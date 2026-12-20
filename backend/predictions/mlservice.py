"""Loads the trusted model artifact once and reports its health.

The model is only ever loaded through `promotion_ml.load_trusted_pipeline`, which checks the file exists,
the metadata schema, the major version, the feature schema, the class labels and the SHA-256 checksum
before `joblib.load` is called. The application never trains a model.
"""
import json
import logging
import threading

from django.conf import settings

from promotion_ml import ModelArtifactError, load_trusted_pipeline

log = logging.getLogger("promotion")
_lock = threading.Lock()
_state = {"loaded": False, "pipeline": None, "metadata": None, "error": None}


def get_model(force_reload=False):
    """Return (pipeline, metadata). Raises ModelArtifactError if the artifact is unusable."""
    with _lock:
        # A failed load is tried again on the next call, so fixing the file or .env needs no cache reset.
        if force_reload or not _state["loaded"] or _state["error"]:
            _state.update(loaded=True, pipeline=None, metadata=None, error=None)
            try:
                pipeline, meta = load_trusted_pipeline(
                    settings.MODEL_PATH, settings.MODEL_METADATA_PATH, settings.MODEL_EXPECTED_MAJOR_VERSION)
                _state.update(pipeline=pipeline, metadata=meta)
                log.info("Loaded promotion model %s (%s)", meta.get("model_version"), meta.get("algorithm"))
            except ModelArtifactError as exc:
                _state["error"] = str(exc)
                log.error("Promotion model unavailable: %s", exc)
        if _state["error"]:
            raise ModelArtifactError(_state["error"])
        return _state["pipeline"], _state["metadata"]


def reset_cache():
    with _lock:
        _state.update(loaded=False, pipeline=None, metadata=None, error=None)


def model_health():
    try:
        _, meta = get_model()
        return {"ok": True, "metadata": meta, "error": None}
    except ModelArtifactError as exc:
        return {"ok": False, "metadata": None, "error": str(exc)}


def artifact_paths():
    """The absolute paths the app reads the model from, for the health page and `check_model`."""
    return [("Model file", settings.MODEL_PATH), ("Model metadata", settings.MODEL_METADATA_PATH),
            ("Training report", settings.TRAINING_REPORT_PATH)]


def training_report():
    try:
        return json.loads(settings.TRAINING_REPORT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def drift_warnings(features: dict, meta: dict) -> list[str]:
    """Flag inputs outside the 1st–99th percentile range seen in training (a simple drift signal)."""
    stats = (meta or {}).get("training", {}).get("feature_stats", {})
    warnings = []
    for name, value in features.items():
        s = stats.get(name)
        if s is None or value is None or not isinstance(value, (int, float)):
            continue
        lo, hi = s.get("p01", s.get("min")), s.get("p99", s.get("max"))
        if lo is not None and hi is not None and not (lo <= value <= hi):
            warnings.append(f"{name.replace('_', ' ')} = {value:g} is outside the usual training range "
                            f"({lo:g} to {hi:g}).")
    return warnings
