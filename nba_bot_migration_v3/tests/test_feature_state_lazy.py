"""Lazy CSV load for missing teams."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nsi import config
from nsi.feature_state import FeatureState


class TestFeatureStateLazyLoad(unittest.TestCase):
    def test_load_team_from_csv_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "feature_state.db"
            with mock.patch.object(config, "FEATURE_STATE_DB", db):
                fs = FeatureState()
                try:
                    feats = fs.get_features("SAS")
                    self.assertEqual(feats["Team_Avg_PTS_L5"], feats["Team_Avg_PTS_L5"])
                    self.assertIsNotNone(fs.feature_as_of_utc("SAS"))
                finally:
                    fs.close()


if __name__ == "__main__":
    unittest.main()
