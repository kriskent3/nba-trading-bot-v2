import json
import time
import os
import threading
from typing import Any, Dict, Optional
from nsi import config

class ContextualCache:
    """
    Thread-safe observer cache for contextual/NLP signals.
    Implements TTL-based expiration.
    """
    def __init__(self):
        self.cache_path = config.OBSERVER_CACHE_PATH
        self._lock = threading.Lock()
        self._data: Dict[str, Any] = {}
        self._last_updated = 0.0
        self._load()

    def _load(self):
        with self._lock:
            if os.path.exists(self.cache_path):
                try:
                    with open(self.cache_path, 'r') as f:
                        content = json.load(f)
                        self._data = content.get("signals", {})
                        self._last_updated = content.get("timestamp", 0.0)
                except Exception:
                    self._data = {}
                    self._last_updated = 0.0
            else:
                self._data = {}
                self._last_updated = 0.0

    def _save(self):
        # Note: Writing to disk should happen outside the lock if possible, 
        # but for a simple cache, we'll keep it simple.
        try:
            with open(self.cache_path, 'w') as f:
                json.dump({
                    "timestamp": time.time(),
                    "signals": self._data
                }, f)
            self._last_updated = time.time()
        except Exception:
            pass

    def get_signal(self, ticker: str) -> Optional[Dict[str, Any]]:
        """Returns the signal for a ticker if not stale."""
        with self._lock:
            # For this implementation, we consider the whole cache 'fresh' 
            # based on its last global update. 
            # If the cache is older than the TTL, it's stale.
            ttl = getattr(config, 'CONTEXTUAL_TTL_SEC', 300)
            if time.time() - self._last_updated > ttl:
                return None
            return self._data.get(ticker)

    def update_signals(self, new_signals: Dict[str, Any]):
        """Bulk update signals and trigger save."""
        with self._lock:
            self._data.update(new_signals)
            self._save()

# Singleton instance
cache = ContextualCache()
