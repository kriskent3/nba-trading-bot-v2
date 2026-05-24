"""
shadow_simulation.py
====================
Shadow Backtest — April 24th–29th 2026
Re-processes every real trade from the audit window under two rule sets:

  GHOST BOT   : What actually happened (reconstructed from CSV + broker data)
  SHADOW BOT  : New rules applied retroactively
                  ► Loop Filter      — only FIRST trade per ticker per day
                  ► ML Stake         — fixed 5 contracts for KXNBAGAME markets
                  ► Spread Stake     — 1% Kelly Criterion for KXNBASPREAD markets
                  ► Outcomes         — pulled from Kalshi settlements (broker truth)

Data Sources (all local or API):
  hybrid_forensic_log.csv    — EV, Prob, original stake intent
  nba_permanent_ledger.csv   — immutable execution log
  Kalshi /portfolio/settlements  — real win/loss outcomes

Usage:
    ./venv/bin/python shadow_simulation.py
"""

import os
import csv
import sys
import base64
import json
from datetime import datetime, date, timezone, timedelta
from collections import defaultdict

# ── Optional dotenv ───────────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Required libraries ────────────────────────────────────────────────────────
try:
    import requests
except ImportError:
    print("ERROR: pip install requests"); sys.exit(1)

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
except ImportError:
    print("ERROR: pip install cryptography"); sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────────────────────────
AUDIT_START       = date(2026, 4, 24)
AUDIT_END         = date(2026, 4, 29)

STARTING_BANKROLL = 1000.0       # baseline for Kelly sizing

ML_CONTRACTS      = 5            # fixed contract size for moneyline markets
KELLY_FRACTION    = 0.01         # 1% fractional Kelly for spread markets
LOOP_WINDOW_HOURS = 24           # hours within which a duplicate ticker is a "loop"

FORENSIC_CSV      = "hybrid_forensic_log.csv"
# PRIMARY DATA SOURCE — 8-column headed format:
#   Date | Team | Type | Prob | Price | Stake | Outcome | Profit
LEDGER_CSV        = "clean_april_ledger.csv"

# Market type identifiers (substring match on ticker)
ML_MARKER         = "KXNBAGAME"
SPREAD_MARKER     = "KXNBASPREAD"

# Kalshi contract face value in dollars (1 contract = $0.01 × price_cents)
CONTRACT_FACE     = 1.00         # each contract pays $1 if it wins


