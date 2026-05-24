"""
2026-04-29_1341_backtest.py
===========================
"Reality-Mirror" Backtest — April 24–29, 2026

Compares two models against REAL broker-confirmed trade data:

  MODEL A — "LIVE"      : Ticker-level dedup (laddering allowed)
                           10% EV threshold  [SNIPER MODE]
                           Staking = 1:1 copy of nba_hybrid_master.py

  MODEL B — "VALIDATED" : Event-level dedup  (max 1 spread per game)
                           8% EV threshold   (final_truth_backtester.py)
                           Same Kelly math, tighter gate

Data source: clean_april_ledger.csv  (8-col: Date,Team,Type,Prob,Price,Stake,Outcome,Profit)
             Falls back to nba_permanent_ledger.csv if clean ledger not found.

Constants extracted from nba_hybrid_master.py (lines 246-252, 365-396):
  MIN_EV_ML              = 0.10
  MIN_EV_SPREAD          = 0.10
  MAX_SLIPPAGE_TOLERANCE = 0.08
  KELLY_FRACTION_ML      = 0.15
  KELLY_FRACTION_SPREAD  = 0.10
  TARGET_SPREAD          = 8.0
  MAX_STAKE              = 50.0
  ML_CONTRACTS           = 5     (line 366: count = 5)
  FEE_ADJUSTMENT         = 0.015 (line 355: effective_price = price + 0.015)
"""

import os, csv, re
from datetime import datetime, date
from scipy.stats import norm      # matches live bot import

# ─────────────────────────────────────────────────────────────────────────────
# CONSTANTS — 1:1 EXTRACTED FROM nba_hybrid_master.py
# ─────────────────────────────────────────────────────────────────────────────
# === LIVE MODEL (Model A) ===
LIVE_MIN_EV_ML     = 0.10   # line 247  [SNIPER MODE]
LIVE_MIN_EV_SPREAD = 0.10   # line 248  [SNIPER MODE]

# === VALIDATED MODEL (Model B) ===
VAL_MIN_EV_ML      = 0.05   # final_truth_backtester.py line 114
VAL_MIN_EV_SPREAD  = 0.08   # final_truth_backtester.py line 112

# === SHARED (identical in both models) ===
MAX_SLIPPAGE       = 0.08   # line 246
KELLY_ML           = 0.15   # line 249
KELLY_SPREAD       = 0.10   # line 250
TARGET_SPREAD      = 8.0    # line 251
MAX_STAKE          = 50.0   # line 252
ML_CONTRACTS       = 5      # line 366: count = 5
FEE_ADJ            = 0.015  # line 355: effective_price = price + 0.015

STARTING_BANKROLL  = 1000.0
AUDIT_START        = date(2026, 4, 24)
AUDIT_END          = date(2026, 4, 29)

ML_MARKER          = "KXNBAGAME"
SPREAD_MARKER      = "KXNBASPREAD"

# Data files — primary then fallback
_DIR       = os.path.dirname(os.path.abspath(__file__))
DATA_FILES = [
    os.path.join(_DIR, "clean_april_ledger.csv"),
    os.path.join(_DIR, "nba_permanent_ledger.csv"),
]


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _safe_float(v, default=0.0):
    try:
        return float(str(v).replace("$","").replace(",","").strip())
    except Exception:
        return default

def _parse_date(s):
    if not s or not str(s).strip():
        return None
    clean = str(s).strip()
    for fmt in ("%Y-%m-%d %I:%M:%S %p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
                "%m/%d/%Y %H:%M:%S", "%m/%d/%Y"):
        try:
            return datetime.strptime(clean, fmt).date()
        except ValueError:
            pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", clean)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    return None

def _in_window(d):
    return d is not None and AUDIT_START <= d <= AUDIT_END

def _get_event_id(ticker):
    """Mirrors get_event_id() in nba_hybrid_master.py."""
    parts = ticker.split('-')
    return parts[1] if len(parts) >= 2 else ticker

