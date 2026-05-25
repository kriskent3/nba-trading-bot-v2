import requests
import json
import time
import sys
import os
import math
import pytz
import csv
import re
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv


def _normal_cdf(x, mu=0.0, sigma=1.0):
    z = (x - mu) / sigma
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))

# --- TIMEZONE CONFIG ---
CENTRAL_TZ = pytz.timezone('US/Central')
EASTERN_TZ = pytz.timezone('US/Eastern')

# --- CONFIG ---
TRADE_WINDOW_MIN_BEFORE_TIP = timedelta(minutes=5)
TRADE_WINDOW_MAX_BEFORE_TIP = timedelta(minutes=30)
MAX_SCAN_SLEEP_SECONDS = 300
ACTIVE_WINDOW_START_HOUR = 17
ACTIVE_WINDOW_END_HOUR = 22
ACTIVE_WINDOW_SLEEP_SECONDS = 600
OFF_HOURS_SLEEP_SECONDS = 10    # [LIVE TEST MODE] Forced fast-scan

_BOT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_BOT_DIR, '.env'))

DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")
MEMORY_FILE    = os.path.join(_BOT_DIR, "trade_memory.json")
FORENSIC_V2    = os.path.join(_BOT_DIR, "nba_forensic_v2.csv")
SEGREGATED_LEDGER_FILE = os.path.join(_BOT_DIR, "NBA_KALSHI_BETS.csv")

from kalshi_connector import KalshiClient
from odds_scout import OddsScout

def parse_api_start_utc(commence_time):
    if not commence_time:
        raise ValueError("Missing commence_time")
    normalized = str(commence_time).strip().replace('Z', '+00:00')
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)

def get_today_str():
    return datetime.now(CENTRAL_TZ).strftime('%Y-%m-%d')

def get_event_id(ticker):
    parts = ticker.split('-')
    return parts[1] if len(parts) >= 2 else "UNKNOWN"

def is_event_today(ticker):
    parts = ticker.split('-')
    if len(parts) < 2: return False
    date_str = parts[1][:7]
    try:
        event_date = datetime.strptime(date_str, "%y%b%d").date()
        return event_date == datetime.now(CENTRAL_TZ).date()
    except Exception: return False

