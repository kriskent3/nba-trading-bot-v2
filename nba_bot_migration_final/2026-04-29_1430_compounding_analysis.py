"""
2026-04-29_1430_compounding_analysis.py
========================================
Compounding Sensitivity Analysis (2022-2023)

Compares 4 staking models using the 10% Sniper EV and Event-Level Deduplication.

SCENARIOS:
  A: Fixed $50 Max Stake (Current Live limit).
  B: Fixed $150 Max Stake.
  C: Conservative Compounding (Max Stake = 2% of bankroll).
  D: Full Kelly Compounding (No Max Stake cap).

Metrics: Final Bankroll, Max DD ($), Recovery Time (days).
"""

import pandas as pd
import numpy as np
import os, requests, io
from scipy.stats import norm
from datetime import datetime, timedelta

# --- CONSTANTS ---
STARTING_BANKROLL      = 1000.0
MIN_EV_ML              = 0.10  # Sniper Mode
MIN_EV_SPREAD          = 0.10  # Sniper Mode
MAX_SLIPPAGE           = 0.08
KELLY_FRACTION_ML      = 0.15
KELLY_FRACTION_SPREAD  = 0.10  # Using 10% of Kelly per live bot/previous tests
TARGET_SPREAD          = 8.0
ML_CONTRACTS           = 5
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
        
    results_all = results_df[results_df['YEAR_INT'] == 2022].sort_values('GAME_DATE')
    results_all['DAYS_REST'] = results_all.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    for _, row in results_all.iterrows():
        key = (row['GAME_DATE'].date(), row['TEAM_ABBREVIATION'])
        if key in results_map:
            results_map[key]['REST'] = row['DAYS_REST'] if pd.notna(row['DAYS_REST']) else 2

    # Simple Era win rates
    train_df = results_df[results_df['YEAR_INT'] < 2022]
    era_map = {}
    for team in results_all['TEAM_ABBREVIATION'].unique():
        # Using team as era for simplicity in this stress test
        data = train_df[train_df['TEAM_ABBREVIATION'] == team]
        if len(data) > 0:
            era_map[team] = (len(data[data['WL'] == 'W']) / len(data)) * 100
            
    return sharp_df, results_map, era_map

