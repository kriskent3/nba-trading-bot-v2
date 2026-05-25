import pandas as pd
import numpy as np
import requests
import io

DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def get_league_data():
    print("Downloading 10-year League-Wide dataset...")
    response = requests.get(DATA_URL)
    return pd.read_csv(io.StringIO(response.text))

def analyze_league_predictability(df):
    print("\n--- LEAGUE-WIDE SCOUTING REPORT ---")
    
    # 1. Basic Cleaning
    df = df.copy()
    df['IS_HOME'] = df['MATCHUP'].str.contains('vs.')
    
    # 2. Group by Team and Location to find the "Edges"
    df['IS_WIN'] = (df['WL'] == 'W').astype(float)
    
    # Group and calculate mean win rate per team and location
    grouped = df.groupby(['TEAM_NAME', 'IS_HOME'], observed=False)['IS_WIN'].mean() * 100

    # Reshape to have Home/Away as columns
    stats = grouped.unstack(level='IS_HOME', fill_value=0.0)

    # Rename columns and ensure both Home and Away columns exist
    stats = stats.rename(columns={True: 'Home_Win_Rate', False: 'Away_Win_Rate'})
    if 'Home_Win_Rate' not in stats.columns:
        stats['Home_Win_Rate'] = 0.0
    if 'Away_Win_Rate' not in stats.columns:
        stats['Away_Win_Rate'] = 0.0
    stats.columns.name = None
    
    # Calculate additional metrics
    stats['Home_Advantage'] = stats['Home_Win_Rate'] - stats['Away_Win_Rate']
    stats['Confidence_Score'] = stats['Home_Win_Rate']

    # Maintain original team order before sorting
    all_teams = df['TEAM_NAME'].unique()
    stats = stats.reindex(all_teams)
    stats.index.name = 'Team'
    stats = stats.reset_index()
    
    # Return structured report sorted by Home Win Rate
    report = stats[['Team', 'Home_Win_Rate', 'Away_Win_Rate', 'Home_Advantage', 'Confidence_Score']]
    return report.sort_values(by="Home_Win_Rate", ascending=False)

if __name__ == "__main__":
    df = get_league_data()
    master_report = analyze_league_predictability(df)
    
    print("\n[TOP 10 MOST PREDICTABLE HOME TEAMS (Last 10 Years)]")
    print(master_report[['Team', 'Home_Win_Rate', 'Home_Advantage']].head(10).to_string(index=False))
    
    print("\n[LEAGUE-WIDE INSIGHT]")
    avg_home_win = master_report['Home_Win_Rate'].mean()
    print(f"Average NBA Home Win Rate: {avg_home_win:.2f}%")
    print("The RL Bot should prioritize any team with a Home Win Rate > 65%.")
