import pandas as pd
import numpy as np
import requests
import io

DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def get_data():
    response = requests.get(DATA_URL, timeout=15)
    return pd.read_csv(io.StringIO(response.text))

def analyze_matchups(df):
    print("\n--- BUILDING THE MATCHUP MATRIX (10-Year Analysis) ---")
    
    # 1. We need to extract the 'Opponent' from the MATCHUP column
    # Matchup looks like: 'MIA vs. LAL' or 'MIA @ LAL'
    def get_opponent(row):
        matchup = row['MATCHUP']
        team = row['TEAM_ABBREVIATION']
        parts = matchup.split(' ')
        for p in parts:
            if p not in [team, 'vs.', '@', '']:
                return p
        return "UNKNOWN"

    df['OPPONENT'] = df.apply(get_opponent, axis=1)
    
    # 2. Group by Team and Opponent
    matchup_groups = df.groupby(['TEAM_ABBREVIATION', 'OPPONENT'])
    
    matchup_data = []
    for (team, opp), group in matchup_groups:
        # We removed the '15-game' filter to ensure all matchups are covered!
        wins = len(group[group['WL'] == 'W'])
        total = len(group)
        win_rate = (wins / total) * 100
        
        matchup_data.append({
            "Team": team,
            "Opponent": opp,
            "Win_Rate": win_rate,
            "Games_Played": total
        })
    
    matrix_df = pd.DataFrame(matchup_data)
    
    # Return the FULL matrix so the bot can analyze every game!
    return matrix_df

if __name__ == "__main__":
    df = get_data()
    top_matchups = analyze_matchups(df)
    
    print("\n[THE 'BULLY' MATCHUPS: Top 10 High-Probability Pairs]")
    print(top_matchups[['Team', 'Opponent', 'Win_Rate', 'Games_Played']].to_string(index=False))
    
    print("\n[AI STRATEGY]")
    print("The RL Bot should automatically increase its 'Confidence' when it sees these specific matchups.")
    print("For example, if Team A wins 85% of the time vs Team B, the bot should be ready to bet heavily.")
