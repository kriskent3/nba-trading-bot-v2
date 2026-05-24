import json

# Game Results
RESULTS = {
    "26APR24BOSPHI": {"winner": "BOS", "margin": 14},
    "26APR25MINDEN": {"winner": "MIN", "margin": 16},
    "26APR25NYKATL": {"winner": "NYK", "margin": 16},
    "26APR25OKCPHX": {"winner": "OKC", "margin": 12},
    "26APR25DETORL": {"winner": "ORL", "margin": 8},
    "26APR26BOSPHI": {"winner": "BOS", "margin": 32},
    "26APR26LALHOU": {"winner": "HOU", "margin": 19},
    "26APR27DETORL": {"winner": None, "margin": None}, # Future/Ongoing
    "26APR28ATLNYK": {"winner": None, "margin": None}, # Future
    "26APR28PHIBOS": {"winner": None, "margin": None}  # Future
}

def analyze():
    with open('all_fills.json', 'r') as f:
        fills = json.load(f)
    
    global_stats = {"cost": 0, "payout": 0, "wins": 0, "total": 0}
    ml_stats = {"cost": 0, "payout": 0, "wins": 0, "total": 0, "trades": []}
    combo_stats = {"cost": 0, "payout": 0, "wins": 0, "total": 0, "trades": []}
    
    for f in fills:
        ticker = f['ticker']
        # Extract game ID (e.g., 26APR24BOSPHI)
        parts = ticker.split('-')
        game_id = parts[1]
        team_suffix = parts[2]
        
        # Extract team and target spread (if any)
        team = "".join([c for c in team_suffix if c.isalpha()])
        spread_val = "".join([c for c in team_suffix if c.isdigit()])
        spread_val = int(spread_val) if spread_val else 0
        
        res = RESULTS.get(game_id)
        if not res or res['winner'] is None:
            continue # Skip future/incomplete games for PnL
            
        cost = (float(f['yes_price_dollars']) * float(f['count_fp'])) + float(f.get('fee_cost', 0))
        is_win = False
        
        if "KXNBAGAME" in ticker:
            # Moneyline
            if team == res['winner']:
                is_win = True
            bucket = ml_stats
        else:
            # Spread
            # If our team won by MORE than the spread value
            if team == res['winner'] and res['margin'] >= spread_val:
                is_win = True
            bucket = combo_stats
            
        payout = float(f['count_fp']) if is_win else 0
        
        # Update Stats
        global_stats['cost'] += cost
        global_stats['payout'] += payout
        if is_win: global_stats['wins'] += 1
        global_stats['total'] += 1
        
        bucket['cost'] += cost
        bucket['payout'] += payout
        if is_win: bucket['wins'] += 1
        bucket['total'] += 1
        bucket['trades'].append({
            "ticker": ticker, "cost": cost, "payout": payout, "profit": payout - cost, "is_win": is_win
        })
        
    # Sort for Decision Attribution
    all_trades = ml_stats['trades'] + combo_stats['trades']
    all_trades.sort(key=lambda x: x['profit'], reverse=True)
    top_wins = all_trades[:3]
    top_losses = sorted(all_trades, key=lambda x: x['profit'])[:3]
    
    return {
        "global": global_stats,
        "ml": ml_stats,
        "combo": combo_stats,
        "top_wins": top_wins,
        "top_losses": top_losses
    }

if __name__ == "__main__":
    report = analyze()
    print(json.dumps(report, indent=2))
