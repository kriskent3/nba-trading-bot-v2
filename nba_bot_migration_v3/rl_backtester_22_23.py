"""
rl_backtester_22_23.py  (v3 - Multi-Season + 6D State + MANUAL_EXIT Filter)
=============================================================================
Isolated DQN backtesting harness for the 2020-2023 NBA seasons.

UPGRADES in v3:
  - Loads and concatenates 3 seasons: sbr_2020_2021_raw.csv,
    sbr_2021_2022_raw.csv, sbr_2022_2023_raw.csv
  - Filters out any MANUAL_EXIT rows to prevent data poisoning
  - Injects B2B_PENALTY and THREE_PT_ATTEMPT_RATE into the 6D state vector
  - Automatically uses CUDA (RTX 2060) via the agent's DEVICE setting

DATA FIX: Uses the raw CSVs which contain real American moneyline odds
in the 'ML' column. These are converted to implied decimal probabilities
and used as market_price for genuine EV simulation.

Schema of raw CSVs:
    Date, Rot, VH, Team, 1st, 2nd, 3rd, 4th, Final, Open, Close, ML, 2H

NO Kalshi API calls. NO Discord webhooks. Fully local.

Usage:
    python rl_backtester_22_23.py
"""

import os
import sys
import random
import warnings
import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

try:
    import torch
except ImportError:
    print("ERROR: PyTorch is not installed.")
    print("  Install: pip install torch --index-url https://download.pytorch.org/whl/cu118")
    sys.exit(1)

from nba_rl_agent_template import NBABettingAgent, EPSILON_MIN, DEVICE

# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────
# Three seasons for training — concatenated automatically
TRAIN_RAW_CSVS = [
    "sbr_2020_2021_raw.csv",
    "sbr_2021_2022_raw.csv",
    "sbr_2022_2023_raw.csv",
]
CLEAN_CSV       = "sbr_2022_2023_cleaned.csv"   # Sharp probs (2022-23 holdout base)
MODEL_SAVE_PATH = "dqn_nba_agent.pth"
TRAIN_EPISODES  = 20
STARTING_BANKROLL = 1000.0
BET_SIZE          = 20.0
RANDOM_SEED       = 42

random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)
torch.manual_seed(RANDOM_SEED)
if torch.cuda.is_available():
    torch.cuda.manual_seed_all(RANDOM_SEED)

# ─────────────────────────────────────────────────────────────────────────────
# 1. ODDS CONVERTER
# ─────────────────────────────────────────────────────────────────────────────
def american_to_implied(american_odds) -> float | None:
    """
    Converts American moneyline odds to an implied win probability (0.0 - 1.0).
      +150  ->  100 / (150 + 100)  =  0.400
      -200  ->  200 / (200 + 100)  =  0.667
    Returns None if the value cannot be parsed.
    """
    try:
        odds = float(american_odds)
    except (ValueError, TypeError):
        return None
    if abs(odds) < 10:
        return None
    if odds > 0:
        return 100.0 / (odds + 100.0)
    else:
        return abs(odds) / (abs(odds) + 100.0)


# ─────────────────────────────────────────────────────────────────────────────
# 2. TEAM NAME NORMALISER
# ─────────────────────────────────────────────────────────────────────────────
TEAM_NORMALISER = {
    "LALakers"    : "LAL", "GoldenState"  : "GSW", "Philadelphia" : "PHI",
    "Boston"      : "BOS", "Washington"   : "WAS", "Indiana"      : "IND",
    "Orlando"     : "ORL", "Detroit"      : "DET", "NewYork"      : "NYK",
    "Memphis"     : "MEM", "NewOrleans"   : "NOP", "Brooklyn"     : "BKN",
    "Cleveland"   : "CLE", "Toronto"      : "TOR", "Houston"      : "HOU",
    "Atlanta"     : "ATL", "Chicago"      : "CHI", "Miami"        : "MIA",
    "Charlotte"   : "CHA", "SanAntonio"   : "SAS", "OklahomaCity" : "OKC",
    "Minnesota"   : "MIN", "Denver"       : "DEN", "Utah"         : "UTA",
    "Dallas"      : "DAL", "Phoenix"      : "PHX", "Portland"     : "POR",
    "Sacramento"  : "SAC", "Milwaukee"    : "MIL", "LAClippers"   : "LAC",
}

def normalise_team(raw_name: str) -> str:
    return TEAM_NORMALISER.get(raw_name.strip(), raw_name.strip().upper()[:3])


