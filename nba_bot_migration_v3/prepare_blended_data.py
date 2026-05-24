import pandas as pd
import numpy as np

SBR_TEAM_MAP = {
    'Atlanta': 'ATL', 'Boston': 'BOS', 'Brooklyn': 'BKN', 'Charlotte': 'CHA',
    'Chicago': 'CHI', 'Cleveland': 'CLE', 'Dallas': 'DAL', 'Denver': 'DEN',
    'Detroit': 'DET', 'GoldenState': 'GSW', 'Houston': 'HOU', 'Indiana': 'IND',
    'LAClippers': 'LAC', 'LALakers': 'LAL', 'Memphis': 'MEM', 'Miami': 'MIA',
    'Milwaukee': 'MIL', 'Minnesota': 'MIN', 'NewOrleans': 'NOP', 'NewYork': 'NYK',
    'OklahomaCity': 'OKC', 'Orlando': 'ORL', 'Philadelphia': 'PHI', 'Phoenix': 'PHX',
    'Portland': 'POR', 'Sacramento': 'SAC', 'SanAntonio': 'SAS', 'Toronto': 'TOR',
    'Utah': 'UTA', 'Washington': 'WAS'
}

def clean_sbr_data():
    df = pd.read_csv("sbr_2022_2023_raw.csv")
    df.columns = df.iloc[0]
    df = df[1:].reset_index(drop=True)
    
    # SBR lists pairs of rows (Visitor then Home)
    games = []
    
    for i in range(0, len(df), 2):
        if i + 1 >= len(df): break
        
        v_row = df.iloc[i]
        h_row = df.iloc[i+1]
        
        v_team_raw = str(v_row['Team']).strip()
        h_team_raw = str(h_row['Team']).strip()
        
        v_team = SBR_TEAM_MAP.get(v_team_raw, None)
        h_team = SBR_TEAM_MAP.get(h_team_raw, None)
        
        if not v_team or not h_team:
            continue
            
        def get_ml_prob(ml):
            try:
                ml = float(ml)
                if ml > 0: return 100 / (ml + 100)
                elif ml < 0: return -ml / (-ml + 100)
                else: return 0.5
            except:
                return None
                
        v_prob = get_ml_prob(v_row['ML'])
        h_prob = get_ml_prob(h_row['ML'])
        
        if v_prob is None or h_prob is None: continue
            
        # Remove vig
        total_implied = v_prob + h_prob
        if total_implied <= 0: continue
        
        v_sharp_prob = v_prob / total_implied
        h_sharp_prob = h_prob / total_implied
        
        date_str = str(v_row['Date'])
        # Date format in SBR is usually MMDD, e.g. 1018 is Oct 18.
        # It doesn't have year. The season is 2022-2023.
        # Oct-Dec are 2022, Jan-Jun are 2023.
        try:
            m = int(date_str[:-2])
            if m >= 10: year = 2022
            else: year = 2023
            date_formatted = f"{year}-{m:02d}-{date_str[-2:]}"
        except:
            continue
            
        games.append({
            'DATE': date_formatted,
            'TEAM': v_team,
            'OPP': h_team,
            'SHARP_PROB': v_sharp_prob,
            'IS_HOME': False
        })
        games.append({
            'DATE': date_formatted,
            'TEAM': h_team,
            'OPP': v_team,
            'SHARP_PROB': h_sharp_prob,
            'IS_HOME': True
        })
        
    sbr_df = pd.DataFrame(games)
    sbr_df.to_csv("sbr_2022_2023_cleaned.csv", index=False)
    print(f"Cleaned SBR data. Extracted {len(sbr_df)} team-game sharp probabilities.")

if __name__ == "__main__":
    clean_sbr_data()
