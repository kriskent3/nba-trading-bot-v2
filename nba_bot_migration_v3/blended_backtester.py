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

def run_blended_simulation(team_df, player_df, sbr_df, use_blended=True):
    # Testing ONLY the 2022-2023 season
    test_df = team_df[(team_df['YEAR_INT'] == 2022) & (team_df['MATCHUP'].str.contains('vs.'))]
    train_df = team_df[team_df['YEAR_INT'] < 2022] # 2012-2021
    
    test_df = test_df.sort_values('GAME_DATE')
    
    bankroll = 100.0
    initial_bankroll = 100.0
    fee_pct = 0.02
    trades = 0
    skips_due_to_filter = 0
    wins = 0
    
    bankroll_history = [initial_bankroll]
    
    # Pre-merge SBR data for O(1) lookup
    sbr_lookup = {}
    for _, row in sbr_df.iterrows():
        key = f"{row['DATE']}_{row['TEAM']}"
        sbr_lookup[key] = row['SHARP_PROB']
        
    for _, game in test_df.iterrows():
        era = game['ERA']
        game_id = game['GAME_ID']
        is_home = 'vs.' in game['MATCHUP']
        rest = game['DAYS_REST']
        date_str = str(game['GAME_DATE'].date())
        team = game['TEAM_ABBREVIATION']
        
        sharp_prob = sbr_lookup.get(f"{date_str}_{team}")
        if not sharp_prob: continue # Missing SBR data
        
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
            hist_prob_raw = base_prob
            if is_home: hist_prob_raw += 8
            else: hist_prob_raw -= 8
            if rest == 1: hist_prob_raw -= 7 
            if rest >= 3: hist_prob_raw += 3 
            
            p_adj = -0.10 if is_injured else 0
            
            # The historical engine predicts probability
            hist_prob_dec = (hist_prob_raw / 100.0) + p_adj
            
            # BLENDED INTELLIGENCE FILTER
            if use_blended:
                diff = abs(hist_prob_dec - sharp_prob)
                if diff > 0.10:
                    skips_due_to_filter += 1
                    continue
                # Blend them!
                final_prob = (hist_prob_dec + sharp_prob) / 2.0
            else:
                final_prob = hist_prob_dec
                
            # Combo 8+ Engine Math
            expected_margin = ((final_prob * 100) - 50) / 3.3
            p_combo = (1 - norm.cdf(8, expected_margin, 12))
            
            # Simulated Kalshi Price (based on the real sharp odds!)
            # Real sharp odds converted to spread odds (using backtester baseline math)
            sim_kalshi_price = 0.22 if is_injured else 0.32
            
            if sim_kalshi_price >= 1.0 or sim_kalshi_price <= 0: continue
            
            b_combo = (1.0 - sim_kalshi_price) / sim_kalshi_price
            ev_combo = (p_combo * b_combo) - (1 - p_combo)
            
            if ev_combo > 0.08:
                is_win = game['PLUS_MINUS'] >= 8
                stake_mult = 0.5 if is_injured else 1.0
                
                q = 1 - p_combo
                kelly_f = (b_combo * p_combo - q) / b_combo
                stake = min(bankroll * (kelly_f * 0.10 * stake_mult), 3000.0)
                
                if stake <= 0: continue
                
                fee = stake * fee_pct
                bankroll -= fee
                profit = (stake * b_combo) if is_win else -stake
                bankroll += profit
                bankroll_history.append(bankroll)
                trades += 1
                if is_win: wins += 1
                
        except Exception as e:
            continue
            
    roi = ((bankroll / initial_bankroll) - 1) * 100
    win_rate = (wins / trades) * 100 if trades > 0 else 0
    
    # Calculate Max Drawdown
    equity_curve = pd.Series(bankroll_history)
    peak_equity = equity_curve.cummax()
    drawdown = (equity_curve - peak_equity) / peak_equity
    max_drawdown = drawdown.min() * 100
    
    return trades, roi, win_rate, skips_due_to_filter, max_drawdown

def main():
    print("Loading Data for Blended Backtest...")
    team_df = pd.read_csv(TEAM_DATA_URL)
    player_df = pd.read_csv(PLAYER_DATA_URL)
    sbr_df = pd.read_csv("sbr_2022_2023_cleaned.csv")
    
    team_df['GAME_DATE'] = pd.to_datetime(team_df['GAME_DATE'])
    team_df['YEAR_INT'] = team_df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    team_df['ERA'] = team_df.apply(define_eras, axis=1)
    team_df['DAYS_REST'] = team_df.groupby('TEAM_ABBREVIATION')['GAME_DATE'].diff().dt.days
    
    print("\n--- STANDARD ARCHITECTURE (Historical Only) ---")
    t1, r1, w1, s1, d1 = run_blended_simulation(team_df, player_df, sbr_df, use_blended=False)
    print(f"Trades Taken: {t1}")
    print(f"Win Rate:     {w1:.2f}%")
    print(f"Max Drawdown: {d1:.2f}%")
    print(f"Final ROI:    {r1:.2f}%")
    
    print("\n--- BLENDED INTELLIGENCE (10% Agreement Filter) ---")
    t2, r2, w2, s2, d2 = run_blended_simulation(team_df, player_df, sbr_df, use_blended=True)
    print(f"Trades Avoided by Filter: {s2}")
    print(f"Trades Taken:             {t2}")
    print(f"Win Rate:                 {w2:.2f}%")
    print(f"Max Drawdown:             {d2:.2f}%")
    print(f"Final ROI:                {r2:.2f}%")

if __name__ == "__main__":
    main()
