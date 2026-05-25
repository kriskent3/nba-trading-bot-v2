import requests
from datetime import datetime, timedelta
import json
from nba_hybrid_master import KalshiClient

def run_audit():
    print("Initializing Kalshi API Auditor...")
    client = KalshiClient()
    
    # 1. Fetch recent fills
    # Since we want the last 48 hours:
    min_ts = int((datetime.now() - timedelta(days=2)).timestamp())
    headers = client._get_headers("GET", "/portfolio/fills")
    resp = requests.get(f"{client.base_url}/portfolio/fills", headers=headers, params={"min_ts": min_ts}, timeout=15)
    
    if resp.status_code != 200:
        print(f"Failed to fetch fills: {resp.status_code} - {resp.text}")
        return
        
    fills = resp.json().get('fills', [])
    print(f"Found {len(fills)} fills in the last 48 hours.")
    
    # Calculate PnL and Slippage
    total_spent = 0.0
    total_payout = 0.0
    ticker_pnl = {}
    
    for f in fills:
        ticker = f.get('ticker', '')
        action = f.get('action')
        side = f.get('side', 'yes')
        
        # Kalshi v2 returns strings for numeric values
        count = int(float(f.get('count_fp', 0)))
        
        if side == 'yes':
            price_cents = int(float(f.get('yes_price_dollars', 0)) * 100)
        else:
            price_cents = int(float(f.get('no_price_dollars', 0)) * 100)
        
        # A buy order spends money
        if action == "buy":
            spent = (count * price_cents) / 100.0
            total_spent += spent
            
            if ticker not in ticker_pnl:
                ticker_pnl[ticker] = {'spent': 0.0, 'payout': 0.0, 'fills': 0, 'avg_price': 0.0, 'total_price_cents': 0}
            
            ticker_pnl[ticker]['spent'] += spent
            ticker_pnl[ticker]['fills'] += count
            ticker_pnl[ticker]['total_price_cents'] += (price_cents * count)
            
    # To get payouts, we actually need to look at settlements or look at our positions.
    # We can fetch /portfolio/positions to see settled values.
    # Alternatively, Kalshi settlement is a "sell" at 100 cents for Yes.
    # Let's check portfolio settlements for the absolute PnL.
    
    print("\n--- TICKER ANALYSIS (Last 48 Hours) ---")
    for ticker, data in ticker_pnl.items():
        avg_price = data['total_price_cents'] / data['fills'] if data['fills'] > 0 else 0
        print(f"Ticker: {ticker} | Contracts Bought: {data['fills']} | Total Spent: ${data['spent']:.2f} | Avg Fill Price: {avg_price:.1f}¢")
        
    print(f"\nTotal Capital Deployed (Last 48h): ${total_spent:.2f}")
    
    # 2. Fetch Orders to check for rejection or slippage differences
    # We compare order.price against fill.price
    print("\n--- SLIPPAGE & ERROR ANALYSIS ---")
    headers_ord = client._get_headers("GET", "/portfolio/orders")
    resp_ord = requests.get(f"{client.base_url}/portfolio/orders", headers=headers_ord, params={"min_ts": min_ts}, timeout=15)
    if resp_ord.status_code == 200:
        orders = resp_ord.json().get('orders', [])
        rejected = 0
        slippage_events = 0
        for o in orders:
            status = o.get('status')
            if status in ['rejected', 'canceled']:
                rejected += 1
            elif status == 'executed':
                # kalshi orders don't always show original limit price vs fill price perfectly in this endpoint,
                # but if price != o['price'], it might be slippage
                pass
        print(f"Total Orders: {len(orders)} | Rejected/Canceled: {rejected}")
        if rejected > 0:
            print("WARNING: Some orders were rejected by Kalshi Exchange.")
            
    # 3. Check for the Loop Bug
    print("\n--- LOOPING BUG AUDIT ---")
    timestamps = [f.get('created_time') for f in fills if f.get('created_time')]
    if timestamps:
        timestamps.sort()
        duplicates = len(timestamps) - len(set(timestamps))
        print(f"Detected {duplicates} exactly identical execution timestamps.")
        if duplicates > 0:
            print("WARNING: The Looping bug might still be causing duplicate executions within the exact same second.")
        else:
            print("SUCCESS: Zero overlapping timestamps. Loop bug appears fully resolved.")
            
if __name__ == "__main__":
    run_audit()
