import requests
import time
from nba_hybrid_master import KalshiClient

def get_active_positions():
    client = KalshiClient()
    headers = client._get_headers('GET', '/portfolio/positions')
    # Use V2 endpoint
    resp = requests.get(client.base_url + '/portfolio/positions', headers=headers, timeout=15)
    if resp.status_code != 200:
        print(f"Error: {resp.status_code} - {resp.text}")
        return []
    
    positions = resp.json().get('positions', [])
    # Filter for active NBA positions
    active = [p for p in positions if 'KXNBA' in p['ticker'] and p['position_abs'] > 0]
    return active

if __name__ == "__main__":
    active = get_active_positions()
    print("TICKER|SIZE|AVG_PRICE")
    for p in active:
        print(f"{p['ticker']}|{p['position_abs']}|{p['avg_cost_price']}")
