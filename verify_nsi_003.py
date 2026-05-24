import sys
from pathlib import Path

# Add the project root to sys.path so we can import nsi
project_root = Path(r"C:\Users\krisk\Desktop\NBA_BOT_FINAL\NBA_BOT_FOR_TRANSFER")
sys.path.append(str(project_root))

from nsi.feature_state import FeatureState
from nsi.config import ENGINEERED_CSV, FEATURE_STATE_DB

def test_feature_state():
    print(f"--- Testing FeatureState ---")
    print(f"Engineered CSV: {ENGINEERED_CSV}")
    print(f"Feature State DB: {FEATURE_STATE_DB}")
    
    if not ENGINEERED_CSV.exists():
        print(f"ERROR: Engineered CSV not found at {ENGINEERED_CSV}")
        return

    # 1. Test Initialization and Seeding
    print("Initializing FeatureState (this may trigger seeding)...")
    fs = FeatureState()
    
    # Check if seeding worked by checking row count
    import sqlite3
    conn = sqlite3.connect(str(FEATURE_STATE_DB))
    conn.row_factory = sqlite3.Row
    row_count = conn.execute("SELECT COUNT(*) as n FROM team_features").fetchone()["n"]
    print(f"Seeding check: {row_count} teams in database.")
    
    if row_count == 0:
        print("ERROR: Seeding failed. No teams found.")
        fs.close()
        conn.close()
        return

    # 2. Test Upsert
    print("Testing upsert...")
    test_team = "LAL"  # Los Angeles Lakers
    test_features = {
        "H2H_Win_Pct_Last_10": 0.75,
        "Top_Scorer_Point_Std_Dev_L5": 4.2,
        "Rest_Advantage": 1.5,
        "Team_Avg_PTS_L5": 115.0,
        "Team_Avg_Opp_PTS_L5": 108.0,
        "Home_Away": 1,
        "Spread": -3.5,
    }
    fs.upsert(test_team, test_features)
    
    # Verify upsert
    updated_row = conn.execute("SELECT * FROM team_features WHERE team_key = ?", (test_team,)).fetchone()
    if updated_row:
        print(f"Upsert successful for {test_team}:")
        print(f"  H2H_Win_Pct_Last_10: {updated_row['H2H_Win_Pct_Last_10']} (Expected 0.75)")
        print(f"  Spread: {updated_row['Spread']} (Expected -3.5)")
        print(f"  Updated UTC: {updated_row['updated_utc']}")
    else:
        print(f"ERROR: Upsert failed for {test_team}")

    # 3. Test Get Features
    print("Testing get_features...")
    features = fs.get_features(test_team)
    if features["H2H_Win_Pct_Last_10"] == 0.75:
        print("get_features successful.")
    else:
        print(f"ERROR: get_features returned incorrect value: {features['H2H_Win_Pct_Last_10']}")

    # 4. Test Feature Freshness
    print("Testing feature_as_of_utc...")
    ts = fs.feature_as_of_utc(test_team)
    if ts:
        print(f"Timestamp retrieved: {ts}")
    else:
        print(f"ERROR: feature_as_of_utc returned None for {test_team}")

    fs.close()
    conn.close()
    print("--- Test Completed Successfully ---")

if __name__ == "__main__":
    try:
        test_feature_state()
    except Exception as e:
        print(f"TEST FAILED with error: {e}")
        import traceback
        traceback.print_exc()
