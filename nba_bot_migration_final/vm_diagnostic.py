"""
vm_diagnostic.py
================
Cloud VM Diagnostic Script — NBA Hybrid Betting Bot
Run this on the VM to answer two questions:
  1. Financial performance from April 24th to today
  2. Did the bot fail silently on April 28th, or did it correctly find no +EV trades?

Usage:
    python vm_diagnostic.py

Automatically locates all known ledger and log file variants.
No arguments required.
"""

import os
import re
import csv
import glob
from datetime import datetime, date, timezone

try:
    from dotenv import load_dotenv
    load_dotenv()          # picks up .env in the current working directory
except ImportError:
    pass   # dotenv not installed — env vars must already be exported


# ─────────────────────────────────────────────────────────────────────────────
# KALSHI LIVE BANKROLL FETCH
# ─────────────────────────────────────────────────────────────────────────────

FALLBACK_BANKROLL = 1000.0   # used only if the API call fails

def fetch_kalshi_balance() -> float:
    """
    Authenticates with the Kalshi API using credentials from .env (the same
    credentials the live bot uses) and returns the current portfolio balance
    in dollars.

    Returns FALLBACK_BANKROLL and prints a warning if anything goes wrong,
    so the rest of the diagnostic script always continues cleanly.
    """
    try:
        import base64
        import requests as _requests
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding

        key_id          = os.getenv("KALSHI_KEY_ID")
        key_path        = os.getenv("KALSHI_PRIVATE_KEY_PATH", "kalshi_private.key")
        environment     = os.getenv("KALSHI_ENVIRONMENT", "demo").lower()

        if not key_id:
            raise ValueError("KALSHI_KEY_ID not set in .env")

        if environment == "live":
            base_url = "https://api.elections.kalshi.com/trade-api/v2"
        else:
            base_url = "https://demo-api.kalshi.co/trade-api/v2"

        with open(key_path, "rb") as kf:
            private_key = serialization.load_pem_private_key(kf.read(), password=None)

        # Build RSA-PSS signed headers (matches KalshiClient._get_headers)
        path      = "/portfolio/balance"
        full_path = f"/trade-api/v2{path}"
        timestamp = str(int(datetime.now().timestamp() * 1000))
        msg       = f"{timestamp}GET{full_path}"
        signature = private_key.sign(
            msg.encode("utf-8"),
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.MAX_LENGTH,
            ),
            hashes.SHA256(),
        )
        sig_b64 = base64.b64encode(signature).decode("utf-8")

        headers = {
            "KALSHI-ACCESS-KEY"       : key_id,
            "KALSHI-ACCESS-SIGNATURE" : sig_b64,
            "KALSHI-ACCESS-TIMESTAMP" : timestamp,
            "Content-Type"            : "application/json",
        }

        resp = _requests.get(f"{base_url}{path}", headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()

        # Kalshi returns balance in cents — convert to dollars
        raw_balance = data.get("balance", data.get("portfolio_balance", None))
        if raw_balance is None:
            raise ValueError(f"Unexpected balance payload: {data}")

        balance_dollars = float(raw_balance) / 100.0
        print(f"  [KALSHI] ✅ Live balance fetched: ${balance_dollars:,.2f} "
              f"(environment: {environment})")
        return balance_dollars

    except Exception as exc:
        print(f"  [KALSHI] ⚠️  Could not fetch live balance — {exc}")
        print(f"  [KALSHI]    Falling back to ${FALLBACK_BANKROLL:,.2f} for ROI calculation.")
        return FALLBACK_BANKROLL

# ─────────────────────────────────────────────────────────────────────────────
# FILE DISCOVERY — searches the current directory for known file names
# ─────────────────────────────────────────────────────────────────────────────

# Ledger CSVs to search (in priority order)
LEDGER_CANDIDATES = [
    "hybrid_forensic_log.csv",
    "brutal_forensic_log.csv",
    "forensic_trade_log.csv",
    "nba_permanent_ledger.csv",
]

# Log files to search (in priority order)
LOG_CANDIDATES = [
    "nohup.out",
    "bot.log",
    "nba_bot.log",
    "nba_hybrid_master.log",
    "app.log",
    "run.log",
]

ANALYSIS_START  = date(2026, 4, 24)   # Financial window start
FORENSIC_DATE   = date(2026, 4, 28)   # The silent day under investigation

# Known error signatures to flag in logs
ERROR_PATTERNS = [
    "Traceback",
    "Exception",
    "Error",
    "error",
    "403",
    "401",
    "500",
    "timeout",
    "ConnectionError",
    "KeyError",
    "expired",
    "invalid",
    "failed",
    "Failed",
]

# Strings that confirm the bot was alive and working the API
API_SUCCESS_PATTERNS = [
    "authenticated",
    "Authenticated",
    "login",
    "token",
    "markets fetched",
    "GET /markets",
    "200",
    "Fetching",
    "Polling",
    "Kalshi",
    "OddsScout",
    "consensus",
]

# EV-related log keywords
EV_PATTERNS = [
    "EV",
    "ev =",
    "ev:",
    "expected value",
    "edge",
    "threshold",
    "SNIPER",
    "ABORT",
    "NO BET",
    "No trade",
    "Skipping",
    "below",
    "MIN_EV",
]


# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def find_file(candidates: list) -> str | None:
    """Returns the first existing file from a priority list."""
    for name in candidates:
        if os.path.isfile(name):
            return name
        # Also check one directory up (in case script is in a subfolder)
        up = os.path.join("..", name)
        if os.path.isfile(up):
            return up
    return None


def find_all_ledgers() -> list:
    """Returns ALL matching ledger files found (may be more than one)."""
    found = []
    for name in LEDGER_CANDIDATES:
        if os.path.isfile(name):
            found.append(name)
    # Also glob for any *forensic* or *ledger* CSVs not in the list
    for pattern in ["*forensic*.csv", "*ledger*.csv", "*trade_log*.csv"]:
        for f in glob.glob(pattern):
            if f not in found:
                found.append(f)
    return found


def parse_date_from_string(s: str) -> date | None:
    """
    Tries multiple timestamp formats common in the bot's logs and CSV ledgers.
    Returns a date object or None if no date can be extracted.
    """
    formats = [
        "%Y-%m-%d %I:%M:%S %p",   # 2026-04-28 03:15:00 PM
        "%Y-%m-%d %H:%M:%S",      # 2026-04-28 15:15:00
        "%Y-%m-%d",               # 2026-04-28
        "%m/%d/%Y %H:%M:%S",      # 04/28/2026 15:15:00
        "%m/%d/%Y",               # 04/28/2026
        "%d/%b/%Y %H:%M:%S",      # 28/Apr/2026 15:15:00
    ]
    # Also try to extract an ISO date string anywhere in the text
    iso_match = re.search(r"(\d{4}-\d{2}-\d{2})", s)
    if iso_match:
        try:
            return datetime.strptime(iso_match.group(1), "%Y-%m-%d").date()
        except ValueError:
            pass
    # Try full formats
    for fmt in formats:
        try:
            return datetime.strptime(s.strip(), fmt).date()
        except ValueError:
            continue
    return None


def divider(char="=", width=65):
    print(char * width)


def section(title: str):
    divider()
    print(f"  {title}")
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# GOAL 1 — FINANCIAL PERFORMANCE (April 24 → Today)
# ─────────────────────────────────────────────────────────────────────────────

def analyze_ledger():
    section("GOAL 1: FINANCIAL PERFORMANCE  (Apr 24 → Today)")
    today = date.today()
    print(f"  Window : {ANALYSIS_START}  →  {today}")
    print()

    ledger_files = find_all_ledgers()
    if not ledger_files:
        print("  [ERROR] No ledger CSV found.")
        print("  Checked:", ", ".join(LEDGER_CANDIDATES))
        print("  Is the bot running from this directory? Try: ls *.csv")
        divider()
        return

    # Aggregate across all ledger files found
    all_trades = []
    for lf in ledger_files:
        print(f"  [INFO] Reading ledger: {lf}")
        try:
            with open(lf, "r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    all_trades.append((lf, row))
        except Exception as e:
            print(f"  [WARN] Could not read {lf}: {e}")

    if not all_trades:
        print("  [ERROR] All ledger files were empty or unreadable.")
        divider()
        return

    # Identify timestamp and outcome columns dynamically
    sample_row = all_trades[0][1]
    all_cols   = list(sample_row.keys())

    # Always print all raw column headers so mismatches are immediately visible
    print(f"  [INFO] Raw CSV columns found: {all_cols}")

    ts_col  = next((c for c in sample_row if any(k in c.lower() for k in
                    ["timestamp", "time", "date"])), None)
    out_col = next((c for c in sample_row if any(k in c.lower() for k in
                    ["outcome", "result", "win", "status"])), None)

    # Aggressive PnL detection — covers every naming convention seen in the bot's CSVs
    PNL_KEYWORDS = ["pnl", "profit", "net", "return", "gain", "loss", "p&l",
                    "pl", "amount", "value", "dollar", "usd", "payoff"]
    pnl_col = next((c for c in sample_row
                    if any(k in c.lower() for k in PNL_KEYWORDS)), None)

    # If still not found, fall back to any numeric-looking column that isn't Date/Outcome
    if pnl_col is None:
        for c in all_cols:
            if c in (ts_col, out_col):
                continue
            # Check if at least one value in this column looks numeric
            for _, r in all_trades[:10]:
                raw = str(r.get(c, "")).replace("$", "").replace(",", "").strip()
                try:
                    float(raw)
                    pnl_col = c
                    break
                except ValueError:
                    pass
            if pnl_col:
                break

    ev_col  = next((c for c in sample_row if "ev" in c.lower()), None)
    tkr_col = next((c for c in sample_row if any(k in c.lower() for k in
                    ["ticker", "market", "event", "game", "team"])), None)

    print(f"  [INFO] Mapped → Timestamp: '{ts_col}' | Outcome: '{out_col}' "
          f"| PnL: '{pnl_col}' | EV: '{ev_col}' | Ticker: '{tkr_col}'")
    if pnl_col is None:
        print(f"  [WARN] PnL column NOT found. ROI will show $0.00.")
        print(f"         Add the exact column name to PNL_KEYWORDS above to fix this.")
    print()

    # Filter to the analysis window
    in_window      = []
    skipped        = 0
    debug_shown    = 0   # cap debug output to first 5 failures to avoid spam
    for (src, row) in all_trades:
        ts_raw = row.get(ts_col, "") if ts_col else ""

        # Silently skip blank/empty rows — these are CSV padding, not real trades
        if not ts_raw or not str(ts_raw).strip():
            continue

        row_date = parse_date_from_string(ts_raw)
        if row_date is None:
            if debug_shown < 5:
                print(f"  [DEBUG] Failed to parse date string: '{ts_raw}'")
                debug_shown += 1
            skipped += 1
            continue
        if ANALYSIS_START <= row_date <= today:
            in_window.append((src, row, row_date))

    if skipped:
        print(f"  [WARN] {skipped} row(s) skipped — could not parse date.")
        if debug_shown >= 5 and skipped > 5:
            print(f"  [DEBUG] ... ({skipped - 5} more skipped rows not shown)")
        print(f"  [HINT] Copy the date string above and share it to get the")
        print(f"         correct format added to parse_date_from_string().")

    if not in_window:
        print(f"  No trades found between {ANALYSIS_START} and {today}.")
        print("  This may mean the bot has not placed any trades in this window,")
        print("  or the timestamp column format is unrecognised.")
        divider()
        return

    # ── Compute metrics ───────────────────────────────────────────────────────
    total_trades = len(in_window)
    wins = losses = manual_exits = 0
    total_pnl = 0.0
    print("  [INFO] Fetching live Kalshi balance for ROI denominator...")
    STARTING_BANKROLL = fetch_kalshi_balance()

    trade_rows = []
    for (src, row, row_date) in in_window:
        outcome_raw = str(row.get(out_col, "")).strip().upper() if out_col else ""
        pnl_raw     = row.get(pnl_col, "0") if pnl_col else "0"

        try:
            pnl_val = float(str(pnl_raw).replace("$", "").replace(",", ""))
        except ValueError:
            pnl_val = 0.0

        if "WIN" in outcome_raw or outcome_raw == "W":
            wins += 1
        elif "LOSS" in outcome_raw or outcome_raw in ("L", "LOSE"):
            losses += 1
        elif "MANUAL" in outcome_raw:
            manual_exits += 1

        total_pnl += pnl_val
        trade_rows.append((row_date, row.get(tkr_col, "N/A") if tkr_col else "N/A",
                           outcome_raw, pnl_val, row.get(ev_col, "N/A") if ev_col else "N/A"))

    decided = wins + losses
    win_rate = (wins / decided * 100) if decided > 0 else 0.0
    roi      = (total_pnl / STARTING_BANKROLL * 100)

    print(f"  {'Total Trades Placed':<30} {total_trades:>6}")
    print(f"  {'Wins':<30} {wins:>6}")
    print(f"  {'Losses':<30} {losses:>6}")
    print(f"  {'Manual Exits (excluded)':<30} {manual_exits:>6}")
    print(f"  {'Win Rate':<30} {win_rate:>5.1f}%")
    print(f"  {'Total PnL':<30} ${total_pnl:>+8.2f}")
    print(f"  {'Starting Bankroll (Kalshi)':<30} ${STARTING_BANKROLL:>8,.2f}")
    print(f"  {'ROI (vs live balance)':<30} {roi:>+5.2f}%")

    print()
    print("  ── Individual Trades ─────────────────────────────────────────")
    print(f"  {'Date':<12} {'Ticker':<28} {'Outcome':<12} {'PnL':>8}  {'EV':>8}")
    print(f"  {'-'*68}")
    for (d, tkr, out, pnl, ev) in sorted(trade_rows, key=lambda x: x[0]):
        ev_str = f"{float(ev):.4f}" if ev not in ("N/A", "", None) else "N/A"
        try:
            ev_str = f"{float(ev):.4f}"
        except (ValueError, TypeError):
            ev_str = str(ev)
        print(f"  {str(d):<12} {str(tkr):<28} {out:<12} ${pnl:>+7.2f}  {ev_str:>8}")

    divider()


# ─────────────────────────────────────────────────────────────────────────────
# GOAL 2 — FORENSIC DIAGNOSTIC FOR APRIL 28TH
# ─────────────────────────────────────────────────────────────────────────────

def analyze_log():
    section(f"GOAL 2: FORENSIC DIAGNOSTIC — {FORENSIC_DATE} (April 28th)")

    log_file = find_file(LOG_CANDIDATES)
    if not log_file:
        # Last resort: grab the most recently modified .log or .out file
        candidates = glob.glob("*.log") + glob.glob("*.out")
        if candidates:
            log_file = max(candidates, key=os.path.getmtime)
            print(f"  [INFO] Auto-detected log file: {log_file}")
        else:
            print("  [ERROR] No log file found.")
            print("  Checked:", ", ".join(LOG_CANDIDATES))
            print()
            print("  If your bot runs via nohup, the log is usually 'nohup.out'.")
            print("  If you use a systemd service, run: journalctl -u your-service-name --since '2026-04-28'")
            divider()
            return
    else:
        print(f"  [INFO] Reading log file: {log_file}")

    # ── Build bulletproof multi-format date regex for April 28th 2026 ──────────
    # Covers every format Python's logging module and common log handlers produce:
    #   ISO     : 2026-04-28  (logging.basicConfig default)
    #   US slash: 04/28/2026  (strftime %m/%d/%Y)
    #   EU slash: 28/04/2026  (strftime %d/%m/%Y)
    #   Apache  : 28/Apr/2026 (CLF format)
    #   Verbose : Apr 28 2026 | April 28 2026 | Apr 28, 2026
    #   Compact : 20260428
    FORENSIC_YEAR  = FORENSIC_DATE.year    # 2026
    FORENSIC_MONTH = FORENSIC_DATE.month   # 4
    FORENSIC_DAY   = FORENSIC_DATE.day     # 28
    MM  = f"{FORENSIC_MONTH:02d}"          # "04"
    DD  = f"{FORENSIC_DAY:02d}"            # "28"
    YY  = str(FORENSIC_YEAR)              # "2026"
    MON_SHORT = FORENSIC_DATE.strftime("%b")   # "Apr"
    MON_LONG  = FORENSIC_DATE.strftime("%B")   # "April"

    FORENSIC_PATTERNS = re.compile(
        r"(?:"
        rf"{YY}-{MM}-{DD}"             # 2026-04-28
        rf"| {MM}/{DD}/{YY}"           # 04/28/2026
        rf"| {DD}/{MM}/{YY}"           # 28/04/2026
        rf"| {DD}/{MON_SHORT}/{YY}"    # 28/Apr/2026
        rf"| {MON_SHORT}\s+{DD}\s*[,]?\s*{YY}"  # Apr 28 2026 | Apr 28, 2026
        rf"| {MON_LONG}\s+{DD}\s*[,]?\s*{YY}"   # April 28 2026 | April 28, 2026
        rf"| {YY}{MM}{DD}"             # 20260428
        r")",
        re.IGNORECASE,
    )

    print(f"  [INFO] Date patterns checked: ISO, US/EU slash, Apache CLF,"
          f" verbose month, compact (7 variants)")

    # Collect all lines from the forensic date
    lines_on_date = []
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if FORENSIC_PATTERNS.search(line):
                    lines_on_date.append(line.rstrip())
                # Also capture continuation lines of a multiline Traceback
                # that immediately follow a matched (date-stamped) line
                elif lines_on_date and (line.startswith(" ") or line.startswith("\t")):
                    lines_on_date.append(line.rstrip())
    except Exception as e:
        print(f"  [ERROR] Could not read {log_file}: {e}")
        divider()
        return

    print(f"  Total log lines found on {FORENSIC_DATE}: {len(lines_on_date)}")
    print()

    if not lines_on_date:
        print("  ⚠️  FINDING: ZERO log lines found for April 28th.")
        print()
        print("  Possible causes:")
        print("   1. The bot process crashed/was killed BEFORE April 28th")
        print("      and was never restarted.")
        print("   2. The bot is logging to a DIFFERENT file or stdout only.")
        print("   3. The VM itself was powered off on April 28th.")
        print()
        print("  Recommended next steps:")
        print("   → Run:  ps aux | grep nba_hybrid_master")
        print("     to check if the process is currently alive.")
        print("   → Run:  last reboot")
        print("     to check if the VM rebooted around April 28th.")
        print("   → Run:  journalctl --since '2026-04-28' --until '2026-04-29' | head -100")
        print("     to search the system journal.")
        divider()
        return

    # ── API Health Check ──────────────────────────────────────────────────────
    print("  ── 2a. API HEALTH CHECK ──────────────────────────────────────")
    errors_found   = []
    api_ok_lines   = []

    for line in lines_on_date:
        for pat in ERROR_PATTERNS:
            if pat in line:
                errors_found.append(line)
                break
        for pat in API_SUCCESS_PATTERNS:
            if pat in line:
                api_ok_lines.append(line)
                break

    if errors_found:
        print(f"\n  🔴 ERRORS / EXCEPTIONS DETECTED ({len(errors_found)} line(s)):")
        print()
        for i, line in enumerate(errors_found[:20], 1):   # cap at 20 to avoid spam
            print(f"  [{i:02d}] {line}")
        if len(errors_found) > 20:
            print(f"  ... and {len(errors_found) - 20} more (check raw log).")
    else:
        print("\n  ✅ No errors, exceptions, or HTTP failure codes detected.")

    if api_ok_lines:
        print(f"\n  ✅ API SUCCESS SIGNALS DETECTED ({len(api_ok_lines)} line(s)):")
        for line in api_ok_lines[:10]:
            print(f"     {line}")
        if len(api_ok_lines) > 10:
            print(f"     ... and {len(api_ok_lines) - 10} more.")
    else:
        print("\n  ⚠️  No API success signals found. Bot may not have reached the API call.")

    print()

    # ── Algorithmic Health Check ──────────────────────────────────────────────
    print("  ── 2b. ALGORITHMIC HEALTH CHECK (EV Decisions) ───────────────")
    ev_lines = []
    for line in lines_on_date:
        for pat in EV_PATTERNS:
            if pat in line:
                ev_lines.append(line)
                break

    if ev_lines:
        print(f"\n  ✅ EV CALCULATION LINES FOUND ({len(ev_lines)} entries).")
        print("  This confirms the bot reached the decision engine on April 28th.")
        print("  If no trades were placed, the EV was below the required threshold.\n")

        # Extract numeric EV values for a quick stats summary
        ev_values = []
        for line in ev_lines:
            nums = re.findall(r"[-+]?\d*\.?\d+", line)
            for n in nums:
                try:
                    val = float(n)
                    if -1.0 < val < 1.0 and val != 0.0:   # plausible EV range
                        ev_values.append(val)
                        break
                except ValueError:
                    pass

        if ev_values:
            print(f"  EV Stats on April 28th:")
            print(f"    Games evaluated : {len(ev_values)}")
            print(f"    Max EV found    : {max(ev_values):+.4f}")
            print(f"    Min EV found    : {min(ev_values):+.4f}")
            print(f"    Mean EV         : {sum(ev_values)/len(ev_values):+.4f}")
            positive_ev = sum(1 for v in ev_values if v > 0)
            print(f"    Positive EV rows: {positive_ev} / {len(ev_values)}")
            print()

        print("  ── EV Decision Log (all lines) ─────────────────────────────")
        for line in ev_lines:
            print(f"     {line}")
    else:
        print("\n  ⚠️  NO EV calculation lines found on April 28th.")
        print("  This suggests the bot either:")
        print("   (a) Crashed during the API call before reaching the decision engine, OR")
        print("   (b) The log format does not contain 'EV' or threshold keywords.")
        print()
        print("  Check the raw log with:")
        print(f"    grep '2026-04-28' {log_file} | head -60")

    print()

    # ── Raw line dump (last resort context) ──────────────────────────────────
    print("  ── 2c. FULL ACTIVITY TIMELINE (all April 28th lines) ─────────")
    print(f"  Showing all {len(lines_on_date)} lines. Scroll up for error detail.\n")
    for line in lines_on_date:
        print(f"     {line}")

    divider()


# ─────────────────────────────────────────────────────────────────────────────
# SCP INSTRUCTIONS
# ─────────────────────────────────────────────────────────────────────────────

def print_scp_instructions():
    section("SCP PULL COMMANDS — Copy Logs to Local Laptop")
    print("""
  Run these commands in PowerShell ON YOUR LOCAL LAPTOP (not on the VM).
  Replace [VM_NAME] and [ZONE] with your actual instance details.
  Your VM details:  instance=nba-trading-bot  zone=us-central1-f

  ── Pull the bot log ──────────────────────────────────────────────────────
  gcloud compute scp nba-trading-bot:~/ULTIMATE_NBA_BOT_DEPLOYMENT/nohup.out .\\nohup_apr28.out --zone us-central1-f

  ── Pull all CSVs (ledger + forensic logs) ────────────────────────────────
  gcloud compute scp "nba-trading-bot:~/ULTIMATE_NBA_BOT_DEPLOYMENT/*.csv" .\\ --zone us-central1-f

  ── Pull EVERYTHING from the bot folder ───────────────────────────────────
  gcloud compute scp --recurse nba-trading-bot:~/ULTIMATE_NBA_BOT_DEPLOYMENT .\\ --zone us-central1-f

  ── Quick SSH one-liner (grep April 28th directly) ────────────────────────
  gcloud compute ssh nba-trading-bot --zone us-central1-f --command "grep '2026-04-28' ~/ULTIMATE_NBA_BOT_DEPLOYMENT/nohup.out | tail -100"

  ── Check if the bot process is currently running ─────────────────────────
  gcloud compute ssh nba-trading-bot --zone us-central1-f --command "ps aux | grep nba_hybrid_master"

  ── Check if the VM rebooted around April 28th ────────────────────────────
  gcloud compute ssh nba-trading-bot --zone us-central1-f --command "last reboot | head -10"
""")
    divider()


# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

def main():
    print()
    divider("=")
    print("  NBA HYBRID BOT — VM DIAGNOSTIC REPORT")
    print(f"  Generated : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  Directory : {os.getcwd()}")
    divider("=")
    print()

    analyze_ledger()
    print()
    analyze_log()
    print()
    print_scp_instructions()

    print("""
  VERDICT GUIDE
  ─────────────
  ✅ API OK + EV lines found + no errors
     → VALID DECISION: The bot ran correctly. No +EV opportunities existed
       on April 28th. Markets were priced efficiently against our model.

  🔴 Errors / Traceback found
     → SILENT FAILURE: Fix the error (check token expiry, 403 auth,
       network timeout) then redeploy and restart the bot.

  ⚠️  Zero log lines for April 28th
     → PROCESS CRASH: The bot was not running. Check if nohup died after
       a VM reboot. Restart with:
       nohup python nba_hybrid_master.py >> nohup.out 2>&1 &
""")
    divider("=")


if __name__ == "__main__":
    main()
