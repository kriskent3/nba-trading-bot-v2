import pandas as pd
import numpy as np
from scipy.stats import norm

# --- Load Real Sharp Line Data (2022-2023) as MARKET PRICES ---
sharp_df = pd.read_csv('sbr_2022_2023_cleaned.csv')
sharp_df['DATE'] = pd.to_datetime(sharp_df['DATE'])

# --- Load Actual Game Results + ERA Model ---
TEAM_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"
print("Downloading team results...")
team_df = pd.read_csv(TEAM_DATA_URL)
team_df['GAME_DATE'] = pd.to_datetime(team_df['GAME_DATE'])
team_df['YEAR_INT'] = team_df['SEASON_YEAR'].str.split('-').str[0].astype(int)

# Build ERA model (same as final_truth_backtester.py)
ERA_ENGINES = {
    "LAKERS_LEBRON": ["LeBron James", "Anthony Davis"],
    "WARRIORS_DYNASTY": ["Stephen Curry", "Draymond Green"],
    "CELTICS_ELITE": ["Jayson Tatum", "Jaylen Brown"],
    "BUCKS_GIANNIS": ["Giannis Antetokounmpo"],
    "NUGGETS_JOKIC": ["Nikola Jokic"]
}

def define_eras(row):
    year = int(row['SEASON_YEAR'].split('-')[0])
    team = row['TEAM_ABBREVIATION']
    if team == 'LAL' and year >= 2018: return "LAKERS_LEBRON"
    if team == 'GSW' and 2014 <= year <= 2019: return "WARRIORS_DYNASTY"
    if team == 'BOS' and year >= 2017: return "CELTICS_ELITE"
    if team == 'MIL' and year >= 2018: return "BUCKS_GIANNIS"
    if team == 'DEN' and year >= 2018: return "NUGGETS_JOKIC"
    return f"{team}_GENERIC"

team_df['ERA'] = team_df.apply(define_eras, axis=1)

# Training data: everything before 2022
train_df = team_df[team_df['YEAR_INT'] < 2022]

# Build era win rates for AI probability
era_win_rates = {}
for era in train_df['ERA'].unique():
    era_data = train_df[train_df['ERA'] == era]
    if len(era_data) > 0:
        era_win_rates[era] = (len(era_data[era_data['WL'] == 'W']) / len(era_data)) * 100

# Game results lookup
results_22 = team_df[(team_df['YEAR_INT'] == 2022) & (team_df['MATCHUP'].str.contains('vs.'))]
result_lookup = {}
for _, row in results_22.iterrows():
    key = (row['GAME_DATE'].date(), row['TEAM_ABBREVIATION'])
    era = define_eras(row)
    result_lookup[key] = {'WL': row['WL'], 'PM': row['PLUS_MINUS'], 'ERA': era, 
                          'REST': row.get('DAYS_REST', 2)}

# Rest days
team_df_22 = team_df[team_df['YEAR_INT'] == 2022].sort_values('GAME_DATE')
team_df_22['DAYS_REST'] = team_df_22.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
for _, row in team_df_22.iterrows():
    key = (row['GAME_DATE'].date(), row['TEAM_ABBREVIATION'])
    if key in result_lookup:
        result_lookup[key]['REST'] = row['DAYS_REST'] if pd.notna(row['DAYS_REST']) else 2

# --- CONFIG ---
MIN_EV_ML = 0.05
MIN_EV_SPREAD = 0.08
TARGET_SPREAD = 8.0
MAX_SLIPPAGE = 0.15
FEE_PCT = 0.02

