"""NSI scan cycle — markets → payload → hybrid strategy (mock-safe)."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from nsi import config
from nsi.feature_state import FeatureState
from nsi.payload_adapter import payload_to_game_data
from nsi.payload_builder import build_payload
from nsi.statistical_observer import predict_cover_prob


def _parse_team_from_ticker(ticker: str) -> str:
    from nsi.payload_builder import _team_code_from_ticker

    code = _team_code_from_ticker(ticker)
    parts = ticker.upper().split("-")
    for part in reversed(parts):
        letters = "".join(c for c in part if c.isalpha())
        if len(letters) == 3 and letters.isalpha():
            return letters
    return code or "UNK"


def _market_type_from_ticker(ticker: str) -> str:
    upper = ticker.upper()
    if "SPREAD" in upper or "BSPREAD" in upper:
        return "SPREAD"
    return "ML"


def _price_cents_from_market(market: dict[str, Any]) -> int:
    for key in ("yes_ask", "last_price", "yes_bid"):
        val = market.get(key)
        if val is not None:
            try:
                return int(float(val))
            except (TypeError, ValueError):
                pass
    return 50


def fetch_open_nba_markets(kalshi_client, limit: int = 50) -> list[dict[str, Any]]:
    if getattr(kalshi_client, "mock_mode", True):
        return []
    try:
        if hasattr(kalshi_client, "get_open_nba_markets"):
            return kalshi_client.get_open_nba_markets(limit=limit)
    except Exception as exc:
        print(f"[NSI] Market fetch failed: {exc}", flush=True)
    return []


def _mock_markets() -> list[dict[str, Any]]:
    date_tag = datetime.now().strftime("%y%b%d").upper()
    return [
        {"ticker": f"KXNBA-{date_tag}ATLNYK-ATL-ML", "yes_ask": 45},
        {"ticker": f"KXNBA-{date_tag}BOSPHI-BOS-SPREAD-8", "yes_ask": 52},
    ]


def run_nsi_scan_cycle(
    kalshi_client,
    execute_strategy,
    balance: float,
    *,
    mock_only: bool | None = None,
    memory=None,
    is_game_traded_fn=None,
    mark_traded_fn=None,
) -> int:
    """
    Build payloads for open NBA markets and evaluate via execute_hybrid_strategy.
    Returns count of payloads processed. Does not place live orders when mock_only.
    """
    if not config.NSI_ENABLED:
        return 0

    mock_only = config.NSI_MOCK_MODE if mock_only is None else mock_only
    feature_state = FeatureState()
    processed = 0

    try:
        markets = fetch_open_nba_markets(kalshi_client)
        if not markets:
            markets = _mock_markets()
            print("[NSI] Using mock market list (no Kalshi markets or mock_mode).", flush=True)

        for market in markets:
            ticker = str(market.get("ticker", ""))
            if not ticker:
                continue
            if is_game_traded_fn and memory is not None and is_game_traded_fn(ticker, memory):
                continue

            market_type = _market_type_from_ticker(ticker)
            team = _parse_team_from_ticker(ticker)
            strike = None
            if market_type == "SPREAD":
                match = re.search(r"-(\d+(?:\.\d+)?)$", ticker)
                if match:
                    strike = float(match.group(1))

            features = feature_state.get_features(team, spread=strike)
            stat_prob = predict_cover_prob(features)
            price_cents = _price_cents_from_market(market)

            payload = build_payload(
                ticker=ticker,
                market_type=market_type,
                price_cents=price_cents,
                statistical_prob=stat_prob,
                strike=strike,
                feature_as_of_utc=feature_state.feature_as_of_utc(team),
            )
            pid = payload.get("lineage", {}).get("payload_id", "?")
            feat_as_of = payload.get("lineage", {}).get("feature_as_of_utc", "?")
            print(
                f"[NSI] payload_id={pid} feature_as_of_utc={feat_as_of} "
                f"ticker={ticker} edge={payload.get('pricing', {}).get('edge_net_fees', 0):.4f}",
                flush=True,
            )
            from nsi.payload_adapter import should_execute

            if not should_execute(payload):
                reason = payload.get("execution_directive", {}).get("abort_reason", "GATED")
                print(f"[NSI] HOLD {ticker}: {reason}", flush=True)
                continue
            game_data = payload_to_game_data(payload)
            decision, error = execute_strategy(game_data, balance, market_type=market_type)

            processed += 1
            summary = {
                "ticker": ticker,
                "market_type": market_type,
                "stat_prob": round(stat_prob, 4),
                "ai_prob": round(game_data["ai_prob"], 4),
                "action": payload["execution_directive"]["action"],
                "mock_only": mock_only,
                "decision": decision["Type"] if decision else None,
                "error": error,
            }
            print(f"[NSI] payload={json.dumps(summary)}", flush=True)

            if decision and not mock_only and mark_traded_fn and memory is not None:
                mark_traded_fn(ticker, memory)
    finally:
        feature_state.close()

    return processed
