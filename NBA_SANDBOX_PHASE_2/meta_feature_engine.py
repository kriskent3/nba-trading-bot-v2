import pandas as pd
from datetime import datetime, timedelta
try:
    from nba_api.stats.endpoints import leaguedashteamstats, leaguegamefinder
    from nba_api.stats.static import teams
    NBA_API_AVAILABLE = True
except ImportError:
    NBA_API_AVAILABLE = False

class MetaFeatureEngine:
    def __init__(self, season='2023-24'):
        print(f"PHASE 2 SANDBOX: Initializing Meta-Feature Engine for Season {season}...")
        self.season = season
        self.team_stats_cache = self._fetch_season_stats()

    def _fetch_season_stats(self):
        """Pulls both Base (FGA/FG3A) and Advanced (PACE) tables for the specified season."""
        if not NBA_API_AVAILABLE:
            print(f" -> [OFFICE MOCK MODE] nba_api missing. Using synthetic benchmarks for {self.season}.")
            return pd.DataFrame()

        try:
            # Pass the specified season to the API
            base_df = leaguedashteamstats.LeagueDashTeamStats(
                measure_type_detailed_defense='Base',
                season=self.season
            ).get_data_frames()[0]
            
            adv_df = leaguedashteamstats.LeagueDashTeamStats(
                measure_type_detailed_defense='Advanced',
                season=self.season
            ).get_data_frames()[0]
            
            # 3. Unified Merge on TEAM_NAME
            merged = pd.merge(
                base_df[['TEAM_NAME', 'FGA', 'FG3A']], 
                adv_df[['TEAM_NAME', 'PACE']], 
                on='TEAM_NAME'
            )
            return merged
        except Exception as e:
            print(f"PHASE 2 WARNING: API Merge failed ({e}). Falling back to Mock Mode.")
            return pd.DataFrame()

    def get_daily_meta_features(self, team_name):
        """Calculates Rest, Pace, and 3PAr from the live cache or API."""
        if not NBA_API_AVAILABLE or self.team_stats_cache.empty:
            # High-fidelity defaults if API is missing
            return {"rest": 1, "pace": 100, "three_p_ar": 0.35, "is_mock": True}

        try:
            nba_team = teams.find_teams_by_full_name(team_name)[0]
            team_id = nba_team['id']
            
            game_log = leaguegamefinder.LeagueGameFinder(team_id_nullable=team_id).get_data_frames()[0]
            game_log['GAME_DATE'] = pd.to_datetime(game_log['GAME_DATE'])
            last_game_date = game_log.iloc[0]['GAME_DATE']
            # Calculate rest days based on the last game in the log
            days_rest = (datetime.now() - last_game_date).days - 1
            
            team_row = self.team_stats_cache[self.team_stats_cache['TEAM_NAME'] == team_name].iloc[0]
            pace = team_row['PACE']
            three_p_ar = team_row['FG3A'] / team_row['FGA']
            
            return {
                "rest": max(days_rest, 0),
                "pace": pace,
                "three_p_ar": three_p_ar,
                "is_mock": False
            }
        except Exception as e:
            print(f"Error processing meta-features for {team_name}: {e}")
            return {"rest": 1, "pace": 100, "three_p_ar": 0.35, "is_mock": True}
