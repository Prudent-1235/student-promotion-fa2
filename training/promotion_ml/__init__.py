"""Shared machine-learning code for the FA2 student promotion project.

The notebook and the Django application import the same feature engineering,
input validation and model-loading code, so training and live inference stay
consistent.
"""
from .schema import (  # noqa: F401
    BASE_NUMERIC_FEATURES, CATEGORICAL_FEATURES, MODEL_INPUT_COLUMNS,
    ENGINEERED_FEATURES, CLASS_LABELS, ALLOWED_PROGRAMMES, ALLOWED_LEVELS,
)
from .features import AcademicFeatureEngineer, engineer_features  # noqa: F401
from .validation import validate_record, validate_frame  # noqa: F401
from .inference import (  # noqa: F401
    ModelArtifactError, load_trusted_pipeline, predict_frame, review_action,
)

__version__ = "1.0.0"
