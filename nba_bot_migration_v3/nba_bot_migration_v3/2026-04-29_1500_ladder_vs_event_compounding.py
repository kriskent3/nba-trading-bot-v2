"""
2026-04-29_1500_ladder_vs_event_compounding.py
==============================================
[FIXED] Laddering vs Event-Level Compounding (2022-2023)

FIX: Synthetic pricing is now derived from the SHARP MARKET ML line, not the bot's 
internal probability. This allows the bot to find +EV edges when its model 
disagrees with the market.

SCENARIOS:
  A: Concentrated Laddering  - Ticker-level dedup (allows multiple spreads per game).
  B: Diversified Event-Level - Event-level dedup (only the highest EV ticker per game engine).

Metrics: Final Bankroll, Sharpe Ratio, Max DD %, Win Rate %.
"""

import pandas as pd
import numpy as np
import os, requests, io
from scipy.stats import norm
from datetime import datetime

# --- CONSTANTS ---
STARTING_BANKROLL      = 1000.0
MIN_EV_ML              = 0.10
MIN_EV_SPREAD          = 0.10
MAX_SLIPPAGE           = 0.08
KELLY_FRACTION_ML      = 0.15
KELLY_FRACTION_SPREAD  = 0.10
TARGET_SPREAD          = 8.0
FEE_ADJ                = 0.015

SBR_FILE = "sbr_2022_2023_cleaned.csv"
RESULTS_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def load_data():
    sharp_df = pd.read_csv(SBR_FILE)
    sharp_df['DATE'] = pd.to_datetime(sharp_df['DATE'])
    res = requests.get(RESULTS_URL, timeout=15)
    results_df = pd.read_csv(io.StringIO(res.text))
    results_df['GAME_DATE'] = pd.to_datetime(results_df['GAME_DATE'])
    results_df['YEAR_INT'] = results_df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    
    results_map = {}
    results_22 = results_df[(results_df['YEAR_INT'] == 2022) & (results_df['MATCHUP'].str.contains('vs.'))]
    for _, row in results_22.iterrows():
        key = (row['GAME_DATE'].date(), row['TEAM_ABBREVIATION'])
        results_map[key] = {'WON': row['WL'] == 'W', 'PM': row['PLUS_MINUS'], 'REST': 2}
        
    train_df = results_df[results_df['YEAR_INT'] < 2022]
    era_map = {}
    for team in results_df['TEAM_ABBREVIATION'].unique():
        data = train_df[train_df['TEAM_ABBREVIATION'] == team]
        if len(data) > 0:
            era_map[team] = (len(data[data['WL'] == 'W']) / len(data)) * 100
            
    return sharp_df, results_map, era_map

def generate_tickers(date, team, bot_prob, market_price_ml):
    """
    FIXED: Market spread price is now derived from Market ML price, 
    allowing bot to find EV edge when bot_prob != market_price_ml.
    """
    tickers = []
    
    # 1. Moneyline
    eff_price_ml = min(market_price_ml + FEE_ADJ, 0.99)
    b_ml = (1.0 - eff_price_ml) / eff_price_ml
    ev_ml = (bot_prob - (1 - bot_prob) / b_ml) if b_ml > 0 else -1
    # Standard formula used in bot: (prob * b) - (1 - prob)
    ev_ml = (bot_prob * b_ml) - (1 - bot_prob)
    
    tickers.append({
        'type': 'ML', 
        'ev': ev_ml, 
        'price': market_price_ml, 
        'prob': bot_prob, 
        'ticker': f"ML-{team}"
    })
    
    # 2. Spreads
    # Derived MARKET margin (the "sharp" expectation)
    market_expected_margin = ((market_price_ml * 100) - 50) / 3.3
    
    # Derived BOT margin (the "internal" expectation)
    bot_expected_margin = ((bot_prob * 100) - 50) / 3.3
    
    for offset in [0, 2, 4, 6, 8]:
        spread_val = TARGET_SPREAD + offset
        
        # What the market thinks the spread prob is
        market_spread_prob = (1 - norm.cdf(spread_val, market_expected_margin, 12))
        
        # What the bot thinks the spread prob is
        bot_spread_prob = (1 - norm.cdf(spread_val, bot_expected_margin, 12))
        
        # Market price = Market prob + slight buffer
        price_spread = max(0.05, min(market_spread_prob + 0.02, 0.95))
        
        eff_price_sp = min(price_spread + FEE_ADJ, 0.99)
        b_sp = (1.0 - eff_price_sp) / eff_price_sp
        ev_sp = (bot_spread_prob * b_sp) - (1 - bot_spread_prob)
        
        tickers.append({
            'type': 'SPREAD', 
            'ev': ev_sp, 
            'price': price_spread, 
            'prob': bot_spread_prob, 
            'target': spread_val,
            'ticker': f"SP-{team}-{spread_val}"
        })
        
    return tickers

