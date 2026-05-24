"""Map Intelligence Payload → execute_hybrid_strategy game_data (NSI-005)."""

from __future__ import annotations

from datetime import datetime, timezone

from nsi import config


def is_payload_stale(payload: dict, now: datetime | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    timing = payload.get("timing", {})
    quote = timing.get("quote_as_of_utc")
    ttl = int(timing.get("payload_ttl_sec", config.PAYLOAD_TTL_SEC))
    if not quote:
        return False
    try:
        as_of = datetime.fromisoformat(str(quote).replace("Z", "+00:00"))
        age = (now - as_of).total_seconds()
        return age > ttl
    except (TypeError, ValueError):
        return False


def payload_to_game_data(payload: dict) -> dict:
    """
    Convert v1.1 payload to legacy game_data dict for execute_hybrid_strategy.

    SPREAD markets set statistical_observer_prob from ensemble (NSI-007).
    """
    mc = payload["market_context"]
    core = payload["intelligence_signal"]["core_prediction"]
    breakdown = payload["intelligence_signal"]["ensemble_breakdown"]
    market_type = mc.get("market_type", "ML").upper()

    pricing = payload.get("pricing", {})
    fair_prob = float(
        core.get("calibrated_prob")
        or pricing.get("fair_prob")
        or core.get("ai_prob", 0.5)
    )
    game_data = {
        "ticker": mc["ticker"],
        "price": int(mc["current_price"]),
        "ai_prob": fair_prob,
        "type": market_type,
        "payload_id": payload.get("lineage", {}).get("payload_id"),
        "edge_net_fees": float(payload.get("pricing", {}).get("edge_net_fees", 0.0)),
    }
    if market_type == "SPREAD":
        stat = float(breakdown["statistical_observer_prob"])
        game_data["statistical_observer_prob"] = stat
        game_data["spread_prob"] = stat
    return game_data


def should_execute(payload: dict) -> bool:
    """True if strategist approved and payload is fresh."""
    if is_payload_stale(payload):
        return False
    risk = payload.get("execution_directive", {}).get("risk_mitigation", {})
    if risk.get("safety_flag") not in ("PROCEED", "SIZE_DOWN"):
        return False
    if payload.get("execution_directive", {}).get("action") != "BUY":
        return False
    return True
