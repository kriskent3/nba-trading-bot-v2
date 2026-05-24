import json
from datetime import datetime, timezone
from unittest.mock import MagicMock
from nsi.strategist_v0 import apply_strategist

def test_strategist():
    # Mock payload
    payload = {
        "payload_metadata": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat()
        },
        "contract": {
            "event_id": "26MAY17LALBOS"
        },
        "market_context": {
            "ticker": "KXNBA-26MAY17LALBOS",
            "market_liquidity": {
                "bid_depth_usd": 100.0,
                "ask_depth_usd": 100.0
            }
        },
        "intelligence_signal": {
            "core_prediction": {
                "ai_prob": 0.6,
                "conviction_score": 0.8,
                "fair_prob": 0.65
            }
        },
        "pricing": {
            "market_implied_prob": 0.5,
            "edge_net_fees": 0.1,
            "payload_ttl_sec": 120
        },
        "timing": {
            "quote_as_of_utc": datetime.now(timezone.utc).isoformat(),
            "payload_ttl_sec": 120
        },
        "execution_directive": {}
    }

    # Mock KalshiClient
    mock_client = MagicMock()
    mock_client.mock_mode = False
    mock_client.get_positions.return_value = {
        "market_positions": [
            {
                "ticker": "KXNBA-26MAY17LALBOS",
                "value_usd": 50.0
            }
        ]
    }

    print("Running apply_strategist test...")
    updated_payload = apply_strategist(payload, kalshi_client=mock_client)
    
    print("\nUpdated Payload Directive:")
    print(json.dumps(updated_payload["execution_directive"], indent=2))
    
    directive = updated_payload["execution_directive"]
    
    # Assertions
    assert "action" in directive
    assert "target_stake_usd" in directive
    assert "risk_mitigation" in directive
    assert "safety_flag" in directive["risk_mitigation"]
    assert "reduce_only" in directive
    
    # Check portfolio context integration
    assert "portfolio_context" in updated_payload
    assert updated_payload["portfolio_context"]["event_exposure_usd"] == 50.0
    
    print("\nTest passed!")

if __name__ == "__main__":
    try:
        test_strategist()
    except Exception as e:
        print(f"\nTest failed: {e}")
        import traceback
        traceback.print_exc()
