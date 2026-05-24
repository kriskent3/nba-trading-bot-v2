"""Tests for NSI payload adapter and builder."""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

_BOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_BOT_DIR))

from nsi.payload_adapter import payload_to_game_data
from nsi.payload_builder import build_payload
from nsi.statistical_observer import predict_cover_prob


class TestPayloadAdapter(unittest.TestCase):
    def test_fixture_roundtrip(self) -> None:
        fixture_path = _BOT_DIR / "tests" / "fixtures" / "sample_payload_v1_1.json"
        with open(fixture_path, encoding="utf-8") as f:
            payload = json.load(f)
        game_data = payload_to_game_data(payload)
        self.assertEqual(game_data["ticker"], payload["market_context"]["ticker"])
        self.assertEqual(game_data["type"], "SPREAD")
        self.assertAlmostEqual(game_data["ai_prob"], 0.58, places=4)
        self.assertAlmostEqual(game_data["statistical_observer_prob"], 0.55, places=4)
        self.assertEqual(game_data["price"], 52)

    def test_builder_has_v11_blocks(self) -> None:
        payload = build_payload(
            ticker="KXNBA-26MAY17DEMO-ATL-ML",
            market_type="ML",
            price_cents=48,
            statistical_prob=0.54,
        )
        self.assertIn("pricing", payload)
        self.assertIn("lineage", payload)
        self.assertIn("contract", payload)
        game_data = payload_to_game_data(payload)
        self.assertIn("ai_prob", game_data)

    def test_statistical_observer_neutral_fallback(self) -> None:
        prob = predict_cover_prob({"Spread": -3.5, "Home_Away": 1})
        self.assertGreaterEqual(prob, 0.0)
        self.assertLessEqual(prob, 1.0)


if __name__ == "__main__":
    unittest.main()
