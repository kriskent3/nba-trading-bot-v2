from nsi.payload_builder import build_payload_from_market
import json

def test_payload_generation():
    market = {
        'ticker': 'KXNBA-LALBOS-SPREAD',
        'yes_bid': 45,
        'yes_ask': 55,
        'last_price': 50,
        'expected_expiration_time': '2026-05-24T00:00:00Z'
    }
    
    payload = build_payload_from_market(market)
    
    print('--- Generated Payload ---')
    print(json.dumps(payload, indent=2))
    
    # 1.1 Check market_implied_prob (mid of 45 and 55 is 50)
    expected_prob = 0.50
    actual_prob = payload['pricing']['market_implied_prob']
    assert actual_prob == expected_prob, f'Expected {expected_prob}, got {actual_prob}'
    
    # 1.5 Check edge_net_fees
    assert 'edge_net_fees' in payload['pricing'], 'Missing edge_net_fees in pricing'
    
    # 1.1 Check market_type
    assert payload['market_context']['market_type'] == 'SPREAD'
    
    print('\n✅ Payload verification successful!')

if __name__ == '__main__':
    try:
        test_payload_generation()
    except Exception as e:
        print(f'\n❌ Payload verification failed: {e}')
        import traceback
        traceback.print_exc()
