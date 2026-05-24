from odds_scout_v2 import OddsScoutV2
import json

def run_dry_test():
    print("\n" + "="*50)
    print("--- PHASE 2 SANDBOX: DRY RUN INITIALIZED ---")
    print("="*50)
    
    scout = OddsScoutV2()
    
    # Pre-fetch odds (Simulates 1 Credit Usage)
    scout.fetch_all_odds()
    
    # Set up a high-stakes test matchup
    matchup = ("Los Angeles Lakers", "Denver Nuggets")
    
    print(f"\nAUDITING MATCHUP: {matchup[0]} vs {matchup[1]}")
    print("-" * 50)
    
    for team, opponent in [(matchup[0], matchup[1]), (matchup[1], matchup[0])]:
        result = scout.get_adjusted_probability(team, opponent)
        
        if result:
            meta = result['meta_features']['team']
            print(f"TEAM: {team.upper()}")
            print(f" -> Raw Consensus:    {result['raw_consensus']*100:.1f}%")
            print(f" -> Adjusted Alpha:   {result['adjusted_probability']*100:.1f}%")
            print(f" -> Rest Days:        {meta['rest']} days")
            print(f" -> Pace:             {meta['pace']:.1f}")
            print(f" -> 3PAr Variance:    {meta['three_p_ar']*100:.1f}% {'[HIGH VARIANCE]' if result['is_high_variance'] else '[STABLE]'}")
            print("-" * 30)
        else:
            print(f"FAILED: No data found for {team}. Is the team name correct?")

if __name__ == "__main__":
    run_dry_test()
