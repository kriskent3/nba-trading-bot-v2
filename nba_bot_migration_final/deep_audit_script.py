import pandas as pd
import numpy as np

def run_deep_audit():
    print("\n--- DEEP FORENSIC AUDIT STARTING ---")
    
    try:
        df = pd.read_csv("hybrid_forensic_log.csv")
    except FileNotFoundError:
        print("Log not found.")
        return

    df['Date'] = pd.to_datetime(df['Date'])
    df['Year'] = df['Date'].dt.year
    
    initial_bankroll = 100.0
    
    # 1. Overall Metrics
    total_trades = len(df)
    total_profit = df['Profit'].sum()
    final_bankroll = initial_bankroll + total_profit
    roi = (total_profit / initial_bankroll) * 100
    
    wins = len(df[df['Outcome'] == 'WIN'])
    win_rate = (wins / total_trades) * 100 if total_trades > 0 else 0
    
    print(f"\n[GLOBAL METRICS]")
    print(f"Initial Bankroll:  ${initial_bankroll:.2f}")
    print(f"Final Bankroll:    ${final_bankroll:.2f}")
    print(f"Total ROI:         {roi:.2f}%")
    print(f"Global Win Rate:   {win_rate:.2f}% ({wins}/{total_trades})")
    
    # 2. Drawdown
    df['Cumulative_Profit'] = df['Profit'].cumsum()
    df['Equity'] = initial_bankroll + df['Cumulative_Profit']
    df['Peak_Equity'] = df['Equity'].cummax()
    df['Drawdown'] = (df['Equity'] - df['Peak_Equity']) / df['Peak_Equity']
    max_drawdown = df['Drawdown'].min() * 100
    
    print(f"Max Drawdown:      {max_drawdown:.2f}%")
    
    # 3. Engine Breakdown
    print("\n[ENGINE PERFORMANCE]")
    for engine in ['ML', 'Combo']:
        engine_df = df[df['Type'] == engine]
        if len(engine_df) == 0: continue
        e_wins = len(engine_df[engine_df['Outcome'] == 'WIN'])
        e_total = len(engine_df)
        e_win_rate = (e_wins / e_total) * 100
        e_profit = engine_df['Profit'].sum()
        print(f"{engine} Bot -> Trades: {e_total} | Win%: {e_win_rate:.2f}% | Profit: ${e_profit:.2f}")

    # 4. Year-by-Year Breakdown
    print("\n[YEAR-BY-YEAR BREAKDOWN]")
    for year in [2023, 2024]:
        year_df = df[df['Year'] == year]
        if len(year_df) == 0: continue
        y_profit = year_df['Profit'].sum()
        y_trades = len(year_df)
        y_wins = len(year_df[year_df['Outcome'] == 'WIN'])
        y_win_rate = (y_wins / y_trades) * 100
        print(f"Year {year} -> Trades: {y_trades} | Win%: {y_win_rate:.2f}% | Profit: ${y_profit:.2f}")

if __name__ == "__main__":
    run_deep_audit()
