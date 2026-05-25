import pandas as pd
import numpy as np
import requests
import io

DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def get_league_data():
    print("Downloading 10-year League-Wide dataset...")
    response = requests.get(DATA_URL, timeout=15)
    return pd.read_csv(io.StringIO(response.text))

def analyze_league_predictability(df):
    print("\n--- LEAGUE-WIDE SCOUTING REPORT ---")
    
    # 1. Basic Cleaning
    df['IS_HOME'] = df['MATCHUP'].str.contains('vs.')
    
    # 2. Group by Team and Location to find the "Edges"
    team_stats = []
    
    all_teams = df['TEAM_NAME'].unique()
    
    for team in all_teams:
        team_df = df[df['TEAM_NAME'] == team]
        
        # Calculate Home Win Rate
        home_games = team_df[team_df['IS_HOME'] == True]
        home_wr = (len(home_games[home_games['WL'] == 'W']) / len(home_games)) * 100 if len(home_games) > 0 else 0
        
        # Calculate Away Win Rate
        away_games = team_df[team_df['IS_HOME'] == False]
        away_wr = (len(away_games[away_games['WL'] == 'W']) / len(away_games)) * 100 if len(away_games) > 0 else 0
        
        # Calculate "Predictability" (How much better/worse they are at home than the league average)
        # Higher Home Win Rate = More predictable for our bot.
        team_stats.append({
            "Team": team,
            "Home_Win_Rate": home_wr,
            "Away_Win_Rate": away_wr,
            "Home_Advantage": home_wr - away_wr,
            "Confidence_Score": home_wr # Initial metric for our RL Bot
        })
    
    return pd.DataFrame(team_stats).sort_values(by="Home_Win_Rate", ascending=False)

if __name__ == "__main__":
    df = get_league_data()
    master_report = analyze_league_predictability(df)
    
    print("\n[TOP 10 MOST PREDICTABLE HOME TEAMS (Last 10 Years)]")
    print(master_report[['Team', 'Home_Win_Rate', 'Home_Advantage']].head(10).to_string(index=False))
    
    print("\n[LEAGUE-WIDE INSIGHT]")
    avg_home_win = master_report['Home_Win_Rate'].mean()
    print(f"Average NBA Home Win Rate: {avg_home_win:.2f}%")
    print("The RL Bot should prioritize any team with a Home Win Rate > 65%.")
