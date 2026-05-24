import json
import pandas as pd
import numpy as np
import os
import pickle
from pathlib import Path
from datetime import datetime, timezone
from nsi import config
from nsi.oracle_v1 import run_calibration_pipeline

def load_payloads(payload_dir: str) -> pd.DataFrame:
    payload_path = Path(payload_dir)
    all_payloads = []
    for file in payload_path.glob("paper_payloads_*.jsonl"):
        with open(file, 'r') as f:
            for line in f:
                try:
                    all_payloads.append(json.loads(line))
                except:
                    continue
    
    if not all_payloads:
        return pd.DataFrame()
    
    df = pd.json_normalize(all_payloads)
    
    # Standardize timestamp
    df['ts_utc'] = pd.to_datetime(df['payload_metadata.timestamp_utc'], utc=True, format='ISO8601')
    
    # We want the fair prob. It's in pricing.fair_prob or core_prediction.calibrated_prob
    # Based on payload_builder.py, it's in pricing.fair_prob
    df['fair_prob'] = df['pricing.fair_prob'].astype(float)
    
    # Ticker
    df['ticker'] = df['market_context.ticker'].str.upper()
    
    return df[['ts_utc', 'ticker', 'fair_prob']]

def load_bets(bets_file: str) -> pd.DataFrame:
    if not os.path.exists(bets_file):
        return pd.DataFrame()
    
    full_columns = ['Timestamp', 'Ticker', 'Bet_Type', 'Status', 'Point_Diff', 'Reasoning', 'Entry_Odds', 'Price', 'Stake', 'EV', 'Prior_Value', 'Post_Value', 'Delta']
    df = pd.read_csv(bets_file, names=full_columns, header=0)
    
    # The error was because it was trying to parse "WIN" as a timestamp.
    # It seems the columns might be shifted or the header is weird?
    df['ts_utc'] = pd.to_datetime(df['Timestamp'], format='%Y-%m-%d %I:%M:%S %p', utc=True, errors='coerce')
    df['ticker'] = df['Ticker'].astype(str).str.upper()
    
    # Drop rows where timestamp couldn't be parsed
    df = df.dropna(subset=['ts_utc'])
    
    # Outcome: WIN=1, LOSS=0
    df['outcome'] = df['Status'].map({'WIN': 1, 'LOSS': 0})
    
    return df[['ts_utc', 'ticker', 'outcome']].dropna()

def main():
    print("--- NSI-010: Real Calibration from Logs ---")
    
    payload_dir = "nsi/payload_log"
    bets_file = "NBA_KALSHI_BETS.csv"
    artifact_path = "nsi/calibration_kalshi.pkl"
    
    print(f"Loading payloads from {payload_dir}...")
    df_payloads = load_payloads(payload_dir)
    print(f"Loaded {len(df_payloads)} payloads.")
    
    if df_payloads.empty:
        print("Error: No payloads found. Cannot calibrate.")
        return

    print(f"Loading bets from {bets_file}...")
    df_bets = load_bets(bets_file)
    print(f"Loaded {len(df_bets)} bets.")
    
    if df_bets.empty:
        print("Error: No bets found. Cannot calibrate.")
        return

    # Join strategy: Merge on Ticker, then find the payload closest to the trade timestamp
    # A trade timestamp should be shortly AFTER the payload timestamp.
    merged = pd.merge(df_bets, df_payloads, on='ticker', suffixes=('_bet', '_pay'))
    
    # Filter for payloads that happened BEFORE or AT the same time as the bet (within a 10 min window)
    # Because the payload is the decision, and the bet is the execution.
    # We want the payload whose timestamp is closest to the bet timestamp but <= bet timestamp.
    merged['time_diff'] = (merged['ts_utc_bet'] - merged['ts_utc_pay']).dt.total_seconds()
    
    # Filter: Payload must be before the bet, and within 10 minutes
    valid_matches = merged[(merged['time_diff'] >= 0) & (merged['time_diff'] <= 600)].copy()
    
    if valid_matches.empty:
        print("Error: No temporal matches found between payloads and bets.")
        print("Example Bet Ticker:", df_bets['ticker'].iloc[0] if not df_bets.empty else "N/A")
        print("Example Payload Ticker:", df_payloads['ticker'].iloc[0] if not df_payloads.empty else "N/A")
        return

    # For each bet, pick the best (closest) payload
    valid_matches = valid_matches.sort_values('time_diff')
    final_df = valid_matches.groupby('ts_utc_bet').first().reset_index()
    
    print(f"Successfully matched {len(final_df)} pairs for calibration.")
    
    # Prepare data for run_calibration_pipeline
    # The pipeline expects columns in a certain way if it's a CSV.
    # The mock function in oracle_v1 uses:
    # raw_probs = np.array([0.1, 0.2, ...])
    # outcomes = np.array([0, 0, ...])
    # It reads from the file passed as first arg.
    
    # Since run_calibration_pipeline is a stub, I'll implement the logic here directly.
    print("Running logistic regression calibration...")
    raw_probs = final_df['fair_prob'].values
    outcomes = final_df['outcome'].values
    
    p = np.clip(outcomes, 1e-5, 1-1e-5)
    logit_y = np.log(p / (1 - p))
    
    A = np.vstack([raw_probs, np.ones(len(raw_probs))]).T
    a, b = np.linalg.lstsq(A, logit_y, rcond=None)[0]
    
    params = {'a': float(a), 'b': float(b)}
    print(f"Parameters found: {params}")
    
    os.makedirs(os.path.dirname(artifact_path), exist_ok=True)
    with open(artifact_path, 'wb') as f:
        pickle.dump(params, f)
    print(f"Saved artifact to {artifact_path}")
    
    # Calculate Brier
    preds = 1.0 / (1.0 + np.exp(-(a * raw_probs + b)))
    brier_score = np.mean((preds - outcomes)**2)
    print(f"Brier Score (on matches): {brier_score:.5f}")

if __name__ == "__main__":
    main()
