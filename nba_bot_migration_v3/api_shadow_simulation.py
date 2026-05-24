"""
api_shadow_simulation.py
========================
Shadow Backtest — Purely API-Driven (No Local CSVs)

Pulls Fills + Settlements directly from Kalshi broker API for April 24–Today.

GHOST BOT  : Actual account performance (all fills, original stakes, loops included)
SHADOW BOT : New rules applied retroactively
               ► Loop Filter  — first fill per ticker per calendar day only
               ► ML Cap       — KXNBAGAME  → fixed 5 contracts
               ► Kelly Spread — KXNBASPREAD → 1% Kelly using fill price as implied prob

Usage:
    ./venv/bin/python api_shadow_simulation.py
"""

import os, sys, base64, json
from datetime import datetime, date, timezone, timedelta
from collections import defaultdict

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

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
AUDIT_END         = date.today()
STARTING_BANKROLL = 1000.0
ML_CONTRACTS      = 5
KELLY_FRACTION    = 0.01
ML_MARKER         = "KXNBAGAME"
SPREAD_MARKER     = "KXNBASPREAD"

# ─────────────────────────────────────────────────────────────────────────────
# KALSHI CLIENT
# ─────────────────────────────────────────────────────────────────────────────
class KalshiClient:
    def __init__(self):
        self.key_id  = os.getenv("KALSHI_KEY_ID", "")
        key_path     = os.getenv("KALSHI_PRIVATE_KEY_PATH", "kalshi_private.key")
        env          = os.getenv("KALSHI_ENVIRONMENT", "demo").lower()
        self.base    = ("https://api.elections.kalshi.com/trade-api/v2"
                        if env == "live"
                        else "https://demo-api.kalshi.co/trade-api/v2")
        self.env     = env
        with open(key_path, "rb") as kf:
            self._key = serialization.load_pem_private_key(kf.read(), password=None)

    def _hdrs(self, method, path):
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

    def _get_all(self, path, list_key, params=None):
        results, cursor = [], None
        while True:
            p = dict(params or {}); p["limit"] = 1000
            if cursor:
                p["cursor"] = cursor
            r = requests.get(f"{self.base}{path}",
                             headers=self._hdrs("GET", path),
                             params=p, timeout=15)
            r.raise_for_status()
            data  = r.json()
            batch = data.get(list_key, [])
            results.extend(batch)
            cursor = data.get("cursor")
            if not cursor or not batch:
                break
        return results

    def get_balance(self):
        data = self._get_all.__func__  # not used here
        r = requests.get(f"{self.base}/portfolio/balance",
                         headers=self._hdrs("GET", "/portfolio/balance"),
                         timeout=15)
        r.raise_for_status()
        raw = r.json().get("balance", 0)
        return float(raw) / 100.0

    def get_fills(self):
        return self._get_all("/portfolio/fills", "fills")

    def get_settlements(self):
        return self._get_all("/portfolio/settlements", "settlements")

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _ts_to_date(ts) -> date | None:
    if ts is None: return None
    try:
        if isinstance(ts, (int, float)):
            if ts > 1e10: ts /= 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).date()
        return datetime.fromisoformat(str(ts).replace("Z","+00:00")).date()
    except Exception:
        return None

def _ts_to_dt(ts):
    if ts is None: return None
    try:
        if isinstance(ts, (int, float)):
            if ts > 1e10: ts /= 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        return datetime.fromisoformat(str(ts).replace("Z","+00:00"))
    except Exception:
        return None

def _in_window(d):
    return d is not None and AUDIT_START <= d <= AUDIT_END

def divider(c="=", w=72): print(c * w)
def section(t): divider(); print(f"  {t}"); divider()