# ─────────────────────────────────────────────────────────────────────────────
# KALSHI AUTH CLIENT  (read-only, same signing logic as live bot)
# ─────────────────────────────────────────────────────────────────────────────
class _KalshiReader:
    def __init__(self):
        self.key_id   = os.getenv("KALSHI_KEY_ID", "")
        key_path      = os.getenv("KALSHI_PRIVATE_KEY_PATH", "kalshi_private.key")
        env           = os.getenv("KALSHI_ENVIRONMENT", "demo").lower()
        self.base_url = ("https://api.elections.kalshi.com/trade-api/v2"
                         if env == "live"
                         else "https://demo-api.kalshi.co/trade-api/v2")
        with open(key_path, "rb") as kf:
            self._key = serialization.load_pem_private_key(kf.read(), password=None)

    def _headers(self, method, path):
        fp  = f"/trade-api/v2{path}"
        ts  = str(int(datetime.now(timezone.utc).timestamp() * 1000))
        sig = self._key.sign(
            f"{ts}{method}{fp}".encode(),
            padding.PSS(mgf=padding.MGF1(hashes.SHA256()),
                        salt_length=padding.PSS.MAX_LENGTH),
            hashes.SHA256())
        return {"KALSHI-ACCESS-KEY": self.key_id,
                "KALSHI-ACCESS-SIGNATURE": base64.b64encode(sig).decode(),
                "KALSHI-ACCESS-TIMESTAMP": ts,
                "Content-Type": "application/json"}

    def get_settlements(self):
        all_s, cursor = [], None
        while True:
            p = {"limit": 1000}
            if cursor:
                p["cursor"] = cursor
            r = requests.get(f"{self.base_url}/portfolio/settlements",
                             headers=self._headers("GET", "/portfolio/settlements"),
                             params=p, timeout=15)
            r.raise_for_status()
            data = r.json()
            batch = data.get("settlements", [])
            all_s.extend(batch)
            cursor = data.get("cursor")
            if not cursor or not batch:
                break
        return all_s


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _parse_date(s: str, debug: bool = False) -> date | None:
    """
    Flexible date parser for CSV timestamp strings.
    Tries formats in priority order. Falls back to a lazy 'YYYY-MM-DD' search
    as a last resort so no trade row is silently dropped.
    """
    import re
    if not s or not str(s).strip():
        return None
    clean = str(s).strip()

    # Priority 1: exact bot format  2026-04-28 03:15:00 PM
    # (Must come BEFORE the generic ISO regex so it matches the full string first)
    for fmt in (
        "%Y-%m-%d %I:%M:%S %p",   # 2026-04-28 03:15:00 PM  ← your actual format
        "%Y-%m-%d %H:%M:%S",      # 2026-04-28 15:15:00
        "%Y-%m-%d",               # 2026-04-28
        "%m/%d/%Y %H:%M:%S",      # 04/28/2026 15:15:00
        "%m/%d/%Y %I:%M:%S %p",   # 04/28/2026 03:15:00 PM
        "%m/%d/%Y",               # 04/28/2026
    ):
        try:
            return datetime.strptime(clean, fmt).date()
        except ValueError:
            pass

    # Priority 2: regex extract any YYYY-MM-DD substring (handles extra chars)
    iso = re.search(r"(\d{4}-\d{2}-\d{2})", clean)
    if iso:
        try:
            return date.fromisoformat(iso.group(1))
        except ValueError:
            pass

    # Priority 3: lazy month bucket — if '2026-04' appears, extract the day
    lazy = re.search(r"(\d{4})-(\d{2})-(\d{2})", clean)
    if lazy:
        try:
            return date(int(lazy.group(1)), int(lazy.group(2)), int(lazy.group(3)))
        except ValueError:
            pass

    # Last resort: if the string contains 'YYYY-MM' just return the 1st of that month
    month_only = re.search(r"(\d{4})-(\d{2})", clean)
    if month_only:
        try:
            return date(int(month_only.group(1)), int(month_only.group(2)), 1)
        except ValueError:
            pass

    return None   # genuinely unparseable


def _parse_kalshi_ts(ts) -> date | None:
    if ts is None:
        return None
    try:
        if isinstance(ts, (int, float)):
            if ts > 1e10:
                ts /= 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).date()
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).date()
    except Exception:
        return None


def _parse_dt(s: str):
    """Parse a full datetime (for loop-window comparison)."""
    import re
    if not s:
        return None
    iso = re.search(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2})", str(s))
    if iso:
        try:
            return datetime.fromisoformat(iso.group(1).replace(" ", "T"))
        except ValueError:
            pass
    return None


def _in_window(d: date | None) -> bool:
    return d is not None and AUDIT_START <= d <= AUDIT_END


def _safe_float(v, default=0.0) -> float:
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except (ValueError, TypeError):
        return default


def divider(c="=", w=72):
    print(c * w)

