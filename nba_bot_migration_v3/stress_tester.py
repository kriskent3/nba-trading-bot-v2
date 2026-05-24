import pandas as pd
import numpy as np
import requests
import io
from scipy.stats import norm

# --- CONFIG ---
TEAM_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"
PLAYER_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_box_scores_2010_2024_part_3.csv"

# The players who make an ERA possible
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

def run_final_truth_backtest():
    print("Downloading Team Data...")
    team_df = pd.read_csv(TEAM_DATA_URL)
    
    print("Downloading Player Injury Logs (Part 3)... This may take a minute.")
    player_df = pd.read_csv(PLAYER_DATA_URL)
    
    # Pre-process dates and IDs
    team_df['GAME_DATE'] = pd.to_datetime(team_df['GAME_DATE'])
    team_df['YEAR_INT'] = team_df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    team_df['ERA'] = team_df.apply(define_eras, axis=1)
    team_df['DAYS_REST'] = team_df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    
    # Filter for Test Period
    test_df = team_df[(team_df['YEAR_INT'] >= 2023) & (team_df['MATCHUP'].str.contains('vs.'))]
    train_df = team_df[team_df['YEAR_INT'] < 2023]
    
    bankroll = 100.0
    initial_bankroll = 100.0
    trades = 0
    wins = 0
    skips = 0
    
    max_stake = 3000.0
    fee_pct = 0.02
    
    log_data = []
    
    # --- FIX 1: ENSURE CHRONOLOGICAL SORTING ---
    test_df = test_df.sort_values('GAME_DATE')
    
    log_data = []
    
    print("\n--- RUNNING DEEP FORENSIC HYBRID AUDIT ---")
    
    for _, game in test_df.iterrows():
        era = game['ERA']
        game_id = game['GAME_ID']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
        # --- SMART INJURY SCOUT ---
        stars = ERA_ENGINES.get(era, [])
        is_injured = False
        if stars:
            game_box = player_df[player_df['gameId'] == game_id]
            star_status = game_box[game_box['personName'].isin(stars)]
            for star in stars:
                star_row = star_status[star_status['personName'] == star]
                if len(star_row) == 0: 
                    is_injured = True; break
                comment = str(star_row['comment'].iloc[0])
                if "DNP" in comment or "Inactive" in comment:
                    is_injured = True; break
        
        # --- STRATEGY LOGIC ---
        try:
            era_stats = train_df[train_df['ERA'] == era]
            if len(era_stats) == 0: continue
            base_prob = (len(era_stats[era_stats['WL'] == 'W']) / len(era_stats)) * 100
            prob = base_prob
            if is_home: prob += 8
            else: prob -= 8
            if rest == 1: prob -= 7 
            if rest >= 3: prob += 3 
            
            p_adj = -0.10 if is_injured else 0
            expected_margin = (prob - 50) / 3.3
            
            # Bot 1: Moneyline
            p_ml = (prob / 100) + p_adj
            price_ml = 0.52 if is_injured else 0.58
            b_ml = (1.0 - price_ml) / price_ml
            ev_ml = (p_ml * b_ml) - (1 - p_ml)
            
            # Bot 2: Combo 8+
            p_combo = (1 - norm.cdf(8, expected_margin, 12)) + p_adj
            price_combo = 0.22 if is_injured else 0.32
            b_combo = (1.0 - price_combo) / price_combo
            ev_combo = (p_combo * b_combo) - (1 - p_combo)
            
            trade_type = None
            # FIX 2: Correct Price and P Mapping
            if ev_combo > 0.08:
                trade_type = "Combo"
                p, b, price_val = p_combo, b_combo, price_combo
                is_win = game['PLUS_MINUS'] >= 8
                stake_mult = 0.5 if is_injured else 1.0
            elif ev_ml > 0.05:
                trade_type = "ML"
                p, b, price_val = p_ml, b_ml, price_ml
                is_win = game['WL'] == 'W'
                stake_mult = 0.7 if is_injured else 1.0
                
            if trade_type:
                q = 1 - p
                kelly_f = (b * p - q) / b
                risk_pct = 0.10 if trade_type == "Combo" else 0.15
                stake = min(bankroll * (kelly_f * risk_pct * stake_mult), max_stake)
                
                # Check for Negative Stake (No edge)
                if stake <= 0: continue
                
                fee = stake * fee_pct
                bankroll -= fee
                profit = (stake * b) if is_win else -stake
                bankroll += profit
                
                trades += 1
                if is_win: wins += 1
                
                log_data.append([game['GAME_DATE'], game['TEAM_ABBREVIATION'], trade_type, round(p, 4), round(price_val, 4), round(stake, 2), "WIN" if is_win else "LOSS", round(profit, 2)])
        except Exception as e:
            continue

    # Save Forensic Log
    log_df = pd.DataFrame(log_data, columns=['Date', 'Team', 'Type', 'Prob', 'Price', 'Stake', 'Outcome', 'Profit'])
    log_df.to_csv("hybrid_forensic_log.csv", index=False)

    print("\n--- THE HYBRID DUAL-ENGINE RESULTS ---")
    print(f"Final Bankroll:   ${round(bankroll, 2)}")
    print(f"Total Profit:     ${round(bankroll - initial_bankroll, 2)}")
    print(f"ROI:              {round(((bankroll/initial_bankroll)-1)*100, 2)}%")
    print(f"Win Rate:         {round((wins/trades)*100 if trades > 0 else 0, 2)}%")
    print(f"Forensic Log Saved to: hybrid_forensic_log.csv")

if __name__ == "__main__":
    run_final_truth_backtest()