# ─────────────────────────────────────────────────────────────────────────────
# STEP 1 — FETCH AND PARSE BROKER DATA
# ─────────────────────────────────────────────────────────────────────────────
def fetch_data(client: KalshiClient):
    """
    Returns:
      fills_window : list of fill dicts in audit window, sorted chronologically
      settle_map   : dict  ticker -> {won, revenue, cost, net}
    """
    print("  [API] Fetching fills from Kalshi...")
    all_fills = client.get_fills()
    print(f"  [API] Total fills on account        : {len(all_fills)}")

    fills_window = []
    for f in all_fills:
        ts  = f.get("created_time") or f.get("updated_time")
        d   = _ts_to_date(ts)
        if not _in_window(d):
            continue
        ticker = f.get("market_ticker", f.get("ticker", ""))
        side   = str(f.get("side", "yes")).lower()
        count  = int(f.get("count", f.get("contracts", 1)))

        # Price: try dollars field first, fallback to cents
        price_d = float(f.get("yes_price_dollars",
                         f.get("no_price_dollars", 0)))
        if price_d == 0:
            price_cents = int(f.get("yes_price",
                               f.get("no_price", f.get("price", 50))))
            price_d = price_cents / 100.0

        count_fp = float(f.get("count_fp", count))
        cost_d   = price_d * count_fp

        fills_window.append({
            "ts"     : ts,
            "date"   : d,
            "dt"     : _ts_to_dt(ts),
            "ticker" : ticker,
            "side"   : side,
            "count"  : count,
            "count_fp": count_fp,
            "price_d": price_d,
            "cost_d" : cost_d,
        })

    fills_window.sort(key=lambda x: x["ts"] or "")
    print(f"  [API] Fills in audit window         : {len(fills_window)}")

    print("  [API] Fetching settlements from Kalshi...")
    all_settlements = client.get_settlements()
    print(f"  [API] Total settlements on account  : {len(all_settlements)}")

    settle_map = {}
    for s in all_settlements:
        ticker  = s.get("market_ticker", s.get("ticker", ""))
        if not ticker:
            continue
        revenue = float(s.get("revenue", 0)) / 100.0
        yes_c = float(s.get("yes_total_cost_dollars",
                       s.get("yes_cost_dollars", s.get("yes_cost", 0))))
        no_c  = float(s.get("no_total_cost_dollars",
                       s.get("no_cost_dollars",  s.get("no_cost",  0))))
        if yes_c > 1000 or no_c > 1000:
            yes_c /= 100.0; no_c /= 100.0
        cost = yes_c + no_c
        settle_map[ticker] = {
            "won"    : revenue > 0,
            "revenue": revenue,
            "cost"   : cost,
            "net"    : (revenue - cost) if revenue > 0 else -cost,
        }

    in_window = sum(1 for s in all_settlements
                    if _in_window(_ts_to_date(
                        s.get("settled_time") or s.get("created_time"))))
    print(f"  [API] Settlements in audit window   : {in_window}")
    print()
    return fills_window, settle_map


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2 — KELLY CALC (price-implied prob as fallback when EV unavailable)
# ─────────────────────────────────────────────────────────────────────────────
def kelly_stake(bankroll: float, price_d: float) -> float:
    """
    Uses fill price as the implied win probability (Kalshi YES price ≈ prob).
    Returns dollar stake = KELLY_FRACTION × Kelly% × bankroll.
    """
    if price_d <= 0 or price_d >= 1.0:
        return price_d * ML_CONTRACTS   # fallback: 5 contracts
    b = (1.0 / price_d) - 1.0          # net odds per $1 risked
    p = price_d                         # implied probability
    q = 1.0 - p
    raw_k = (b * p - q) / b if b > 0 else 0.0
    if raw_k <= 0:
        return 0.0
    return KELLY_FRACTION * raw_k * bankroll


