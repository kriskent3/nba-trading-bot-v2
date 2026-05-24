"""Intelligence Payload v1.1 builder (NSI-004)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from nsi import config
from nsi.feature_state import FeatureState
from nsi.observer_cache import get_observer_data
from nsi.oracle_v0 import combine_observers
from nsi.oracle_v1 import OracleV1
from nsi.statistical_observer import last_load_error, model_available, predict_cover_prob
from nsi.strategist_v0 import evaluate_directive


_ORACLE_V1: OracleV1 | None = None


def _get_oracle() -> OracleV1:
    global _ORACLE_V1
    if _ORACLE_V1 is None:
        _ORACLE_V1 = OracleV1()
    return _ORACLE_V1


def _market_implied_prob(price_cents: int) -> float:
    """Convert price in cents to probability (0-1).
    
    Note: This is a simple conversion. For Kalshi, 
    price_cents / 100.0 is the implied probability.
    """
    return max(0.01, min(0.99, float(price_cents) / 100.0))


def _parse_event_id(ticker: str) -> str:
    parts = ticker.split("-")
    return parts[1] if len(parts) >= 2 else "UNKNOWN"


def _team_code_from_ticker(ticker: str) -> str:
    for part in reversed(ticker.upper().split("-")):
        letters = "".join(c for c in part if c.isalpha())
        if len(letters) == 3 and letters.isalpha():
            return letters
    parts = ticker.split("-")
    if len(parts) >= 3:
        return "".join(c for c in parts[2] if c.isalpha())[:3].upper()
    return ""


def _parse_strike(ticker: str) -> float | None:
    match = re.search(r"-(\d+(?:\.\d+)?)$", ticker)
    return float(match.group(1)) if match else None


def build_payload(
    ticker: str,
    market_type: str,
    price_cents: int | None = None,
    *,
    current_price: int | None = None,
    statistical_prob: float | None = None,
    strike: float | None = None,
    feature_as_of_utc: str | None = None,
    team_key: str | None = None,
    game_start_utc: str | None = None,
    portfolio_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build v1.0 + v1.1 payload; observer prob may be precomputed by pipeline."""
    price = int(current_price if current_price is not None else (price_cents or 50))
    now = datetime.now(timezone.utc)
    quote_as_of = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    event_id = _parse_event_id(ticker)
    team = (team_key or _team_code_from_ticker(ticker)).upper()
    mtype = market_type.upper()
    strike_val = strike if strike is not None else (_parse_strike(ticker) or 0.0)

    features_used: dict[str, float | int] | None = None
    if statistical_prob is None and team:
        fs = FeatureState()
        try:
            features_used = fs.get_features(team, spread=strike_val if mtype == "SPREAD" else None)
            statistical_prob = predict_cover_prob(features_used)
            if feature_as_of_utc is None:
                feature_as_of_utc = fs.feature_as_of_utc(team) or quote_as_of
        finally:
            fs.close()
    stat_prob = float(statistical_prob if statistical_prob is not None else 0.5)
    feature_as_of_utc = feature_as_of_utc or quote_as_of

    ensemble = combine_observers(stat_prob)
    
    # Fetch and incorporate observer cache data (Phase 2)
    ctx_data = get_observer_data("contextual_transformer")
    mom_data = get_observer_data("momentum_observer")
    
    ctx_prob = None
    if ctx_data:
        # Check TTL
        as_of = datetime.fromisoformat(ctx_data["as_of_utc"].replace("Z", "+00:00"))
        if (datetime.now(timezone.utc) - as_of).total_seconds() < config.PAYLOAD_TTL_SEC:
            ctx_prob = float(ctx_data["prob"])
            
    mom_prob = None
    if mom_data:
        # Check TTL
        as_of = datetime.fromisoformat(mom_data["as_of_utc"].replace("Z", "+00:00"))
        if (datetime.now(timezone.utc) - as_of).total_seconds() < config.PAYLOAD_TTL_SEC:
            mom_prob = float(mom_data["prob"])
            
    ensemble = combine_observers(stat_prob, ctx_prob, mom_prob)
    
    raw_fair = float(ensemble["ai_prob"])
    oracle = _get_oracle()
    fair_prob = float(oracle.calibrate(raw_fair))
    market_prob = _market_implied_prob(price)
    fee = config.KALSHI_FEE_BPS / 10000.0
    slippage = float(getattr(config, "EXPECTED_SLIPPAGE", 0.015))
    edge_net = oracle.get_edge(fair_prob, market_prob, fee, slippage)

    directive = evaluate_directive(
        fair_prob,
        market_prob,
        ensemble["conviction_score"],
        edge_net,
    )

    model_tag = "nba_spread_model" if model_available() else f"fallback:{last_load_error()}"
    calibration_version = "iso_kalshi_v1" if oracle.model is not None else "none_v0"

    return {
        "payload_metadata": {
            "version": config.PAYLOAD_VERSION,
            "timestamp_utc": quote_as_of,
            "source_id": config.SOURCE_ID,
            "execution_priority": "NORMAL",
        },
        "contract": {
            "event_id": event_id,
            "series_ticker": ticker.split("-")[0] if "-" in ticker else "KXNBA",
            "side": "YES",
            "strike": strike_val,
            "settlement_rule": "spread_home" if mtype == "SPREAD" else "moneyline",
        },
        "timing": {
            "game_start_utc": game_start_utc or quote_as_of,
            "time_to_expiry_sec": 7200,
            "quote_as_of_utc": quote_as_of,
            "payload_ttl_sec": config.PAYLOAD_TTL_SEC,
        },
        "market_context": {
            "ticker": ticker,
            "market_type": mtype,
            "current_price": price,
            "price_type": "mid",
            "market_liquidity": {
                "bid_depth_usd": 0.0,
                "ask_depth_usd": 0.0,
                "spread_bps": 0,
            },
        },
        "pricing": {
            "market_implied_prob": market_prob,
            "fair_prob": fair_prob,
            "edge_net_fees": edge_net,
            "fee_bps": config.KALSHI_FEE_BPS,
            "reference_lines": [{"source": "kalshi_mid", "prob": market_prob}],
        },
        "uncertainty": {
            "prob_std": 0.04,
            "calibration_version": calibration_version,
        },
        "lineage": {
            "payload_id": str(uuid.uuid4()),
            "correlation_id": None,
            "model_versions": {"stat": model_tag, "ctx": "none"},
            "feature_as_of_utc": feature_as_of_utc,
            "team_key": team,
            "features_used": features_used,
        },
        "portfolio_context": portfolio_context
        or {
            "event_exposure_usd": 0.0,
            "daily_pnl_usd": 0.0,
            "correlation_group": event_id,
        },
        "risk_rules": [
            {"type": "max_loss_usd", "threshold": 25.0, "action": "ABORT"},
        ],
        "intelligence_signal": {
            "core_prediction": {
                "ai_prob": fair_prob,
                "calibrated_prob": fair_prob,
                "conviction_score": ensemble["conviction_score"],
                "edge_over_market": edge_net,
            },
            "ensemble_breakdown": {
                "statistical_observer_prob": ensemble["statistical_observer_prob"],
                "calibrated_observer_prob": fair_prob,
                "contextual_transformer_prob": ensemble.get("contextual_transformer_prob"),
                "momentum_observer_prob": ensemble.get("momentum_observer_prob"),
            },
        },
        "execution_directive": {
            "action": directive["action"],
            "target_stake_usd": directive["target_stake_usd"],
            "max_slippage_bps": 800,
            "entry_mode": "LIMIT",
            "risk_mitigation": {
                "stop_loss_logic": "portfolio_max_loss",
                "safety_flag": directive["safety_flag"],
            },
        },
    }


def build_payload_from_market(
    market: dict[str, Any],
    portfolio_context: dict[str, Any] | None = None,
    price_type: str = "mid",
) -> dict[str, Any]:
    """Build v1.1 payload from Kalshi market data.
    
    Choice of price_type: 'mid', 'bid', 'ask'.
    """
    ticker = str(market.get("ticker", ""))
    yes_bid = int(market.get("yes_bid", 0) or 0)
    yes_ask = int(market.get("yes_ask", 0) or 0)
    last = int(market.get("last_price", 0) or 0)
    
    if price_type == "mid":
        price = (yes_bid + yes_ask) // 2 if yes_bid and yes_ask else (last or yes_bid or yes_ask or 50)
    elif price_type == "bid":
        price = yes_bid
    elif price_type == "ask":
        price = yes_ask
    else:
        raise ValueError(f"Invalid price_type: {price_type}")
        
    mtype = "SPREAD" if "SPREAD" in ticker.upper() or "BSPREAD" in ticker.upper() else "ML"
    return build_payload(
        ticker=ticker,
        market_type=mtype,
        price_cents=price,
        game_start_utc=market.get("expected_expiration_time") or market.get("close_time"),
        portfolio_context=portfolio_context,
    )