def section(t):
    divider(); print(f"  {t}"); divider()


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — LOAD FORENSIC CSV  (trade intent: EV, Prob, stake, ticker, time)
# ─────────────────────────────────────────────────────────────────────────────
def load_forensic() -> list[dict]:
    """
    PRIMARY  : nba_permanent_ledger.csv  — headerless, 6-column positional format
                 Col 0  timestamp   "2026-04-29 12:36:16 PM"
                 Col 1  ticker      "KXNBASPREAD-26APR29ORLDET-DET25"
                 Col 2  engine      "Combo 8.0+"
                 Col 3  prob/EV     2.7040
                 Col 4  price       0.12   (fill price, 0.0-1.0 dollars)
                 Col 5  stake       0.56   (dollars risked)
                 Col 6  profit      (optional, older rows)
                 Col 7  outcome     (optional, older rows)

    FALLBACK : hybrid_forensic_log.csv — header-based DictReader parsing
    """
    rows = []

    # ── PRIMARY: headerless nba_permanent_ledger.csv ──────────────────────────
    if os.path.isfile(LEDGER_CSV):
        print(f"  [DATA] Reading primary source : {LEDGER_CSV}")
        try:
            with open(LEDGER_CSV, newline="", encoding="utf-8-sig") as f:
                all_raw = list(csv.reader(f))

            print(f"  [DATA] Total raw rows in file : {len(all_raw)}")

            # Auto-detect header row: if col 0 doesn't parse as a date it's a header
            start = 0
            if all_raw and not _parse_date(all_raw[0][0] if all_raw[0] else ""):
                print(f"  [DATA] Header row detected    : {all_raw[0]}")
                start = 1
            else:
                print(f"  [DATA] No header — treating all rows as data")

            # Print first 10 rows for visual confirmation
            print(f"  [RAW DEBUG] First 10 rows:")
            for i, r in enumerate(all_raw[start:start + 10]):
                print(f"  [RAW DEBUG]   Row {i}: {r}")
            print()

            skipped = 0
            for i, row in enumerate(all_raw[start:], start=start):
                if not row or len(row) < 5:
                    skipped += 1
                    continue

                ts_raw = str(row[0]).strip()
                if not ts_raw:
                    skipped += 1
                    continue

                d = _parse_date(ts_raw)
                if d is None:
                    print(f"  [DEBUG] Row {i} — date parse failed: '{ts_raw}'")
                    skipped += 1
                    continue
                if not _in_window(d):
                    continue

                ticker  = str(row[1]).strip() if len(row) > 1 else ""
                engine  = str(row[2]).strip() if len(row) > 2 else "ML"
                prob    = _safe_float(row[3] if len(row) > 3 else 0)
                price   = _safe_float(row[4] if len(row) > 4 else 0)
                stake   = _safe_float(row[5] if len(row) > 5 else 0)
                # Col 6 = Outcome  |  Col 7 = Profit  (confirmed 8-column format)
                outcome = str(row[6]).strip().upper() if len(row) > 6 else "PENDING"
                profit  = _safe_float(row[7] if len(row) > 7 else 0)

                rows.append({
                    "ts_raw" : ts_raw,
                    "date"   : d,
                    "dt"     : _parse_dt(ts_raw),
                    "ticker" : ticker,
                    "ev"     : prob,
                    "prob"   : prob,
                    "price"  : price,
                    "stake"  : stake,
                    "profit" : profit,
                    "engine" : engine,
                    "outcome": outcome,
                    "source" : LEDGER_CSV,
                })

            print(f"  [DATA] Ledger rows in window  : {len(rows)}")
            if skipped:
                print(f"  [DATA] Rows skipped           : {skipped}")

        except Exception as e:
            print(f"  [WARN] Could not read {LEDGER_CSV}: {e}")

    # ── FALLBACK: header-based hybrid_forensic_log.csv ────────────────────────
    if not rows and os.path.isfile(FORENSIC_CSV):
        print(f"  [DATA] Ledger empty — falling back to {FORENSIC_CSV}")
        try:
            with open(FORENSIC_CSV, newline="", encoding="utf-8-sig") as f:
                reader = csv.DictReader(f)
                cols   = list(reader.fieldnames or [])
                print(f"  [DATA] Forensic headers : {cols}")
                for row in reader:
                    ts_raw = next((row[c] for c in cols
                                   if any(k in c.lower() for k in
                                          ["timestamp", "time", "date"])), "")
                    if not ts_raw or not str(ts_raw).strip():
                        continue
                    d = _parse_date(ts_raw)
                    if d is None or not _in_window(d):
                        continue
                    ticker  = next((row[c] for c in cols
                                    if any(k in c.lower() for k in
                                           ["ticker", "market", "event",
                                            "team", "game"])), "")
                    prob    = _safe_float(next((row[c] for c in cols
                                               if any(k in c.lower() for k in
                                                      ["prob", "sharp", "ev",
                                                       "model"])), 0))
                    price   = _safe_float(next((row[c] for c in cols
                                               if any(k in c.lower() for k in
                                                      ["price", "fill"])), 0))
                    stake   = _safe_float(next((row[c] for c in cols
                                               if any(k in c.lower() for k in
                                                      ["stake", "amount",
                                                       "contracts"])), 0))
                    profit  = _safe_float(next((row[c] for c in cols
                                               if any(k in c.lower() for k in
                                                      ["profit", "pnl",
                                                       "net", "gain"])), 0))
                    engine  = next((row[c] for c in cols
                                    if any(k in c.lower() for k in
                                           ["type", "engine", "strategy"])), "ML")
                    outcome = next((row[c] for c in cols
                                    if any(k in c.lower() for k in
                                           ["outcome", "result", "win"])),
                                   "PENDING")
                    rows.append({
                        "ts_raw" : ts_raw,
                        "date"   : d,
                        "dt"     : _parse_dt(ts_raw),
                        "ticker" : str(ticker).strip(),
                        "ev"     : prob,
                        "prob"   : prob,
                        "price"  : price,
                        "stake"  : stake,
                        "profit" : profit,
                        "engine" : str(engine).upper(),
                        "outcome": str(outcome).strip().upper(),
                        "source" : FORENSIC_CSV,
                    })
            print(f"  [DATA] Forensic rows in window: {len(rows)}")
        except Exception as e:
            print(f"  [WARN] Could not read {FORENSIC_CSV}: {e}")

    rows.sort(key=lambda x: (x["date"], x["ts_raw"]))
    print(f"  [DATA] Total rows loaded      : {len(rows)}")
    if rows:
        r0 = rows[0]
        print(f"  [DATA] Sample row \u2192 ticker='{r0['ticker']}' | "
              f"price={r0['price']} | stake={r0['stake']} | "
              f"outcome='{r0['outcome']}'")
    return rows



# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — LOAD BROKER SETTLEMENTS  (ground-truth win/loss outcomes)
# ─────────────────────────────────────────────────────────────────────────────
def load_settlements() -> dict:
    """
    Returns dict: ticker -> {"revenue_dollars": float, "cost_dollars": float,
                              "won": bool, "net": float}
    Falls back gracefully if API is unavailable.
    """
    print("  [API] Fetching settlement outcomes from Kalshi...")
    try:
        client = _KalshiReader()
        raw    = client.get_settlements()
        print(f"  [API] Retrieved {len(raw)} total settlements.")
    except Exception as e:
        print(f"  [API] ⚠️  Could not fetch settlements: {e}")
        print("  [API] Falling back to CSV outcome column for win/loss.")
        return {}

    results = {}
    for s in raw:
        ticker  = s.get("market_ticker", s.get("ticker", ""))
        if not ticker:
            continue
        revenue = float(s.get("revenue", 0)) / 100.0

        yes_cost = float(s.get("yes_total_cost_dollars",
                         s.get("yes_cost_dollars", s.get("yes_cost", 0))))
        no_cost  = float(s.get("no_total_cost_dollars",
                         s.get("no_cost_dollars",  s.get("no_cost",  0))))
        if yes_cost > 1000 or no_cost > 1000:   # still in cents
            yes_cost /= 100.0
            no_cost  /= 100.0
        cost = yes_cost + no_cost

        won = (revenue > 0)
        net = revenue - cost if won else -cost

        results[ticker] = {
            "revenue": revenue,
            "cost"   : cost,
            "won"    : won,
            "net"    : net,
        }
    in_window_count = sum(
        1 for s in raw
        if _in_window(_parse_kalshi_ts(
            s.get("settled_time") or s.get("created_time")))
    )
    print(f"  [API] Settlements in audit window: {in_window_count}")
    return results


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — RESOLVE OUTCOME  (broker first, CSV fallback)
# ─────────────────────────────────────────────────────────────────────────────
def resolve_outcome(trade: dict, settlements: dict) -> tuple[bool | None, float]:
    """
    Returns (won: bool|None, fill_price_dollars: float).
    Priority: Kalshi settlement > CSV outcome column.
    """
    ticker = trade["ticker"]

    # Try broker settlement
    if ticker in settlements:
        s = settlements[ticker]
        return s["won"], s.get("revenue", 0) / max(s.get("cost", 1), 0.01)

    # Fallback: CSV outcome string
    outcome = trade["outcome"]
    if "WIN" in outcome or outcome == "W":
        return True,  None
    if "LOSS" in outcome or outcome in ("L", "LOSE"):
        return False, None

    return None, None   # unknown / pending


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — KELLY STAKE CALCULATOR
# ─────────────────────────────────────────────────────────────────────────────
def kelly_contracts(ev: float, prob: float,
                    bankroll: float, price_dollars: float) -> int:
    """
    Fractional Kelly position size in contracts.

    Kelly fraction = (bp - q) / b  where b = odds-to-1, p = win prob, q = 1-p
    Applied at KELLY_FRACTION (1%) of bankroll.
    Returns at least 1 contract if EV is positive, else 0.
    """
    if prob <= 0 or price_dollars <= 0 or price_dollars >= 1.0:
        return 0
    # Decimal odds for YES: payout per $1 risked
    b = (1.0 / price_dollars) - 1.0
    q = 1.0 - prob
    raw_kelly = (b * prob - q) / b if b > 0 else 0.0
    if raw_kelly <= 0:
        return 0
    dollar_stake = KELLY_FRACTION * raw_kelly * bankroll
    contracts    = max(1, int(dollar_stake / price_dollars))
    return contracts


