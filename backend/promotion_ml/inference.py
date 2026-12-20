"""Trusted model loading and advisory prediction."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .schema import CLASS_LABELS, ENGINEERED_FEATURES, MODEL_INPUT_COLUMNS
from .features import engineer_features
from .validation import validate_record

SUPPORTED_METADATA_SCHEMA = "fa2-promotion-model/1"


class ModelArtifactError(RuntimeError):
    """Raised when the model file is missing, altered or incompatible."""


def sha256_of(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_trusted_pipeline(model_path, metadata_path, expected_major_version=1):
    """Load a pipeline only if it matches its metadata (hash, schema, version).

    Joblib files can execute code when loaded, so a file is loaded only from
    our own artifact folder and only when its SHA-256 matches the metadata
    written at export time.
    """
    model_path, metadata_path = Path(model_path), Path(metadata_path)
    if not model_path.exists():
        raise ModelArtifactError(f"Model file not found at {model_path}. Check that this file exists, or fix MODEL_DIR in .env "
            f"(run 'python manage.py check_model' to see where the app is looking).")
    if not metadata_path.exists():
        raise ModelArtifactError(f"Model metadata not found at {metadata_path}.")
    meta = json.loads(metadata_path.read_text(encoding="utf-8"))
    if meta.get("metadata_schema") != SUPPORTED_METADATA_SCHEMA:
        raise ModelArtifactError("Unsupported model metadata format.")
    version = str(meta.get("model_version", "0"))
    if int(version.split(".")[0]) != expected_major_version:
        raise ModelArtifactError(
            f"Incompatible model version {version}; this application expects {expected_major_version}.x.")
    if meta.get("feature_schema", {}).get("input_columns") != MODEL_INPUT_COLUMNS:
        raise ModelArtifactError("Model feature schema does not match the application's input schema.")
    if meta.get("class_labels") != CLASS_LABELS:
        raise ModelArtifactError("Model class labels do not match the application's labels.")
    actual = sha256_of(model_path)
    if actual != meta.get("artifact_sha256"):
        raise ModelArtifactError("Model file checksum does not match its metadata; refusing to load it.")
    import joblib
    pipeline = joblib.load(model_path)
    if list(pipeline.classes_) != CLASS_LABELS:
        raise ModelArtifactError("Loaded model classes do not match the metadata.")
    return pipeline, meta


def review_action(label: str, top_score: float) -> str:
    if top_score < 0.6:
        return "Low-confidence score: Registrar performs a full manual review before confirming."
    return {
        "PROMOTED": "Registrar verifies official records and regulations, then confirms or returns.",
        "REPEAT": "Registrar checks failed core modules and regulations; consider academic counselling.",
        "REVIEW": "Refer to the academic review panel; Registrar confirms only after review.",
    }[label]


def predict_frame(pipeline, df: pd.DataFrame) -> pd.DataFrame:
    """Score each row of ``df`` or mark it NOT_SCORED with reasons.

    Returns the original inputs, the engineered features, status, predicted
    historical label, one score column per class and the review action.
    Scores are model outputs, not calibrated probabilities.
    """
    df = df.copy()
    reasons = [validate_record(r) for r in df.to_dict(orient="records")]
    eng = engineer_features(df.reindex(columns=list(df.columns) + [c for c in MODEL_INPUT_COLUMNS if c not in df.columns]))
    result = df.copy()
    for c in ENGINEERED_FEATURES:
        result[c] = eng[c].round(4)
    result["status"] = ["NOT_SCORED" if r else "SCORED" for r in reasons]
    result["reason"] = ["; ".join(r) if r else "" for r in reasons]
    result["predicted_label"] = None
    for label in CLASS_LABELS:
        result[f"score_{label}"] = np.nan
    result["review_action"] = "Correct the source record; no recommendation issued."
    ok = result["status"] == "SCORED"
    if ok.any() and "preprocess" in getattr(pipeline, "named_steps", {}):
        # The model must only ever see finite numbers. Validation should already guarantee this;
        # this second check makes sure no NaN or Inf ever reaches the classifier.
        Z = np.asarray(pipeline.named_steps["preprocess"].transform(df.loc[ok, MODEL_INPUT_COLUMNS]), dtype=float)
        bad = ~np.isfinite(Z).all(axis=1)
        if bad.any():
            idx = result.index[ok][bad]
            result.loc[idx, "status"] = "NOT_SCORED"
            result.loc[idx, "reason"] = "Model inputs were not finite after preprocessing."
            ok = result["status"] == "SCORED"
    if ok.any():
        X = df.loc[ok, MODEL_INPUT_COLUMNS]
        proba = pipeline.predict_proba(X)
        labels = np.array(pipeline.classes_)[proba.argmax(axis=1)]
        result.loc[ok, "predicted_label"] = labels
        for i, label in enumerate(pipeline.classes_):
            result.loc[ok, f"score_{label}"] = proba[:, i].round(4)
        result.loc[ok, "review_action"] = [review_action(l, p.max()) for l, p in zip(labels, proba)]
    return result
