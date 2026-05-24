import pandas as pd
import numpy as np
from scipy.stats import norm

TEAM_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"
PLAYER_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_box_scores_2010_2024_part_3.csv"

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

def run_simulation(team_df, player_df, use_flat_betting=False, price_penalty=0.0):
    test_df = team_df[(team_df['YEAR_INT'] >= 2023) & (team_df['MATCHUP'].str.contains('vs.'))]
    train_df = team_df[team_df['YEAR_INT'] < 2023]
    
    test_df = test_df.sort_values('GAME_DATE')
    
    bankroll = 100.0
    initial_bankroll = 100.0
    fee_pct = 0.02
    
    trades = 0
    
    for _, game in test_df.iterrows():
        era = game['ERA']
        game_id = game['GAME_ID']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        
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
            
            # Bot 2: Combo 8+ (Only this bot traded in the log!)
            p_combo = (1 - norm.cdf(8, expected_margin, 12)) + p_adj
            price_combo = (0.22 if is_injured else 0.32) + price_penalty
            
            # Avoid divide by zero
            if price_combo >= 1.0 or price_combo <= 0: continue
            
            b_combo = (1.0 - price_combo) / price_combo
            ev_combo = (p_combo * b_combo) - (1 - p_combo)
            
            if ev_combo > 0.08:
                is_win = game['PLUS_MINUS'] >= 8
                stake_mult = 0.5 if is_injured else 1.0
                
                q = 1 - p_combo
                kelly_f = (b_combo * p_combo - q) / b_combo
                
                if use_flat_betting:
                    stake = 5.0
                else:
                    stake = min(bankroll * (kelly_f * 0.10 * stake_mult), 3000.0)
                
                if stake <= 0: continue
                
                fee = stake * fee_pct
                bankroll -= fee
                profit = (stake * b_combo) if is_win else -stake
                bankroll += profit
                trades += 1
                
        except Exception as e:
            continue
            
    roi = ((bankroll / initial_bankroll) - 1) * 100
    return trades, roi

def main():
    print("Downloading Data...")
    team_df = pd.read_csv(TEAM_DATA_URL)
    player_df = pd.read_csv(PLAYER_DATA_URL)
    team_df['GAME_DATE'] = pd.to_datetime(team_df['GAME_DATE'])
    team_df['YEAR_INT'] = team_df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    team_df['ERA'] = team_df.apply(define_eras, axis=1)
    team_df['DAYS_REST'] = team_df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    
    print("\n--- BASELINE (Kelly, No Penalty) ---")
    t, r = run_simulation(team_df, player_df, use_flat_betting=False, price_penalty=0.0)
    print(f"Trades: {t} | ROI: {r:.2f}%")
    
    print("\n--- STRESS TEST 1: FLAT BETTING ($5 per trade) ---")
    t, r = run_simulation(team_df, player_df, use_flat_betting=True, price_penalty=0.0)
    print(f"Trades: {t} | Final Bankroll: ${100 + (r/100*100):.2f} (from $100) | ROI: {r:.2f}%")
    
    print("\n--- STRESS TEST 2: MARKET REALITY (Price Penalty +$0.04) ---")
    t, r = run_simulation(team_df, player_df, use_flat_betting=False, price_penalty=0.04)
    print(f"Trades: {t} | Final Bankroll: ${100 + (r/100*100):.2f} (from $100) | ROI: {r:.2f}%")
    
    print("\n--- STRESS TEST 3: EXTREME MARKET REALITY (Price Penalty +$0.08) ---")
    t, r = run_simulation(team_df, player_df, use_flat_betting=False, price_penalty=0.08)
    print(f"Trades: {t} | Final Bankroll: ${100 + (r/100*100):.2f} (from $100) | ROI: {r:.2f}%")

if __name__ == "__main__":
    main()
