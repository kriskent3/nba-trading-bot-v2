import pandas as pd

try:
    df = pd.read_csv('forensic_trade_log.csv')
    print("--- BACKTEST ANALYSIS ---")
    print(f"Total Trades: {len(df)}")
    print(f"Win Rate: {(df['Outcome'] == 'WIN').mean() * 100:.2f}%")
    print(f"Total Profit: {df['Profit'].sum():.2f}")
    
    max_win = df.loc[df['Profit'].idxmax()]
    print(f"\nLARGEST GAIN:")
    print(f"Date: {max_win['Date']}, Team: {max_win['Team']}")
    print(f"Prob: {max_win['Prob']}%, Price: ${max_win['Price']:.2f}")
    print(f"Stake: ${max_win['Stake']:.2f}, Profit: +${max_win['Profit']:.2f}")

    max_loss = df.loc[df['Profit'].idxmin()]
    print(f"\nLARGEST LOSS:")
    print(f"Date: {max_loss['Date']}, Team: {max_loss['Team']}")
    print(f"Prob: {max_loss['Prob']}%, Price: ${max_loss['Price']:.2f}")
    print(f"Stake: ${max_loss['Stake']:.2f}, Loss: -${abs(max_loss['Profit']):.2f}")

except Exception as e:
    print(f"Error reading CSV: {e}")
