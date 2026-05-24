import sys
import os
import unittest
from unittest.mock import MagicMock, patch

# Add project root to sys.path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from nsi.strategist_v0 import evaluate_directive, apply_strategist
from nsi.payload_builder import build_payload, build_payload_from_market
from nsi.config import SIZE_DOWN_FACTOR

class TestPhase3Integration(unittest.TestCase):

    def setUp(self):
        self.mock_market = {
            "ticker": "KXNBA-26MAY17LALBOS-ML",
            "yes_bid": 45,
            "yes_ask": 47,
            "last_price": 46,
            "expected_expiration_time": "2026-05-17T23:00:00Z"
        }
        self.mock_portfolio_ctx = {
            "event_exposure_usd": 150.0,  # Above the 100.0 threshold in strategist
            "daily_pnl_usd": 10.0,
            "correlation_group": "26MAY17LALBOS"
        }

    def test_strategist_size_down(self):
        """Verify that high exposure triggers SIZE_DOWN and reduces stake."""
        # ai_prob=0.6, market_prob=0.46, conviction=0.8, edge=0.12 (>= EDGE_MIN 0.10)
        directive = evaluate_directive(
            ai_prob=0.6,
            market_implied_prob=0.46,
            conviction=0.8,
            edge_net_fees=0.12,
            current_exposure=150.0,
        )
        
        self.assertEqual(directive["safety_flag"], "SIZE_DOWN")
        
        # Base stake: min(50, 0.12 * 500 * 0.8) = 48; SIZE_DOWN_FACTOR 0.5 -> 24.0
        self.assertAlmostEqual(directive["target_stake_usd"], 24.0)

    def test_payload_includes_portfolio_context(self):
        """Verify that the payload builder includes the provided portfolio context."""
        payload = build_payload_from_market(self.mock_market, portfolio_context=self.mock_portfolio_ctx)
        
        self.assertEqual(payload["portfolio_context"]["event_exposure_usd"], 150.0)
        self.assertEqual(payload["portfolio_context"]["correlation_group"], "26MAY17LALBOS")

    def test_strategist_apply_with_client(self):
        """Verify apply_strategist correctly uses the client for portfolio context."""
        mock_client = MagicMock()
        # Mock get_portfolio_context return via the client dependency in apply_strategist
        # Note: apply_strategist calls get_portfolio_context(event_id, kalshi_client)
        
        # We need to mock the function inside the module where it's used
        with patch("nsi.portfolio_manager.get_portfolio_context") as mock_get_ctx:
            mock_get_ctx.return_value = self.mock_portfolio_ctx
            
            # Build a simple payload
            payload = build_payload_from_market(self.mock_market, portfolio_context=self.mock_portfolio_ctx)
            
            # Apply strategist
            updated_payload = apply_strategist(payload, kalshi_client=mock_client)
            
            # Verify exposure was retrieved and used
            # strategist evaluates edge=0.08, conviction=0.8 (from ensemble)
            # exposure=150 triggers SIZE_DOWN
            self.assertEqual(updated_payload["execution_directive"]["risk_mitigation"]["safety_flag"], "SIZE_DOWN")
            mock_get_ctx.assert_called_once()

if __name__ == "__main__":
    unittest.main()
