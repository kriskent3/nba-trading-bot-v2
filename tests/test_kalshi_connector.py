"""Unit tests for Kalshi connector parsing helpers."""

import pytest
from unittest.mock import MagicMock, patch
import requests
import time
from kalshi_connector import KalshiClient

@pytest.fixture
def base_client():
    """Fixture to create a KalshiClient with mocked authentication to avoid environment dependency."""
    with patch("kalshi_connector.load_dotenv"), \
         patch("kalshi_connector.os.getenv") as mock_getenv, \
         patch("kalshi_connector.os.path.exists", return_value=True), \
         patch("builtins.open", MagicMock()), \
         patch("kalshi_connector.serialization.load_pem_private_key"):

        mock_getenv.side_effect = lambda k, default=None: {
            "KALSHI_ENVIRONMENT": "demo",
            "KALSHI_KEY_ID": "fake-key-id",
        }.get(k, default)

        client = KalshiClient(mock_mode=False)
        # Mock the session to avoid real network calls
        client.session = MagicMock(spec=requests.Session)
        # Mock _sign_request to avoid crypto logic if not needed
        client._sign_request = MagicMock(return_value="fake-signature")
        return client

def test_request_with_retry_mock_mode():
    client = KalshiClient(mock_mode=True)
    assert client._request_with_retry("GET", "http://example.com") is None

def test_request_with_retry_success(base_client):
    mock_response = MagicMock()
    mock_response.status_code = 200
    base_client.session.request.return_value = mock_response

    res = base_client._request_with_retry("GET", "https://demo-api.kalshi.co/trade-api/v2/test")

    assert res == mock_response
    assert base_client.session.request.call_count == 1
    mock_response.raise_for_status.assert_called_once()

def test_request_with_retry_fails_then_succeeds(base_client):
    mock_response = MagicMock()
    mock_response.status_code = 200

    # Fail twice with an exception, then succeed
    base_client.session.request.side_effect = [
        Exception("First failure"),
        requests.exceptions.ConnectionError("Second failure"),
        mock_response
    ]

    with patch("time.sleep") as mock_sleep, patch("builtins.print") as mock_print:
        res = base_client._request_with_retry("GET", "https://demo-api.kalshi.co/trade-api/v2/test")

        assert res == mock_response
        assert base_client.session.request.call_count == 3
        assert mock_sleep.call_count == 2
        mock_sleep.assert_any_call(1) # 2^0
        mock_sleep.assert_any_call(2) # 2^1

        # Verify retry logs
        retry_logs = [call.args[0] for call in mock_print.call_args_list if "[RETRY]" in call.args[0]]
        assert len(retry_logs) == 2
        assert "First failure" in retry_logs[0]
        assert "Second failure" in retry_logs[1]

def test_request_with_retry_max_retries_exceeded(base_client):
    base_client.session.request.side_effect = Exception("Persistent failure")

    with patch("time.sleep") as mock_sleep, patch("builtins.print") as mock_print:
        with pytest.raises(Exception) as excinfo:
            base_client._request_with_retry("GET", "https://demo-api.kalshi.co/trade-api/v2/test")

        assert "Persistent failure" in str(excinfo.value)
        assert base_client.session.request.call_count == 3
        assert mock_sleep.call_count == 2 # Sleeps after 1st and 2nd attempt, not after 3rd

        # Verify fatal log
        fatal_logs = [call.args[0] for call in mock_print.call_args_list if "[FATAL]" in call.args[0]]
        assert len(fatal_logs) == 1
        assert "Kalshi connection failed after 3 attempts" in fatal_logs[0]

def test_request_with_retry_http_error(base_client):
    mock_response_fail = MagicMock()
    mock_response_fail.raise_for_status.side_effect = requests.exceptions.HTTPError("403 Forbidden")

    mock_response_success = MagicMock()
    mock_response_success.status_code = 200

    base_client.session.request.side_effect = [mock_response_fail, mock_response_success]

    with patch("time.sleep") as mock_sleep, patch("builtins.print") as mock_print:
        res = base_client._request_with_retry("GET", "https://demo-api.kalshi.co/trade-api/v2/test")

        assert res == mock_response_success
        assert base_client.session.request.call_count == 2

        retry_logs = [call.args[0] for call in mock_print.call_args_list if "[RETRY]" in call.args[0]]
        assert "403 Forbidden" in retry_logs[0]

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
