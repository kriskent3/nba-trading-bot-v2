import sys
import os
import requests
import json
import time
from datetime import datetime

# CLEAN THE CACHE: Ensure we are viewing fresh live data
if os.path.exists("odds_cache.json"):
    os.remove("odds_cache.json")

# Path Hack to allow importing from parent directory and current sandbox
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from odds_scout import OddsScout
from meta_feature_engine import MetaFeatureEngine

class OddsScoutV2(OddsScout):
    def __init__(self, season='2023-24'):
        super().__init__()
        # HARDCODED OVERRIDES FOR SANDBOX PHASE 2
        self.api_key = "9811c865f9d7abc691461587c852e881"
        self.base_url = "https://parlay-api.com/v4/sports/basketball_nba/odds"
        self.meta_engine = MetaFeatureEngine(season=season)

    def fetch_all_odds(self):
        """Override to force Decimal odds and use ParlayAPI keys."""
        params = {
            "apiKey": self.api_key,
            "regions": "us",
            "markets": "h2h",
            "oddsFormat": "decimal"
        }
        
        try:
            print(f"PARLAY-API: Fetching bulk odds from {self.base_url}...")
            response = requests.get(self.base_url, params=params, timeout=15)
            if response.status_code == 200:
                # ... (Standard processing logic from parent class)
                # Note: parent.fetch_all_odds will use its own URL/key unless overridden here
                # For Phase 2 Sandbox, we manually parse the ParlayAPI response
                data = response.json()
                new_cache = {}
                for game in data:
                    for book in game.get('bookmakers', []):
                        for market in book.get('markets', []):
                            if market.get('key') == 'h2h':
                                outcomes = market.get('outcomes', [])
                                if len(outcomes) == 2:
                                    o1, o2 = 1/outcomes[0]['price'], 1/outcomes[1]['price']
                                    total = o1 + o2
                                    new_cache[outcomes[0]['name']] = o1 / total
                                    new_cache[outcomes[1]['name']] = o2 / total
                self.cached_odds = new_cache
                return self.cached_odds
            else:
                print(f"PHASE 2 ERROR: API returned status {response.status_code}")
                return {}
        except Exception as e:
            print(f"PHASE 2 CONNECTION ERROR: {e}")
            return {}

    def get_adjusted_probability(self, team_name, opponent_name, manual_raw_prob=None, manual_team_rest=None, manual_opp_rest=None):
        """Alpha Adjuster with Manual Input Support for Backtesting."""
        # 1. Determine Raw Consensus (Manual Override vs. Lookup)
        if manual_raw_prob is not None:
            raw_prob = manual_raw_prob
        else:
            # Clean team names for fuzzy matching
            clean_name = team_name.strip().lower()
            raw_prob = None
            for cached_name, prob in self.cached_odds.items():
                cached_clean = cached_name.strip().lower()
                if clean_name in cached_clean or cached_clean in clean_name:
                    raw_prob = prob
                    break
        
        if raw_prob is None:
            return None
            
        print(f"PHASE 2 LIVE: Adjusting {team_name} vs {opponent_name} (Consensus: {raw_prob:.3f})")
        
        # 2. Determine Meta-Features (Manual Override vs. Engine)
        if manual_team_rest is not None and manual_opp_rest is not None:
            # Pull Pace/3PAr from engine but override Rest
            team_meta = self.meta_engine.get_daily_meta_features(team_name)
            opp_meta = self.meta_engine.get_daily_meta_features(opponent_name)
            team_meta['rest'] = manual_team_rest
            opp_meta['rest'] = manual_opp_rest
        else:
            team_meta = self.meta_engine.get_daily_meta_features(team_name)
            opp_meta = self.meta_engine.get_daily_meta_features(opponent_name)
        
        adj_prob = raw_prob
        
        # 1. Rest Penalty: Back-to-Back (-2.5%)
        if team_meta.get('rest') == 0:
            print(f" -> APPLYING B2B PENALTY (-0.025) to {team_name}")
            adj_prob -= 0.025
            
        # 2. Rest Advantage: +1.0% per day (Capped at 2.0%)
        rest_diff = team_meta.get('rest', 0) - opp_meta.get('rest', 0)
        if rest_diff > 0:
            bonus = min(rest_diff * 0.01, 0.02)
            print(f" -> APPLYING REST ADVANTAGE (+{bonus:.3f}) to {team_name}")
            adj_prob += bonus
        
        # 3. Variance Flag: 3PAr > 40%
        high_variance = team_meta.get('three_p_ar', 0) > 0.40
        if high_variance:
            print(f" -> WARNING: {team_name} is High Variance (3PAr: {team_meta['three_p_ar']:.2f})")
            
        return {
            "adjusted_probability": round(adj_prob, 4),
            "is_high_variance": high_variance,
            "raw_consensus": raw_prob,
            "meta_features": {
                "team": team_meta,
                "opponent": opp_meta
            }
        }

if __name__ == "__main__":
    # Test Block
    scout_v2 = OddsScoutV2()
    scout_v2.fetch_all_odds()
    
    # Sample Test: Celtics vs Knicks
    result = scout_v2.get_adjusted_probability("Boston Celtics", "New York Knicks")
    if result:
        print("\n--- FINAL ALPHA ADJUSTMENT REPORT ---")
        print(f"Team: Boston Celtics")
        print(f"Raw Consensus: {result['raw_consensus']:.4f}")
        print(f"Adjusted Prob: {result['adjusted_probability']:.4f}")
        print(f"High Variance: {result['is_high_variance']}")
