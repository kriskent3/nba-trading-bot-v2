import pandas as pd

TEAM_DATA_URL = "https://raw.githubusercontent.com/NocturneBear/NBA-Data-2010-2024/main/regular_season_totals_2010_2024.csv"

def data_provenance_audit():
    print("Loading raw dataset...")
    df = pd.read_csv(TEAM_DATA_URL)
    
    # 1. Total Population
    total_raw = len(df)
    
    # 2. Date Range
    df['GAME_DATE'] = pd.to_datetime(df['GAME_DATE'])
    start_date = df['GAME_DATE'].min()
    end_date = df['GAME_DATE'].max()
    
    # 3. Filter Funnel (Mirroring backtester logic)
    # Stage 1: Regular Season vs Preseason (The URL implies regular season)
    regular_only = len(df)
    
    # Stage 2: Years in the test window (2023+)
    df['YEAR_INT'] = df['SEASON_YEAR'].str.split('-').str[0].astype(int)
    test_window = df[df['YEAR_INT'] >= 2023]
    test_window_count = len(test_window)
    
    # Stage 3: Matchup Deduplication (Backtest uses 'vs.' to avoid double-counting games from both sides)
    matchups_only = test_window[test_window['MATCHUP'].str.contains('vs.')]
    matchup_count = len(matchups_only)
    
    # 4. Odds Source Check
    columns = df.columns.tolist()
    has_odds = 'ML_PRICE' in columns or 'SPREAD_PRICE' in columns
    
    return {
        "raw_count": total_raw,
        "start_date": str(start_date),
        "end_date": str(end_date),
        "test_window_count": test_window_count,
        "matchup_count": matchup_count,
        "columns": columns,
        "has_odds": has_odds
    }

if __name__ == "__main__":
    res = data_provenance_audit()
    print(res)
