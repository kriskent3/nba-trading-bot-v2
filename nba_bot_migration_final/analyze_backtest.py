import pandas as pd
import numpy as np

def analyze():
    df = pd.read_csv('hybrid_forensic_log.csv')
    df['Date'] = pd.to_datetime(df['Date'])
    
    # Analyze by Type
    types = ['ML', 'Combo']
    
    for t in types:
        print(f"--- STRATEGY: {t} ---")
        strat_df = df[df['Type'] == t].copy()
        
        trades = len(strat_df)
        wins = len(strat_df[strat_df['Outcome'] == 'WIN'])
        win_rate = (wins / trades) * 100 if trades > 0 else 0
        total_pnl = strat_df['Profit'].sum()
        
        # Risk to Reward
        # Risk = Stake, Reward = Profit (when win)
        # Avg Risk:
        avg_risk = strat_df['Stake'].mean()
        avg_reward = strat_df[strat_df['Outcome'] == 'WIN']['Profit'].mean()
        r2r = avg_reward / avg_risk if avg_risk > 0 else 0
        
        print(f"Total Trades: {trades}")
        print(f"Win Rate: {win_rate:.2f}%")
        print(f"Total PnL (Nominal): ${total_pnl:.2f}")
        print(f"Avg Risk: ${avg_risk:.2f} | Avg Reward: ${avg_reward:.2f} | R:R Ratio = 1 : {r2r:.2f}")
        
        # Drawdown calculation
        # To calculate drawdown accurately, we need the rolling cumulative sum
        # But wait, this is just nominal PnL sum, not compounded equity curve if we mix the two.
        # Let's calculate a simulated equity curve starting at 100 just for this strategy.
        equity = 100.0
        equity_curve = [100.0]
        for p in strat_df['Profit']:
            equity += p
            equity_curve.append(equity)
            
        peak = 100.0
        max_dd = 0.0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd = (peak - eq) / peak
            if dd > max_dd:
                max_dd = dd
                
        final_roi = ((equity_curve[-1] / 100.0) - 1) * 100
        print(f"Independent ROI (Starting at $100): {final_roi:.2f}%")
        print(f"Max Drawdown: {max_dd*100:.2f}%")
        
        # Anomalies
        max_win = strat_df['Profit'].max()
        max_loss = strat_df['Profit'].min()
        print(f"Largest Single Win: ${max_win:.2f}")
        print(f"Largest Single Loss: ${max_loss:.2f}")
        print("\n")

if __name__ == "__main__":
    analyze()
