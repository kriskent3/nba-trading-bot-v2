from nba_hybrid_master import KalshiClient
import requests

def test_tickers():
    client = KalshiClient()
    headers = client._get_headers("GET", "/markets")
    params = {"series_ticker": "KXNBASPREAD", "status": "open", "limit": 5}
    resp = requests.get(f"{client.base_url}/markets", headers=headers, params=params, timeout=15)
    markets = resp.json().get('markets', [])
    print("Found Spreads:")
    for m in markets:
        print(f"Ticker: {m['ticker']} | Title: {m.get('title', '')}")

if __name__ == "__main__":
    test_tickers()