def run_sim(sharp_df, results_map, era_map, scenario_name):
    bankroll = STARTING_BANKROLL
    peak = bankroll
    max_dd_dollars = 0.0
    recovery_start_date = None
    max_recovery_days = 0
    
    equity_history = [(sharp_df['DATE'].min(), bankroll)]
    trades_log = []

    for _, row in sharp_df.iterrows():
        team = row['TEAM']
        date = row['DATE'].date()
        is_home = row['IS_HOME']
        market_price_ml = row['SHARP_PROB']
        
        result = results_map.get((date, team))
        if not result: continue
        
        rest = result['REST']
        won_game = result['WON']
        plus_minus = result['PM']
        
        # AI Logic
        base_wr = era_map.get(team, 50.0)
        prob_val = base_wr
        if is_home: prob_val += 8
        else: prob_val -= 8
        if rest == 1: prob_val -= 7
        if rest >= 3: prob_val += 3
        prob_val = max(5, min(prob_val, 95))
        p = prob_val / 100.0

        # Evaluate ML
        eff_price_ml = min(market_price_ml + FEE_ADJ, 0.99)
        b_ml = (1.0 - eff_price_ml) / eff_price_ml
        ev_ml = (p * b_ml) - (1 - p)
        
        # Evaluate Spread
        expected_margin = ((p * 100) - 50) / 3.3
        spread_prob = (1 - norm.cdf(TARGET_SPREAD, expected_margin, 12))
        # Simulated Kalshi price for spread (fair + 8% vig + fee)
        price_spread = max(0.05, min(spread_prob * 1.08, 0.95))
        eff_price_sp = min(price_spread + FEE_ADJ, 0.99)
        b_sp = (1.0 - eff_price_sp) / eff_price_sp
        ev_sp = (spread_prob * b_sp) - (1 - spread_prob)

        # Decide Trade (Event-Level Dedup: One per game, prioritize Spread if both valid)
        trade = None
        if ev_sp > MIN_EV_SPREAD:
            f = ((b_sp * spread_prob) - (1 - spread_prob)) / b_sp
            raw_stake = bankroll * f * KELLY_FRACTION_SPREAD
            # Apply Scenario Caps
            if scenario_name == 'A':   stake = min(raw_stake, 50.0)
            elif scenario_name == 'B': stake = min(raw_stake, 150.0)
            elif scenario_name == 'C': stake = min(raw_stake, bankroll * 0.02)
            else:                      stake = raw_stake # No cap
            
            if stake > 0:
                trade = {'win': plus_minus >= TARGET_SPREAD, 'stake': stake, 'b': b_sp}
        elif ev_ml > MIN_EV_ML:
            # Fixed 5 contracts for ML as per live bot
            stake = 5 * market_price_ml
            # In compounding scenarios, maybe ML also scales? 
            # Prompt says Scenario D lets Kelly dictate. But ML in bot is fixed.
            # We'll stick to fixed for ML unless it's Scenario C/D
            if scenario_name in ['C', 'D']:
                f_ml = ((b_ml * p) - (1 - p)) / b_ml
                stake = bankroll * f_ml * KELLY_FRACTION_ML
            
            if stake > 0:
                trade = {'win': won_game, 'stake': stake, 'b': b_ml}

        if trade:
            profit = (trade['stake'] * trade['b']) if trade['win'] else -trade['stake']
            bankroll += profit
            equity_history.append((row['DATE'], bankroll))
            
            # Drawdown and Recovery
            if bankroll > peak:
                if recovery_start_date:
                    days = (row['DATE'] - recovery_start_date).days
                    max_recovery_days = max(max_recovery_days, days)
                    recovery_start_date = None
                peak = bankroll
            else:
                dd = peak - bankroll
                max_dd_dollars = max(max_dd_dollars, dd)
                if not recovery_start_date:
                    recovery_start_date = row['DATE']

    return {
        'final_br': bankroll,
        'max_dd_dollars': max_dd_dollars,
        'max_recovery_days': max_recovery_days,
        'history': equity_history
    }

def main():
    print("=== COMPOUNDING SENSITIVITY ANALYSIS (2022-2023) ===")
    sharp_df, results_map, era_map = load_data()
    
    scenarios = ['A', 'B', 'C', 'D']
    names = {
        'A': 'Fixed $50',
        'B': 'Fixed $150',
        'C': '2% Bankroll',
        'D': 'Full Kelly'
    }
    
    results = {}
    for s in scenarios:
        print(f"Running Scenario {s}: {names[s]}...")
        results[s] = run_sim(sharp_df, results_map, era_map, s)
        
    # Table Output
    print("\n" + "="*80)
    print(f"{'Scenario':<20} | {'Final BR':<12} | {'ROI %':<8} | {'Max DD ($)':<12} | {'Recov (Days)':<12}")
    print("-" * 80)
    for s in scenarios:
        res = results[s]
        roi = ((res['final_br'] / STARTING_BANKROLL) - 1) * 100
        print(f"{names[s]:<20} | ${res['final_br']:>10.2f} | {roi:>7.1f}% | ${res['max_dd_dollars']:>10.2f} | {res['max_recovery_days']:>12}")
    print("="*80)

    # Tipping Point Analysis
    hist_a = results['A']['history']
    hist_d = results['D']['history']
    
    tipping_point_br = None
    # Find when D is consistently 10% ahead of A
    for i in range(min(len(hist_a), len(hist_d))):
        br_a = hist_a[i][1]
        br_d = hist_d[i][1]
        if br_d > br_a * 1.10:
            tipping_point_br = br_a
            break
            
    print("\n--- TIPPING POINT ANALYSIS ---")
    if tipping_point_br:
        print(f"Scenario D (Full Compounding) begins to outperform the $50 cap by 10% at a bankroll of: ${tipping_point_br:,.2f}")
    else:
        print("Scenario D did not significantly outperform Scenario A in this dataset.")

if __name__ == "__main__":
    main()
