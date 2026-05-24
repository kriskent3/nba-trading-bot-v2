"""Unit tests for Kalshi connector parsing helpers."""

from kalshi_connector import KalshiClient


def test_parse_balance_from_cents():
    assert KalshiClient._parse_balance_payload({"balance": 12_345}) == 123.45

def test_parse_balance_from_dollar_string():
    assert KalshiClient._parse_balance_payload({"balance_dollars": "99.50"}) == 99.50

def test_parse_balance_prefers_nonzero_dollars_field():
    data = {"balance_dollars": "10.00", "balance": 999_999}
    assert KalshiClient._parse_balance_payload(data) == 10.0

def test_parse_balance_uses_cents_when_dollars_zero():
    data = {"balance_dollars": "0.00", "balance": 50_000}
    assert KalshiClient._parse_balance_payload(data) == 500.0

def test_strategist_uses_calibrated_prob_for_buy():
    from nsi.strategist_v0 import apply_strategist
    payload = {
        "timing": {"quote_as_of_utc": "2099-01-01T00:00:00+00:00", "payload_ttl_sec": 120},
        "pricing": {
            "market_implied_prob": 0.23,
            "fair_prob": 0.78,
            "edge_net_fees": 0.52,
        },
        "intelligence_signal": {
            "core_prediction": {
                "ai_prob": 0.5,
                "calibrated_prob": 0.78,
                "conviction_score": 0.5,
            }
        },
        "execution_directive": {"action": "HOLD", "risk_mitigation": {"safety_flag": "PROCEED"}},
    }
    out = apply_strategist(payload)
    assert out["execution_directive"]["action"] == "BUY"

def test_normalize_market_dollar_quotes():
    market = {"ticker": "KXNBA-TEST", "yes_bid_dollars": "0.43", "yes_ask_dollars": "0.45"}
    out = KalshiClient._normalize_market(market)
    assert out["yes_bid"] == 43
    assert out["yes_ask"] == 45

def test_get_account_value_mock():
    client = KalshiClient(mock_mode=True)
    # In mock mode, _fetch_balance_info returns None
    assert client.get_account_value() is None

def test_get_account_value_with_data():
    client = KalshiClient(mock_mode=True)
    # Manually patch the return value of _fetch_balance_info for testing
    # We need to bypass the real network call in mock mode
    
    # For testing purposes, we'll create a subclass that overrides _fetch_balance_info
    class MockClient(KalshiClient):
        def _fetch_balance_info(self):
            return {"balance_dollars": "100.00", "portfolio_value": 5000}
    
    client = MockClient(mock_mode=True)
    # 100.00 + 50.00 = 150.0
    assert client.get_account_value() == 150.0

def test_get_account_value_large_data():
    client = KalshiClient(mock_mode=True)
    class MockClient(KalshiClient):
        def _fetch_balance_info(self):
            return {"balance_dollars": "100.00", "portfolio_value": 50000}
    
    client = MockClient(mock_mode=True)
    # 100.00 + 500.00 = 600.0
    assert client.get_account_value() == 600.0
