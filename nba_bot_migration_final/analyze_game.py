import requests
import json
from nba_hybrid_master import KalshiClient

def analyze_game_pnl(game_id):
    client = KalshiClient()
    headers = client._get_headers('GET', '/portfolio/fills')
    resp = requests.get(client.base_url + '/portfolio/fills', headers=headers, params={'limit': 200}, timeout=15)
    if resp.status_code != 200:
        return f"Error: {resp.text}"
    
    fills = resp.json().get('fills', [])
    game_fills = [f for f in fills if game_id in f.get('ticker', '')]
    
    # Game Result: BOS 128 - PHI 96 (BOS by 32)
    # ML Winner: BOS
    # Spread Winner: BOS-19.5 (since 32 > 19.5)
    
    report = []
    total_cost = 0
    total_payout = 0
    wins = 0
    total_contracts = 0
    
    for f in game_fills:
        ticker = f['ticker']
        price = float(f['yes_price_dollars'])
        count = float(f['count_fp'])
        fee = float(f.get('fee_cost', 0))
        cost = (price * count) + fee
        total_cost += cost
        total_contracts += count
        
        is_win = False
        if "BOS19" in ticker: # Boston win by 20+
            is_win = True
            payout = count * 1.0
            wins += 1
        elif "-PHI" in ticker: # Philly win ML
            is_win = False
            payout = 0
        else:
            payout = 0
            
        total_payout += payout
        report.append({
            "ticker": ticker,
            "count": count,
            "price": price,
            "fee": fee,
            "cost": cost,
            "payout": payout,
            "status": "WIN" if is_win else "LOSS"
        })
        
    return {
        "fills": report,
        "total_cost": total_cost,
        "total_payout": total_payout,
        "net_pnl": total_payout - total_cost,
        "win_rate": (wins / len(report)) * 100 if report else 0
    }

if __name__ == "__main__":
    res = analyze_game_pnl("26APR26BOSPHI")
    print(json.dumps(res, indent=2))
