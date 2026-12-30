from __future__ import annotations

import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from syndicate.features.football.ingestion import nflverse_ingestion as ing


class NewNflverseFetcherTests(unittest.TestCase):
    """Covers the roster/injuries/depth_chart fetchers added this session
    -- mirrors the existing _pbp_rows/_player_stats_rows pattern exactly,
    so these tests just confirm URL construction and cache-path shape
    without hitting the network (download_to_cache is mocked)."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.nfl_root = os.path.join(self._tmp.name, "nfl_source")
        os.makedirs(self.nfl_root, exist_ok=True)
        self._root_patch = patch.object(ing, "nflverse_tracking_root", return_value=Path(self.nfl_root) / "tracking" / "nflverse")
        self._root_patch.start()
        self.addCleanup(self._root_patch.stop)

    def _write_csv(self, path: Path, rows: list[dict]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fieldnames = list(rows[0].keys()) if rows else ["a"]
        with path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(row)

    def test_roster_rows_requests_the_real_rosters_release_url(self) -> None:
        captured = {}

        def fake_download(url, target_path):
            captured["url"] = url
            captured["target_path"] = target_path
            self._write_csv(target_path, [{"team": "GB", "full_name": "Test Player", "position": "DL"}])
            return target_path

        with patch.object(ing, "download_to_cache", side_effect=fake_download):
            rows = ing.load_nflverse_roster(2026)

        self.assertEqual(captured["url"], f"{ing.NFLVERSE_BASE_URL}/rosters/roster_2026.csv")
        self.assertTrue(str(captured["target_path"]).endswith(os.path.join("roster", "roster_2026.csv")))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["full_name"], "Test Player")

    def test_injuries_rows_requests_the_real_injuries_release_url(self) -> None:
        captured = {}

        def fake_download(url, target_path):
            captured["url"] = url
            self._write_csv(target_path, [{"team": "ARI", "full_name": "Test Player", "report_status": "Questionable"}])
            return target_path

        with patch.object(ing, "download_to_cache", side_effect=fake_download):
            rows = ing.load_nflverse_injuries(2025)

        self.assertEqual(captured["url"], f"{ing.NFLVERSE_BASE_URL}/injuries/injuries_2025.csv")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["report_status"], "Questionable")

    def test_depth_chart_rows_requests_the_real_depth_charts_release_url(self) -> None:
        captured = {}

        def fake_download(url, target_path):
            captured["url"] = url
            self._write_csv(target_path, [{"team": "GB", "player_name": "Test Player", "pos_abb": "C", "pos_rank": "1"}])
            return target_path

        with patch.object(ing, "download_to_cache", side_effect=fake_download):
            rows = ing.load_nflverse_depth_chart(2026)

        self.assertEqual(captured["url"], f"{ing.NFLVERSE_BASE_URL}/depth_charts/depth_charts_2026.csv")
        self.assertEqual(len(rows), 1)

    def test_failed_download_returns_empty_not_fabricated(self) -> None:
        with patch.object(ing, "download_to_cache", return_value=None):
            self.assertEqual(ing.load_nflverse_roster(2099), ())
            self.assertEqual(ing.load_nflverse_injuries(2099), ())
            self.assertEqual(ing.load_nflverse_depth_chart(2099), ())


if __name__ == "__main__":
    unittest.main()


class NflverseRefreshTests(unittest.TestCase):
    """The current-season refresh (SYNDICATE_NFLVERSE_REFRESH_HOURS) is OFF unless set and never loses the old file."""

    def setUp(self) -> None:
        import time as _t
        self._t = _t
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "player_stats_2026.csv"
        self.path.write_text("week,x\n1,a\n2,b\n3,c\n", encoding="utf-8")
        old = self._t.time() - 3 * 86400
        os.utime(self.path, (old, old))
        ing._LAST_REFRESH_TRY.clear()
        self.calls = []

    def _fetch(self, text):
        def fake(url, target):
            self.calls.append(url)
            Path(target).write_text(text, encoding="utf-8")
            return Path(target)
        return fake

    def test_off_by_default_never_downloads(self) -> None:
        with patch.dict(os.environ, {}, clear=False), patch.object(ing, "download_to_cache", self._fetch("week,x\n1,a\n")):
            os.environ.pop(ing.REFRESH_ENV, None)
            rows = ing._download_csv_rows("u", self.path, refresh=True)
        self.assertEqual(len(rows), 3)
        self.assertEqual(self.calls, [])

    def test_on_and_stale_replaces_the_file_with_a_bigger_one(self) -> None:
        with patch.dict(os.environ, {ing.REFRESH_ENV: "24"}), patch.object(ing, "download_to_cache", self._fetch("week,x\n1,a\n2,b\n3,c\n4,d\n5,e\n")):
            rows = ing._download_csv_rows("u", self.path, refresh=True)
        self.assertEqual(len(rows), 5)
        self.assertEqual(len(self.calls), 1)
        self.assertFalse(self.path.with_name(self.path.name + ".refresh").exists())

    def test_smaller_download_keeps_the_old_file(self) -> None:
        with patch.dict(os.environ, {ing.REFRESH_ENV: "24"}), patch.object(ing, "download_to_cache", self._fetch("week\n")):
            rows = ing._download_csv_rows("u", self.path, refresh=True)
        self.assertEqual(len(rows), 3)

    def test_failed_download_keeps_old_and_is_not_retried_within_the_hour(self) -> None:
        with patch.dict(os.environ, {ing.REFRESH_ENV: "24"}), patch.object(ing, "download_to_cache", return_value=None) as dl:
            ing._download_csv_rows("u", self.path, refresh=True)
            rows = ing._download_csv_rows("u", self.path, refresh=True)
        self.assertEqual(len(rows), 3)
        self.assertEqual(dl.call_count, 1)

    def test_fresh_file_and_non_refreshable_callers_are_untouched(self) -> None:
        now = self._t.time()
        os.utime(self.path, (now, now))
        with patch.dict(os.environ, {ing.REFRESH_ENV: "24"}), patch.object(ing, "download_to_cache", self._fetch("week,x\n1,a\n2,b\n3,c\n4,d\n")):
            self.assertEqual(len(ing._download_csv_rows("u", self.path, refresh=True)), 3)
            old = now - 5 * 86400
            os.utime(self.path, (old, old))
            self.assertEqual(len(ing._download_csv_rows("u", self.path)), 3)   # refresh=False: the roster/depth/injury callers keep the old once-only behaviour
        self.assertEqual(self.calls, [])

    def test_bad_env_values_mean_off(self) -> None:
        for v in ("", "0", "-3", "abc"):
            with patch.dict(os.environ, {ing.REFRESH_ENV: v}):
                self.assertIsNone(ing.refresh_hours())

    def test_snap_counts_cache_key_turns_over_only_when_on(self) -> None:
        from syndicate.features.football.features import player_usage as pu
        pu._load_snap_counts.cache_clear()
        with patch.object(pu, "_download_csv", return_value=[{"a": 1}]) as dl, patch.object(pu.time, "time", return_value=1_000_000.0):
            os.environ.pop(ing.REFRESH_ENV, None)
            pu._load_snap_counts(2026); pu._load_snap_counts(2026)
            self.assertEqual(dl.call_count, 1)                                  # OFF: cached for the process, as before
            with patch.dict(os.environ, {ing.REFRESH_ENV: "1"}):
                pu._load_snap_counts(2026)                                      # ON: a new bucket key, so one more download
                self.assertEqual(dl.call_count, 2)
                with patch.object(pu.time, "time", return_value=1_000_000.0 + 7200):
                    pu._load_snap_counts(2026)
                self.assertEqual(dl.call_count, 3)
        pu._load_snap_counts.cache_clear()
