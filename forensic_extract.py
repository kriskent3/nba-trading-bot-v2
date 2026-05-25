import requests
import json
from nba_hybrid_master import KalshiClient

def get_performance_data():
    client = KalshiClient()
    headers = client._get_headers('GET', '/portfolio/fills')
    
    # Get Fills (Max limit to catch all since April 24)
    resp = requests.get(client.base_url + '/portfolio/fills', headers=headers, params={'limit': 1000}, timeout=15)
    if resp.status_code != 200:
        return f"Error Fills: {resp.text}"
    fills = resp.json().get('fills', [])
    
    # Get Orders (to find the 'edge' logic if possible, or we'll infer from the bot.log)
    # Actually, the fills contain the price. The 'edge' is price vs ai_prob.
    
    return fills

if __name__ == "__main__":
    data = get_performance_data()
    with open('all_fills.json', 'w') as f:
        json.dump(data, f, indent=4)
    print(f"Extracted {len(data)} fills.")
