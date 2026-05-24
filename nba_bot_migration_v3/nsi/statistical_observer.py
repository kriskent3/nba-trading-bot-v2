"""XGBoost statistical observer — P(cover spread) from engineered features."""

from __future__ import annotations

from typing import Any

from nsi import config

_model = None
_load_error: str | None = None


def _load_model():
    global _model, _load_error
    if _model is not None or _load_error is not None:
        return _model
    path = config.MODEL_PATH
    if not path.is_file():
        _load_error = f"Model not found: {path}"
        return None
    try:
        from xgboost import XGBClassifier
    except ImportError:
        _load_error = "xgboost not installed"
        return None
    try:
        model = XGBClassifier()
        model.load_model(str(path))
        _model = model
        return _model
    except Exception as exc:
        _load_error = str(exc)
        return None


def model_available() -> bool:
    return _load_model() is not None


def last_load_error() -> str | None:
    _load_model()
    return _load_error


def predict_cover_prob(features: dict[str, Any]) -> float:
    """Return probability that the team covers the spread (0–1)."""
    model = _load_model()
    row = {name: float(features.get(name, config.DEFAULT_FEATURE_VALUES[name])) for name in config.STATISTICAL_FEATURES}
    if model is None:
        # Neutral fallback when model file missing (keeps pipeline alive in CI).
        spread = float(row.get("Spread", 0.0))
        return 0.5 + max(-0.15, min(0.15, -spread * 0.01))

    import numpy as np

    X = np.array([[row[name] for name in config.STATISTICAL_FEATURES]], dtype=float)
    proba = model.predict_proba(X)[0]
    if len(proba) >= 2:
        return float(proba[1])
    return float(proba[0])
