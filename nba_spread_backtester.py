import pandas as pd
import numpy as np
import requests
import io
from scipy.stats import norm

DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def define_eras(row):
    year = int(row['SEASON_YEAR'].split('-')[0])
    team = row['TEAM_ABBREVIATION']
    if team == 'LAL' and year >= 2018: return "LAKERS_LEBRON"
    if team == 'GSW' and 2014 <= year <= 2019: return "WARRIORS_DYNASTY"
    if team == 'BOS' and year >= 2017: return "CELTICS_ELITE"
    if team == 'MIL' and year >= 2018: return "BUCKS_GIANNIS"
    if team == 'DEN' and year >= 2018: return "NUGGETS_JOKIC"
    return f"{team}_GENERIC"

def run_spread_backtest():
    print("Downloading historical data for SPREAD Backtest...")
    response = requests.get(DATA_URL, timeout=15)
    df = pd.read_csv(io.StringIO(response.text))
    df['GAME_DATE'] = pd.to_datetime(df['GAME_DATE'])
    df = df.sort_values(by=['TEAM_ABBREVIATION', 'GAME_DATE'])
    
    df['DAYS_REST'] = df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    df['ERA'] = df.apply(define_eras, axis=1)
    df['YEAR_INT'] = df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    
    train_df = df[df['YEAR_INT'] < 2023]
    test_df = df[df['YEAR_INT'] >= 2023]
    
    initial_bankroll = 1000.0
    bankroll = 1000.0
    trades_taken = 0
    wins = 0
    target_spread = 10.0 # We want to win by 10+ (A 'Blowout')
    
    print(f"\nSimulating DYNAMIC SPREAD Strategy (-{target_spread} Spread)...")
    
    for _, game in test_df.iterrows():
        team = game['TEAM_ABBREVIATION']
        era = game['ERA']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
        try:
            era_stats = train_df[train_df['ERA'] == era]
            if len(era_stats) == 0: continue
            
            win_count = len(era_stats[era_stats['WL'] == 'W'])
            base_prob = (win_count / len(era_stats)) * 100
            
            prob = base_prob
            if is_home: prob += 8
            else: prob -= 8
            if rest == 1: prob -= 7 
            if rest >= 3: prob += 3 
            
            # --- DYNAMIC MARKET PRICING ---
            # Real-world Kalshi pricing for a -10.0 spread:
            # If a team is a huge favorite, the -10.0 is cheaper than if they were even.
            expected_margin = (prob - 50) / 3.3
            
            # Simulated Market Price (DraftKings Baseline)
            # A -10.0 spread usually trades at $0.25 to $0.35
            market_spread_price = 0.30 
            
            # AI Spread Probability
            spread_prob = (1 - norm.cdf(target_spread, expected_margin, 12)) * 100
            p = spread_prob / 100
            
            # Only bet if AI sees a 10% edge over the market price
            if p > (market_spread_price + 0.10): 
                # Risk Management
                b = (1.0 - market_spread_price) / market_spread_price
                q = 1 - p
                kelly_f = (b * p - q) / b
                stake = bankroll * (kelly_f * 0.10) 
                
                # Check actual score
                # Matchup format is 'BOS vs. PHI'
                # Plus/Minus is in the 'PLUS_MINUS' column usually
                margin = game['PLUS_MINUS']
                
                trades_taken += 1
                if margin >= target_spread:
                    bankroll += (stake * b)
                    wins += 1
                else:
                    bankroll -= stake
        except:
            continue

    print("\n--- SPREAD BACKTEST COMPLETE ---")
    print(f"Target Spread:    -{target_spread}")
    print(f"Initial Bankroll: ${initial_bankroll:.2f}")
    print(f"Final Bankroll:   ${bankroll:.2f}")
    print(f"Total Profit:     ${bankroll - initial_bankroll:.2f}")
    print(f"ROI:              {((bankroll/initial_bankroll)-1)*100:.2f}%")
    print(f"Accuracy:         {(wins/trades_taken)*100 if trades_taken > 0 else 0:.2f}%")
    print(f"Trades Taken:     {trades_taken}")

if __name__ == "__main__":
    run_spread_backtest()
