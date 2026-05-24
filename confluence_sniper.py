import time
import os
import json
import logging
import requests
import math
from datetime import datetime, timezone, timedelta

# Import custom modules from the local environment
try:
    from kalshi_connector import KalshiClient
    from odds_scout import OddsScout
except ImportError as e:
    print(f"CRITICAL: Failed to import custom modules. Check your PYTHONPATH. Error: {e}")
    exit(1)

# --- CONFIGURATION ---
TARGET_SPREAD = 8.0
MIN_EV_ML = 0.10
MIN_EV_SPREAD = 0.10
MAX_RETRIES = 3
BACKOFF_FACTOR = 2

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[logging.FileHandler(os.path.join(os.path.dirname(__file__), 'sniper_debug.log'))]
)

def fast_norm_cdf(x):
    """Zero-dependency approximation of the Normal Cumulative Distribution Function."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def retry_decorator(func):
    """Decorator for exponential backoff on network calls."""
    def wrapper(*args, **kwargs):
        retries = 0
        while retries < MAX_RETRIES:
            try:
                return func(*args, **kwargs)
            except Exception as e:
                retries += 1
                if retries >= MAX_RETRIES:
                    logging.error(f"Final attempt failed for {func.__name__}: {e}")
                    raise e
                wait = BACKOFF_FACTOR ** retries
                logging.warning(f"Error in {func.__name__}: {e}. Retrying in {wait}s... (Attempt {retries}/{MAX_RETRIES})")
                time.sleep(wait)
        return None
    return wrapper

class ConfluenceSniper:
    def __init__(self):
        self.client = KalshiClient()
        self.scout = OddsScout()
        self.report_items = []

    @retry_decorator
    def fetch_data(self):
        logging.info("Fetching market data...")
        self.scout.fetch_all_odds()
        
        # Define the temporal window: Now to 48 hours from now
        now = datetime.now(timezone.utc)
        window_end = now + timedelta(hours=48)
        
        # Dynamic Prefix Discovery:
        # Instead of hardcoding KXNBAGAME, we fetch all open markets 
        # and identify the current active NBA series prefix.
        params = {
            "status": "open",
            "commence_time_gte": now.isoformat(),
            "commence_time_lte": window_end.isoformat(),
            "limit": 200
        }
        
        try:
            response = self.client._request_with_retry("GET", f"{self.client.base_url}/markets", params=params)
            if not response:
                return [], []
            response.raise_for_status()
            all_markets = response.json().get('markets', [])
            
            # Identify the current NBA series prefixes from the results
            # We look for tickers containing 'BGAME' (Moneyline) or 'BSPREAD' (Spread)
            # This allows us to handle prefix changes (e.g., KXNBA -> KXMLB) automatically.
            
            ml_markets = []
            sp_markets = []
            
            for m in all_markets:
                ticker = m.get('ticker', '')
                if "BGAME" in ticker:
                    ml_markets.append(m)
                elif "BSPREAD" in ticker:
                    sp_markets.append(m)
            
            logging.info(f"Scan Complete: Found {len(ml_markets)} ML markets and {len(sp_markets)} Spread markets.")
            return ml_markets, sp_markets
            
        except Exception as e:
            logging.error(f"CRITICAL: Market scan failed: {e}")
            return [], []

    def calculate_ev(self, prob, price_market, market_type):
        effective_price = min(price_market + 0.015, 0.99)
        b = (1.0 - effective_price) / effective_price

        if market_type == "ML":
            ev = (prob * b) - (1 - prob)
            return ev, prob
        elif market_type == "SPREAD":
            expected_margin = ((prob * 100) - 50) / 3.3
            standardized_x = (TARGET_SPREAD - expected_margin) / 12
            spread_prob = (1 - fast_norm_cdf(standardized_x))
            ev = (spread_prob * b) - (1 - spread_prob)
            return ev, spread_prob
        return 0, 0

    def run(self):
        try:
            markets_ml, markets_sp = self.fetch_data()
        except Exception as e:
            logging.error(f"Critical failure in data fetching: {e}")
            print("CRITICAL ERROR: Could not fetch data. Check sniper_debug.log.")
            return

        TEAM_MAPPING = {
            "LAL": "Los Angeles Lakers", "GSW": "Golden State Warriors", "BOS": "Boston Celtics",
            "MIL": "Milwaukee Bucks", "DEN": "Denver Nuggets", "PHI": "Philadelphia 76ers",
            "OKC": "Oklahoma City Thunder", "PHX": "Phoenix Suns", "MIN": "Minnesota Timberwolves",
            "DET": "Detroit Pistons", "ORL": "Orlando Magic", "NYK": "New York Knicks", "ATL": "Atlanta Hawks",
            "MIA": "Miami Heat", "SAC": "Sacramento Kings"
        }

        ml_probs = {}

        for m in markets_ml:
            ticker = m.get('ticker', '')
            parts = ticker.split('-')
            if len(parts) < 2: continue
            team_code = parts[1]
            
            if team_code in TEAM_MAPPING:
                full_name = TEAM_MAPPING[team_code]
                prob, _ = self.scout.get_game_context(full_name)
                
                if prob:
                    try:
                        book_resp = self.client._request_with_retry("GET", f"{self.client.base_url}/markets/{ticker}/orderbook")
                        if book_resp and book_resp.status_code == 200:
                            book_data = book_resp.json()
                            no_bids = book_data.get('orderbook_fp', {}).get('no_dollars', [])
                            if no_bids:
                                best_no_bid_decimal = float(no_bids[-1][0])
                                price = int(round((1.0 - best_no_bid_decimal) * 100))
                                ev, _ = self.calculate_ev(prob, price/100, "ML")
                                ml_probs[ticker] = {
                                    "prob": prob,
                                    "price": price/100,
                                    "ev": ev
                                }
                    except Exception as e:
                        logging.warning(f"Error fetching orderbook for ML ticker {ticker}: {e}")
                    
        for m in markets_sp:
            ticker = m.get('ticker', '')
            parts = ticker.split('-')
            if len(parts) < 2: continue
            
            match_found = False
            for ml_ticker, ml_data in ml_probs.items():
                if parts[1][:3] in ml_ticker:
                    match_found = True
                    break
            
            if not match_found: continue

            try:
                book_resp = self.client._request_with_retry("GET", f"{self.client.base_url}/markets/{ticker}/orderbook")
                if book_resp and book_resp.status_code == 200:
                    book_data = book_resp.json()
                    no_bids = book_data.get('orderbook_fp', {}).get('no_dollars', [])
                    if not no_bids: continue
                    
                    best_no_bid_decimal = float(no_bids[-1][0])
                    spread_price = int(round((1.0 - best_no_bid_decimal) * 100))
                    
                    target_ml_ticker = None
                    for ml_t in ml_probs.keys():
                        if parts[1][:3] in ml_t:
                            target_ml_ticker = ml_t
                            break
                    
                    if not target_ml_ticker: continue
                    
                    ml_base_prob = ml_probs[target_ml_ticker]['prob']
                    ev_sp, calc_spread_prob = self.calculate_ev(ml_base_prob, spread_price/100, "SPREAD")

                    if ml_probs[target_ml_ticker]['ev'] > MIN_EV_ML and ev_sp > MIN_EV_SPREAD:
                        self.report_items.append({
                            "Ticker": ticker,
                            "ML_Ticker": target_ml_ticker,
                            "Type": "HIGH CONFLUENCE",
                            "ML_EV": ml_probs[target_ml_ticker]['ev'],
                            "Spread_EV": ev_sp,
                            "Spread_Prob": calc_spread_prob,
                            "Spread_Price": spread_price/100
                        })
            except Exception as e:
                logging.warning(f"Error fetching orderbook for Spread ticker {ticker}: {e}")
            
        self.print_report()

    def print_report(self):
        print("\n" + "="*50)
        print(f"🚀 NBA HIGH CONFLUENCE SNIPER REPORT | {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*50)
        
        if not self.report_items:
            print("No high confluence opportunities found at this time.")
        else:
            print(f"Found {len(self.report_items)} HIGH PRIORITY TARGETS:\n")
            for item in self.report_items:
                print(f"🎯 TARGET: {item['Ticker']}")
                print(f"   └─ ML Context: {item['ML_Ticker']} (EV: {item['ML_EV']:.3f})")
                print(f"   └─ Spread:     EV: {item['Spread_EV']:.3f} | Prob: {item['Spread_Prob']*100:.1f}% | Price: ${item['Spread_Price']:.2f}")
                print("-" * 30)
        
        print("="*50 + "\n")

if __name__ == "__main__":
    sniper = ConfluenceSniper()
    sniper.run()
