"""
sync_settlements.py
===================
1:00 AM Daily Settlement Sync — NBA Forensic Ledger v2

Reads all PENDING rows from nba_forensic_v2.csv, queries the Kalshi
/portfolio/settlements API, and stamps each matched row with:

  Outcome   WIN | LOSS
  Revenue   Payout received (dollars)
  Net_PnL   Revenue - Stake_USD
  Status    PENDING → SETTLED

Scheduled via crontab to run at 1:00 AM US/Central daily.

Usage (manual):
    ./venv/bin/python sync_settlements.py

Crontab:
    0 7 * * * cd /home/krisk/ULTIMATE_NBA_BOT_DEPLOYMENT && ./venv/bin/python sync_settlements.py >> /home/krisk/ULTIMATE_NBA_BOT_DEPLOYMENT/sync_log.txt 2>&1
    (7:00 UTC = 1:00 AM CST / 2:00 AM CDT — handles DST automatically)
"""

import os, sys, csv, base64, shutil, tempfile
from datetime import datetime, timezone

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
_DIR         = os.path.dirname(os.path.abspath(__file__))
FORENSIC_V2  = os.path.join(_DIR, "nba_forensic_v2.csv")
SEGREGATED_LEDGER_FILE = os.path.join(_DIR, "NBA_KALSHI_BETS.csv")
BACKUP_SUFFIX = ".bak"

# Updated column schema (adds Outcome, Revenue, Net_PnL to v2 headers)
FULL_HEADERS = [
    "Timestamp_UTC", "Ticker", "Engine", "Win_Prob",
    "Price", "Contracts", "Stake_USD", "Order_ID",
    "Status", "Outcome", "Revenue", "Net_PnL", "Settled_At"
]

# Segregated Ledger Headers (matching nba_hybrid_master.py)
SEGREGATED_HEADERS = [
    "Timestamp", "Ticker", "Bet_Type", "Status", "Point_Diff", 
    "Reasoning", "Entry_Odds", "Price", "Stake", "EV", 
    "Prior_Account_Value", "Post_Account_Value", "Account_Delta"
]

# ─────────────────────────────────────────────────────────────────────────────
# KALSHI CLIENT (minimal, read-only)
# ─────────────────────────────────────────────────────────────────────────────
class _KalshiSync:
    def __init__(self):
        self.key_id  = os.getenv("KALSHI_KEY_ID", "")
        key_path     = os.getenv("KALSHI_PRIVATE_KEY_PATH", "kalshi_private.key")
        env          = os.getenv("KALSHI_ENVIRONMENT", "demo").lower()
        self.base    = ("https://api.elections.kalshi.com/trade-api/v2"
                        if env == "live"
                        else "https://demo-api.kalshi.co/trade-api/v2")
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

    def get_balance(self):
        path = "/portfolio/balance"
        headers = self._hdrs("GET", path)
        try:
            response = requests.get(f"{self.base}{path}", headers=headers, timeout=15)
            return response.json()
        except:
            return {"balance": 0}

    def get_all_settlements(self):
        results, cursor = [], None
        path = "/portfolio/settlements"
        while True:
            p = {"limit": 1000}
            if cursor:
                p["cursor"] = cursor
            r = requests.get(f"{self.base}{path}",
                             headers=self._hdrs("GET", path),
                             params=p, timeout=15)
            r.raise_for_status()
            data  = r.json()
            batch = data.get("settlements", [])
            results.extend(batch)
            cursor = data.get("cursor")
            if not cursor or not batch:
                break
        return results


# ─────────────────────────────────────────────────────────────────────────────
# SETTLEMENT PARSING
# ─────────────────────────────────────────────────────────────────────────────
def _parse_settlement(s: dict) -> dict:
    """
    Extracts normalized PnL fields from a raw Kalshi settlement record.
    Returns dict with keys: won, revenue, cost, net, settled_at
    """
    revenue = float(s.get("revenue", 0)) / 100.0

    yes_c = float(s.get("yes_total_cost_dollars",
                   s.get("yes_cost_dollars", s.get("yes_cost", 0))))
    no_c  = float(s.get("no_total_cost_dollars",
                   s.get("no_cost_dollars",  s.get("no_cost",  0))))
    # Normalise: if values look like cents, convert
    if yes_c > 1000 or no_c > 1000:
        yes_c /= 100.0
        no_c  /= 100.0
    cost = yes_c + no_c

    won  = revenue > 0
    net  = (revenue - cost) if won else -cost

    settled_raw = s.get("settled_time") or s.get("created_time") or ""
    try:
        settled_dt  = datetime.fromisoformat(
            str(settled_raw).replace("Z", "+00:00"))
        settled_at  = settled_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        settled_at = str(settled_raw)

    return {
        "won"       : won,
        "revenue"   : revenue,
        "cost"      : cost,
        "net"       : net,
        "settled_at": settled_at,
    }


