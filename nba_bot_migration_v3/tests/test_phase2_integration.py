import unittest
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nsi import config
from nsi.observer_cache import update_observer_data, clear_cache
from nsi.payload_builder import build_payload

class TestPhase2Integration(unittest.TestCase):
    def setUp(self):
        # Use a local test cache file
        self.test_cache_path = Path(__file__).parent.parent / "nsi" / "test_observer_cache.json"
        config.OBSERVER_CACHE_PATH = self.test_cache_path
        clear_cache()

    def tearDown(self):
        clear_cache()
        if self.test_cache_path.exists():
            self.test_cache_path.unlink()

    def test_fresh_observer_data(self):
        """Verify that fresh observer data is correctly incorporated into the payload."""
        ticker = "KXNBA-26MAY17LALBOS-ML"
        stat_prob = 0.5
        ctx_prob = 0.7
        mom_prob = 0.3
        
        # Update cache with fresh data
        update_observer_data("contextual_transformer", ctx_prob)
        update_observer_data("momentum_observer", mom_prob)
        
        payload = build_payload(
            ticker=ticker,
            market_type="ML",
            current_price=50,
            statistical_prob=stat_prob
        )
        
        breakdown = payload["intelligence_signal"]["ensemble_breakdown"]
        self.assertAlmostEqual(breakdown["contextual_transformer_prob"], ctx_prob)
        self.assertAlmostEqual(breakdown["momentum_observer_prob"], mom_prob)
        self.assertAlmostEqual(breakdown["statistical_observer_prob"], stat_prob)

    def test_stale_observer_data(self):
        """Verify that stale observer data is ignored (falls back to statistical_prob)."""
        ticker = "KXNBA-26MAY17LALBOS-ML"
        stat_prob = 0.5
        ctx_prob = 0.7
        mom_prob = 0.3
        
        # Update cache with stale data (older than TTL)
        stale_time = (datetime.now(timezone.utc) - timedelta(seconds=config.PAYLOAD_TTL_SEC + 10)).isoformat()
        
        # Manually update the cache to simulate staleness since update_observer_data uses now()
        with open(self.test_cache_path, "w", encoding="utf-8") as f:
            json.dump({
                "contextual_transformer": {"prob": ctx_prob, "as_of_utc": stale_time},
                "momentum_observer": {"prob": mom_prob, "as_of_utc": stale_time}
            }, f)

        payload = build_payload(
            ticker=ticker,
            market_type="ML",
            current_price=50,
            statistical_prob=stat_prob
        )
        
        breakdown = payload["intelligence_signal"]["ensemble_breakdown"]
        # According to oracle_v0.py, if ctx_prob is None, it becomes stat_prob
        # But the breakdown dictionary uses:
        # "contextual_transformer_prob": ctx if contextual_prob is not None else None
        # Since we pass None to combine_observers, it should be None in the breakdown.
        self.assertIsNone(breakdown["contextual_transformer_prob"])
        self.assertIsNone(breakdown["momentum_observer_prob"])
        self.assertAlmostEqual(breakdown["statistical_observer_prob"], stat_prob)

if __name__ == "__main__":
    unittest.main()
