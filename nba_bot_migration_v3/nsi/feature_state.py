"""Incremental feature state for the statistical observer (SQLite + CSV seed)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from nsi import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS team_features (
    team_key TEXT PRIMARY KEY,
    H2H_Win_Pct_Last_10 REAL,
    Top_Scorer_Point_Std_Dev_L5 REAL,
    Rest_Advantage REAL,
    Team_Avg_PTS_L5 REAL,
    Team_Avg_Opp_PTS_L5 REAL,
    Home_Away INTEGER,
    Spread REAL,
    updated_utc TEXT
);
"""


class FeatureState:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path or config.FEATURE_STATE_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(_SCHEMA)
        self._conn.commit()
        self._seed_from_csv_if_empty()

    def close(self) -> None:
        self._conn.close()

    def _seed_from_csv_if_empty(self) -> None:
        row = self._conn.execute("SELECT COUNT(*) AS n FROM team_features").fetchone()
        if row and row["n"] > 0:
            return
        csv_path = config.ENGINEERED_CSV
        if not csv_path.is_file():
            return
        try:
            import pandas as pd
        except ImportError:
            return

        df = pd.read_csv(csv_path, low_memory=False)
        if "team_key" not in df.columns:
            return
        df = df.sort_values("game_date" if "game_date" in df.columns else df.columns[0])
        latest = df.groupby("team_key", as_index=False).tail(1)
        spread_col = "home_close_spread" if "home_close_spread" in latest.columns else "team_close_spread"
        for _, row_data in latest.iterrows():
            team = str(row_data.get("team_key", "")).strip().upper()
            if not team:
                continue
            spread_val = float(row_data.get(spread_col, 0.0) or 0.0)
            home = 1 if str(row_data.get("is_home", "")).lower() in ("true", "1", "home") else 0
            self.upsert(
                team,
                {
                    "H2H_Win_Pct_Last_10": float(row_data.get("H2H_Win_Pct_Last_10", 0.5) or 0.5),
                    "Top_Scorer_Point_Std_Dev_L5": float(
                        row_data.get("Top_Scorer_Point_Std_Dev_L5", 5.0) or 5.0
                    ),
                    "Rest_Advantage": float(row_data.get("Rest_Advantage", 0.0) or 0.0),
                    "Team_Avg_PTS_L5": float(row_data.get("Team_Avg_PTS_L5", 110.0) or 110.0),
                    "Team_Avg_Opp_PTS_L5": float(row_data.get("Team_Avg_Opp_PTS_L5", 110.0) or 110.0),
                    "Home_Away": home,
                    "Spread": spread_val,
                },
            )

    def upsert(self, team_key: str, features: dict[str, Any]) -> None:
        team_key = team_key.strip().upper()
        merged = {**config.DEFAULT_FEATURE_VALUES, **features}
        now = datetime.now(timezone.utc).isoformat()
        self._conn.execute(
            """
            INSERT INTO team_features (
                team_key, H2H_Win_Pct_Last_10, Top_Scorer_Point_Std_Dev_L5,
                Rest_Advantage, Team_Avg_PTS_L5, Team_Avg_Opp_PTS_L5,
                Home_Away, Spread, updated_utc
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(team_key) DO UPDATE SET
                H2H_Win_Pct_Last_10=excluded.H2H_Win_Pct_Last_10,
                Top_Scorer_Point_Std_Dev_L5=excluded.Top_Scorer_Point_Std_Dev_L5,
                Rest_Advantage=excluded.Rest_Advantage,
                Team_Avg_PTS_L5=excluded.Team_Avg_PTS_L5,
                Team_Avg_Opp_PTS_L5=excluded.Team_Avg_Opp_PTS_L5,
                Home_Away=excluded.Home_Away,
                Spread=excluded.Spread,
                updated_utc=excluded.updated_utc
            """,
            (
                team_key,
                float(merged["H2H_Win_Pct_Last_10"]),
                float(merged["Top_Scorer_Point_Std_Dev_L5"]),
                float(merged["Rest_Advantage"]),
                float(merged["Team_Avg_PTS_L5"]),
                float(merged["Team_Avg_Opp_PTS_L5"]),
                int(merged["Home_Away"]),
                float(merged["Spread"]),
                now,
            ),
        )
        self._conn.commit()

    def _load_team_from_csv(self, team_key: str) -> bool:
        """Upsert one team from the latest CSV row when missing from SQLite."""
        csv_path = config.ENGINEERED_CSV
        if not csv_path.is_file():
            return False
        try:
            import pandas as pd
        except ImportError:
            return False

        team_key = team_key.strip().upper()
        df = pd.read_csv(csv_path, low_memory=False)
        if "team_key" not in df.columns:
            return False
        subset = df[df["team_key"].astype(str).str.upper() == team_key]
        if subset.empty:
            return False
        sort_col = "game_date" if "game_date" in subset.columns else subset.columns[0]
        row_data = subset.sort_values(sort_col).iloc[-1]
        spread_col = (
            "home_close_spread"
            if "home_close_spread" in row_data.index
            else "team_close_spread"
        )
        spread_val = float(row_data.get(spread_col, 0.0) or 0.0)
        home = 1 if str(row_data.get("is_home", "")).lower() in ("true", "1", "home") else 0
        self.upsert(
            team_key,
            {
                "H2H_Win_Pct_Last_10": float(row_data.get("H2H_Win_Pct_Last_10", 0.5) or 0.5),
                "Top_Scorer_Point_Std_Dev_L5": float(
                    row_data.get("Top_Scorer_Point_Std_Dev_L5", 5.0) or 5.0
                ),
                "Rest_Advantage": float(row_data.get("Rest_Advantage", 0.0) or 0.0),
                "Team_Avg_PTS_L5": float(row_data.get("Team_Avg_PTS_L5", 110.0) or 110.0),
                "Team_Avg_Opp_PTS_L5": float(row_data.get("Team_Avg_Opp_PTS_L5", 110.0) or 110.0),
                "Home_Away": home,
                "Spread": spread_val,
            },
        )
        return True

    @classmethod
    def rebuild_from_csv(cls) -> "FeatureState":
        """Delete and reseed feature_state.db from engineered_features_data.csv."""
        db = config.FEATURE_STATE_DB
        if db.is_file():
            db.unlink()
        return cls()

    def get_features(self, team_key: str, spread: float | None = None, home_away: int | None = None) -> dict[str, float | int]:
        team_key = team_key.strip().upper()
        row = self._conn.execute(
            "SELECT * FROM team_features WHERE team_key = ?", (team_key,)
        ).fetchone()
        if row is None:
            self._load_team_from_csv(team_key)
            row = self._conn.execute(
                "SELECT * FROM team_features WHERE team_key = ?", (team_key,)
            ).fetchone()
        base = dict(config.DEFAULT_FEATURE_VALUES)
        if row:
            for key in config.STATISTICAL_FEATURES:
                if key in row.keys() and row[key] is not None:
                    base[key] = row[key]
        if spread is not None:
            base["Spread"] = float(spread)
        if home_away is not None:
            base["Home_Away"] = int(home_away)
        return {k: base[k] for k in config.STATISTICAL_FEATURES}

    def feature_as_of_utc(self, team_key: str) -> str | None:
        row = self._conn.execute(
            "SELECT updated_utc FROM team_features WHERE team_key = ?", (team_key.strip().upper(),)
        ).fetchone()
        return row["updated_utc"] if row else None