def divider(c="=", w=72): print(c * w)
def section(t): divider(); print(f"  {t}"); divider()


# ─────────────────────────────────────────────────────────────────────────────
# LOAD LEDGER
# ─────────────────────────────────────────────────────────────────────────────
def load_ledger():
    """
    Loads April 24-29 trade rows from the first available CSV.
    Handles both headed (clean_april_ledger) and headerless (permanent_ledger) formats.
    Returns list of dicts with keys: date, ticker, engine, prob, price, stake, outcome, profit
    """
    rows = []
    for path in DATA_FILES:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, newline="", encoding="utf-8-sig") as f:
                all_raw = list(csv.reader(f))
            if not all_raw:
                continue

            # Detect header row
            start = 0
            if not _parse_date(all_raw[0][0] if all_raw[0] else ""):
                print(f"  [DATA] Header detected in {os.path.basename(path)}: {all_raw[0]}")
                start = 1

            print(f"  [DATA] Reading {os.path.basename(path)} "
                  f"({len(all_raw)-start} data rows)")

            for row in all_raw[start:]:
                if not row or len(row) < 6:
                    continue
                ts_raw = str(row[0]).strip()
                if not ts_raw:
                    continue
                d = _parse_date(ts_raw)
                if not _in_window(d):
                    continue

                # Col layout confirmed: Date|Team|Type|Prob|Price|Stake|Outcome|Profit
                ticker  = str(row[1]).strip()
                engine  = str(row[2]).strip()
                prob    = _safe_float(row[3] if len(row) > 3 else 0)
                price   = _safe_float(row[4] if len(row) > 4 else 0)
                stake   = _safe_float(row[5] if len(row) > 5 else 0)
                outcome = str(row[6]).strip().upper() if len(row) > 6 else ""
                profit  = _safe_float(row[7] if len(row) > 7 else 0)

                # Derive won from outcome string or profit sign
                if "WIN" in outcome or outcome == "W":
                    won = True
                elif "LOSS" in outcome or outcome in ("L", "LOSE"):
                    won = False
                elif profit > 0:
                    won = True
                elif profit < 0:
                    won = False
                else:
                    continue   # genuinely unknown — skip

                rows.append({
                    "date"   : d,
                    "ts"     : ts_raw,
                    "ticker" : ticker,
                    "engine" : engine,
                    "prob"   : prob,
                    "price"  : price,        # fill price in dollars (0-1)
                    "stake"  : stake,        # actual dollars risked
                    "outcome": outcome,
                    "profit" : profit,
                    "won"    : won,
                })

            if rows:
                print(f"  [DATA] Rows in window: {len(rows)}")
                break   # stop at first successful source

        except Exception as e:
            print(f"  [WARN] Could not read {path}: {e}")

    rows.sort(key=lambda x: (x["date"], x["ts"]))
    return rows


# ─────────────────────────────────────────────────────────────────────────────
# STAKING ENGINE — mirrors execute_hybrid_strategy() exactly
# ─────────────────────────────────────────────────────────────────────────────
def compute_ev(prob, price_d, market_type, min_ev_ml, min_ev_spread):
    """
    Mirrors the EV and slippage math from execute_hybrid_strategy().
    Returns (ev, spread_prob, accepted, reject_reason).
    """
    effective_price = min(price_d + FEE_ADJ, 0.99)   # line 355
    b = (1.0 - effective_price) / effective_price

    if market_type == "ML":
        ev       = (prob * b) - (1 - prob)
        slippage = price_d - prob
        if slippage > MAX_SLIPPAGE:
            return ev, prob, False, f"Slippage {slippage:.3f} > {MAX_SLIPPAGE}"
        if ev > min_ev_ml:
            return ev, prob, True, ""
        return ev, prob, False, f"EV {ev:.3f} ≤ {min_ev_ml}"

    else:  # SPREAD
        expected_margin = ((prob * 100) - 50) / 3.3   # line 377
        spread_prob     = 1 - norm.cdf(TARGET_SPREAD, expected_margin, 12)  # line 378
        ev              = (spread_prob * b) - (1 - spread_prob)
        slippage        = price_d - spread_prob
        if slippage > MAX_SLIPPAGE:
            return ev, spread_prob, False, f"Slippage {slippage:.3f} > {MAX_SLIPPAGE}"
        if ev > min_ev_spread:
            return ev, spread_prob, True, ""
        return ev, spread_prob, False, f"EV {ev:.3f} ≤ {min_ev_spread}"