# ─────────────────────────────────────────────────────────────────────────────
# STEP 3 — SIMULATE
# ─────────────────────────────────────────────────────────────────────────────
def simulate(fills: list[dict], settle_map: dict):
    ghost_br  = STARTING_BANKROLL
    shadow_br = STARTING_BANKROLL
    ghost_peak = shadow_peak = STARTING_BANKROLL

    ghost  = {"trades":0,"wins":0,"losses":0,"pnl":0.0,
               "staked":0.0,"max_dd":0.0}
    shadow = {"trades":0,"wins":0,"losses":0,"pnl":0.0,
               "staked":0.0,"max_dd":0.0,
               "loop_blocked":0,"loop_saved":0.0}

    first_seen = {}   # (ticker, date) -> True
    log        = []

    for f in fills:
        ticker  = f["ticker"]
        d       = f["date"]
        price_d = f["price_d"]
        cost_d  = f["cost_d"]   # actual dollars staked

        # ── Resolve outcome from settlement map ───────────────────────────────
        s = settle_map.get(ticker)
        if s is None:
            # No settlement yet → mark PENDING, skip from PnL calc
            log.append({"date":str(d), "ticker":ticker[:40],
                        "outcome":"PENDING ⏳", "ghost_stake":cost_d,
                        "ghost_pnl":0.0, "shadow_stake":0.0,
                        "shadow_pnl":0.0, "flag":"PENDING"})
            continue

        won = s["won"]

        # ── GHOST BOT: exact replay of actual fill ────────────────────────────
        ghost_pnl = (cost_d / price_d - cost_d) if won else -cost_d
        ghost_br += ghost_pnl
        ghost["trades"] += 1
        ghost["staked"] += cost_d
        ghost["pnl"]    += ghost_pnl
        ghost["wins" if won else "losses"] += 1
        if ghost_br > ghost_peak: ghost_peak = ghost_br
        dd = (ghost_peak - ghost_br) / max(ghost_peak, 1e-9)
        ghost["max_dd"] = max(ghost["max_dd"], dd)

        # ── SHADOW BOT: new rules ─────────────────────────────────────────────
        loop_key = (ticker, d)
        is_first = loop_key not in first_seen

        if not is_first:
            shadow["loop_blocked"] += 1
            shadow["loop_saved"]   += cost_d
            shadow_stake = 0.0
            shadow_pnl   = 0.0
            flag = "🔁 LOOP BLOCKED"
        else:
            first_seen[loop_key] = True
            is_spread = SPREAD_MARKER.lower() in ticker.lower()

            if is_spread:
                shadow_stake = kelly_stake(shadow_br, price_d)
                flag = f"KELLY(${shadow_stake:.2f})"
            else:
                shadow_stake = ML_CONTRACTS * price_d
                flag = f"ML({ML_CONTRACTS}c)"

            shadow_pnl = (shadow_stake / price_d - shadow_stake) if won \
                         else -shadow_stake
            shadow_br        += shadow_pnl
            shadow["trades"] += 1
            shadow["staked"] += shadow_stake
            shadow["pnl"]    += shadow_pnl
            shadow["wins" if won else "losses"] += 1

        if shadow_br > shadow_peak: shadow_peak = shadow_br
        dd = (shadow_peak - shadow_br) / max(shadow_peak, 1e-9)
        shadow["max_dd"] = max(shadow["max_dd"], dd)

        log.append({
            "date"        : str(d),
            "ticker"      : ticker[:40],
            "outcome"     : "WIN ✅" if won else "LOSS ❌",
            "ghost_stake" : cost_d,
            "ghost_pnl"   : ghost_pnl,
            "shadow_stake": shadow_stake,
            "shadow_pnl"  : shadow_pnl,
            "flag"        : flag,
        })

    ghost["final_br"]  = ghost_br
    shadow["final_br"] = shadow_br
    return ghost, shadow, log