# ─────────────────────────────────────────────────────────────────────────────
# STEP 5 — SIMULATE  (runs both Ghost and Shadow in one pass)
# ─────────────────────────────────────────────────────────────────────────────
def simulate(trades: list[dict], settlements: dict):
    """
    Single-pass simulation producing Ghost and Shadow metrics simultaneously.
    Returns (ghost_results, shadow_results, trade_log)
    """

    # ── State trackers ────────────────────────────────────────────────────────
    ghost_bankroll  = STARTING_BANKROLL
    shadow_bankroll = STARTING_BANKROLL

    ghost_peak  = ghost_bankroll
    shadow_peak = shadow_bankroll

    ghost_stats  = {"trades": 0, "wins": 0, "losses": 0,
                    "pnl": 0.0, "max_dd": 0.0, "staked": 0.0}
    shadow_stats = {"trades": 0, "wins": 0, "losses": 0,
                    "pnl": 0.0, "max_dd": 0.0, "staked": 0.0,
                    "loop_blocked": 0, "loop_saved": 0.0}

    # Loop filter state: ticker -> earliest datetime seen that day
    ticker_first_seen: dict = {}   # (ticker, date) -> datetime

    trade_log = []   # for the detailed table

    for trade in trades:
        ticker  = trade["ticker"]
        d       = trade["date"]
        dt      = trade["dt"]
        ev      = trade["ev"]
        prob    = trade["prob"]
        engine  = trade["engine"]

        # Normalise price to dollars (Kalshi fills in cents 1-99)
        price_raw = trade["price"]
        price_d   = price_raw / 100.0 if price_raw > 1.5 else price_raw
        if price_d <= 0:
            price_d = 0.50   # default to 50¢ if missing

        # Resolve actual outcome — broker first, CSV string second, Profit sign third
        won, _ = resolve_outcome(trade, settlements)

        if won is None:
            # LAST RESORT: use sign of the CSV 'Profit' column
            profit_val = trade.get("profit", 0.0)
            if profit_val > 0:
                won = True
                print(f"  [DEBUG] '{ticker}' outcome from Profit sign: WIN  "
                      f"(profit={profit_val:+.2f})")
            elif profit_val < 0:
                won = False
                print(f"  [DEBUG] '{ticker}' outcome from Profit sign: LOSS "
                      f"(profit={profit_val:+.2f})")
            else:
                print(f"  [DEBUG] '{ticker}' SKIPPED — outcome=PENDING, "
                      f"no settlement, profit=0 → cannot determine win/loss")
                continue

        # ── Ghost Bot: replay original stake ──────────────────────────────────
        orig_stake_dollars = trade["stake"]
        if orig_stake_dollars <= 0:
            orig_stake_dollars = 5 * price_d   # reconstruct: assume 5 contracts

        ghost_pnl = orig_stake_dollars * (1.0 / price_d - 1) if won \
                    else -orig_stake_dollars

        ghost_bankroll        += ghost_pnl
        ghost_stats["trades"] += 1
        ghost_stats["staked"] += orig_stake_dollars
        ghost_stats["pnl"]    += ghost_pnl
        if won:
            ghost_stats["wins"]   += 1
        else:
            ghost_stats["losses"] += 1

        # Drawdown
        if ghost_bankroll > ghost_peak:
            ghost_peak = ghost_bankroll
        dd = (ghost_peak - ghost_bankroll) / max(ghost_peak, 1e-9)
        ghost_stats["max_dd"] = max(ghost_stats["max_dd"], dd)

        # ── Shadow Bot: apply new rules ───────────────────────────────────────
        loop_key     = (ticker, d)
        is_first     = loop_key not in ticker_first_seen
        shadow_flag  = ""

        if not is_first:
            # LOOP FILTER: block duplicate — record capital saved
            shadow_stats["loop_blocked"] += 1
            shadow_stats["loop_saved"]   += orig_stake_dollars
            shadow_flag = "🔁 BLOCKED"
            shadow_pnl  = 0.0
            shadow_stake = 0.0
        else:
            # Mark this ticker as seen for the day
            ticker_first_seen[loop_key] = dt

            # Determine market type and apply correct staking
            is_spread = SPREAD_MARKER.lower() in ticker.lower()

            if is_spread:
                # 1% Kelly sizing
                n_contracts  = kelly_contracts(ev, prob, shadow_bankroll, price_d)
                shadow_stake = n_contracts * price_d
                shadow_flag  = f"KELLY({n_contracts}c)"
            else:
                # Fixed 5 contracts for moneyline
                n_contracts  = ML_CONTRACTS
                shadow_stake = n_contracts * price_d
                shadow_flag  = f"ML({n_contracts}c)"

            if shadow_stake > 0:
                shadow_pnl = shadow_stake * (1.0 / price_d - 1) if won \
                             else -shadow_stake
            else:
                shadow_pnl = 0.0

            shadow_bankroll        += shadow_pnl
            shadow_stats["trades"] += 1
            shadow_stats["staked"] += shadow_stake
            shadow_stats["pnl"]    += shadow_pnl
            if won:
                shadow_stats["wins"]   += 1
            else:
                shadow_stats["losses"] += 1

        # Drawdown
        if shadow_bankroll > shadow_peak:
            shadow_peak = shadow_bankroll
        dd = (shadow_peak - shadow_bankroll) / max(shadow_peak, 1e-9)
        shadow_stats["max_dd"] = max(shadow_stats["max_dd"], dd)

        # Log row for display
        trade_log.append({
            "date"        : str(d),
            "ticker"      : ticker[:38],
            "outcome"     : "WIN ✅" if won else "LOSS ❌",
            "ghost_stake" : orig_stake_dollars,
            "ghost_pnl"   : ghost_pnl,
            "shadow_stake": shadow_stake if not is_first else shadow_stake,
            "shadow_pnl"  : shadow_pnl,
            "shadow_flag" : shadow_flag,
        })

    ghost_stats["final_bankroll"]  = ghost_bankroll
    shadow_stats["final_bankroll"] = shadow_bankroll
    return ghost_stats, shadow_stats, trade_log


