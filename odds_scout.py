
import requests
import os
import json
import time
from dotenv import load_dotenv

class OddsScout:
    def __init__(self):
        # Ensure environment variables are loaded
        load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
        
        self.base_url = "https://api.the-odds-api.com/v4/sports/"
        self.api_key = os.getenv("ODDS_API_KEY")
        self.cache_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "odds_cache.json")
        self.cache_expiry = 1800 # 30 minutes

    def _load_cache_from_disk(self):
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, 'r') as f:
                    data = json.load(f)
                    if time.time() - data.get('timestamp', 0) < self.cache_expiry:
                        print("ODDS API: Using local disk cache (Saved Credits).")
                        return data.get('odds', {})
            except:
                pass
        return {}

    def fetch_all_odds(self):
        # 1. Try Cache
        odds = self._load_cache_from_disk()
        if odds:
            return odds

        # 2. Fetch from API
        print("ODDS API: Fetching bulk NBA odds (1 Credit)...")
        params = {
            'apiKey': self.api_key,
            'regions': 'us',
            'markets': 'h2h,spreads',
            'oddsFormat': 'decimal'
        }
        
        try:
            # MANDATORY TIMEOUT
            response = requests.get(self.base_url, params=params, timeout=10)
            if response.status_code == 200:
                data = response.json()
                # Save to cache
                with open(self.cache_file, 'w') as f:
                    json.dump({'timestamp': time.time(), 'odds': data}, f)
                return data
            else:
                print(f"!!! ERROR: Odds API returned status {response.status_code}. Response: {response.text}")
                return {}
        except Exception as e:
            print(f"!!! ERROR: Odds API Fetch Failed: {e}")
            return {}


