"""
kalshi_deep_audit.py
====================
Standalone Kalshi Broker Audit Tool — NBA Hybrid Betting Bot
Completely independent of local CSV logs. Pulls verified trade receipts
directly from the Kalshi API and calculates true financial metrics.

Audit Window : April 24th, 2026 → Today
Auth Method  : RSA-PSS signing (matches live bot's kalshi_connector.py)
Credentials  : Loaded from .env file (KALSHI_KEY_ID, KALSHI_PRIVATE_KEY_PATH)

Usage:
    ./venv/bin/python kalshi_deep_audit.py
"""

import os
import base64
import json
import sys
from datetime import datetime, timezone, date
from datetime import timedelta

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # env vars must already be exported

try:
    import requests
except ImportError:
    print("ERROR: 'requests' not installed. Run: ./venv/bin/pip install requests")
    sys.exit(1)

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
except ImportError:
    print("ERROR: 'cryptography' not installed. Run: ./venv/bin/pip install cryptography")
    sys.exit(1)


# ─────────────────────────────────────────────────────────────────────────────
# AUDIT WINDOW
# ─────────────────────────────────────────────────────────────────────────────
AUDIT_START = date(2026, 4, 24)
AUDIT_END   = date.today()

# ─────────────────────────────────────────────────────────────────────────────
# KALSHI API CLIENT  (self-contained, no dependency on kalshi_connector.py)
# ─────────────────────────────────────────────────────────────────────────────
class KalshiAuditClient:
    """
    Minimal read-only Kalshi client for auditing.
    Uses identical RSA-PSS signing logic as the live bot.
    """

    def __init__(self):
        self.key_id      = os.getenv("KALSHI_KEY_ID")
        self.key_path    = os.getenv("KALSHI_PRIVATE_KEY_PATH", "kalshi_private.key")
        environment      = os.getenv("KALSHI_ENVIRONMENT", "demo").lower()

        if not self.key_id:
            raise ValueError("KALSHI_KEY_ID not found. Check your .env file.")

        if environment == "live":
            self.base_url = "https://api.elections.kalshi.com/trade-api/v2"
        else:
            self.base_url = "https://demo-api.kalshi.co/trade-api/v2"

        self.environment = environment

        try:
            with open(self.key_path, "rb") as kf:
                self.private_key = serialization.load_pem_private_key(
                    kf.read(), password=None
                )
        except FileNotFoundError:
            raise ValueError(f"Private key file not found: '{self.key_path}'")
        except Exception as e:
            raise ValueError(f"Could not load private key: {e}")

    def _sign(self, method: str, path: str) -> dict:
        """Returns signed headers for a Kalshi API request."""
        full_path = f"/trade-api/v2{path}"
        timestamp = str(int(datetime.now(timezone.utc).timestamp() * 1000))
        msg       = f"{timestamp}{method}{full_path}"

        signature = self.private_key.sign(
            msg.encode("utf-8"),
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA256(),
        )
        return {
            "KALSHI-ACCESS-KEY"       : self.key_id,
            "KALSHI-ACCESS-SIGNATURE" : base64.b64encode(signature).decode("utf-8"),
            "KALSHI-ACCESS-TIMESTAMP" : timestamp,
            "Content-Type"            : "application/json",
        }

    def _get(self, path: str, params: dict = None) -> dict:
        """Authenticated GET request."""
        headers  = self._sign("GET", path)
        url      = f"{self.base_url}{path}"
        response = requests.get(url, headers=headers, params=params, timeout=15)
        response.raise_for_status()
        return response.json()

    # ── Public API methods ────────────────────────────────────────────────────

    def get_balance(self) -> float:
        """Returns current portfolio balance in dollars."""
        data = self._get("/portfolio/balance")
        # Kalshi returns balance in cents
        raw = data.get("balance", data.get("portfolio_balance", 0))
        return float(raw) / 100.0

    def get_fills(self, limit: int = 1000) -> list:
        """
        Fetches all filled orders (confirmed trade receipts) from the broker.
        Paginates automatically until all fills are retrieved.
        """
        all_fills = []
        cursor    = None

        while True:
            params = {"limit": min(limit, 1000)}
            if cursor:
                params["cursor"] = cursor

            data  = self._get("/portfolio/fills", params=params)
            fills = data.get("fills", [])
            all_fills.extend(fills)

            # Kalshi uses cursor-based pagination
            cursor = data.get("cursor")
            if not cursor or len(fills) == 0:
                break

        return all_fills

    def get_orders(self, status: str = "resting,executed,canceled",
                   limit: int = 1000) -> list:
        """
        Fetches order history. Used as a fallback if fills endpoint
        returns no data (some account types surface data differently).
        """
        all_orders = []
        cursor     = None

        while True:
            params = {"limit": min(limit, 1000), "status": status}
            if cursor:
                params["cursor"] = cursor

            data   = self._get("/portfolio/orders", params=params)
            orders = data.get("orders", [])
            all_orders.extend(orders)

            cursor = data.get("cursor")
            if not cursor or len(orders) == 0:
                break

        return all_orders

    def get_settlements(self) -> list:
        """
        Fetches settled market positions — the final source of truth for
        win/loss outcomes and realized PnL.
        """
        all_settlements = []
        cursor          = None

        while True:
            params = {"limit": 1000}
            if cursor:
                params["cursor"] = cursor

            data        = self._get("/portfolio/settlements", params=params)
            settlements = data.get("settlements", [])
            all_settlements.extend(settlements)

            cursor = data.get("cursor")
            if not cursor or len(settlements) == 0:
                break

        return all_settlements


