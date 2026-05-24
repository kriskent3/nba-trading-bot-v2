"""Run a single NSI payload scan (paper by default) and exit."""

from __future__ import annotations

import os
import sys

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _REPO)

from dotenv import load_dotenv

load_dotenv(os.path.join(_REPO, ".env"))

from kalshi_connector import KalshiClient
from nba_hybrid_master import load_memory, run_nsi_payload_scan
from odds_scout import OddsScout


def main() -> None:
    print("Python:", sys.executable)
    print("NSI_PAPER_MODE:", os.getenv("NSI_PAPER_MODE", "1"))
    print("NSI_MOCK_MODE:", os.getenv("NSI_MOCK_MODE", "0"))
    kalshi = KalshiClient()
    scout = OddsScout()
    memory = load_memory()
    balance = kalshi.get_available_cash()
    print(f"Balance (cash): {balance:.2f}")
    run_nsi_payload_scan(kalshi, scout, memory, balance)
    print("Smoke scan complete.")


if __name__ == "__main__":
    main()
