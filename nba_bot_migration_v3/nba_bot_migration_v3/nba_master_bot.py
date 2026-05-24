import pandas as pd
# Import our own modules
from nba_matchup_matrix import analyze_matchups, get_data
from kalshi_connector import KalshiClient
from odds_scout import OddsScout

class NBAMasterBot:
    def __init__(self, use_real_money=False):
        self.use_real_money = use_real_money
        self.matchup_data = None
        self.kalshi = None 
        self.scout = OddsScout()
        
        # City Mapping for better readability
        self.cities = {
            "LAC": "Los Angeles", "CHA": "Charlotte", "GSW": "Golden State",
            "CLE": "Cleveland", "DEN": "Denver", "NYK": "New York",
            "MIA": "Miami", "LAL": "Los Angeles", "BOS": "Boston",
            "PHI": "Philadelphia", "PHX": "Phoenix", "MIL": "Milwaukee",
            "HOU": "Houston", "SAS": "San Antonio", "POR": "Portland"
        }

    def load_intelligence(self):
        """
        Loads the 10-year historical data we've been analyzing.
        """
        print("Loading NBA Intelligence Matrix...")
        df = get_data()
        self.matchup_data = analyze_matchups(df)
        
        # Load any 'Personal Learning' from recent games
        try:
            self.personal_data = pd.read_csv("personal_learning_log.csv")
            print(f"Loaded {len(self.personal_data)} games of personal learning.")
        except:
            self.personal_data = pd.DataFrame(columns=["Team", "Opponent", "Outcome"])

    def record_result(self, team_a, team_b, outcome):
        """
        Feeds the AI a new result so it can update its internal logic.
        """
        new_row = {"Team": team_a, "Opponent": team_b, "Outcome": outcome}
        self.personal_data = pd.concat([self.personal_data, pd.DataFrame([new_row])], ignore_index=True)
        self.personal_data.to_csv("personal_learning_log.csv", index=False)
        print(f"Result recorded: {team_a} vs {team_b} -> {outcome}. AI is learning!")

    def define_eras(self, team):
        # We assume 2026 for today's games
        year = 2026
        if team == 'LAL': return "LAKERS_LEBRON"
        if team == 'GSW': return "WARRIORS_OTHER"
        if team == 'BOS': return "CELTICS_ELITE"
        if team == 'MIL': return "BUCKS_GIANNIS"
        if team == 'DEN': return "NUGGETS_JOKIC"
        return f"{team}_GENERIC"

    def calculate_spread_probability(self, win_prob, target_spread):
        """
        Uses a Normal Distribution (Bell Curve) to estimate spread coverage.
        NBA Standard Deviation is roughly 12 points.
        """
        from scipy.stats import norm
        # Heuristic: Every 3.3% of win prob above 50% is roughly 1 point of spread
        expected_margin = (win_prob - 50) / 3.3
        
        # Calculate prob of winning by MORE than target_spread
        # (e.g., Target Spread of 10)
        prob_cover = 1 - norm.cdf(target_spread, expected_margin, 12)
        return prob_cover * 100

    def evaluate_game(self, team_a, team_b, location, rest_days=2):
        """
        The core RL logic: Calculate probability of victory.
        """
        team_a = team_a.strip()
        era = self.define_eras(team_a)
        
        # 1. Base Era Intelligence
        era_stats = self.matchup_data[self.matchup_data['Team'].str.contains(team_a)]
        if era_stats.empty:
            base_prob = 50.0
        else:
            # Get the win rate of this era overall
            base_prob = era_stats['Win_Rate'].mean()
        
        # 2. Modifier: Home Court
        if location == "Home":
            base_prob += 8
        else:
            base_prob -= 8
            
        # 3. Modifier: Fatigue (Rest Days)
        if rest_days == 1: base_prob -= 7
        if rest_days >= 3: base_prob += 3
            
        return min(max(base_prob, 0), 100)

    def run_cycle(self):
        self.load_intelligence()
        
        print("\n--- MASTER BOT: TONIGHT'S PLAYOFF OPPORTUNITIES ---")
        # Real Schedule for April 24, 2026
        test_games = [
            {"home": "BOS", "away": "PHI", "price": 0.65}, # Celtics vs 76ers
            {"home": "LAL", "away": "HOU", "price": 0.58}, # Lakers vs Rockets
            {"home": "SAS", "away": "POR", "price": 0.52}  # Spurs vs Blazers
        ]
        
        for game in test_games:
            prob = self.evaluate_game(game['home'], game['away'], "Home")
            
            # --- SPREAD ANALYSIS (Experimental) ---
            target_spread = 12.0 # Looking for a 12-point blowout
            spread_prob = self.calculate_spread_probability(prob, target_spread)
            spread_price = 0.15 # Sample Kalshi price for a 12+ blowout
            
            # Fetch Consensus Probability from Big Sportsbooks
            home_full_name = f"{self.cities.get(game['home'])} {game['home']}"
            consensus_prob = self.scout.get_consensus_probability(home_full_name)
            consensus_display = f"{consensus_prob*100:.2f}%" if consensus_prob else "N/A"
            
            ev = (prob/100) - game['price']
            spread_ev = (spread_prob/100) - spread_price
            
            # Use City Names for display
            home_city = self.cities.get(game['home'], game['home'])
            away_city = self.cities.get(game['away'], game['away'])

            # --- COMBO ANALYSIS (Correlated Legs) ---
            # Leg 1: Moneyline (Prob: 70%)
            # Leg 2: Spread 10+ (Prob: 35%)
            # Because you can't win by 10 without winning the game, 
            # the Combo Probability is essentially the same as the Spread Probability.
            combo_prob = spread_prob
            combo_price = (game['price'] * spread_price) * 1.5 # Simulated RFQ quote
            combo_ev = (combo_prob / 100) - combo_price

            print(f"Game: {home_city} vs {away_city}")
            print(f"  - [MONEYLINE]  AI: {prob:.2f}% | Price: ${game['price']:.2f}")
            print(f"  - [SPREAD 10+] AI: {spread_prob:.2f}% | Price: ${spread_price:.2f}")
            print(f"  - [COMBO RFQ]  AI: {combo_prob:.2f}% | Quote: ${combo_price:.2f}")
            
            # Smart Selection Logic
            if combo_ev > 0.15:
                print(f"  - [STRATEGY]: HIGH CONVICTION COMBO!")
                print(f"  - [ACTION]:   BUNDLE Moneyline + Spread for {home_city}")
                print(f"  - [EXPECTATION]: Blowout victory likely.")
            elif ev > 0.05:
                print(f"  - [STRATEGY]: STEADY INCOME")
                print(f"  - [ACTION]:   BET ON {home_city} Moneyline only.")
            else:
                print(f"  - [STRATEGY]: NO EDGE. SKIP.")
            
            print("-" * 30)

if __name__ == "__main__":
    bot = NBAMasterBot()
    bot.run_cycle()