def run_sim(sharp_df, results_map, era_map, use_event_dedup):
    bankroll = STARTING_BANKROLL
    peak = bankroll
    max_dd = 0.0
    daily_returns = []
    trades_log = []

    for curr_date, group in sharp_df.groupby('DATE'):
        prev_br = bankroll
        
        for _, row in group.iterrows():
            team = row['TEAM']
            date = row['DATE'].date()
            result = results_map.get((date, team))
            if not result: continue
            
            # AI Win Prob
            base_wr = era_map.get(team, 50.0)
            prob_val = base_wr + (8 if row['IS_HOME'] else -8)
            # Add rest days effect
            rest = result['REST']
            if rest == 1: prob_val -= 7
            if rest >= 3: prob_val += 3
            prob_val = max(5, min(prob_val, 95))
            bot_prob = prob_val / 100.0
            
            game_tickers = generate_tickers(date, team, bot_prob, row['SHARP_PROB'])
            
            # Filter by EV and Slippage before selection
            valid_tickers = []
            for t in game_tickers:
                min_ev = MIN_EV_ML if t['type'] == 'ML' else MIN_EV_SPREAD
                if t['ev'] > min_ev:
                    valid_tickers.append(t)
            
            if not valid_tickers: continue

            if use_event_dedup:
                # Group by type and take best EV
                final_selection = []
                ml_options = [t for t in valid_tickers if t['type'] == 'ML']
                if ml_options:
                    final_selection.append(max(ml_options, key=lambda x: x['ev']))
                sp_options = [t for t in valid_tickers if t['type'] == 'SPREAD']
                if sp_options:
                    final_selection.append(max(sp_options, key=lambda x: x['ev']))
            else:
                final_selection = valid_tickers
                
            for t in final_selection:
                eff_price = min(t['price'] + FEE_ADJ, 0.99)
                b = (1.0 - eff_price) / eff_price
                fraction = KELLY_FRACTION_ML if t['type'] == 'ML' else KELLY_FRACTION_SPREAD
                
                # Full Kelly f: (b*p - q) / b
                f = (b * t['prob'] - (1 - t['prob'])) / b
                stake = bankroll * f * fraction
                
                if stake > 0:
                    win = result['WON'] if t['type'] == 'ML' else (result['PM'] >= t['target'])
                    profit = (stake * b) if win else -stake
                    bankroll += profit
                    trades_log.append({'win': win, 'profit': profit})
                    
                    if bankroll > peak: peak = bankroll
                    dd = (peak - bankroll) / peak
                    max_dd = max(max_dd, dd)

        daily_returns.append((bankroll - prev_br) / prev_br if prev_br > 0 else 0)

    # Metrics
    win_rate = sum(1 for t in trades_log if t['win']) / len(trades_log) if trades_log else 0
    sharpe = (np.mean(daily_returns) / np.std(daily_returns) * np.sqrt(252)) if len(daily_returns) > 1 and np.std(daily_returns) > 0 else 0
    
    return bankroll, sharpe, max_dd, win_rate, len(trades_log)

def main():
    print("=== LADDER VS EVENT-LEVEL COMPOUNDING ANALYSIS (FIXED) ===")
    sharp_df, results_map, era_map = load_data()
    
    print("\nRunning Scenario A: Concentrated Laddering (Ticker-Level)...")
    br_a, sharpe_a, dd_a, wr_a, count_a = run_sim(sharp_df, results_map, era_map, False)
    
    print("Running Scenario B: Diversified Event-Level (Event-Level)...")
    br_b, sharpe_b, dd_b, wr_b, count_b = run_sim(sharp_df, results_map, era_map, True)
    
    print("\n" + "="*80)
    print(f"{'Metric':<25} | {'Scenario A (Ladder)':>22} | {'Scenario B (Event)':>22}")
    print("-" * 80)
    print(f"{'Total Trades':<25} | {count_a:>22} | {count_b:>22}")
    print(f"{'Final Bankroll':<25} | ${br_a:>21,.2f} | ${br_b:>21,.2f}")
    print(f"{'ROI':<25} | {((br_a/STARTING_BANKROLL)-1)*100:>21.1f}% | {((br_b/STARTING_BANKROLL)-1)*100:>21.1f}%")
    print(f"{'Sharpe Ratio':<25} | {sharpe_a:>22.2f} | {sharpe_b:>22.2f}")
    print(f"{'Max Drawdown':<25} | {dd_a*100:>21.1f}% | {dd_b*100:>21.1f}%")
    print(f"{'Win Rate':<25} | {wr_a*100:>21.1f}% | {wr_b*100:>21.1f}%")
    print("="*80)
    
    print("\nVERDICT:")
    if br_a > br_b:
        print(f"Scenario A (Laddering) generated more absolute wealth (${br_a - br_b:,.2f} extra profit).")
    else:
        print(f"Scenario B (Event-Level) generated more absolute wealth (${br_b - br_a:,.2f} extra profit).")
        
    if sharpe_b > sharpe_a:
        print(f"Scenario B (Event-Level) is more efficient (Sharpe: {sharpe_b:.2f} vs {sharpe_a:.2f}).")
    else:
        print(f"Scenario A (Laddering) is more efficient (Sharpe: {sharpe_a:.2f} vs {sharpe_b:.2f}).")

if __name__ == "__main__":
    main()