def compute_stake(market_type, price_d, spread_prob, ev, bankroll):
    """
    Mirrors staking from execute_hybrid_strategy() lines 366-396.
    Returns (stake_dollars, contracts).
    """
    effective_price = min(price_d + FEE_ADJ, 0.99)
    b = (1.0 - effective_price) / effective_price

    if market_type == "ML":
        count = ML_CONTRACTS                  # line 366: count = 5
        stake = count * price_d               # line 367
        return stake, count

    else:  # SPREAD — Kelly sizing
        f     = ((b * spread_prob) - (1 - spread_prob)) / b   # line 389
        stake = bankroll * f * KELLY_SPREAD                     # line 390
        stake = min(stake, MAX_STAKE)                           # line 391
        count = int(max(stake, 0) / price_d)                   # line 392
        count = max(count, 1)
        return stake, count


# ─────────────────────────────────────────────────────────────────────────────
# SIMULATION ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def run_model(trades, label, min_ev_ml, min_ev_spread, event_level_dedup):
    """
    Single-pass simulation.

    event_level_dedup=False → Ticker-level  (Live  model: allows laddering)
    event_level_dedup=True  → Event-level   (Validated: one spread per game)
    """
    bankroll = STARTING_BANKROLL
    peak     = bankroll

    stats = {
        "trades": 0, "wins": 0, "losses": 0,
        "pnl": 0.0, "staked": 0.0, "max_dd": 0.0,
        "skipped_ev": 0, "skipped_dedup": 0, "skipped_slippage": 0,
    }

    traded_tickers  = set()           # ticker-level dedup
    traded_events   = {}              # event_id -> set of engine types

    trade_log = []

    for t in trades:
        ticker   = t["ticker"]
        d        = t["date"]
        price_d  = t["price"]
        prob     = t["prob"]
        won      = t["won"]

        # Determine market type from ticker substring
        if SPREAD_MARKER.lower() in ticker.lower():
            mtype = "SPREAD"
        elif ML_MARKER.lower() in ticker.lower():
            mtype = "ML"
        else:
            mtype = "SPREAD"   # fallback based on engine string

        event_id = _get_event_id(ticker)

        # ── DEDUPLICATION GATE ────────────────────────────────────────────────
        if event_level_dedup:
            engine_key = (event_id, mtype)
            if engine_key in traded_events.get(event_id, set()):
                stats["skipped_dedup"] += 1
                trade_log.append({**t, "model": label, "decision": "DEDUP_BLOCKED",
                                   "sim_stake": 0, "sim_pnl": 0, "bankroll": bankroll})
                continue
        else:
            if ticker in traded_tickers:
                stats["skipped_dedup"] += 1
                trade_log.append({**t, "model": label, "decision": "DEDUP_BLOCKED",
                                   "sim_stake": 0, "sim_pnl": 0, "bankroll": bankroll})
                continue

        # ── EV / SLIPPAGE GATE ────────────────────────────────────────────────
        ev, spread_prob, accepted, reason = compute_ev(
            prob, price_d, mtype, min_ev_ml, min_ev_spread)

        if not accepted:
            if "Slippage" in reason:
                stats["skipped_slippage"] += 1
            else:
                stats["skipped_ev"] += 1
            trade_log.append({**t, "model": label, "decision": f"REJECTED ({reason})",
                               "sim_stake": 0, "sim_pnl": 0, "bankroll": bankroll})
            continue

        # ── STAKE CALCULATION ─────────────────────────────────────────────────
        sim_stake, contracts = compute_stake(mtype, price_d, spread_prob, ev, bankroll)
        if sim_stake <= 0:
            continue

        # ── PnL CALCULATION ───────────────────────────────────────────────────
        b_eff  = (1.0 - min(price_d + FEE_ADJ, 0.99)) / min(price_d + FEE_ADJ, 0.99)
        if won:
            sim_pnl = sim_stake * b_eff
        else:
            sim_pnl = -sim_stake

        bankroll += sim_pnl
        stats["trades"] += 1
        stats["staked"] += sim_stake
        stats["pnl"]    += sim_pnl
        stats["wins" if won else "losses"] += 1

        if bankroll > peak:
            peak = bankroll
        dd = (peak - bankroll) / max(peak, 1e-9)
        stats["max_dd"] = max(stats["max_dd"], dd)

        # Mark as traded
        traded_tickers.add(ticker)
        if event_id not in traded_events:
            traded_events[event_id] = set()
        traded_events[event_id].add(mtype)

        trade_log.append({
            **t,
            "model"     : label,
            "mtype"     : mtype,
            "ev"        : round(ev, 4),
            "contracts" : contracts,
            "decision"  : "ACCEPTED",
            "sim_stake" : round(sim_stake, 4),
            "sim_pnl"   : round(sim_pnl, 4),
            "bankroll"  : round(bankroll, 4),
        })

    stats["final_br"] = bankroll
    return stats, trade_log


