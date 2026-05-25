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

def run_hybrid_backtest():
    print("Downloading historical data...")
    response = requests.get(DATA_URL, timeout=15)
    df = pd.read_csv(io.StringIO(response.text))
    df['GAME_DATE'] = pd.to_datetime(df['GAME_DATE'])
    
    # Sort chronologically so we can walk forward day-by-day
    df = df.sort_values(by=['GAME_DATE', 'TEAM_ABBREVIATION'])
    
    df['DAYS_REST'] = df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    df['ERA'] = df.apply(define_eras, axis=1)
    df['YEAR_INT'] = df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    
    train_df = df[df['YEAR_INT'] < 2023]
    test_df = df[df['YEAR_INT'] >= 2023]
    
    bankroll = 1000.0
    initial_bankroll = 1000.0
    
    trade_log = []
    
    TARGET_SPREAD = 10.0
    KELLY_ML = 0.25
    KELLY_SPREAD = 0.10
    KALSHI_FEE_SLIPPAGE = 0.015 # 1.5 cents per contract in slippage/fees
    
    print("\nSimulating DUAL-ENGINE Hybrid Strategy (Day-by-Day)...")
    
    # Calculate base probabilities for Eras
    era_win_rates = {}
    for era in train_df['ERA'].unique():
        stats = train_df[train_df['ERA'] == era]
        if len(stats) > 0:
            era_win_rates[era] = (len(stats[stats['WL'] == 'W']) / len(stats)) * 100

    for _, game in test_df.iterrows():
        team = game['TEAM_ABBREVIATION']
        era = game['ERA']
        
        if era not in era_win_rates: continue
        
        base_prob = era_win_rates[era]
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
        prob = base_prob
        if is_home: prob += 8
        else: prob -= 8
        if rest == 1: prob -= 7 
        if rest >= 3: prob += 3 
        
        # Determine Market Pricing (Kalshi does NOT have traditional sportsbook Vig)
        # We only apply the 1.5 cent Kalshi Taker Fee as slippage.
        fair_market_price = base_prob / 100.0
        market_price_ml = fair_market_price + KALSHI_FEE_SLIPPAGE
        
        p = prob / 100.0
        
        # 1. Evaluate Safety Engine (ML)
        trade_taken = False
        outcome_wl = "WIN" if game['WL'] == 'W' else "LOSS"
        
        if p > 0.58 and market_price_ml < 0.58:
            q = 1 - p
            b = (1.0 - market_price_ml) / market_price_ml
            kelly_f = (b * p - q) / b
            
            if kelly_f > 0:
                stake = bankroll * (kelly_f * KELLY_ML)
                profit = (stake * b) if outcome_wl == "WIN" else -stake
                
                trade_log.append({
                    "Date": game['GAME_DATE'],
                    "Engine": "ML",
                    "Team": team,
                    "Prob": round(p, 3),
                    "Price": round(market_price_ml, 3),
                    "Stake": round(stake, 2),
                    "Outcome": outcome_wl,
                    "Profit": round(profit, 2)
                })
                bankroll += profit
                trade_taken = True
                
        # 2. Evaluate Growth Engine (Combo 10+)
        # Market spread price usually around 0.30 for -10.0 spread, + fees
        market_price_spread = 0.30 + KALSHI_FEE_SLIPPAGE
        
        expected_margin = (prob - 50) / 3.3
        spread_prob = (1 - norm.cdf(TARGET_SPREAD, expected_margin, 12))
        
        if spread_prob > (market_price_spread + 0.10):
            q_sp = 1 - spread_prob
            b_sp = (1.0 - market_price_spread) / market_price_spread
            kelly_f_sp = (b_sp * spread_prob - q_sp) / b_sp
            
            if kelly_f_sp > 0:
                stake_sp = bankroll * (kelly_f_sp * KELLY_SPREAD)
                
                margin = game['PLUS_MINUS'] if 'PLUS_MINUS' in game else 0
                outcome_sp = "WIN" if margin >= TARGET_SPREAD else "LOSS"
                profit_sp = (stake_sp * b_sp) if outcome_sp == "WIN" else -stake_sp
                
                trade_log.append({
                    "Date": game['GAME_DATE'],
                    "Engine": "SPREAD",
                    "Team": team,
                    "Prob": round(spread_prob, 3),
                    "Price": round(market_price_spread, 3),
                    "Stake": round(stake_sp, 2),
                    "Outcome": outcome_sp,
                    "Profit": round(profit_sp, 2)
                })
                bankroll += profit_sp

    df_log = pd.DataFrame(trade_log)
    df_log.to_csv("hybrid_forensic_log.csv", index=False)
    
    print("\n--- SIMULATION COMPLETE ---")
    print(f"Total Trades: {len(df_log)}")
    print(f"Final Bankroll: ${bankroll:.2f}")

if __name__ == "__main__":
    run_hybrid_backtest()