# ─────────────────────────────────────────────────────────────────────────────
# 3. SINGLE RAW CSV PARSER
# ─────────────────────────────────────────────────────────────────────────────
def _parse_raw_csv(path: str, season_start_month: int = 10) -> pd.DataFrame:
    """
    Parses one SBR raw CSV into a normalised game-level DataFrame.

    Args:
        path               : File path to the raw CSV.
        season_start_month : Month when the season tips off (Oct=10).
                             Months >= this value belong to the first calendar year.

    Returns:
        DataFrame with columns:
            DATE, TEAM, IS_HOME, MARKET_PRICE, OUTCOME,
            B2B_PENALTY, THREE_PT_ATTEMPT_RATE
    """
    raw = pd.read_csv(path, header=1)
    raw.columns = ["Date", "Rot", "VH", "Team", "Q1", "Q2", "Q3", "Q4", "Final",
                   "Open", "Close", "ML", "2H"]

    # Infer the base calendar year from the file name (e.g., sbr_2020_2021 -> 2020)
    base_name = os.path.basename(path)          # e.g. sbr_2020_2021_raw.csv
    parts = base_name.split("_")
    try:
        base_year = int(parts[1])               # First season year
    except (IndexError, ValueError):
        base_year = 2022                        # Fallback

    def to_full_date(mmdd_str: str) -> str:
        mmdd  = str(mmdd_str).zfill(4)
        month = int(mmdd[:2])
        day   = int(mmdd[2:])
        year  = base_year if month >= season_start_month else (base_year + 1)
        return f"{year}-{month:02d}-{day:02d}"

    raw["DATE"]   = raw["Date"].apply(to_full_date)
    raw["TEAM"]   = raw["Team"].apply(normalise_team)
    raw["IS_HOME"] = raw["VH"].astype(str).str.strip() == "H"
    raw["MARKET_PRICE"] = raw["ML"].apply(american_to_implied)

    # Pair away/home rows to derive OUTCOME
    raw_sorted = raw.sort_values(["DATE", "Rot"]).reset_index(drop=True)
    outcomes = []
    i = 0
    while i < len(raw_sorted) - 1:
        away = raw_sorted.iloc[i]
        home = raw_sorted.iloc[i + 1]
        if (away["DATE"] == home["DATE"]
                and away["IS_HOME"] == False
                and home["IS_HOME"] == True):
            try:
                away_score = int(away["Final"])
                home_score = int(home["Final"])
                away_out   = "W" if away_score > home_score else "L"
                home_out   = "W" if home_score > away_score else "L"
            except (ValueError, TypeError):
                away_out = home_out = None

            for row_data, is_home, outcome in [
                (away, False, away_out),
                (home, True,  home_out),
            ]:
                outcomes.append({
                    "DATE"         : row_data["DATE"],
                    "TEAM"         : row_data["TEAM"],
                    "IS_HOME"      : is_home,
                    "MARKET_PRICE" : row_data["MARKET_PRICE"],
                    "OUTCOME"      : outcome,
                    # Placeholder meta-features — populated by pipeline if available
                    "B2B_PENALTY"          : 0.0,
                    "THREE_PT_ATTEMPT_RATE": 0.33,   # League average default
                })
            i += 2
        else:
            i += 1

    return pd.DataFrame(outcomes)


