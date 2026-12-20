"""Explainable feature engineering shared by training and deployment."""
import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin

from .schema import MODEL_INPUT_COLUMNS


def _safe_ratio(num, den):
    num = pd.to_numeric(num, errors="coerce")
    den = pd.to_numeric(den, errors="coerce")
    out = num / den.where(den > 0)
    return out.replace([np.inf, -np.inf], np.nan)


def engineer_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``df`` with the engineered academic features added.

    Missing inputs give missing engineered values; inside the training
    pipeline they are imputed by an imputer fitted on training folds only.
    In deployment, records with missing inputs never reach this function
    because validation returns NOT_SCORED first.
    """
    out = df.copy()
    out["pass_rate"] = _safe_ratio(out["passed_modules"], out["registered_modules"])
    out["fail_rate"] = _safe_ratio(out["failed_modules"], out["registered_modules"])
    out["credit_completion_rate"] = _safe_ratio(out["earned_credits"], out["registered_credits"])
    out["credit_shortfall"] = (pd.to_numeric(out["registered_credits"], errors="coerce")
                               - pd.to_numeric(out["earned_credits"], errors="coerce"))
    out["semester_change"] = (pd.to_numeric(out["semester_2_avg"], errors="coerce")
                              - pd.to_numeric(out["semester_1_avg"], errors="coerce"))
    out["reassessment_rate"] = _safe_ratio(out["reassessment_modules"], out["registered_modules"])
    core = pd.to_numeric(out["core_modules_failed"], errors="coerce")
    out["has_core_failure"] = np.where(core.isna(), np.nan, (core > 0).astype(float))
    return out


class AcademicFeatureEngineer(BaseEstimator, TransformerMixin):
    """Pipeline step: selects the approved inputs and adds engineered features."""

    def fit(self, X, y=None):
        missing = [c for c in MODEL_INPUT_COLUMNS if c not in X.columns]
        if missing:
            raise ValueError(f"Missing model input columns: {missing}")
        return self

    def transform(self, X):
        X = pd.DataFrame(X).copy()
        missing = [c for c in MODEL_INPUT_COLUMNS if c not in X.columns]
        if missing:
            raise ValueError(f"Missing model input columns: {missing}")
        X = X[MODEL_INPUT_COLUMNS].copy()
        for c in MODEL_INPUT_COLUMNS:
            if c != "programme":
                X[c] = pd.to_numeric(X[c], errors="coerce").astype(float)
        return engineer_features(X)

    def get_feature_names_out(self, input_features=None):
        from .schema import ENGINEERED_FEATURES
        return np.array(MODEL_INPUT_COLUMNS + ENGINEERED_FEATURES, dtype=object)
