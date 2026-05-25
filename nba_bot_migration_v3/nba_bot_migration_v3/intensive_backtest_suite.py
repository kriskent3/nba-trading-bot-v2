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

def run_strategy(test_df, train_df, mode="ML", target_spread=0):
    bankroll = 1000.0
    initial_bankroll = 1000.0
    trades = 0
    wins = 0
    max_drawdown = 0
    peak_bankroll = 1000.0
    
    # --- BRUTAL REALITY PARAMETERS II ---
    transaction_fee = 0.02 
    max_stake_allowed = 3000.0 # Increased per user request
    
    forensic_log = []
    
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
            
            p = 0
            base_price = 0
            target = 0
            
            if mode == "ML":
                p = prob / 100
                base_price = 0.55
                target = 0.5
            elif mode == "Spread":
                expected_margin = (prob - 50) / 3.3
                p = 1 - norm.cdf(target_spread, expected_margin, 12)
                base_price = 0.35 if target_spread == 8 else 0.20
                target = target_spread
            elif mode == "Combo":
                expected_margin = (prob - 50) / 3.3
                p = 1 - norm.cdf(target_spread, expected_margin, 12) 
                base_price = 0.28 if target_spread == 8 else 0.15
                target = target_spread
            
            # Slippage
            price = base_price + np.random.uniform(0.01, 0.04)
                
            # --- INSTITUTIONAL EV MATH (Douzas Method) ---
            # 1. Calculate Potential Profit Multiplier (b)
            b = (1.0 - price) / price
            
            # 2. Calculate the 'Sharp' Expected Value
            # Formula: EV = (AI_Prob * Potential_Profit) - (Loss_Prob * Stake)
            ev = (p * b) - (1 - p)
            
            # 3. Apply the 'Institutional Edge' Filter
            # Institutional pros only bet if EV > 0.05 (5% profit expectation per $1)
            if ev > 0.05:
                q = 1 - p
                kelly_f = (b * p - q) / b
                
                raw_stake = bankroll * (kelly_f * 0.10)
                stake = min(raw_stake, max_stake_allowed)
                
                bankroll -= (stake * transaction_fee)
                
                margin = game['PLUS_MINUS']
                trades += 1
                
                outcome = "WIN" if (mode == "ML" and game['WL'] == 'W') or (margin >= target) else "LOSS"
                profit = (stake * b) if outcome == "WIN" else -stake
                
                # Forensic Logging
                forensic_log.append({
                    "Date": game['GAME_DATE'],
                    "Team": game['TEAM_ABBREVIATION'],
                    "Era": era,
                    "Strategy": mode,
                    "AI_Prob": round(p * 100, 2),
                    "Price": round(price, 2),
                    "Stake": round(stake, 2),
                    "Outcome": outcome,
                    "Profit": round(profit, 2)
                })
                
                bankroll += profit
                if outcome == "WIN": wins += 1
                
                if bankroll > peak_bankroll: peak_bankroll = bankroll
                dd = (peak_bankroll - bankroll) / peak_bankroll
                if dd > max_drawdown: max_drawdown = dd
        except:
            continue
    
    # Save the log for the user's preferred strategy (Combo 8)
    if mode == "Combo" and target_spread == 8:
        pd.DataFrame(forensic_log).to_csv("brutal_forensic_log.csv", index=False)
            
    return {
        "Strategy": f"{mode} {target if target > 0 else ''}",
        "ROI %": round(((bankroll/initial_bankroll)-1)*100, 2),
        "Win %": round((wins/trades)*100, 2) if trades > 0 else 0,
        "Trades": trades,
        "Max DD %": round(max_drawdown * 100, 2)
    }

def main():
    print("Downloading historical data for INTENSIVE AUDIT...")
    response = requests.get(DATA_URL, timeout=15)
    df = pd.read_csv(io.StringIO(response.text))
    df['GAME_DATE'] = pd.to_datetime(df['GAME_DATE'])
    df = df.sort_values(by=['TEAM_ABBREVIATION', 'GAME_DATE'])
    df['DAYS_REST'] = df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    df['ERA'] = df.apply(define_eras, axis=1)
    df['YEAR_INT'] = df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    
    train_df = df[df['YEAR_INT'] < 2023]
    test_df = df[(df['YEAR_INT'] >= 2023) & (df['MATCHUP'].str.contains('vs.'))]
    
    results = []
    results.append(run_strategy(test_df, train_df, "ML"))
    results.append(run_strategy(test_df, train_df, "Spread", 8))
    results.append(run_strategy(test_df, train_df, "Spread", 12))
    results.append(run_strategy(test_df, train_df, "Combo", 8))
    results.append(run_strategy(test_df, train_df, "Combo", 12))
    
    print("\n--- INTENSIVE AUDIT RESULTS ---")
    print(pd.DataFrame(results).to_string(index=False))

if __name__ == "__main__":
    main()