# ─────────────────────────────────────────────────────────────────────────────
# 4. MULTI-SEASON DATA LOADER
# ─────────────────────────────────────────────────────────────────────────────
def load_all_seasons() -> pd.DataFrame:
    """
    Loads and concatenates all available season CSVs.
    Filters out MANUAL_EXIT rows so poisoned partial-outcome data
    never enters the RL training loop.
    Also merges sharp probabilities from the cleaned CSV where available.
    """
    frames = []
    for csv_path in TRAIN_RAW_CSVS:
        if not os.path.exists(csv_path):
            print(f"[WARN] Season file not found, skipping: '{csv_path}'")
            continue
        season_df = _parse_raw_csv(csv_path)
        frames.append(season_df)
        print(f"[DATA] Loaded {len(season_df):,} rows from {csv_path}")

    if not frames:
        print("ERROR: No season CSV files found. At minimum sbr_2022_2023_raw.csv is required.")
        sys.exit(1)

    combined = pd.concat(frames, ignore_index=True)

    # ── MANUAL EXIT SAFETY FILTER ─────────────────────────────────────────────
    # Drop any rows explicitly flagged as MANUAL_EXIT so the agent does not
    # train on partial-outcome data from positions the user closed early.
    pre_filter = len(combined)
    if "OUTCOME" in combined.columns:
        combined = combined[combined["OUTCOME"] != "MANUAL_EXIT"]
    manual_exit_removed = pre_filter - len(combined)
    if manual_exit_removed > 0:
        print(f"[FILTER] Removed {manual_exit_removed} MANUAL_EXIT rows (data poisoning protection).")

    # ── MERGE SHARP PROBS ─────────────────────────────────────────────────────
    if os.path.exists(CLEAN_CSV):
        clean = pd.read_csv(CLEAN_CSV)
        clean["IS_HOME"] = clean["IS_HOME"].astype(str).str.strip().str.lower() == "true"
        combined = pd.merge(
            combined,
            clean[["DATE", "TEAM", "SHARP_PROB"]],
            on=["DATE", "TEAM"],
            how="left",
        )
        # For seasons without sharp prob data, fall back to market price
        combined["SHARP_PROB"] = combined["SHARP_PROB"].fillna(combined["MARKET_PRICE"])
    else:
        print(f"[WARN] '{CLEAN_CSV}' not found. Using MARKET_PRICE as SHARP_PROB fallback.")
        combined["SHARP_PROB"] = combined["MARKET_PRICE"]

    # ── FINAL CLEAN ───────────────────────────────────────────────────────────
    combined = combined.dropna(subset=["MARKET_PRICE", "OUTCOME", "SHARP_PROB"])
    combined = combined[combined["OUTCOME"].isin(["W", "L"])].reset_index(drop=True)

    print(f"[DATA] Combined training rows: {len(combined):,}")
    ev_gap = ((combined["SHARP_PROB"] - combined["MARKET_PRICE"]).abs() > 0.01).mean()
    print(f"[DATA] Rows with genuine EV gap (>1%): {ev_gap*100:.1f}%")

    return combined


# ─────────────────────────────────────────────────────────────────────────────
# 5. ERA ASSIGNMENT
# ─────────────────────────────────────────────────────────────────────────────
def assign_era(team: str, date_str: str) -> str:
    year = int(date_str[:4])
    if team == "MIA":
        if year <= 2014: return "HEAT_BIG3_ERA"
        if year <= 2019: return "HEAT_REBUILD_ERA"
        return "HEAT_BUTLER_ERA"
    if team == "LAL":
        if year <= 2016: return "LAKERS_KOBE_FINAL"
        if year <= 2018: return "LAKERS_YOUNG_CORE"
        return "LAKERS_LEBRON_ERA"
    if team in ("DEN", "MIL"):
        return "NUGGETS_JOKIC"
    if team == "BOS":
        return "CELTICS_TATUM"
    return "GENERIC_ERA"


