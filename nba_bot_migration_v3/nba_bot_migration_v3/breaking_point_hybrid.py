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
    "LAL": ["LeBron James", "Anthony Davis"],
    "GSW": ["Stephen Curry", "Draymond Green"],
    "BOS": ["Jayson Tatum", "Jaylen Brown"],
    "MIL": ["Giannis Antetokounmpo"],
    "DEN": ["Nikola Jokic"]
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

def run_stress_test(team_df, player_df, fee_pct, slippage_cents):
    bankroll = 100.0
    initial_bankroll = 100.0
    
    # Filter for Test Period once
    test_df = team_df[(team_df['YEAR_INT'] >= 2023) & (team_df['MATCHUP'].str.contains('vs.'))].sort_values('GAME_DATE')
    train_df = team_df[team_df['YEAR_INT'] < 2023]
    
    for _, game in test_df.iterrows():
        if bankroll <= 0: return -100
        
        era = game['ERA']
        game_id = game['GAME_ID']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
        # Injury Scout
        stars = ERA_ENGINES.get(era, [])
        is_injured = False
        if stars:
            game_box = player_df[player_df['gameId'] == game_id]
            star_status = game_box[game_box['personName'].isin(stars)]
            for star in stars:
                star_row = star_status[star_status['personName'] == star]
                if len(star_row) == 0: is_injured = True; break
                comment = str(star_row['comment'].iloc[0])
                if "DNP" in comment or "Inactive" in comment: is_injured = True; break
        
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
            
            # Hybrid Choice (Simply checking Combo first for this test)
            p_combo = (1 - norm.cdf(8, expected_margin, 12)) + p_adj
            price_combo = (0.22 if is_injured else 0.32) + (slippage_cents / 100)
            b_combo = (1.0 - price_combo) / price_combo
            ev_combo = (p_combo * b_combo) - (1 - p_combo)
            
            if ev_combo > 0.08:
                q = 1 - p_combo
                kelly_f = (b_combo * p_combo - q) / b_combo
                stake_mult = 0.5 if is_injured else 1.0
                stake = min(bankroll * (kelly_f * 0.10 * stake_mult), 3000)
                
                if stake <= 0: continue
                bankroll -= (stake * fee_pct)
                if game['PLUS_MINUS'] >= 8: bankroll += (stake * b_combo)
                else: bankroll -= stake
        except:
            continue
            
    return round(((bankroll/initial_bankroll)-1)*100, 2)

def find_breaking_point():
    print("Downloading historical data...")
    team_df = pd.read_csv(TEAM_DATA_URL)
    player_df = pd.read_csv(PLAYER_DATA_URL)
    
    print("Pre-processing dates and eras...")
    team_df['GAME_DATE'] = pd.to_datetime(team_df['GAME_DATE'])
    team_df['YEAR_INT'] = team_df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    team_df['ERA'] = team_df.apply(define_eras, axis=1)
    team_df['DAYS_REST'] = team_df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days

    print("\n--- HYBRID BREAKING POINT SEARCH ---")
    print("Scenario: $100 Start, 2023-24 Season")
    print("-" * 40)
    print("Fee % | Slippage | Final ROI")
    print("-" * 40)
    
    for fee in [0.02, 0.05, 0.10, 0.15]:
        for slip in [4, 8, 12, 16]:
            roi = run_stress_test(team_df, player_df, fee, slip)
            status = "CRASHED" if roi <= -90 else f"{roi}%"
            print(f"{int(fee*100):>4}% | {slip:>8}c | {status}")

if __name__ == "__main__":
    find_breaking_point()