def run_sim(ml_mode, ml_contracts):
    bankroll = 100.0
    ml_stats = {'wins': 0, 'losses': 0, 'pnl': 0.0}
    combo_stats = {'wins': 0, 'losses': 0, 'pnl': 0.0}
    equity = [100.0]
    
    for _, row in sharp_df.iterrows():
        team = row['TEAM']
        date = row['DATE'].date()
        is_home = row['IS_HOME']
        
        # Sharp line = what the MARKET charges (real-world Kalshi price)
        market_price_ml = round(row['SHARP_PROB'], 2)
        market_price_ml = max(0.05, min(market_price_ml, 0.95))
        
        result = result_lookup.get((date, team))
        if not result: continue
        
        era = result['ERA']
        rest = result.get('REST', 2)
        won_game = result['WL'] == 'W'
        plus_minus = result['PM']
        
        # === BOT'S AI PROBABILITY (from ERA model — independent of market) ===
        base_prob = era_win_rates.get(era, 50.0)
        ai_prob_raw = base_prob
        if is_home: ai_prob_raw += 8
        else: ai_prob_raw -= 8
        if rest == 1: ai_prob_raw -= 7
        if rest is not None and rest >= 3: ai_prob_raw += 3
        ai_prob = ai_prob_raw / 100.0
        ai_prob = max(0.05, min(ai_prob, 0.95))
        
        # --- ML EVALUATION ---
        b_ml = (1.0 - market_price_ml) / market_price_ml
        ev_ml = (ai_prob * b_ml) - (1 - ai_prob)
        slippage_ml = market_price_ml - ai_prob
        
        if ev_ml > MIN_EV_ML and slippage_ml < MAX_SLIPPAGE:
            if ml_mode == 'kelly':
                f = ((b_ml * ai_prob) - (1 - ai_prob)) / b_ml
                stake = min(bankroll * f * 0.15, 3000.0)
            else:
                stake = market_price_ml * ml_contracts
            
            if stake <= 0 or stake > bankroll: continue
            
            fee = stake * FEE_PCT
            bankroll -= fee
            
            if won_game:
                profit = stake * b_ml
                bankroll += profit
                ml_stats['wins'] += 1
                ml_stats['pnl'] += profit - fee
            else:
                bankroll -= stake
                ml_stats['losses'] += 1
                ml_stats['pnl'] -= (stake + fee)
            
            equity.append(bankroll)
        
        # --- COMBO/SPREAD EVALUATION (always Kelly) ---
        expected_margin = ((ai_prob * 100) - 50) / 3.3
        spread_prob = (1 - norm.cdf(TARGET_SPREAD, expected_margin, 12))
        
        # Market price for spread: sharp line implies a spread price
        # Kalshi typically prices spreads at roughly the spread_prob + 5-15% vig
        market_price_combo = round(spread_prob * 1.08, 2)  # ~8% vig
        market_price_combo = max(0.05, min(market_price_combo, 0.95))
        
        b_combo = (1.0 - market_price_combo) / market_price_combo
        ev_combo = (spread_prob * b_combo) - (1 - spread_prob)
        
        if ev_combo > MIN_EV_SPREAD:
            f = ((b_combo * spread_prob) - (1 - spread_prob)) / b_combo
            stake = min(bankroll * f * 0.10, 3000.0)
            
            if stake <= 0 or stake > bankroll: continue
            
            fee = stake * FEE_PCT
            bankroll -= fee
            
            won_spread = plus_minus >= TARGET_SPREAD
            if won_spread:
                profit = stake * b_combo
                bankroll += profit
                combo_stats['wins'] += 1
                combo_stats['pnl'] += profit - fee
            else:
                bankroll -= stake
                combo_stats['losses'] += 1
                combo_stats['pnl'] -= (stake + fee)
            
            equity.append(bankroll)
    
    # Drawdown
    peak = equity[0]
    max_dd = 0.0
    for eq in equity:
        if eq > peak: peak = eq
        dd = (peak - eq) / peak
        if dd > max_dd: max_dd = dd
    
    return bankroll, ml_stats, combo_stats, max_dd

# ===== RUN ALL SCENARIOS =====
print("\n" + "="*65)
print("REAL-WORLD SIMULATION (2022-23 Sharp Lines as Market Prices)")
print("Bot AI = ERA Model | Market = Sharp Closing Lines")
print("="*65)

scenarios = [
    ("A: FULL KELLY (Both Engines)", 'kelly', 0),
    ("B: COMBO KELLY + ML FLAT 5 CONTRACTS", 'flat', 5),
    ("C: COMBO KELLY + ML FLAT 1 CONTRACT", 'flat', 1),
    ("D: COMBO KELLY + ML FLAT 10 CONTRACTS", 'flat', 10),
]

for name, mode, count in scenarios:
    bankroll, ml, combo, dd = run_sim(mode, count)
    ml_total = ml['wins'] + ml['losses']
    combo_total = combo['wins'] + combo['losses']
    ml_wr = ml['wins'] / ml_total * 100 if ml_total > 0 else 0
    combo_wr = combo['wins'] / combo_total * 100 if combo_total > 0 else 0
    
    print(f"\nSCENARIO {name}")
    print(f"  Final Bankroll:    ${bankroll:.2f}")
    print(f"  ROI:               {((bankroll/100)-1)*100:.2f}%")
    print(f"  Max Drawdown:      {dd*100:.2f}%")
    print(f"  ML:    {ml_total} trades | WR: {ml_wr:.1f}% | PnL: ${ml['pnl']:.2f}")
    print(f"  Combo: {combo_total} trades | WR: {combo_wr:.1f}% | PnL: ${combo['pnl']:.2f}")

    if mode == 'flat' and ml_total > 0:
        avg_cost = (count * sharp_df['SHARP_PROB'].mean())
        print(f"  Avg ML Buy-In:     ${avg_cost:.2f} per trade ({count} contracts)")

print("\n" + "="*65)
