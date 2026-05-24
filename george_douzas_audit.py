import pandas as pd
import numpy as np

def run_george_douzas_audit():
    print("\n--- INSTITUTIONAL AUDIT (George Douzas Framework) ---")
    print("Loading hybrid_forensic_log.csv...")
    
    try:
        results = pd.read_csv("hybrid_forensic_log.csv")
    except FileNotFoundError:
        print("Error: hybrid_forensic_log.csv not found. Run the backtester first.")
        return
        
    if len(results) == 0:
        print("No trades were taken in the simulation.")
        return

    results['Date'] = pd.to_datetime(results['Date'])
    
    # --- PERFORMANCE METRICS ---
    total_trades = len(results)
    wins = len(results[results['Outcome'] == 'WIN'])
    win_percentage = (wins / total_trades) * 100
    
    # --- STREAKS ---
    # To find streaks, we group consecutive identical outcomes
    results['Streak_ID'] = (results['Outcome'] != results['Outcome'].shift()).cumsum()
    streak_counts = results.groupby(['Outcome', 'Streak_ID']).size()
    
    longest_win_streak = streak_counts.get('WIN', pd.Series([0])).max()
    longest_loss_streak = streak_counts.get('LOSS', pd.Series([0])).max()
    
    # --- RISK AUDIT ---
    daily_pnl = results.groupby('Date')['Profit'].sum()
    
    # Standard Sharpe (Daily) -> Annualized (sqrt(252))
    std_dev = daily_pnl.std()
    sharpe = (daily_pnl.mean() / std_dev) * np.sqrt(252) if std_dev != 0 else 0
    
    # --- DRAWDOWN ---
    # We must calculate cumulative profit over time
    results['Cumulative'] = results['Profit'].cumsum()
    # Add initial bankroll logic to represent actual equity
    results['Equity'] = 1000.0 + results['Cumulative']
    
    results['Peak_Equity'] = results['Equity'].cummax()
    results['Drawdown'] = (results['Equity'] - results['Peak_Equity']) / results['Peak_Equity']
    max_drawdown = results['Drawdown'].min() * 100 # Percentage
    
    final_profit = results['Cumulative'].iloc[-1]
    
    print("\n=== FINAL AUDIT REPORT ===")
    print(f"Total Trades Analyzed: {total_trades}")
    print(f"Win/Loss Percentage:   {win_percentage:.2f}%")
    print(f"Longest Win Streak:    {int(longest_win_streak)} trades")
    print(f"Longest Loss Streak:   {int(longest_loss_streak)} trades")
    print("-" * 30)
    print(f"Maximum Drawdown:      {max_drawdown:.2f}%")
    print(f"Daily Sharpe Ratio:    {sharpe:.2f}")
    print(f"Final Profit:          ${final_profit:.2f}")
    print(f"Final ROI:             {(final_profit / 1000.0) * 100:.2f}%")
    
    if sharpe > 1.0:
        print("\nVERDICT: [EXCELLENT]")
        print("This strategy has an institutional-grade risk/reward profile.")
    elif sharpe > 0.5:
        print("\nVERDICT: [GOOD]")
        print("Profitable, but expects high volatility.")
    else:
        print("\nVERDICT: [RISKY]")
        print("Profit is inconsistent or negative.")

if __name__ == "__main__":
    run_george_douzas_audit()
