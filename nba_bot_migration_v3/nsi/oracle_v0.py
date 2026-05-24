"""Oracle v0 — weighted ensemble of observer probabilities."""

from __future__ import annotations

from typing import Any

STAT_WEIGHT = 0.85
CTX_WEIGHT = 0.10
MOM_WEIGHT = 0.05


def combine_observers(
    statistical_prob: float,
    contextual_prob: float | None = None,
    momentum_prob: float | None = None,
) -> dict[str, Any]:
    ctx = statistical_prob if contextual_prob is None else float(contextual_prob)
    mom = statistical_prob if momentum_prob is None else float(momentum_prob)
    ai_prob = (
        STAT_WEIGHT * float(statistical_prob)
        + CTX_WEIGHT * ctx
        + MOM_WEIGHT * mom
    )
    ai_prob = max(0.01, min(0.99, ai_prob))
    spread = max(abs(statistical_prob - ai_prob), abs(ctx - ai_prob))
    conviction = max(0.0, min(1.0, 1.0 - spread * 2.0))
    return {
        "ai_prob": ai_prob,
        "conviction_score": conviction,
        "statistical_observer_prob": float(statistical_prob),
        "contextual_transformer_prob": ctx if contextual_prob is not None else None,
        "momentum_observer_prob": mom if momentum_prob is not None else None,
    }
