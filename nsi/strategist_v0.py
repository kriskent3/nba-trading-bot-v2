"""Strategist v0 — rule-based execution gates (no RL)."""

from __future__ import annotations

from datetime import datetime, timezone

from nsi import config


def evaluate_directive(
    ai_prob: float,
    market_implied_prob: float,
    conviction: float,
    edge_net_fees: float,
    safety_flag: str = "PROCEED",
    current_exposure: float = 0.0,
    limit_price_cents: int | None = None,
) -> dict[str, Any]:
    if safety_flag != "PROCEED":
        return {
            "action": "HOLD", 
            "safety_flag": safety_flag, 
            "target_stake_usd": 0.0,
            "abort_reason": f"SAFETY_{safety_flag}"
        }

    if edge_net_fees < config.EDGE_MIN:
        return {
            "action": "HOLD", 
            "safety_flag": "ABORT", 
            "target_stake_usd": 0.0, 
            "abort_reason": "EDGE_BELOW_MIN"
        }

    fee_floor = config.KALSHI_FEE_BPS / 10000.0
    stat_gap = abs(ai_prob - market_implied_prob)
    if stat_gap < fee_floor:
        return {
            "action": "HOLD", 
            "safety_flag": "ABORT", 
            "target_stake_usd": 0.0, 
            "abort_reason": "NOISE_BELOW_FEE_FLOOR"
        }

    if conviction < 0.35:
        return {"action": "HOLD", "safety_flag": "PROCEED", "target_stake_usd": 0.0}

    action = "HOLD"
    if ai_prob > market_implied_prob:
        action = "BUY"
    elif ai_prob < market_implied_prob:
        action = "SELL"

    stake = min(50.0, max(0.0, edge_net_fees * 500.0 * conviction))
    out_safety = "PROCEED"
    
    if current_exposure >= config.EVENT_EXPOSURE_SIZE_DOWN_USD:
        stake *= config.SIZE_DOWN_FACTOR
        out_safety = "SIZE_DOWN"
    
    # If we are in LIQUIDITY_ONLY mode, we might not want to increase stake, but we could still allow exits
    # if action is SELL and user wants to reduce.
    
    return {
        "action": action,
        "safety_flag": out_safety,
        "target_stake_usd": round(stake, 2),
        "limit_price_cents": limit_price_cents,
        "reduce_only": False # Default
    }


def _parse_utc(ts: str) -> datetime:
    return datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00")).astimezone(timezone.utc)


def is_payload_stale(payload: dict, now: datetime | None = None) -> bool:
    timing = payload.get("timing", {})
    ttl = int(timing.get("payload_ttl_sec", config.PAYLOAD_TTL_SEC))
    quote_as_of = timing.get("quote_as_of_utc") or payload.get("payload_metadata", {}).get("timestamp_utc")
    if not quote_as_of:
        return True
    now = now or datetime.now(timezone.utc)
    return (now - _parse_utc(quote_as_of)).total_seconds() > ttl


def strategist_fair_prob(payload: dict) -> float:
    """Fair probability used for BUY/HOLD/SELL — prefer calibrated / pricing fair over raw ai_prob."""
    core = payload.get("intelligence_signal", {}).get("core_prediction", {})
    pricing = payload.get("pricing", {})
    for key in ("calibrated_prob", "fair_prob"):
        val = core.get(key) if key in core else pricing.get(key)
        if val is not None:
            return float(val)
    return float(core.get("ai_prob", 0.5))


def apply_strategist(payload: dict, kalshi_client=None) -> dict:
    """Re-evaluate gates; set abort_reason on execution_directive when stale."""
    if is_payload_stale(payload):
        directive = payload.setdefault("execution_directive", {})
        risk = directive.setdefault("risk_mitigation", {})
        risk["safety_flag"] = "ABORT"
        directive["action"] = "HOLD"
        directive["abort_reason"] = "STALE_PAYLOAD"
        return payload

    pricing = payload.get("pricing", {})
    core = payload.get("intelligence_signal", {}).get("core_prediction", {})
    fair_prob = strategist_fair_prob(payload)
    portfolio_ctx = dict(payload.get("portfolio_context") or {})
    if kalshi_client is not None:
        from nsi.portfolio_manager import get_event_id, get_portfolio_context

        event_id = payload.get("contract", {}).get("event_id") or get_event_id(
            payload.get("market_context", {}).get("ticker", "")
        )
        portfolio_ctx = get_portfolio_context(event_id, kalshi_client)
        payload["portfolio_context"] = portfolio_ctx
    current_exposure = float(portfolio_ctx.get("event_exposure_usd", 0.0))
    directive = evaluate_directive(
        fair_prob,
        float(pricing.get("market_implied_prob", 0.5)),
        float(core.get("conviction_score", 0.0)),
        float(pricing.get("edge_net_fees", 0.0)),
        current_exposure=current_exposure,
    )
    payload["execution_directive"] = {
        "action": directive["action"],
        "target_stake_usd": directive["target_stake_usd"],
        "max_slippage_bps": payload.get("execution_directive", {}).get("max_slippage_bps", 800),
        "entry_mode": "LIMIT",
        "limit_price_cents": directive.get("limit_price_cents"),
        "reduce_only": directive.get("reduce_only", False),
        "risk_mitigation": {
            "stop_loss_logic": "portfolio_max_loss",
            "safety_flag": directive["safety_flag"],
        },
    }
    if directive.get("abort_reason"):
        payload["execution_directive"]["abort_reason"] = directive["abort_reason"]
    return payload
