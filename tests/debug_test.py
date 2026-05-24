import unittest
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from nsi import config
from nsi.observer_cache import update_observer_data, clear_cache, get_observer_data
from nsi.payload_builder import build_payload

class DebugTest(unittest.TestCase):
    def setUp(self):
        self.test_cache_path = Path(__file__).parent.parent / "nsi" / "test_observer_cache.json"
        config.OBSERVER_CACHE_PATH = self.test_cache_path
        clear_cache()

    def tearDown(self):
        clear_cache()
        if self.test_cache_path.exists():
            self.test_cache_path.unlink()

    def test_debug_stale_data(self):
        ticker = "KXNBA-26MAY17LALBOS-ML"
        stat_prob = 0.5
        ctx_prob = 0.7
        mom_prob = 0.3
        
        stale_time = (datetime.now(timezone.utc) - timedelta(seconds=config.PAYLOAD_TTL_SEC + 10)).isoformat()
        
        with open(self.test_cache_path, "w", encoding="utf-8") as f:
            json.dump({
                "contextual_transformer": {"prob": ctx_prob, "as_of_utc": stale_time},
                "momentum_observer": {"prob": mom_prob, "as_of_utc": stale_time}
            }, f)

        print("\n--- DEBUG START ---")
        print(f"Cache file: {self.test_cache_path}")
        print(f"Cache content: {get_observer_data('contextual_transformer')}")
        
        payload = build_payload(
            ticker=ticker,
            market_type="ML",
            current_price=50,
            statistical_prob=stat_prob
        )
        
        print(f"Payload ensemble breakdown: {payload['intelligence_signal']['ensemble_breakdown']}")
        print(f"Payload contextual_transformer_prob: {payload['intelligence_signal']['ensemble_breakdown'].get('contextual_transformer_prob')}")
        print("--- DEBUG END ---\n")

        breakdown = payload["intelligence_signal"]["ensemble_breakdown"]
        self.assertIsNone(breakdown["contextual_transformer_prob"])

if __name__ == "__main__":
    unittest.main()
