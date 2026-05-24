import pandas as pd
import numpy as np

def simulate_hybrid():
    df = pd.read_csv('hybrid_forensic_log.csv')
    df['Date'] = pd.to_datetime(df['Date'])
    df = df.sort_values('Date')
    
    # ===== SCENARIO A: FULL KELLY (Original 908% Engine) =====
    bankroll_a = 100.0
    equity_a = [100.0]
    fee_pct = 0.02
    
    for _, row in df.iterrows():
        stake = row['Stake']
        # Scale stake proportionally to current bankroll (Kelly compounds)
        scale = bankroll_a / 100.0
        scaled_stake = min(stake * scale, 3000.0)
        if scaled_stake <= 0: continue
        
        fee = scaled_stake * fee_pct
        bankroll_a -= fee
        
        if row['Outcome'] == 'WIN':
            b = (1.0 - row['Price']) / row['Price']
            bankroll_a += scaled_stake * b
        else:
            bankroll_a -= scaled_stake
        
        equity_a.append(bankroll_a)
    
    # ===== SCENARIO B: COMBO = KELLY, ML = FLAT CONTRACT =====
    # ML buys exactly 1 contract per game (stake = price)
    # Combo keeps full Kelly sizing
    bankroll_b = 100.0
    equity_b = [100.0]
    
    for _, row in df.iterrows():
        if row['Type'] == 'Combo':
            # Keep Kelly sizing for Combo
            stake = row['Stake']
            scale = bankroll_b / 100.0
            scaled_stake = min(stake * scale, 3000.0)
        else:
            # ML: Flat 1 contract. Cost = price per contract
            scaled_stake = row['Price']
        
        if scaled_stake <= 0: continue
        
        fee = scaled_stake * fee_pct
        bankroll_b -= fee
        
        if row['Outcome'] == 'WIN':
            b = (1.0 - row['Price']) / row['Price']
            bankroll_b += scaled_stake * b
        else:
            bankroll_b -= scaled_stake
        
        equity_b.append(bankroll_b)
    
    # ===== SCENARIO C: COMBO = KELLY, ML = FLAT 5 CONTRACTS =====
    bankroll_c = 100.0
    equity_c = [100.0]
    
    for _, row in df.iterrows():
        if row['Type'] == 'Combo':
            stake = row['Stake']
            scale = bankroll_c / 100.0
            scaled_stake = min(stake * scale, 3000.0)
        else:
            # ML: Flat 5 contracts
            scaled_stake = row['Price'] * 5
        
        if scaled_stake <= 0: continue
        
        fee = scaled_stake * fee_pct
        bankroll_c -= fee
        
        if row['Outcome'] == 'WIN':
            b = (1.0 - row['Price']) / row['Price']
            bankroll_c += scaled_stake * b
        else:
            bankroll_c -= scaled_stake
        
        equity_c.append(bankroll_c)

    # ===== DRAWDOWN CALCULATOR =====
    def calc_drawdown(curve):
        peak = curve[0]
        max_dd = 0.0
        for eq in curve:
            if eq > peak: peak = eq
            dd = (peak - eq) / peak
            if dd > max_dd: max_dd = dd
        return max_dd
    
    # ===== RESULTS =====
    print("=" * 60)
    print("SCENARIO A: FULL KELLY ON BOTH ENGINES (Original)")
    print(f"  Final Bankroll:  ${bankroll_a:.2f}")
    print(f"  ROI:             {((bankroll_a/100)-1)*100:.2f}%")
    print(f"  Max Drawdown:    {calc_drawdown(equity_a)*100:.2f}%")
    
    print()
    print("SCENARIO B: COMBO = KELLY | ML = FLAT 1 CONTRACT")
    print(f"  Final Bankroll:  ${bankroll_b:.2f}")
    print(f"  ROI:             {((bankroll_b/100)-1)*100:.2f}%")
    print(f"  Max Drawdown:    {calc_drawdown(equity_b)*100:.2f}%")
    
    print()
    print("SCENARIO C: COMBO = KELLY | ML = FLAT 5 CONTRACTS")
    print(f"  Final Bankroll:  ${bankroll_c:.2f}")
    print(f"  ROI:             {((bankroll_c/100)-1)*100:.2f}%")
    print(f"  Max Drawdown:    {calc_drawdown(equity_c)*100:.2f}%")
    print("=" * 60)

if __name__ == "__main__":
    simulate_hybrid()