# ─────────────────────────────────────────────────────────────────────────────
# STEP 6 — PRINT RESULTS
# ─────────────────────────────────────────────────────────────────────────────
def print_results(ghost: dict, shadow: dict, log: list):

    # ── Detailed trade log ────────────────────────────────────────────────────
    section("TRADE-BY-TRADE SHADOW LOG")
    print(f"  {'Date':<12} {'Ticker':<40} {'Result':<10} "
          f"{'Ghost $':>9} {'Ghost P/L':>10}  "
          f"{'Shadow $':>9} {'Shadow P/L':>10}  {'Rule'}")
    print(f"  {'-'*116}")

    for t in log:
        print(f"  {t['date']:<12} {t['ticker']:<40} {t['outcome']:<10} "
              f"${t['ghost_stake']:>8.2f} ${t['ghost_pnl']:>+9.2f}  "
              f"${t['shadow_stake']:>8.2f} ${t['shadow_pnl']:>+9.2f}  "
              f"{t['shadow_flag']}")

    # ── Summary table ─────────────────────────────────────────────────────────
    section("SIDE-BY-SIDE PERFORMANCE COMPARISON  (Apr 24–29)")
    W = 28

    def _wr(s):
        d = s["wins"] + s["losses"]
        return (s["wins"] / d * 100) if d > 0 else 0.0

    def _roi(s):
        return (s["pnl"] / STARTING_BANKROLL * 100)

    metrics = [
        ("Starting Bankroll",    f"${STARTING_BANKROLL:,.2f}",
                                 f"${STARTING_BANKROLL:,.2f}"),
        ("Total Trades",         str(ghost["trades"]),
                                 str(shadow["trades"])),
        ("Wins",                 str(ghost["wins"]),
                                 str(shadow["wins"])),
        ("Losses",               str(ghost["losses"]),
                                 str(shadow["losses"])),
        ("Win Rate",             f"{_wr(ghost):+.1f}%",
                                 f"{_wr(shadow):+.1f}%"),
        ("Total Capital Staked", f"${ghost['staked']:,.2f}",
                                 f"${shadow['staked']:,.2f}"),
        ("Net PnL",              f"${ghost['pnl']:+,.2f}",
                                 f"${shadow['pnl']:+,.2f}"),
        ("Final Bankroll",       f"${ghost['final_bankroll']:,.2f}",
                                 f"${shadow['final_bankroll']:,.2f}"),
        ("ROI",                  f"{_roi(ghost):+.2f}%",
                                 f"{_roi(shadow):+.2f}%"),
        ("Max Drawdown",         f"{ghost['max_dd']*100:.2f}%",
                                 f"{shadow['max_dd']*100:.2f}%"),
    ]

    print(f"  {'Metric':<{W}} {'GHOST BOT (Actual)':>20}  {'SHADOW BOT (New Rules)':>22}")
    print(f"  {'-'*70}")
    for label, g_val, s_val in metrics:
        # Highlight rows where Shadow outperforms Ghost
        marker = ""
        try:
            gn = float(g_val.replace("$","").replace("%","").replace(",","").replace("+",""))
            sn = float(s_val.replace("$","").replace("%","").replace(",","").replace("+",""))
            if sn > gn and "PnL" in label:
                marker = "  ◀ BETTER"
            elif sn < gn and "Drawdown" in label:
                marker = "  ◀ BETTER"
        except Exception:
            pass
        print(f"  {label:<{W}} {g_val:>20}  {s_val:>22}{marker}")

    # ── Loop savings highlight ────────────────────────────────────────────────
    divider()
    print()
    print("  ── SATURDAY LOOP ANALYSIS ──────────────────────────────────────────────")
    print()
    print(f"  Duplicate trades blocked by Loop Filter : {shadow['loop_blocked']:>5}")
    print(f"  Capital saved (not staked on dupes)     : ${shadow['loop_saved']:>+9.2f}")
    lost_on_loops = shadow["loop_saved"] if ghost["pnl"] < 0 else 0
    print(f"  Estimated capital preserved from losses : ${lost_on_loops:>+9.2f}")
    print()
    delta_pnl = shadow["pnl"] - ghost["pnl"]
    delta_dd  = (ghost["max_dd"] - shadow["max_dd"]) * 100
    print(f"  Net PnL improvement (Shadow vs Ghost)   : ${delta_pnl:>+9.2f}")
    print(f"  Max Drawdown reduction                  : {delta_dd:>+8.2f}%")
    print()
    if delta_pnl > 0:
        print("  ✅ CONCLUSION: New rules would have IMPROVED performance.")
        print(f"     The shadow bot outperformed the actual bot by ${delta_pnl:+.2f}.")
    elif delta_pnl == 0:
        print("  ➖ CONCLUSION: New rules produce identical results.")
    else:
        print("  ⚠️  CONCLUSION: New rules show LOWER PnL in this window.")
        print("     This may indicate the loop trades were net-profitable —")
        print("     review the individual rows above to confirm.")
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print()
    divider("=")
    print("  SHADOW SIMULATION — NBA Hybrid Bot")
    print(f"  Window    : {AUDIT_START}  →  {AUDIT_END}")
    print(f"  Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Ghost Bot : Actual execution (original stakes, all loops)")
    print(f"  Shadow Bot: Loop filter + ML=5 contracts + 1% Kelly spreads")
    divider("=")
    print()

    section("LOADING DATA")
    trades      = load_forensic()
    settlements = load_settlements()

    if not trades:
        print()
        print("  ❌ No trades found in the audit window.")
        print(f"  Check that {FORENSIC_CSV} or {LEDGER_CSV} exists in this directory.")
        print(f"  Run: ls *.csv")
        divider()
        return

    print()
    section("RUNNING SIMULATION")
    ghost, shadow, log = simulate(trades, settlements)

    print()
    print_results(ghost, shadow, log)


if __name__ == "__main__":
    main()
