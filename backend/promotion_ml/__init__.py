"""Runtime copy of the promotion feature package used by the web app.

The saved pipeline in `model/` refers to these classes, so this package must match the copy in
`training/promotion_ml` that the notebook used to export the model. The web app never imports
anything from `training/`.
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
