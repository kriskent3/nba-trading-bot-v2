"""Observer cache — manages timestamped probabilities for different NSI observers."""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from nsi import config

logger = logging.getLogger(__name__)

def _load_cache() -> Dict[str, Dict[str, Any]]:
    """Load the cache from the configured JSON file."""
    cache_path = config.OBSERVER_CACHE_PATH
    if not cache_path.exists():
        return {}
    try:
        with open(cache_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.error(f"Failed to load observer cache from {cache_path}: {e}")
        return {}

def _save_cache(cache: Dict[str, Dict[str, Any]]) -> None:
    """Save the cache to the configured JSON file."""
    cache_path = config.OBSERVER_CACHE_PATH
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=2)
    except OSError as e:
        logger.error(f"Failed to save observer cache to {cache_path}: {e}")

def get_observer_data(observer_id: str) -> Optional[Dict[str, Any]]:
    """
    Retrieve data for a specific observer.
    Returns: {'prob': float, 'as_of_utc': str} or None
    """
    cache = _load_cache()
    return cache.get(observer_id)

def update_observer_data(observer_id: str, prob: float, as_of_utc: Optional[str] = None) -> None:
    """
    Update or insert data for a specific observer.
    If as_of_utc is not provided, use current UTC time in ISO-8601 format.
    """
    if as_of_utc is None:
        as_of_utc = datetime.now(timezone.utc).isoformat()

    cache = _load_cache()
    cache[observer_id] = {
        "prob": float(prob),
        "as_of_utc": as_of_utc
    }
    _save_cache(cache)

def clear_cache() -> None:
    """Delete the cache file."""
    if config.OBSERVER_CACHE_PATH.exists():
        try:
            config.OBSERVER_CACHE_PATH.unlink()
        except OSError as e:
            logger.error(f"Failed to clear observer cache: {e}")
