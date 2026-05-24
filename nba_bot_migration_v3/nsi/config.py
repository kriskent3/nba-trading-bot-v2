"""NSI configuration — paths and thresholds from environment."""

from __future__ import annotations

import os
from pathlib import Path

_BOT_DIR = Path(__file__).resolve().parent.parent

PAYLOAD_VERSION = os.getenv("NSI_PAYLOAD_VERSION", "1.1.0")
SOURCE_ID = os.getenv("NSI_SOURCE_ID", "NSI_ORACLE_ALPHA_01")
EDGE_MIN = float(os.getenv("NSI_EDGE_MIN", "0.10"))
PAYLOAD_TTL_SEC = int(os.getenv("NSI_PAYLOAD_TTL_SEC", "120"))
KALSHI_FEE_BPS = int(os.getenv("NSI_KALSHI_FEE_BPS", "200"))
OBSERVER_CACHE_PATH = Path(os.getenv("NSI_OBSERVER_CACHE_PATH", str(_BOT_DIR / "nsi" / "observer_cache.json")))
NLP_REFRESH_INTERVAL_SEC = int(os.getenv("NSI_NLP_REFRESH_INTERVAL_SEC", "60"))
NSI_MOCK_MODE = os.getenv("NSI_MOCK_MODE", "1").strip().lower() in ("1", "true", "yes")
NSI_PAPER_MODE = os.getenv("NSI_PAPER_MODE", "1").strip().lower() in ("1", "true", "yes")
NSI_LIVE_TRADING = os.getenv("NSI_LIVE_TRADING", "0").strip().lower() in ("1", "true", "yes")
NSI_LIVE_MAX_CONTRACTS = max(1, int(os.getenv("NSI_LIVE_MAX_CONTRACTS", "1")))
NSI_MAX_ORDERS_PER_SCAN = max(1, int(os.getenv("NSI_MAX_ORDERS_PER_SCAN", "1")))
NSI_REFRESH_FEATURES_ON_START = os.getenv("NSI_REFRESH_FEATURES", "0").strip().lower() in (
    "1",
    "true",
    "yes",
)
SIZE_DOWN_FACTOR = float(os.getenv("NSI_SIZE_DOWN_FACTOR", "0.5"))
EVENT_EXPOSURE_SIZE_DOWN_USD = float(os.getenv("NSI_EVENT_EXPOSURE_SIZE_DOWN_USD", "100.0"))
NSI_LIQUIDITY_THRESHOLD_USD = float(os.getenv("NSI_LIQUIDITY_THRESHOLD_USD", "100.0"))
NSI_ENABLED = os.getenv("NSI_ENABLED", "1").strip().lower() in ("1", "true", "yes")
EXPECTED_SLIPPAGE = float(os.getenv("NSI_EXPECTED_SLIPPAGE", "0.015"))
DEFAULT_PAYLOAD_TTL_SEC = PAYLOAD_TTL_SEC

FEATURE_STATE_DB = Path(os.getenv("NSI_FEATURE_STATE_DB", str(_BOT_DIR / "nsi" / "feature_state.db")))

STATISTICAL_FEATURES = [
    "H2H_Win_Pct_Last_10",
    "Top_Scorer_Point_Std_Dev_L5",
    "Rest_Advantage",
    "Team_Avg_PTS_L5",
    "Team_Avg_Opp_PTS_L5",
    "Home_Away",
    "Spread",
]

DEFAULT_FEATURE_VALUES = {
    "H2H_Win_Pct_Last_10": 0.5,
    "Top_Scorer_Point_Std_Dev_L5": 5.0,
    "Rest_Advantage": 0.0,
    "Team_Avg_PTS_L5": 110.0,
    "Team_Avg_Opp_PTS_L5": 110.0,
    "Home_Away": 1,
    "Spread": 0.0,
}


def _first_existing_dir(candidates: list[Path]) -> Path | None:
    for path in candidates:
        if path.is_dir():
            return path
    return None


def resolve_nba_quant_lab_root() -> Path:
    env_root = os.getenv("NBA_QUANT_LAB_ROOT")
    if env_root:
        return Path(env_root)
    found = _first_existing_dir(
        [
            Path(r"D:\NBA_QUANT_LAB"),
            Path(r"C:\Users\krisk\Downloads\NBA_QUANT_LAB"),
            Path.home() / "Downloads" / "NBA_QUANT_LAB",
        ]
    )
    if found:
        return found
    return Path(r"C:\Users\krisk\Downloads\NBA_QUANT_LAB")


NBA_QUANT_LAB_ROOT = resolve_nba_quant_lab_root()


def resolve_model_path() -> Path:
    env_model = os.getenv("NSI_MODEL_PATH")
    if env_model:
        return Path(env_model)
    default = NBA_QUANT_LAB_ROOT / "3_model_training" / "nba_spread_model.json"
    if default.is_file():
        return default
    alt = Path(r"D:\NBA_QUANT_LAB\3_model_training\nba_spread_model.json")
    if alt.is_file():
        return alt
    return default


MODEL_PATH = resolve_model_path()
ENGINEERED_CSV = NBA_QUANT_LAB_ROOT / "2_raw_csv_storage" / "engineered_features_data.csv"
