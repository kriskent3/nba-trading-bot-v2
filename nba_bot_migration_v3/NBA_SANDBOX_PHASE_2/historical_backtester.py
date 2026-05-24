import os
import json
from odds_scout_v2 import OddsScoutV2

# --- OFFICE RESILIENCE: MOCK HISTORICAL DATA ---
MOCK_HISTORICAL_DATA = [
    {"team": "Denver Nuggets", "opp": "Los Angeles Lakers", "raw_prob": 0.58, "result": "WIN", "team_rest": 2, "opp_rest": 2},
    {"team": "Golden State Warriors", "opp": "Phoenix Suns", "raw_prob": 0.52, "result": "LOSS", "team_rest": 1, "opp_rest": 1},
    {"team": "Boston Celtics", "opp": "New York Knicks", "raw_prob": 0.65, "result": "WIN", "team_rest": 2, "opp_rest": 1},
    {"team": "Milwaukee Bucks", "opp": "Philadelphia 76ers", "raw_prob": 0.55, "result": "WIN", "team_rest": 0, "opp_rest": 2}, # B2B
    {"team": "Minnesota Timberwolves", "opp": "Dallas Mavericks", "raw_prob": 0.48, "result": "WIN", "team_rest": 1, "opp_rest": 1},
    {"team": "Phoenix Suns", "opp": "Utah Jazz", "raw_prob": 0.70, "result": "WIN", "team_rest": 2, "opp_rest": 0},
    {"team": "Sacramento Kings", "opp": "Portland Trail Blazers", "raw_prob": 0.62, "result": "WIN", "team_rest": 1, "opp_rest": 1},
    {"team": "Miami Heat", "opp": "Detroit Pistons", "raw_prob": 0.58, "result": "LOSS", "team_rest": 0, "opp_rest": 2}, # B2B
    {"team": "Oklahoma City Thunder", "opp": "Chicago Bulls", "raw_prob": 0.54, "result": "WIN", "team_rest": 2, "opp_rest": 1},
    {"team": "New York Knicks", "opp": "Cleveland Cavaliers", "raw_prob": 0.45, "result": "LOSS", "team_rest": 1, "opp_rest": 1},
    {"team": "Los Angeles Lakers", "opp": "Phoenix Suns", "raw_prob": 0.48, "result": "WIN", "team_rest": 0, "opp_rest": 2}, # B2B
    {"team": "Denver Nuggets", "opp": "Memphis Grizzlies", "raw_prob": 0.72, "result": "WIN", "team_rest": 1, "opp_rest": 1},
    {"team": "Boston Celtics", "opp": "Washington Wizards", "raw_prob": 0.85, "result": "WIN", "team_rest": 2, "opp_rest": 2},
    {"team": "Golden State Warriors", "opp": "Sacramento Kings", "raw_prob": 0.55, "result": "LOSS", "team_rest": 1, "opp_rest": 0},
    {"team": "Philadelphia 76ers", "opp": "Toronto Raptors", "raw_prob": 0.58, "result": "WIN", "team_rest": 2, "opp_rest": 1},
    {"team": "Milwaukee Bucks", "opp": "Atlanta Hawks", "raw_prob": 0.64, "result": "LOSS", "team_rest": 0, "opp_rest": 2}, # B2B
    {"team": "Phoenix Suns", "opp": "Los Angeles Lakers", "raw_prob": 0.58, "result": "WIN", "team_rest": 1, "opp_rest": 1},
    {"team": "Oklahoma City Thunder", "opp": "Denver Nuggets", "raw_prob": 0.42, "result": "LOSS", "team_rest": 1, "opp_rest": 2},
    {"team": "Sacramento Kings", "opp": "Golden State Warriors", "raw_prob": 0.48, "result": "LOSS", "team_rest": 0, "opp_rest": 1}, # B2B
    {"team": "Miami Heat", "opp": "Minnesota Timberwolves", "raw_prob": 0.52, "result": "LOSS", "team_rest": 1, "opp_rest": 1}
]

def run_historical_backtest():
    print("\n" + "="*50)
    print("--- PHASE 2 SANDBOX: HISTORICAL ALPHA BACKTESTER (2023-24) ---")
    print("="*50)
    
    # Initialize with historical season stats
    scout = OddsScoutV2(season="2023-24")
    
    raw_wins = 0
    adj_wins = 0
    total_trades = 0
    total_pnl = 0.0
    
    print(f"\nSIMULATING 20-GAME SAMPLE FROM 2023-2024 SEASON...")
    print("-" * 60)
    print(f"{'Team':<25} | {'Raw Prob':<10} | {'Adj Prob':<10} | {'Outcome':<8} | {'PnL'}")
    print("-" * 60)
    
    for game in MOCK_HISTORICAL_DATA:
        team = game['team']
        opp = game['opp']
        raw_prob = game['raw_prob']
        outcome = game['result']
        
        # Calculate Adjusted Alpha using historical data (including manual rest injection)
        result = scout.get_adjusted_probability(
            team, opp, 
            manual_raw_prob=raw_prob, 
            manual_team_rest=game['team_rest'], 
            manual_opp_rest=game['opp_rest']
        )
        
        if result:
            adj_prob = result['adjusted_probability']
            is_win = outcome == "WIN"
            
            # 1. Metric: Raw Consensus Win Rate
            if raw_prob > 0.50:
                if is_win: raw_wins += 1
            
            # 2. Metric: Adjusted Alpha Win Rate
            # We only "trade" if Adjusted Prob > 0.50
            if adj_prob > 0.50:
                total_trades += 1
                if is_win: 
                    adj_wins += 1
                    pnl = 100 * (1/raw_prob - 1) # Simplified PnL based on odds
                    total_pnl += pnl
                else:
                    total_pnl -= 100 # LOSS
                    pnl = -100
                
                print(f"{team:<25} | {raw_prob*100:>8.1f}% | {adj_prob*100:>8.1f}% | {outcome:<8} | ${pnl:>7.2f}")
    
    # Calculate Final Metrics
    raw_wr = (raw_wins / 20) * 100 if 20 > 0 else 0
    adj_wr = (adj_wins / total_trades) * 100 if total_trades > 0 else 0
    roi = (total_pnl / (total_trades * 100)) * 100 if total_trades > 0 else 0
    
    print("-" * 60)
    print(f"\nFINAL PERFORMANCE AUDIT (2023-24 SEASON):")
    print(f" -> Total Trades Taken:      {total_trades}")
    print(f" -> Raw Consensus Win Rate:  {raw_wr:.1f}%")
    print(f" -> Adjusted Alpha Win Rate: {adj_wr:.1f}%")
    print(f" -> Total Net PnL:           ${total_pnl:.2f}")
    print(f" -> Strategy ROI:            {roi:.2f}%")
    print("-" * 60)

if __name__ == "__main__":
    run_historical_backtest()
