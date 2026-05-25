import requests
import time
import json
from nba_hybrid_master import KalshiClient

def get_recent_fills():
    client = KalshiClient()
    headers = client._get_headers('GET', '/portfolio/fills')
    resp = requests.get(client.base_url + '/portfolio/fills', headers=headers, params={'limit': 100}, timeout=15)
    if resp.status_code != 200:
        return []
    return resp.json().get('fills', [])

if __name__ == "__main__":
    fills = get_recent_fills()
    if fills:
        print(json.dumps(fills[0], indent=2))
        print("\n--- ALL NBA FILLS ---")
        for f in fills:
            if 'KXNBA' in f.get('ticker', ''):
                # Guessing keys based on previous experience with Kalshi V2
                ticker = f.get('ticker')
                price = f.get('yes_price', f.get('price', 0))
                count = f.get('count', f.get('size', 0))
                time_str = f.get('created_time', f.get('ts', ''))
                print(f"{ticker} | {count} | {price} | {time_str}")