# ─────────────────────────────────────────────────────────────────────────────
# 6. EPISODE RUNNER  (6D state)
# ─────────────────────────────────────────────────────────────────────────────
def run_episode(agent: NBABettingAgent,
                df: pd.DataFrame,
                training: bool = True) -> dict:
    bankroll     = STARTING_BANKROLL
    total_bets   = wins = losses = 0
    pnl          = 0.0
    peak         = bankroll
    max_drawdown = 0.0
    total_loss   = 0.0
    loss_steps   = 0
    rows         = df.to_dict("records")

    for i, row in enumerate(rows):
        sharp_prob   = float(row["SHARP_PROB"])
        market_price = float(row["MARKET_PRICE"])
        is_home      = bool(row["IS_HOME"])
        outcome      = str(row["OUTCOME"])
        date_str     = str(row["DATE"])
        team         = str(row["TEAM"])

        # ── Extract 6D meta-features ─────────────────────────────────────────
        b2b_penalty            = float(row.get("B2B_PENALTY", 0.0))
        three_pt_attempt_rate  = float(row.get("THREE_PT_ATTEMPT_RATE", 0.33))

        era_id = assign_era(team, date_str)

        # Build 6D state vector
        state = agent.get_state(
            historical_win_rate      = sharp_prob,
            era_id                   = era_id,
            is_home                  = is_home,
            kalshi_price             = market_price,
            b2b_penalty              = b2b_penalty,
            three_point_attempt_rate = three_pt_attempt_rate,
        )

        action = agent.decide_action(state, training=training)

        reward = agent.calculate_reward(
            action       = action,
            game_outcome = outcome,
            model_prob   = sharp_prob,
            market_price = market_price,
        )

        # PnL simulation
        trade_pnl = 0.0
        if action != 0 and bankroll >= BET_SIZE:
            if action == 1:   # Bet YES
                payout = BET_SIZE * (1.0 / market_price - 1.0)
                if outcome == "W":
                    trade_pnl = payout;  wins += 1
                else:
                    trade_pnl = -BET_SIZE; losses += 1
            else:             # Bet NO (fade)
                fade_price = max(1.0 - market_price, 0.01)
                payout = BET_SIZE * (1.0 / fade_price - 1.0)
                if outcome == "L":
                    trade_pnl = payout;  wins += 1
                else:
                    trade_pnl = -BET_SIZE; losses += 1
            total_bets += 1
            bankroll   += trade_pnl
            pnl        += trade_pnl

        # Max drawdown tracking
        if bankroll > peak:
            peak = bankroll
        dd = (peak - bankroll) / max(peak, 1e-9)
        if dd > max_drawdown:
            max_drawdown = dd

        # RL learning step
        if training:
            next_state = state
            done       = (i == len(rows) - 1)
            agent.remember(state, action, reward, next_state, done)
            loss = agent.learn()
            if loss is not None:
                total_loss += loss
                loss_steps += 1

    win_rate = (wins / total_bets * 100) if total_bets > 0 else 0.0
    roi      = (pnl / STARTING_BANKROLL) * 100
    avg_loss = total_loss / loss_steps if loss_steps > 0 else 0.0

    return {
        "bankroll"    : bankroll,
        "total_bets"  : total_bets,
        "wins"        : wins,
        "losses"      : losses,
        "win_rate"    : win_rate,
        "pnl"         : pnl,
        "roi"         : roi,
        "max_drawdown": max_drawdown * 100,
        "avg_loss"    : avg_loss,
        "epsilon"     : agent.epsilon,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 7. STATISTICAL BASELINE
# ─────────────────────────────────────────────────────────────────────────────
def run_statistical_baseline(df: pd.DataFrame) -> dict:
    """Bets YES when model probability exceeds market price by >5%."""
    EV_THRESHOLD = 0.05
    bankroll = STARTING_BANKROLL
    bets = wins = losses = 0
    pnl  = 0.0
    peak = bankroll
    max_dd = 0.0

    for _, row in df.iterrows():
        sharp_prob   = float(row["SHARP_PROB"])
        market_price = float(row["MARKET_PRICE"])
        outcome      = str(row["OUTCOME"])
        ev = (sharp_prob / market_price) - 1.0

        if ev > EV_THRESHOLD and bankroll >= BET_SIZE:
            bets  += 1
            payout = BET_SIZE * (1.0 / market_price - 1.0)
            if outcome == "W":
                pnl += payout; bankroll += payout; wins += 1
            else:
                pnl -= BET_SIZE; bankroll -= BET_SIZE; losses += 1

        if bankroll > peak: peak = bankroll
        dd = (peak - bankroll) / max(peak, 1e-9)
        if dd > max_dd: max_dd = dd

    win_rate = (wins / bets * 100) if bets > 0 else 0.0
    roi      = (pnl / STARTING_BANKROLL) * 100
    return {
        "bankroll": bankroll, "total_bets": bets, "wins": wins, "losses": losses,
        "win_rate": win_rate, "pnl": pnl, "roi": roi,
        "max_drawdown": max_dd * 100, "avg_loss": 0.0, "epsilon": 0.0,
    }


# ─────────────────────────────────────────────────────────────────────────────
# 8. REPORT PRINTER
# ─────────────────────────────────────────────────────────────────────────────
def print_report(metrics: dict, label: str = "REPORT"):
    sep = "=" * 58
    print(f"\n{sep}")
    print(f"  {label}")
    print(sep)
    print(f"  {'Final Bankroll':<28} ${metrics['bankroll']:>10.2f}")
    print(f"  {'Total Trades Executed':<28} {metrics['total_bets']:>10d}")
    print(f"  {'Wins':<28} {metrics['wins']:>10d}")
    print(f"  {'Losses':<28} {metrics['losses']:>10d}")
    print(f"  {'Win Rate':<28} {metrics['win_rate']:>9.2f}%")
    print(f"  {'Total PnL':<28} ${metrics['pnl']:>+10.2f}")
    print(f"  {'ROI':<28} {metrics['roi']:>+9.2f}%")
    print(f"  {'Max Drawdown':<28} {metrics['max_drawdown']:>9.2f}%")
    print(sep)


# ─────────────────────────────────────────────────────────────────────────────
# 9. MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print("=" * 58)
    print("  NBA DQN BACKTESTER v3 -- 2020/2021/2022/2023 Seasons")
    print(f"  Device: {DEVICE} | State: 6D | Dropout: 0.2 | WD: 1e-4")
    print("=" * 58)

    df = load_all_seasons()

    # 2022-23 is held out for evaluation; everything before is training
    train_df = df[~df["DATE"].str.startswith("2023")].reset_index(drop=True)
    eval_df  = df[df["DATE"].str.startswith("2023")].reset_index(drop=True)

    if len(train_df) == 0 or len(eval_df) == 0:
        print("[WARN] Year split empty -- using 80/20 split.")
        split    = int(len(df) * 0.8)
        train_df = df.iloc[:split].reset_index(drop=True)
        eval_df  = df.iloc[split:].reset_index(drop=True)

    print(f"[DATA] Training rows  (2020-22): {len(train_df):,}")
    print(f"[DATA] Evaluation rows  (2023) : {len(eval_df):,}")

    agent = NBABettingAgent()
    print(f"\n[AGENT] DQN v3 | eps={agent.epsilon:.2f} | Device: {DEVICE}")

    # ── Training ──────────────────────────────────────────────────────────────
    print(f"\n{'-'*58}")
    print(f"  TRAINING -- {TRAIN_EPISODES} episodes on 2020-22 data")
    print(f"{'-'*58}")

    for ep in range(1, TRAIN_EPISODES + 1):
        ep_df = train_df.sample(frac=1, random_state=ep).reset_index(drop=True)
        m = run_episode(agent, ep_df, training=True)
        print(
            f"  Ep {ep:>2}/{TRAIN_EPISODES} | "
            f"Bets: {m['total_bets']:>4} | "
            f"WR: {m['win_rate']:>5.1f}% | "
            f"PnL: ${m['pnl']:>+8.2f} | "
            f"eps: {m['epsilon']:.4f} | "
            f"AvgLoss: {m['avg_loss']:.5f}"
        )

    agent.save(MODEL_SAVE_PATH)

    # ── Evaluation ────────────────────────────────────────────────────────────
    print(f"\n{'-'*58}")
    print(f"  EVALUATION -- 2023 holdout (eps locked to {EPSILON_MIN})")
    print(f"{'-'*58}")
    agent.epsilon = EPSILON_MIN

    eval_m = run_episode(agent, eval_df, training=False)
    print_report(eval_m, "DQN AGENT -- 2023 HOLDOUT REPORT")

    base_m = run_statistical_baseline(eval_df)
    print_report(base_m, "STATISTICAL BASELINE -- 2023 HOLDOUT REPORT")

    # ── Head-to-head ─────────────────────────────────────────────────────────
    print(f"\n{'='*58}")
    print(f"  HEAD-TO-HEAD COMPARISON (2023 Holdout)")
    print(f"{'='*58}")
    print(f"  {'Metric':<22} {'DQN Agent':>14}  {'Stat Baseline':>14}")
    print(f"  {'-'*52}")
    rows_cmp = [
        ("Trades",       eval_m["total_bets"],  base_m["total_bets"],  "d"),
        ("Win Rate",     eval_m["win_rate"],     base_m["win_rate"],    ".2f%"),
        ("PnL ($)",      eval_m["pnl"],          base_m["pnl"],         "+.2f$"),
        ("ROI (%)",      eval_m["roi"],          base_m["roi"],         "+.2f%"),
        ("Max Drawdown", eval_m["max_drawdown"], base_m["max_drawdown"],".2f%"),
    ]
    for label, dqn_val, stat_val, fmt in rows_cmp:
        if fmt == "d":
            print(f"  {label:<22} {dqn_val:>14d}  {stat_val:>14d}")
        elif fmt.endswith("$"):
            f = fmt[:-1]
            print(f"  {label:<22} {dqn_val:>{f}}  {stat_val:>{f}}")
        elif fmt.endswith("%"):
            f = fmt[:-1]
            print(f"  {label:<22} {dqn_val:>{f}}%  {stat_val:>{f}}%")
    print(f"{'='*58}")
    print(f"\n[DONE] Model saved: {MODEL_SAVE_PATH}")


if __name__ == "__main__":
    main()
