import sys
import os
import json
import pickle
import numpy as np

# Add current directory to sys.path to allow importing nsi
sys.path.append(os.getcwd())

from nsi.oracle_v1 import OracleV1
from nsi.payload_builder import build_payload_from_market, _market_implied_prob
from nsi import config

def test_calibration():
    print("--- Testing Calibration ---")
    oracle = OracleV1()
    if oracle.model is None:
        print("[WARN] No calibration model loaded. Using raw probabilities.")
    else:
        print("[INFO] Calibration model loaded.")
        # Test a few values
        test_probs = [0.1, 0.5, 0.9]
        for p in test_probs:
            calibrated = oracle.calibrate(p)
            print(f"Raw: {p:.4f} -> Calibrated: {calibrated:.4f}")
            assert 0 <= calibrated <= 1, "Calibration must be in [0, 1]"

def test_edge_formula():
    print("\n--- Testing Edge Formula ---")
    oracle = OracleV1()
    fair = 0.60
    market = 0.50
    fee = 0.02  # 200 bps
    slippage = 0.01 # 1%
    # expected: 0.60 - 0.50 - 0.02 - 0.01 = 0.07
    edge = oracle.get_edge(fair, market, fee, slippage)
    print(f"Fair: {fair}, Mkt: {market}, Fee: {fee}, Slip: {slippage} -> Edge: {edge:.4f}")
    assert abs(edge - 0.07) < 1e-6, f"Edge calculation mismatch: {edge}"

def test_market_implied_prob():
    print("\n--- Testing Market Implied Prob ---")
    # Test 50 cents
    assert abs(_market_implied_prob(50) - 0.50) < 1e-6
    # Test 1 cent
    assert abs(_market_implied_prob(1) - 0.01) < 1e-6
    # Test 99 cents
    assert abs(_market_implied_prob(99) - 0.99) < 1e-6
    # Test boundary
    assert _market_implied_prob(0) == 0.01
    assert _market_implied_prob(100) == 0.99
    print("All market_implied_prob tests passed.")

def test_payload_v1_1_completeness():
    print("\n--- Testing Payload v1.1 Completeness ---")
    mock_market = {
        "ticker": "KXNBA-26-LAL-ML",
        "yes_bid": 40,
        "yes_ask": 42,
        "last_price": 41,
        "expected_expiration_time": "2026-05-26T22:00:00Z"
    }
    payload = build_payload_from_market(mock_market)
    
    required_keys = [
        "payload_metadata", "contract", "timing", "market_context", 
        "pricing", "uncertainty", "lineage", "intelligence_signal", 
        "execution_directive", "portfolio_context"
    ]
    
    for key in required_keys:
        assert key in payload, f"Missing top-level key: {key}"
    
    # Check v1.1 specific pricing fields
    pricing = payload["pricing"]
    assert "market_implied_prob" in pricing
    assert "fair_prob" in pricing
    assert "edge_net_fees" in pricing
    assert "fee_bps" in pricing
    
    # Check v1.1 specific timing fields
    timing = payload["timing"]
    assert "payload_ttl_sec" in timing
    
    # Check v1.1 specific intelligence_signal
    intel = payload["intelligence_signal"]
    assert "core_prediction" in intel
    assert "ensemble_breakdown" in intel
    
    print("Payload v1.1 structure is complete.")

if __name__ == "__main__":
    try:
        test_calibration()
        test_edge_formula()
        test_market_implied_prob()
        test_payload_v1_1_completeness()
        print("\n✅ ALL VERIFICATION TESTS PASSED")
    except Exception as e:
        print(f"\n❌ VERIFICATION FAILED: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
