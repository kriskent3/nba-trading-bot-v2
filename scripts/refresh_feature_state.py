"""Rebuild nsi/feature_state.db from NBA_QUANT_LAB engineered_features_data.csv."""

from __future__ import annotations

import os
import sys

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _REPO)

from nsi.feature_state import FeatureState


def main() -> None:
    fs = FeatureState.rebuild_from_csv()
    conn = fs._conn
    n = conn.execute("SELECT COUNT(*) FROM team_features").fetchone()[0]
    print("Seeded teams:", n)
    sample = conn.execute(
        "SELECT team_key, Team_Avg_PTS_L5, H2H_Win_Pct_Last_10 FROM team_features ORDER BY team_key LIMIT 15"
    ).fetchall()
    for row in sample:
        print(" ", dict(row))
    fs.close()
    print("Done. Re-run scripts\\verify_statistical_observer.py")


if __name__ == "__main__":
    main()
