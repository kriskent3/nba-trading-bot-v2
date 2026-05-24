"""Show per-team features in SQLite and XGBoost P(cover) — find duplicate scoring."""

from __future__ import annotations

import os
import sqlite3
import sys

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, _REPO)

from nsi import config
from nsi.statistical_observer import predict_cover_prob

TEAMS = (
    "SAS", "OKC", "NYK", "CLE", "LAL", "BOS", "GSW", "MIA",
    "DEN", "PHI", "PHX", "DAL", "HOU", "MIN", "ATL",
)


def main() -> None:
    print("Python:", sys.executable)
    print("FEATURE_STATE_DB:", config.FEATURE_STATE_DB)
    print("MODEL_PATH:", config.MODEL_PATH)
    print()

    conn = sqlite3.connect(str(config.FEATURE_STATE_DB))
    conn.row_factory = sqlite3.Row
    n = conn.execute("SELECT COUNT(*) FROM team_features").fetchone()[0]
    print(f"Teams in DB: {n}")
    print()

    missing = []
    rows = {}
    for team in TEAMS:
        r = conn.execute("SELECT * FROM team_features WHERE team_key = ?", (team,)).fetchone()
        if not r:
            missing.append(team)
            feats = {k: config.DEFAULT_FEATURE_VALUES[k] for k in config.STATISTICAL_FEATURES}
        else:
            feats = {k: r[k] for k in config.STATISTICAL_FEATURES}
        rows[team] = feats
        prob = predict_cover_prob(feats)
        print(f"{team}: P(cover)={prob:.4f}  in_db={r is not None}  PTS_L5={feats['Team_Avg_PTS_L5']}")

    conn.close()
    if missing:
        print()
        print("MISSING from DB (using defaults — often causes identical probs):", ", ".join(missing))
        print("Run: scripts\\refresh_feature_state.py")


if __name__ == "__main__":
    main()
