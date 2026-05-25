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

def run_stress_test(test_df, train_df, fee_pct, slippage_pct):
    bankroll = 1000.0
    initial_bankroll = 1000.0
    trades = 0
    
    for _, game in test_df.iterrows():
        era = game['ERA']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
        try:
            era_stats = train_df[train_df['ERA'] == era]
            if len(era_stats) == 0: continue
            
            base_prob = (len(era_stats[era_stats['WL'] == 'W']) / len(era_stats)) * 100
            prob = base_prob
            if is_home: prob += 8
            else: prob -= 8
            if rest == 1: prob -= 7 
            if rest >= 3: prob += 3 
            
            # Combo -8.0 logic
            expected_margin = (prob - 50) / 3.3
            p = 1 - norm.cdf(8, expected_margin, 12)
            base_price = 0.28
            
            # Apply Slippage
            price = base_price + slippage_pct
            
            if p > (price + 0.10):
                b = (1.0 - price) / price
                q = 1 - p
                kelly_f = (b * p - q) / b
                stake = min(bankroll * (kelly_f * 0.10), 3000.0)
                
                # Apply Fee
                bankroll -= (stake * fee_pct)
                
                margin = game['PLUS_MINUS']
                trades += 1
                if margin >= 8:
                    bankroll += (stake * b)
                else:
                    bankroll -= stake
        except:
            continue
            
    return round(bankroll, 2)

def main():
    print("Downloading data for BREAKING POINT test...")
    response = requests.get(DATA_URL, timeout=15)
    df = pd.read_csv(io.StringIO(response.text))
    df['GAME_DATE'] = pd.to_datetime(df['GAME_DATE'])
    df = df.sort_values(by=['TEAM_ABBREVIATION', 'GAME_DATE'])
    df['DAYS_REST'] = df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    df['ERA'] = df.apply(define_eras, axis=1)
    df['YEAR_INT'] = df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    
    train_df = df[df['YEAR_INT'] < 2023]
    # FIX: Only look at Home Games to avoid double-counting the same game twice
    test_df = df[(df['YEAR_INT'] >= 2023) & (df['MATCHUP'].str.contains('vs.'))]
    
    frictions = [0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.15]
    results = []
    
    for f in frictions:
        final_bal = run_stress_test(test_df, train_df, f, f)
        results.append({"Friction %": f*100, "Final Bankroll": final_bal, "Status": "PROFIT" if final_bal > 1000 else "FAIL"})
        
    print("\n--- THE BREAKING POINT REPORT ---")
    print(pd.DataFrame(results).to_string(index=False))

if __name__ == "__main__":
    main()
