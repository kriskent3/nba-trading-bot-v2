"""Portfolio Management for NSI — aggregating exposure and PnL."""

from __future__ import annotations

import os
import json
from pathlib import Path
from typing import Any

from kalshi_connector import KalshiClient

# Path to the trade memory file used by the main engine
_BOT_DIR = Path(__file__).resolve().parent.parent
TRADE_MEMORY_FILE = _BOT_DIR / "trade_memory.json"

def get_event_id(ticker: str) -> str:
    """Extract event ID from ticker (e.g., KXNBA-26MAY17LALBOS -> 26MAY17LALBOS)."""
    parts = ticker.split("-")
    return parts[1] if len(parts) >= 2 else "UNKNOWN"

def get_portfolio_context(event_id: str, kalshi_client: KalshiClient) -> dict[str, Any]:
    """Aggregates current exposure and PnL for a specific event.
    
    Returns:
        dict: {
            "event_exposure_usd": float,
            "daily_pnl_usd": float,
            "correlation_group": str
        }
    """
    exposure = 0.0
    pnl = 0.0
    
    # 1. Get current positions from Kalshi
    if not kalshi_client.mock_mode:
        try:
            positions_resp = kalshi_client.get_positions()
            if positions_resp and "market_positions" in positions_resp:
                for pos in positions_resp["market_positions"]:
                    ticker = pos.get("ticker", "")
                    if get_event_id(ticker) == event_id:
                        # We use the market value of the position (in dollars)
                        exposure += float(pos.get("value_usd", 0.0))
        except Exception as e:
            print(f"[PORTFOLIO] Error fetching positions: {e}")

    # 2. Load trade memory to potentially calculate PnL or other stats
    try:
        if TRADE_MEMORY_FILE.exists():
            with open(TRADE_MEMORY_FILE, 'r') as f:
                memory = json.load(f)
                # In a real implementation, we would use trade_memory.json to calculate 
                # realized PnL from closed trades. For now, we maintain the placeholder.
                pass
    except Exception as e:
        print(f"[PORTFOLIO] Error reading trade memory: {e}")

    return {
        "event_exposure_usd": round(exposure, 2),
        "daily_pnl_usd": round(pnl, 2),
        "correlation_group": event_id
    }

def get_total_daily_pnl() -> float:
    """Placeholder for global daily PnL."""
    return 0.0