def log_to_segregated_ledger(ticker, bet_type, status, reasoning, entry_odds, price, stake, ev, current_balance=0.0):
    import re
    import os
    import csv
    from datetime import datetime
    
    timestamp = datetime.now(CENTRAL_TZ).strftime("%Y-%m-%d %I:%M:%S %p")
    point_diff = 'N/A'
    if 'SPREAD' in bet_type:
        match = re.search(r'-(\d+)$', ticker)
        if match: point_diff = match.group(1)
            
    row = [
        timestamp, ticker, bet_type, status, point_diff, reasoning,
        f"{entry_odds:.2f}", f"{price:.2f}", f"{stake:.2f}", f"{ev:.4f}",
        f"{current_balance:.2f}", "0.00", "0.00"
    ]
    
    file_exists = os.path.isfile(SEGREGATED_LEDGER_FILE)
    with open(SEGREGATED_LEDGER_FILE, 'a', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Timestamp", "Ticker", "Bet_Type", "Status", "Point_Diff", "Reasoning", "Entry_Odds", "Price", "Stake", "EV", "Prior_Account_Value", "Post_Account_Value", "Account_Delta"])
        writer.writerow(row)
    print(f"[SEGREGATED LEDGER] Logged {status} trade -> {SEGREGATED_LEDGER_FILE}")

def log_to_ledger(ticker, engine_type, ev, price, stake):
    timestamp = datetime.now(CENTRAL_TZ).strftime("%Y-%m-%d %I:%M:%S %p")
    row = [timestamp, ticker, engine_type, f"{ev:.4f}", f"{price:.2f}", f"{stake:.2f}"]
    file_exists = os.path.isfile(FORENSIC_V2)
    with open(FORENSIC_V2, 'a', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Timestamp", "Ticker", "Engine", "EV", "Price", "Stake"])
        writer.writerow(row)

def log_intent_v2(ticker, engine_type, win_prob, price_d, contracts, stake_usd, order_id=""):
    ts_utc = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    row = [ts_utc, ticker, engine_type, f"{win_prob:.4f}", f"{price_d:.4f}", str(contracts), f"{stake_usd:.4f}", str(order_id), "PENDING"]
    file_exists = os.path.isfile(FORENSIC_V2)
    with open(FORENSIC_V2, 'a', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Timestamp_UTC", "Ticker", "Engine", "Win_Prob", "Price", "Contracts", "Stake_USD", "Order_ID", "Status"])
        writer.writerow(row)

def reconcile_open_positions(kalshi_client):
    if not os.path.isfile(FORENSIC_V2): return
    try:
        response = kalshi_client.get_positions()
        if not response or "market_positions" not in response: return
        open_tickers = {pos.get("ticker") for pos in response.get("market_positions", []) if pos.get("total_cost", 0) != 0 or pos.get("resting_orders_count", 0) > 0}
        df = pd.read_csv(FORENSIC_V2)
        if "Outcome" not in df.columns: df["Outcome"] = "PENDING"
        changed = 0
        for idx, row in df.iterrows():
            if str(row.get("Outcome", "")).strip().upper() == "PENDING":
                if str(row.get("Ticker", "")).strip() not in open_tickers:
                    df.at[idx, "Outcome"] = "MANUAL_EXIT"
                    changed += 1
        if changed > 0:
            df.to_csv(FORENSIC_V2, index=False)
            print(f"[RECONCILE] Stamped {changed} positions as MANUAL_EXIT.")
    except Exception as e: print(f"[RECONCILE] Error: {e}")

def prune_memory(memory):
    now = datetime.now(EASTERN_TZ).date()
    keys_to_delete = []
    for key in memory.keys():
        match = re.search(r'(\d{2}[A-Z]{3}\d{2})', key)
        if match:
            try:
                if (now - datetime.strptime(match.group(1), "%y%b%d").date()).days > 2:
                    keys_to_delete.append(key)
            except Exception: pass
    for k in keys_to_delete: del memory[k]
    if keys_to_delete: save_memory(memory)
    return memory

def portfolio_risk_manager(ticker, memory):
    event_id = get_event_id(ticker)
    parts = ticker.split('-')
    if len(parts) < 3: return True
    target_team = "".join([c for c in parts[2] if c.isalpha()])
    event_trades = memory.get(event_id, [])
    for et in event_trades:
        et_parts = et.split('-')
        if len(et_parts) >= 3 and "".join([c for c in et_parts[2] if c.isalpha()]) == target_team:
            return False
    return True

TEAM_MAPPING = {"LAL": "Lakers", "GSW": "Warriors", "BOS": "Celtics", "MIL": "Bucks", "DEN": "Nuggets", "PHI": "76ers", "OKC": "Thunder", "PHX": "Suns", "MIN": "Timberwolves", "DET": "Pistons", "ORL": "Magic", "NYK": "Knicks", "ATL": "Hawks", "MIA": "Heat", "SAC": "Kings"}
TARGET_CODES = list(TEAM_MAPPING.keys())
MAX_SLIPPAGE_TOLERANCE = 0.08 
MIN_EV_ML = 0.10
MIN_EV_SPREAD = 0.10
KELLY_FRACTION_ML = 0.15 
KELLY_FRACTION_SPREAD = 0.10
MAX_STAKE = 50.0
MAX_SPREADS_PER_GAME = 3

def send_discord_alert(message):
    if not DISCORD_WEBHOOK_URL: return
    try:
        requests.post(DISCORD_WEBHOOK_URL, json={"content": message})
    except requests.exceptions.RequestException as e:
        print(f"Error sending Discord alert: {e}", file=sys.stderr)
    except Exception as e:
        print(f"Unexpected error sending Discord alert: {e}", file=sys.stderr)

def load_memory():
    if os.path.exists(MEMORY_FILE):
        try:
            with open(MEMORY_FILE, 'r') as f: return json.load(f)
        except Exception: pass
    return {}

def save_memory(memory_data):
    with open(MEMORY_FILE, 'w') as f:
        json.dump(memory_data, f, indent=4)

def is_game_traded_today(ticker, memory_data):
    event_id = get_event_id(ticker)
    event_trades = memory_data.get(event_id, [])
    if ticker in event_trades: return True
    if "SPREAD" in ticker:
        spread_count = sum(1 for t in event_trades if "SPREAD" in t)
        if spread_count >= MAX_SPREADS_PER_GAME: return True
    return False

def mark_game_as_traded(ticker, memory_data):
    event_id = get_event_id(ticker)
    if event_id not in memory_data: memory_data[event_id] = []
    if ticker not in memory_data[event_id]: memory_data[event_id].append(ticker)
    save_memory(memory_data)

def sync_memory_with_broker(kalshi, memory_data):
    try:
        fills = kalshi.get_fills()
        for f in fills:
            ticker = f.get('ticker', '')
            if "KXNBA" in ticker:
                eid = get_event_id(ticker)
                if eid not in memory_data: memory_data[eid] = []
                if ticker not in memory_data[eid]: memory_data[eid].append(ticker)
        save_memory(memory_data)
    except Exception: pass
    return memory_data

def get_aligned_sleep():
    now = datetime.now(CENTRAL_TZ)
    interval = ACTIVE_WINDOW_SLEEP_SECONDS if ACTIVE_WINDOW_START_HOUR <= now.hour < ACTIVE_WINDOW_END_HOUR else OFF_HOURS_SLEEP_SECONDS
    return (interval - (now.minute * 60 + now.second) % interval), interval

def execute_hybrid_strategy(game_data, balance, market_type="ML"):
    prob = game_data['ai_prob']
    price_m = game_data['price'] / 100
    eff_p = min(price_m + 0.015, 0.99)
    
    # Extract new strategist directives
    directive = game_data.get("execution_directive", {})
    limit_price_cents = game_data.get("limit_price_cents")
    reduce_only = game_data.get("reduce_only", False)

    if market_type == "ML":
        b = (1.0 - eff_p) / eff_p
        ev = (prob * b) - (1 - prob)
        if (price_m - prob) > MAX_SLIPPAGE_TOLERANCE: return None, "Slippage"
        if ev > MIN_EV_ML:
            count = 5
            stake = count * price_m
            return {"Type": "ML", "EV": ev, "Ticker": game_data['ticker'], "Stake": stake, "Count": count, "Price": game_data['price'], "Prob": prob}, None
        return None, "Low EV"
    else:
        sp_prob = game_data.get("spread_prob", game_data.get("statistical_observer_prob"))
        if sp_prob is None:
            exp_m = ((prob * 100) - 50) / 3.3
            sp_prob = 1.0 - _normal_cdf(8.0, exp_m, 12.0)
        else:
            sp_prob = float(sp_prob)
        b = (1.0 - eff_p) / eff_p
        ev = (sp_prob * b) - (1 - sp_prob)
        if (price_m - sp_prob) > MAX_SLIPPAGE_TOLERANCE: return None, "Slippage"
        if ev > MIN_EV_SPREAD:
            f = ((b * sp_prob) - (1 - sp_prob)) / b
            stake = min(balance * f * KELLY_FRACTION_SPREAD, MAX_STAKE)
            
            # Apply strategist-mandated stake/limit overrides
            if directive.get("target_stake_usd"):
                stake = float(directive["target_stake_usd"])
            
            # If reduce_only is True, we might be exiting a position
            # (Logic for actual order reduction would go here in a real implementation)

            return {
                "Type": "SPREAD", 
                "EV": ev, 
                "Ticker": game_data['ticker'], 
                "Stake": stake, 
                "Count": max(int(stake/price_m), 1), 
                "Price": limit_price_cents if limit_price_cents else game_data['price'], 
                "Prob": sp_prob
            }, None
        return None, "Low EV"

def _fetch_open_nba_markets(kalshi, limit=50):
    if kalshi.mock_mode:
        return []
    try:
        if hasattr(kalshi, "get_open_nba_markets"):
            return kalshi.get_open_nba_markets(limit=limit)
    except Exception as e:
        print(f"[NSI] Market fetch failed: {e}", flush=True)
    return []

def _append_paper_payload(payload: dict) -> None:
    log_dir = os.path.join(_BOT_DIR, "nsi", "payload_log")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(
        log_dir,
        f"paper_payloads_{datetime.now(CENTRAL_TZ).strftime('%Y-%m-%d')}.jsonl",
    )
    with open(log_file, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload) + "\n")


def run_nsi_payload_scan(kalshi, scout, memory, balance):
    """NSI-006: payload pipeline → adapter → execute_hybrid_strategy (paper/mock)."""
    try:
        from nsi.config import (
            NSI_LIVE_MAX_CONTRACTS,
            NSI_LIVE_TRADING,
            NSI_MAX_ORDERS_PER_SCAN,
            NSI_PAPER_MODE,
        )
        from nsi.payload_builder import build_payload_from_market
        from nsi.payload_adapter import payload_to_game_data, should_execute
        from nsi.strategist_v0 import apply_strategist
    except ImportError as e:
        print(f"[NSI] Pipeline unavailable: {e}", flush=True)
        return

    markets = _fetch_open_nba_markets(kalshi)
    if not markets and kalshi.mock_mode:
        date_tag = datetime.now(CENTRAL_TZ).strftime("%y%b%d").upper()
        markets = [
            {"ticker": f"KXNBA-{date_tag}ATLNYK-ATL-ML", "yes_bid": 43, "yes_ask": 45},
            {"ticker": f"KXNBA-{date_tag}BOSPHI-BOS-SPREAD-8", "yes_bid": 50, "yes_ask": 52},
        ]

    candidates = []
    for market in markets[:20]:
        try:
            payload = build_payload_from_market(market)
            payload = apply_strategist(payload, kalshi_client=kalshi)

            if NSI_PAPER_MODE:
                _append_paper_payload(payload)

            lineage = payload.get("lineage", {})
            breakdown = payload.get("intelligence_signal", {}).get("ensemble_breakdown", {})
            pricing = payload.get("pricing", {})
            directive = payload.get("execution_directive", {})
            team = lineage.get("team_key", "?")
            stat_p = float(breakdown.get("statistical_observer_prob", 0.0))
            fair_p = float(pricing.get("fair_prob", 0.0))
            mkt_p = float(pricing.get("market_implied_prob", 0.0))
            edge = float(pricing.get("edge_net_fees", 0.0))
            print(
                f"[NSI] team={team} stat_p={stat_p:.4f} fair_p={fair_p:.4f} mkt_p={mkt_p:.4f} "
                f"edge={edge:.4f} action={directive.get('action', '?')} "
                f"ticker={market.get('ticker')} model={lineage.get('model_versions', {}).get('stat', '?')}",
                flush=True,
            )
            if not should_execute(payload):
                reason = directive.get("abort_reason", directive.get("action", "HOLD"))
                print(f"[NSI] SKIP {market.get('ticker')}: {reason}", flush=True)
                continue
            game_data = payload_to_game_data(payload)
            if is_game_traded_today(game_data["ticker"], memory):
                print(f"[NSI] SKIP already traded: {game_data['ticker']}", flush=True)
                continue
            if not portfolio_risk_manager(game_data["ticker"], memory):
                print(f"[NSI] SKIP portfolio cap: {game_data['ticker']}", flush=True)
                continue
            candidates.append((edge, market, payload, game_data))
        except Exception as e:
            print(f"[NSI] Payload error for {market.get('ticker')}: {e}", flush=True)

    candidates.sort(key=lambda item: item[0], reverse=True)
    live_orders_placed = 0
    for edge, market, payload, game_data in candidates:
        mtype = game_data.get("type", "ML")
        decision, error = execute_hybrid_strategy(game_data, balance, market_type=mtype)
        if error:
            print(f"[NSI] REJECT {game_data['ticker']}: {error}", flush=True)
            continue
        print(
            f"[NSI] SIGNAL {decision['Type']} EV={decision['EV']:.4f} "
            f"prob={decision.get('Prob', 0):.4f} edge={edge:.4f} "
            f"paper={NSI_PAPER_MODE} live={NSI_LIVE_TRADING}",
            flush=True,
        )
        if NSI_PAPER_MODE or kalshi.mock_mode:
            continue
        if not NSI_LIVE_TRADING:
            print(
                f"[NSI] LIVE disabled (set NSI_LIVE_TRADING=1 to place orders): "
                f"{game_data['ticker']}",
                flush=True,
            )
            continue
        if live_orders_placed >= NSI_MAX_ORDERS_PER_SCAN:
            print(
                f"[NSI] LIVE cap: already placed {live_orders_placed} order(s) this scan "
                f"(NSI_MAX_ORDERS_PER_SCAN={NSI_MAX_ORDERS_PER_SCAN})",
                flush=True,
            )
            break
        count = min(int(decision.get("Count", 1)), NSI_LIVE_MAX_CONTRACTS)
        order = kalshi.place_order(
            game_data["ticker"],
            side="yes",
            action="buy",
            count=count,
            yes_price=int(decision["Price"]),
        )
        if order:
            live_orders_placed += 1
            mark_game_as_traded(game_data["ticker"], memory)
            print(f"[NSI] LIVE ORDER placed count={count} ticker={game_data['ticker']}", flush=True)
            send_discord_alert(
                f"**LIVE ORDER** {game_data['ticker']} count={count} @ {decision['Price']}c"
            )
        else:
            print(f"[NSI] LIVE ORDER failed for {game_data['ticker']}", flush=True)

def run_bot():
    print('NBA HYBRID MASTER BOT: DUAL-ENGINE ONLINE', flush=True)
    import sys
    print(f' [DEBUG] Python interpreter: {sys.executable}', flush=True)
    try:
        from nsi.config import NSI_REFRESH_FEATURES_ON_START
        if NSI_REFRESH_FEATURES_ON_START:
            from nsi.feature_state import FeatureState
            FeatureState.rebuild_from_csv()
            print(' [DEBUG] NSI feature_state.db rebuilt from CSV', flush=True)
    except Exception as exc:
        print(f' [WARN] Feature refresh skipped: {exc}', flush=True)
    send_discord_alert('🟢 **NBA Alpha Bot: SYSTEM ONLINE**')
    kalshi = KalshiClient()
    scout = OddsScout()
    memory = load_memory()
    memory = sync_memory_with_broker(kalshi, memory)

    while True:
        print(' [DEBUG] --- HEARTBEAT: Entering Loop ---', flush=True)
        try:
            now_et = datetime.now(EASTERN_TZ)
            print(f' [DEBUG] --- HEARTBEAT: Time is {now_et} ---', flush=True)
            print(' [DEBUG] --- HEARTBEAT: Starting Hybrid Market Scan ---', flush=True)
            
            memory = load_memory()
            memory = prune_memory(memory)
            scout.fetch_all_odds()
            
            # --- Pull Account Metrics ---
            cash = kalshi.get_available_cash()
            positions = kalshi.get_position_value()
            total = kalshi.get_total_equity()
            balance = cash  # Keep balance for existing logic compatibility
            
            print(f' [DEBUG] --- Account Status: Cash={cash:.2f}, Positions={positions:.2f}, Total={total:.2f} ---', flush=True)

            run_nsi_payload_scan(kalshi, scout, memory, balance)
            
            print(' [DEBUG] --- Scan Complete. Sleeping... ---', flush=True)
            sleep_time, _ = get_aligned_sleep()
            time.sleep(sleep_time)
        except Exception as e:
            print(f'[ERROR] Critical loop failure: {e}', flush=True)
            time.sleep(60)

if __name__ == '__main__':
    run_bot()