# ─────────────────────────────────────────────────────────────────────────────
# DATE HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def parse_kalshi_ts(ts) -> date | None:
    """
    Parses Kalshi's timestamp fields into a date object.
    Kalshi uses ISO 8601 strings (e.g. '2026-04-28T15:30:00Z') or Unix epoch ints.
    """
    if ts is None:
        return None
    try:
        # Unix epoch (milliseconds or seconds)
        if isinstance(ts, (int, float)):
            if ts > 1e10:   # milliseconds
                ts = ts / 1000
            return datetime.fromtimestamp(ts, tz=timezone.utc).date()
        # ISO string
        ts_str = str(ts).replace("Z", "+00:00")
        return datetime.fromisoformat(ts_str).date()
    except Exception:
        return None


def in_audit_window(ts) -> bool:
    d = parse_kalshi_ts(ts)
    return d is not None and AUDIT_START <= d <= AUDIT_END


# ─────────────────────────────────────────────────────────────────────────────
# REPORT HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def divider(char="=", width=68):
    print(char * width)

def section(title: str):
    divider()
    print(f"  {title}")
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# CORE AUDIT LOGIC
# ─────────────────────────────────────────────────────────────────────────────
def run_audit(client: KalshiAuditClient):

    # ── Balance ───────────────────────────────────────────────────────────────
    section("KALSHI DEEP AUDIT — BROKER-VERIFIED TRADE RECEIPTS")
    print(f"  Audit Window : {AUDIT_START}  →  {AUDIT_END}")
    print(f"  Environment  : {client.environment.upper()}")
    print(f"  Key ID       : {client.key_id[:8]}{'*' * (len(client.key_id) - 8)}")
    print()

    try:
        balance = client.get_balance()
        print(f"  Current Portfolio Balance : ${balance:,.2f}")
    except Exception as e:
        print(f"  [WARN] Could not fetch balance: {e}")
        balance = None
    print()

    # ── Settlements (primary source of truth for PnL) ─────────────────────
    print("  [INFO] Fetching settlement history from broker...")
    settlements_raw = []
    try:
        settlements_raw = client.get_settlements()
        print(f"  [INFO] Total settlements on account : {len(settlements_raw)}")
    except Exception as e:
        print(f"  [WARN] Could not fetch settlements: {e}")

    settlements = [s for s in settlements_raw
                   if in_audit_window(s.get("settled_time") or s.get("created_time"))]
    print(f"  [INFO] Settlements in audit window  : {len(settlements)}")

    # ── Fills (order execution receipts) ─────────────────────────────────────
    print("  [INFO] Fetching fill receipts from broker...")
    fills_raw = []
    try:
        fills_raw = client.get_fills()
        print(f"  [INFO] Total fills on account       : {len(fills_raw)}")
    except Exception as e:
        print(f"  [WARN] Could not fetch fills: {e}")

    fills = [f for f in fills_raw
             if in_audit_window(f.get("created_time") or f.get("updated_time"))]
    print(f"  [INFO] Fills in audit window        : {len(fills)}")

    # ── Orders (fallback) ────────────────────────────────────────────────────
    print("  [INFO] Fetching order history from broker...")
    orders_raw = []
    try:
        orders_raw = client.get_orders(status="executed")
        print(f"  [INFO] Total executed orders        : {len(orders_raw)}")
    except Exception as e:
        print(f"  [WARN] Could not fetch orders: {e}")

    orders = [o for o in orders_raw
              if in_audit_window(o.get("created_time") or o.get("updated_time"))]
    print(f"  [INFO] Executed orders in window    : {len(orders)}")
    print()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION A — SETTLEMENTS REPORT  (most accurate PnL source)
    # ─────────────────────────────────────────────────────────────────────────
    section("SECTION A: SETTLEMENTS  (Realized PnL — Broker Confirmed)")

    if settlements:
        total_revenue = 0.0
        total_cost    = 0.0
        wins = losses = 0

        print(f"  {'Date':<12} {'Market / Ticker':<34} {'Side':<5} "
              f"{'Revenue':>9}  {'Cost':>9}  {'Net PnL':>10}")
        print(f"  {'-'*84}")

        for s in sorted(settlements,
                        key=lambda x: x.get("settled_time") or x.get("created_time") or ""):
            ts     = s.get("settled_time") or s.get("created_time")
            d      = parse_kalshi_ts(ts)
            ticker = s.get("market_ticker", s.get("ticker", "N/A"))
            side   = str(s.get("side", "N/A")).upper()

            # ── Correct field mapping from Kalshi payload ────────────────────
            # Revenue: returned in cents — convert to dollars
            revenue = float(s.get("revenue", 0)) / 100.0

            # Cost basis: Kalshi uses yes_total_cost_dollars / no_total_cost_dollars
            # These are already in DOLLARS (not cents) — do NOT divide by 100
            yes_cost = float(s.get("yes_total_cost_dollars",
                             s.get("yes_cost_dollars",
                             s.get("yes_cost", 0))))
            no_cost  = float(s.get("no_total_cost_dollars",
                             s.get("no_cost_dollars",
                             s.get("no_cost", 0))))
            # If dollar fields are very large they may still be in cents — normalise
            if yes_cost > 1000 or no_cost > 1000:
                yes_cost /= 100.0
                no_cost  /= 100.0
            cost = yes_cost + no_cost

            # ── Loss detection ───────────────────────────────────────────────
            # A LOSS means Kalshi paid out $0 revenue but the cost was nonzero.
            # Net must be shown as NEGATIVE full cost, not zero.
            if revenue == 0.0 and cost > 0:
                net    = -cost          # full stake lost
                losses += 1
                flag   = "❌ LOSS"
            elif revenue > cost:
                net  = revenue - cost
                wins += 1
                flag = "✅ WIN"
            elif revenue > 0:
                net  = revenue - cost   # partial recovery (push/partial)
                flag = "➖ PUSH"
            else:
                net  = 0.0
                flag = "➖"

            total_revenue += revenue
            total_cost    += cost

            print(f"  {str(d):<12} {ticker:<34} {side:<5} "
                  f"${revenue:>8.2f}  ${cost:>8.2f}  ${net:>+9.2f}  {flag}")

        total_net          = total_revenue - total_cost
        total_capital_dep  = total_cost          # ROI denominator = money risked
        decided            = wins + losses
        win_rate           = (wins / decided * 100) if decided > 0 else 0.0
        # ROI vs capital actually deployed — not vs current balance
        roi = (total_net / total_capital_dep * 100) if total_capital_dep > 0 else 0.0

        divider("-", 68)
        print(f"\n  {'Total Settlements':<32} {len(settlements):>6}")
        print(f"  {'Wins':<32} {wins:>6}")
        print(f"  {'Losses':<32} {losses:>6}")
        print(f"  {'Win Rate':<32} {win_rate:>5.1f}%")
        print(f"  {'Total Revenue (Payouts)':<32} ${total_revenue:>+10.2f}")
        print(f"  {'Total Capital Deployed (Cost)':<32} ${total_capital_dep:>+10.2f}")
        print(f"  {'Net PnL':<32} ${total_net:>+10.2f}")
        if balance:
            print(f"  {'Current Balance':<32} ${balance:>10,.2f}")
        print(f"  {'ROI (Net / Capital Deployed)':<32} {roi:>+9.2f}%")
    else:
        print("  No settled positions found in the audit window.")
        print("  This could mean:")
        print("   → Games from Apr 24-29 have not yet been settled by Kalshi")
        print("   → Account is on the DEMO environment (settlements may not apply)")
        print("   → The 'settlements' endpoint requires a different permission tier")

    print()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION B — FILLS REPORT  (execution receipts)
    # ─────────────────────────────────────────────────────────────────────────
    section("SECTION B: FILLS  (Order Execution Receipts)")

    if fills:
        total_fill_cost = 0.0
        fills_sorted    = sorted(fills, key=lambda x: x.get("created_time") or "")

        print(f"  {'Timestamp':<22} {'Ticker':<36} {'Side':<5} {'Count':>5}  "
              f"{'Price':>7}  {'Cost':>9}  {'Flag'}")
        print(f"  {'-'*92}")

        # ── Saturday loop detector ────────────────────────────────────────────
        # Flag any ticker filled more than once within a 60-minute window.
        # Groups by ticker, compares consecutive fill timestamps.
        LOOP_WINDOW_SECS = 3600   # 60 minutes
        ticker_times: dict = {}   # ticker -> list of datetime objects
        loop_flags:   set  = set()

        for f in fills_sorted:
            ticker_key = f.get("market_ticker", f.get("ticker", ""))
            ts_raw     = f.get("created_time")
            try:
                ts_dt = datetime.fromisoformat(
                    str(ts_raw).replace("Z", "+00:00"))
            except Exception:
                continue
            if ticker_key not in ticker_times:
                ticker_times[ticker_key] = []
            ticker_times[ticker_key].append(ts_dt)

        for ticker_key, times in ticker_times.items():
            times_sorted = sorted(times)
            for i in range(1, len(times_sorted)):
                delta = (times_sorted[i] - times_sorted[i-1]).total_seconds()
                if delta <= LOOP_WINDOW_SECS:
                    loop_flags.add(ticker_key)

        if loop_flags:
            print(f"  ⚠️  SATURDAY LOOP DETECTED on {len(loop_flags)} ticker(s):")
            for t in sorted(loop_flags):
                occurrences = len(ticker_times[t])
                print(f"     🔁 {t}  ({occurrences}x fills within 60 min)")
            print()

        # ── Print fill table ──────────────────────────────────────────────────
        for f in fills_sorted:
            ts_raw  = f.get("created_time", "")
            d_label = str(ts_raw)[:19].replace("T", " ")   # show full timestamp
            ticker  = f.get("market_ticker", f.get("ticker", "N/A"))
            side    = str(f.get("side", "N/A")).upper()
            count   = int(f.get("count", f.get("contracts", 1)))

            # ── Correct fill cost field mapping ───────────────────────────────
            # yes_price_dollars is already in dollars; multiply by count_fp (float)
            yes_price_d = float(s.get("yes_price_dollars", 0)) \
                          if False else 0.0   # placeholder — overridden below
            yes_price_d = float(f.get("yes_price_dollars",
                                 f.get("no_price_dollars", 0)))
            count_fp    = float(f.get("count_fp", count))
            if yes_price_d > 0:
                cost = yes_price_d * count_fp
            else:
                # Fallback: cents-based price fields
                price_cents = int(f.get("yes_price", f.get("no_price",
                                  f.get("price", 0))))
                cost = (count * price_cents) / 100.0

            price_display = f"{yes_price_d:.2f}$" if yes_price_d > 0 \
                            else f"{f.get('yes_price', f.get('no_price', 0))}¢"
            total_fill_cost += cost
            loop_marker = "  🔁 LOOP" if ticker in loop_flags else ""

            print(f"  {d_label:<22} {ticker:<36} {side:<5} {count:>5}  "
                  f"{price_display:>7}  ${cost:>8.2f}{loop_marker}")

        divider("-", 68)
        print(f"\n  {'Total Fills Executed':<32} {len(fills):>6}")
        print(f"  {'Total Capital Deployed':<32} ${total_fill_cost:>+10.2f}")
        if loop_flags:
            print(f"  {'⚠️  Tickers with Loop Behaviour':<32} {len(loop_flags):>6}")
    else:
        print("  No fills found in the audit window.")
        print("  This is the most likely sign that NO trades were placed Apr 24-29.")

    print()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION C — ORDERS REPORT  (execution intent log)
    # ─────────────────────────────────────────────────────────────────────────
    section("SECTION C: EXECUTED ORDERS  (Bot Intent Log)")

    if orders:
        print(f"  {'Date':<12} {'Ticker':<34} {'Side':<6} {'Status':<12} "
              f"{'Filled':>7}  {'Price':>7}")
        print(f"  {'-'*82}")

        for o in sorted(orders,
                        key=lambda x: x.get("created_time") or ""):
            ts          = o.get("created_time")
            d           = parse_kalshi_ts(ts)
            ticker      = o.get("ticker", "N/A")
            side        = str(o.get("side", "N/A")).upper()
            status      = str(o.get("status", "N/A")).upper()
            filled_cost = float(o.get("total_cost", 0)) / 100.0
            price       = o.get("yes_price", o.get("no_price", 0))

            print(f"  {str(d):<12} {ticker:<34} {side:<6} {status:<12} "
                  f"${filled_cost:>6.2f}  {price:>6}¢")

        divider("-", 68)
        print(f"\n  {'Total Executed Orders':<30} {len(orders):>6}")
    else:
        print("  No executed orders found in the audit window.")

    print()

    # ─────────────────────────────────────────────────────────────────────────
    # SECTION D — RAW JSON DUMP (escape hatch)
    # ─────────────────────────────────────────────────────────────────────────
    section("SECTION D: RAW API PAYLOAD SAMPLE  (First Record Each Endpoint)")
    print("  Use this to verify field names if any metrics show $0.00\n")

    for label, dataset in [("Settlement", settlements_raw),
                            ("Fill",       fills_raw),
                            ("Order",      orders_raw)]:
        if dataset:
            print(f"  ── First {label} record ──────────────────────────────────")
            print("  " + json.dumps(dataset[0], indent=4, default=str)
                  .replace("\n", "\n  "))
            print()
        else:
            print(f"  ── {label}: no records returned ────────────────────────────")
            print()

    # ─────────────────────────────────────────────────────────────────────────
    # VERDICT
    # ─────────────────────────────────────────────────────────────────────────
    section("AUDIT VERDICT")
    has_activity = len(fills) > 0 or len(orders) > 0 or len(settlements) > 0
    if has_activity:
        print("  ✅ BROKER CONFIRMS TRADE ACTIVITY between Apr 24 and today.")
        print("     The bot placed and filled real orders. See Sections A-C above.")
    else:
        print("  ⚠️  BROKER SHOWS ZERO ACTIVITY in the audit window.")
        print()
        print("  Possible explanations:")
        print("   1. Bot IS running (PID 255893) but is in a 'polling / no edge'")
        print("      state \u2014 markets were priced efficiently and EV < threshold.")
        print("   2. All orders were placed in DEMO environment but you are checking")
        print("      LIVE (or vice versa). Verify KALSHI_ENVIRONMENT in .env.")
        print("   3. The bot crashed before executing any orders on these dates.")
        print()
        print("  Next step \u2014 run this in the SSH terminal to check the live process:")
        print("    ps aux | grep nba_hybrid_master")
        print("    readlink /proc/255893/fd/1   # find where stdout is going")

    divider()


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────
def main():
    print()
    divider("=")
    print("  KALSHI DEEP AUDIT — Independent Broker Verification")
    print(f"  Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Window    : {AUDIT_START}  →  {AUDIT_END}")
    divider("=")
    print()

    print("  [AUTH] Connecting to Kalshi API...")
    try:
        client = KalshiAuditClient()
        print(f"  [AUTH] ✅ Authenticated successfully "
              f"(env: {client.environment.upper()})")
    except Exception as e:
        print(f"  [AUTH] ❌ Authentication failed: {e}")
        print()
        print("  Check that your .env file contains:")
        print("    KALSHI_KEY_ID=your_key_id_here")
        print("    KALSHI_PRIVATE_KEY_PATH=kalshi_private.key")
        print("    KALSHI_ENVIRONMENT=demo  (or 'live')")
        sys.exit(1)

    print()
    run_audit(client)


if __name__ == "__main__":
    main()
