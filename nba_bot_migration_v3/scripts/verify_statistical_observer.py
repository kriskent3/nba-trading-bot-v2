"""Verify XGBoost model + feature DB load for NSI statistical observer."""

from __future__ import annotations

import os
import sys

# Allow `python scripts\verify_statistical_observer.py` from repo root
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from nsi import config
from nsi.feature_state import FeatureState
from nsi.statistical_observer import last_load_error, model_available, predict_cover_prob


def main() -> None:
    print("Python:", sys.executable)
    try:
        import xgboost  # noqa: F401

        print("xgboost import: OK", getattr(xgboost, "__version__", "?"))
    except ImportError as exc:
        print("xgboost import: FAILED —", exc)
        print()
        print("Install into THIS interpreter (copy/paste):")
        print(f'  "{sys.executable}" -m pip install "xgboost>=2.0.0"')
        print("Then re-run:")
        print("  python scripts\\verify_statistical_observer.py")
        return

    print("MODEL_PATH:", config.MODEL_PATH, "exists=" + str(config.MODEL_PATH.is_file()))
    print("ENGINEERED_CSV:", config.ENGINEERED_CSV, "exists=" + str(config.ENGINEERED_CSV.is_file()))
    print("FEATURE_STATE_DB:", config.FEATURE_STATE_DB, "exists=" + str(config.FEATURE_STATE_DB.is_file()))
    print("model_available:", model_available())
    if not model_available():
        print("load_error:", last_load_error())
        return

    from nsi.oracle_v1 import OracleV1

    oracle = OracleV1()
    fs = FeatureState()
    try:
        for team in ("SAS", "OKC", "NYK", "CLE", "LAL", "BOS"):
            feats = fs.get_features(team)
            in_db = fs.feature_as_of_utc(team) is not None
            raw = predict_cover_prob(feats)
            fair = float(oracle.calibrate(raw))
            print(
                f"  {team}: P(cover)={raw:.4f} fair_cal={fair:.4f} "
                f"in_db={in_db} PTS_L5={feats['Team_Avg_PTS_L5']:.1f}"
            )
    finally:
        fs.close()
    print("OK — statistical observer ready")


if __name__ == "__main__":
    main()