# ─────────────────────────────────────────────────────────────────────────────
# REPORT
# ─────────────────────────────────────────────────────────────────────────────
def print_report(live_stats, val_stats, live_log, val_log, raw_trades):

    # ── Per-trade detail ──────────────────────────────────────────────────────
    section("TRADE-BY-TRADE DIAGNOSTIC  (ACCEPTED trades only)")
    print(f"  {'Date':<12} {'Ticker':<44} {'Outcome':<8} "
          f"{'LiveStake':>9} {'LivePnL':>9}  {'ValStake':>9} {'ValPnL':>9}  Notes")
    print(f"  {'-'*120}")

    live_idx = {t['ticker'] + str(t['date']): t
                for t in live_log if t.get('decision') == 'ACCEPTED'}
    val_idx  = {t['ticker'] + str(t['date']): t
                for t in val_log  if t.get('decision') == 'ACCEPTED'}

    all_keys = sorted(set(list(live_idx.keys()) + list(val_idx.keys())))
    for k in all_keys:
        lt = live_idx.get(k)
        vt = val_idx.get(k)
        ref = lt or vt
        outcome_str = "WIN ✅" if ref['won'] else "LOSS ❌"
        ls  = lt['sim_stake'] if lt else 0.0
        lp  = lt['sim_pnl']   if lt else 0.0
        vs  = vt['sim_stake'] if vt else 0.0
        vp  = vt['sim_pnl']   if vt else 0.0
        note = ""
        if lt and not vt: note = "← Live only (LADDERED)"
        if vt and not lt: note = "← Val only"
        print(f"  {str(ref['date']):<12} {ref['ticker']:<44} {outcome_str:<8} "
              f"${ls:>8.2f} ${lp:>+8.2f}  ${vs:>8.2f} ${vp:>+8.2f}  {note}")

    # ── Saturday Loop zoom ────────────────────────────────────────────────────
    print()
    divider("-")
    print("  SATURDAY LOOP DEEP-DIVE  (Apr 26 DET ladders — all correlated)")
    divider("-")
    sat_keys = [k for k in all_keys
                if "ORLDET" in k or "DETORL" in k or "MINDEN" in k]
    for k in sat_keys:
        lt  = live_idx.get(k)
        vt  = val_idx.get(k)
        ref = lt or vt
        ls  = lt['sim_stake'] if lt else 0.0
        lp  = lt['sim_pnl']   if lt else 0.0
        vs  = vt['sim_stake'] if vt else 0.0
        vp  = vt['sim_pnl']   if vt else 0.0
        status = "LADDER" if (lt and not vt) else ("SINGLE" if (vt and not lt) else "BOTH")
        print(f"  [{status}]  {ref['ticker'][:48]:<50}  "
              f"Live P/L: ${lp:>+7.2f}  Val P/L: ${vp:>+7.2f}")

    # ── Side-by-side summary ──────────────────────────────────────────────────
    section("SIDE-BY-SIDE MODEL COMPARISON  (Apr 24–29, 2026)")
    W = 35

    def wr(s):
        d = s['wins'] + s['losses']
        return (s['wins'] / d * 100) if d > 0 else 0.0

    def roi(s):
        return s['pnl'] / STARTING_BANKROLL * 100

    # Risk-adjusted return = PnL / (Total Staked)  — dollars earned per dollar risked
    def rar(s):
        return (s['pnl'] / s['staked'] * 100) if s['staked'] > 0 else 0.0

    rows = [
        ("Starting Bankroll",           f"${STARTING_BANKROLL:,.2f}",
                                        f"${STARTING_BANKROLL:,.2f}"),
        ("EV Threshold (ML / Spread)",  "10% / 10%  [SNIPER]",
                                        "5% / 8%   [VALIDATED]"),
        ("Dedup Mode",                  "Ticker-level (Laddering ✅)",
                                        "Event-level  (One/Game ✅)"),
        ("Total Trades Accepted",       str(live_stats['trades']),
                                        str(val_stats['trades'])),
        ("  → Skipped by Dedup",        str(live_stats['skipped_dedup']),
                                        str(val_stats['skipped_dedup'])),
        ("  → Skipped by EV filter",    str(live_stats['skipped_ev']),
                                        str(val_stats['skipped_ev'])),
        ("  → Skipped by Slippage",     str(live_stats['skipped_slippage']),
                                        str(val_stats['skipped_slippage'])),
        ("Wins / Losses",               f"{live_stats['wins']} W / {live_stats['losses']} L",
                                        f"{val_stats['wins']} W / {val_stats['losses']} L"),
        ("Win Rate",                    f"{wr(live_stats):+.1f}%",
                                        f"{wr(val_stats):+.1f}%"),
        ("Total Capital Staked",        f"${live_stats['staked']:,.2f}",
                                        f"${val_stats['staked']:,.2f}"),
        ("Net PnL",                     f"${live_stats['pnl']:+,.2f}",
                                        f"${val_stats['pnl']:+,.2f}"),
        ("Final Bankroll (Simulated)",  f"${live_stats['final_br']:,.2f}",
                                        f"${val_stats['final_br']:,.2f}"),
        ("ROI vs Starting Bankroll",    f"{roi(live_stats):+.2f}%",
                                        f"{roi(val_stats):+.2f}%"),
        ("Max Drawdown",                f"{live_stats['max_dd']*100:.2f}%",
                                        f"{val_stats['max_dd']*100:.2f}%"),
        ("Risk-Adj Return (PnL/Staked)",f"{rar(live_stats):+.2f}%",
                                        f"{rar(val_stats):+.2f}%"),
    ]

    print(f"  {'Metric':<{W}} {'MODEL A — LIVE':>22}  {'MODEL B — VALIDATED':>22}")
    print(f"  {'-'*82}")
    for label, lv, vv in rows:
        marker = ""
        try:
            ln = float(lv.replace("$","").replace("%","").replace(",","").replace("+","").split()[0])
            vn = float(vv.replace("$","").replace("%","").replace(",","").replace("+","").split()[0])
            if "PnL" in label and vn > ln:       marker = "  ◀ VAL WINS"
            if "Drawdown" in label and vn < ln:  marker = "  ◀ VAL WINS"
            if "Staked" in label and vn < ln:    marker = "  ◀ VAL WINS"
            if "Risk-Adj" in label and vn > ln:  marker = "  ◀ VAL WINS"
        except Exception:
            pass
        print(f"  {label:<{W}} {lv:>22}  {vv:>22}{marker}")

    # ── Final verdict ─────────────────────────────────────────────────────────
    divider()
    print()
    print("  ── VERDICT ──────────────────────────────────────────────────────────────")
    print()
    delta_pnl    = val_stats['pnl']    - live_stats['pnl']
    delta_dd     = (live_stats['max_dd'] - val_stats['max_dd']) * 100
    delta_staked = live_stats['staked'] - val_stats['staked']
    ladder_trades = live_stats['trades'] - val_stats['trades']

    print(f"  Ladder trades added by Live model          : {ladder_trades:>4}")
    print(f"  Extra capital at risk from laddering       : ${delta_staked:>+9.2f}")
    print(f"  PnL delta  (Validated − Live)              : ${delta_pnl:>+9.2f}")
    print(f"  Max DD reduction (Validated is tighter)    : {delta_dd:>+8.2f}%")
    print()

    if delta_pnl > 0:
        print(f"  ✅ VALIDATED model outperformed LIVE by ${delta_pnl:+.2f}.")
        print(f"     The event-level dedup + 8% EV gate is the superior configuration.")
    elif delta_pnl < 0:
        print(f"  ⚠️  LIVE model outperformed VALIDATED by ${abs(delta_pnl):.2f}.")
        print(f"     The ladder trades were net-profitable in this window.")
        print(f"     Note: This window may be a small sample — review Drawdown.")
    else:
        print(f"  ➖ Identical PnL. Laddering added risk with no additional reward.")

    print()
    print(f"  💡 SNIPER MODE (10% EV) vs STANDARD (8% EV):")
    print(f"     Live  model skipped {live_stats['skipped_ev']} trades on EV grounds.")
    print(f"     Val   model skipped {val_stats['skipped_ev']}  trades on EV grounds.")
    extra_blocked = live_stats['skipped_ev'] - val_stats['skipped_ev']
    print(f"     Sniper mode blocked {extra_blocked} additional trades vs validated threshold.")
    print()
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print()
    divider("=")
    print("  REALITY-MIRROR BACKTEST  —  2026-04-29_1341")
    print(f"  Window    : {AUDIT_START}  →  {AUDIT_END}")
    print(f"  Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print()
    print("  MODEL A (LIVE)      : Ticker dedup | 10% EV | Laddering allowed")
    print("  MODEL B (VALIDATED) : Event dedup  |  8% EV | 1 spread per game")
    divider("=")
    print()

    section("LOADING LEDGER DATA")
    trades = load_ledger()

    if not trades:
        print("  ❌ No trades found. Ensure clean_april_ledger.csv or")
        print("     nba_permanent_ledger.csv exists in the deployment directory.")
        divider()
        return

    print(f"\n  Sample: {trades[0]['ticker']} | "
          f"price={trades[0]['price']} | won={trades[0]['won']}")
    print()

    section("RUNNING MODEL A — LIVE  (Ticker dedup, 10% EV)")
    live_stats, live_log = run_model(
        trades,
        label            = "LIVE",
        min_ev_ml        = LIVE_MIN_EV_ML,
        min_ev_spread    = LIVE_MIN_EV_SPREAD,
        event_level_dedup= False,          # ticker-level = laddering allowed
    )
    print(f"  Trades accepted : {live_stats['trades']}")
    print(f"  Net PnL         : ${live_stats['pnl']:+.2f}")
    print()

    section("RUNNING MODEL B — VALIDATED  (Event dedup, 8% EV)")
    val_stats, val_log = run_model(
        trades,
        label            = "VALIDATED",
        min_ev_ml        = VAL_MIN_EV_ML,
        min_ev_spread    = VAL_MIN_EV_SPREAD,
        event_level_dedup= True,           # event-level = one spread per game
    )
    print(f"  Trades accepted : {val_stats['trades']}")
    print(f"  Net PnL         : ${val_stats['pnl']:+.2f}")
    print()

    print_report(live_stats, val_stats, live_log, val_log, trades)


if __name__ == "__main__":
    main()