# ─────────────────────────────────────────────────────────────────────────────
# STEP 4 — PRINT REPORT
# ─────────────────────────────────────────────────────────────────────────────
def print_report(ghost, shadow, log, balance):

    section("TRADE-BY-TRADE SHADOW LOG  (API-Verified)")
    print(f"  {'Date':<12} {'Ticker':<42} {'Result':<10} "
          f"{'Ghost $':>9} {'Ghost P/L':>10}  "
          f"{'Shadow $':>9} {'Shadow P/L':>10}  Rule")
    print(f"  {'-'*118}")
    for t in log:
        print(f"  {t['date']:<12} {t['ticker']:<42} {t['outcome']:<10} "
              f"${t['ghost_stake']:>8.2f} ${t['ghost_pnl']:>+9.2f}  "
              f"${t['shadow_stake']:>8.2f} ${t['shadow_pnl']:>+9.2f}  "
              f"{t['flag']}")

    section("SIDE-BY-SIDE COMPARISON  (Apr 24 – Today)")
    W = 32

    def wr(s):
        d = s["wins"] + s["losses"]
        return (s["wins"] / d * 100) if d > 0 else 0.0

    rows = [
        ("Starting Bankroll",          f"${STARTING_BANKROLL:,.2f}",
                                       f"${STARTING_BANKROLL:,.2f}"),
        ("Total Fills Processed",      str(ghost["trades"]),
                                       str(shadow["trades"])),
        ("Wins",                       str(ghost["wins"]),     str(shadow["wins"])),
        ("Losses",                     str(ghost["losses"]),   str(shadow["losses"])),
        ("Win Rate",                   f"{wr(ghost):+.1f}%",   f"{wr(shadow):+.1f}%"),
        ("Total Capital Staked",       f"${ghost['staked']:,.2f}",
                                       f"${shadow['staked']:,.2f}"),
        ("Net PnL",                    f"${ghost['pnl']:+,.2f}",
                                       f"${shadow['pnl']:+,.2f}"),
        ("Final Bankroll (Simulated)", f"${ghost['final_br']:,.2f}",
                                       f"${shadow['final_br']:,.2f}"),
        ("Current Live Balance",       f"${balance:,.2f}" if balance else "N/A",
                                       "—"),
        ("ROI vs Starting Bankroll",
             f"{ghost['pnl']/STARTING_BANKROLL*100:+.2f}%",
             f"{shadow['pnl']/STARTING_BANKROLL*100:+.2f}%"),
        ("Max Drawdown",               f"{ghost['max_dd']*100:.2f}%",
                                       f"{shadow['max_dd']*100:.2f}%"),
    ]

    print(f"  {'Metric':<{W}} {'GHOST (Actual)':>20}  {'SHADOW (New Rules)':>20}")
    print(f"  {'-'*74}")
    for label, gv, sv in rows:
        marker = ""
        try:
            gn = float(gv.replace("$","").replace("%","").replace(",","").replace("+",""))
            sn = float(sv.replace("$","").replace("%","").replace(",","").replace("+","").replace("—","0"))
            if "PnL" in label and sn > gn:   marker = "  ◀ BETTER"
            if "Drawdown" in label and sn < gn: marker = "  ◀ BETTER"
        except Exception:
            pass
        print(f"  {label:<{W}} {gv:>20}  {sv:>20}{marker}")

    divider()
    print()
    print("  ── SATURDAY LOOP ANALYSIS ──────────────────────────────────────────────")
    print()
    delta_pnl = shadow["pnl"] - ghost["pnl"]
    delta_dd  = (ghost["max_dd"] - shadow["max_dd"]) * 100
    print(f"  Duplicate fills blocked by Loop Filter : {shadow['loop_blocked']:>5}")
    print(f"  Capital NOT staked on loop fills       : ${shadow['loop_saved']:>+9.2f}")
    print(f"  Net PnL improvement (Shadow vs Ghost)  : ${delta_pnl:>+9.2f}")
    print(f"  Max Drawdown reduction                 : {delta_dd:>+8.2f}%")
    print()
    if delta_pnl > 0:
        print(f"  ✅ CONCLUSION: Loop filter + new staking saved ${delta_pnl:+.2f} "
              f"over the audit window.")
    elif delta_pnl < 0:
        print(f"  ⚠️  CONCLUSION: Shadow PnL is lower by ${abs(delta_pnl):.2f}.")
        print("     The blocked loop fills were net-profitable in this window.")
        print("     Review individual rows above to confirm.")
    else:
        print("  ➖ CONCLUSION: Identical performance — no loop fills detected.")
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print()
    divider("=")
    print("  API SHADOW SIMULATION — 100% Broker-Verified (No Local CSVs)")
    print(f"  Window    : {AUDIT_START}  →  {AUDIT_END}")
    print(f"  Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Ghost Bot : Exact broker fills replayed (loops included)")
    print(f"  Shadow Bot: Loop filter + ML cap ({ML_CONTRACTS}c) + {KELLY_FRACTION*100:.0f}% Kelly spreads")
    divider("=")
    print()

    section("AUTHENTICATING")
    try:
        client = KalshiClient()
        print(f"  ✅ Authenticated  (env: {client.env.upper()}  |  key: "
              f"{client.key_id[:8]}{'*'*(len(client.key_id)-8)})")
    except Exception as e:
        print(f"  ❌ Auth failed: {e}")
        print("  Check KALSHI_KEY_ID, KALSHI_PRIVATE_KEY_PATH, KALSHI_ENVIRONMENT in .env")
        sys.exit(1)
    print()

    balance = None
    try:
        balance = requests.get(
            f"{client.base}/portfolio/balance",
            headers=client._hdrs("GET", "/portfolio/balance"),
            timeout=10).json()
        balance = float(balance.get("balance", 0)) / 100.0
        print(f"  💰 Live Portfolio Balance: ${balance:,.2f}")
    except Exception as e:
        print(f"  [WARN] Could not fetch balance: {e}")
    print()

    section("FETCHING BROKER DATA")
    fills, settle_map = fetch_data(client)

    if not fills:
        print("  ❌ No fills found in the audit window.")
        print("  Verify KALSHI_ENVIRONMENT matches where your trades were placed.")
        divider()
        return

    section("RUNNING SIMULATION")
    ghost, shadow, log = simulate(fills, settle_map)
    print(f"  Ghost Bot  processed {ghost['trades']} trades  "
          f"({shadow['loop_blocked']} loop fills detected)")
    print(f"  Shadow Bot processed {shadow['trades']} trades  "
          f"(after loop filter applied)")
    print()

    print_report(ghost, shadow, log, balance)


if __name__ == "__main__":
    main()