# ─────────────────────────────────────────────────────────────────────────────
# LEDGER HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _safe_float(v, default=0.0):
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except Exception:
        return default


def load_ledger(path: str) -> tuple[list, list]:
    """Returns (headers, rows) where each row is a dict."""
    if not os.path.isfile(path):
        return FULL_HEADERS[:], []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        headers = list(reader.fieldnames or FULL_HEADERS)
        rows    = list(reader)
    # Ensure all extended columns exist
    for h in FULL_HEADERS:
        if h not in headers:
            headers.append(h)
            for r in rows:
                r[h] = ""
    return headers, rows


def save_ledger(path: str, headers: list, rows: list):
    """Atomic write: write to tmp → rename, so a crash never corrupts the file."""
    dir_ = os.path.dirname(path)
    with tempfile.NamedTemporaryFile(
            mode="w", newline="", encoding="utf-8",
            dir=dir_, delete=False, suffix=".tmp") as tmp:
        writer = csv.DictWriter(tmp, fieldnames=headers,
                                extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        tmp_path = tmp.name
    # Backup current file then replace atomically
    if os.path.isfile(path):
        shutil.copy2(path, path + BACKUP_SUFFIX)
    os.replace(tmp_path, path)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN SYNC
# ─────────────────────────────────────────────────────────────────────────────
def run_sync():
    run_ts = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"\n{'='*64}")
    print(f"  SETTLEMENT SYNC — {run_ts}")
    print(f"{'='*64}\n")

    # 1. Load ledger
    if not os.path.isfile(FORENSIC_V2):
        print(f"  [SKIP] {FORENSIC_V2} does not exist yet.")
        print("  No trades have been logged by the bot. Exiting.")
        return

    headers, rows = load_ledger(FORENSIC_V2)
    pending = [r for r in rows
               if str(r.get("Status", "")).strip().upper() == "PENDING"]
    print(f"  Total rows in ledger   : {len(rows)}")
    print(f"  PENDING rows to sync   : {len(pending)}")

    if not pending:
        print("  Nothing to sync. All rows already SETTLED.")
        return

    # 2. Fetch all settlements from Kalshi
    print("\n  [API] Connecting to Kalshi...")
    try:
        client = _KalshiSync()
        all_s  = client.get_all_settlements()
        print(f"  [API] Retrieved {len(all_s)} total settlement records.")
    except Exception as e:
        print(f"  [API] ❌ Could not fetch settlements: {e}")
        print("  Ledger unchanged. Will retry at next scheduled run.")
        return

    # Build ticker → settlement map (most recent settlement wins on dupe)
    settle_map = {}
    for s in all_s:
        t = s.get("market_ticker", s.get("ticker", ""))
        if t:
            settle_map[t] = _parse_settlement(s)

    # 3. Update matching rows
    matched = 0
    unmatched = 0

    for row in rows:
        if str(row.get("Status", "")).strip().upper() != "PENDING":
            continue

        ticker = str(row.get("Ticker", "")).strip()
        s = settle_map.get(ticker)

        if s is None:
            # Market not yet settled — leave as PENDING
            unmatched += 1
            continue

        stake  = _safe_float(row.get("Stake_USD", 0))
        outcome_str = "WIN" if s["won"] else "LOSS"

        row["Status"]     = "SETTLED"
        row["Outcome"]    = outcome_str
        row["Revenue"]    = f"{s['revenue']:.4f}"
        row["Net_PnL"]    = f"{s['net']:.4f}"
        row["Settled_At"] = s["settled_at"]

        matched += 1
        print(f"  ✅ SETTLED  {ticker:<44} "
              f"{outcome_str:<5}  "
              f"Net: ${s['net']:>+7.2f}")

    # 4. Save
    if matched > 0:
        save_ledger(FORENSIC_V2, headers, rows)
        print(f"\n  Ledger saved → {FORENSIC_V2}")
        print(f"  Backup      → {FORENSIC_V2}{BACKUP_SUFFIX}")
    else:
        print("\n  No new settlements found. Ledger unchanged.")

    print(f"\n  ── SUMMARY ──────────────────────────────────────────────────")
    print(f"  Rows matched + settled : {matched}")
    print(f"  Still PENDING          : {unmatched}")
    print(f"  Sync completed at      : {datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}")
    print(f"{'='*64}\n")


if __name__ == "__main__":
    run_sync()
