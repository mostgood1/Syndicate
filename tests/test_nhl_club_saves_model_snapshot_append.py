"""Append-only model snapshot: rungs listed game by game each get frozen once, at their first sighting before the drop."""
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "snapappend", Path(__file__).resolve().parents[1] / "scripts" / "nhl_club_saves_model_snapshot_append.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

NOW = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)


def row(slug, p, at="x"):
    return {"slug": slug, "game_date": "2026-12-27", "club": "bos", "gte_n": 21, "anchored_starter_mean": 24.0,
            "sim_starter_mean": 23.5, "model_p_yes": p, "model_p_yes_no_relief": p, "puck_drop": "d", "captured_at": at}


def test_later_listed_rungs_are_appended_and_earlier_rows_never_change(tmp_path):
    out = tmp_path / "m" / "2026-12-27.csv"
    r1 = A.run_once(tmp_path, "2026-12-27", out, NOW, snap=lambda *a: ([row("a-gte21", 0.30, "t1")], {}))
    assert r1["appended"] == 1
    # later pass: game A re-priced (must NOT overwrite), game B newly listed (must be added)
    r2 = A.run_once(tmp_path, "2026-12-27", out, NOW,
                    snap=lambda *a: ([row("a-gte21", 0.99, "t2"), row("b-gte21", 0.40, "t2")], {}))
    assert r2["appended"] == 1
    rows = A.read_rows(out)
    assert [(r["slug"], r["model_p_yes"], r["captured_at"]) for r in rows] == [("a-gte21", "0.3", "t1"), ("b-gte21", "0.4", "t2")]


def test_an_empty_pass_writes_nothing(tmp_path):
    out = tmp_path / "2026-12-27.csv"
    assert A.run_once(tmp_path, "2026-12-27", out, NOW, snap=lambda *a: ([], {"listed": 0}))["appended"] == 0
    assert not out.exists()


def test_a_second_identical_pass_is_a_noop(tmp_path):
    out = tmp_path / "2026-12-27.csv"
    snap = lambda *a: ([row("a-gte21", 0.3)], {})  # noqa: E731
    A.run_once(tmp_path, "2026-12-27", out, NOW, snap=snap)
    before = out.read_bytes()
    assert A.run_once(tmp_path, "2026-12-27", out, NOW, snap=snap)["appended"] == 0
    assert out.read_bytes() == before


# --- 2026-12-26: start times for a game day come from the schedule, not only the boxscore cache ---------------------------

SCHED = {"gameWeek": [{"date": "2026-12-26", "games": [
    {"startTimeUTC": "2026-12-26T23:00:00Z", "homeTeam": {"abbrev": "FLA"}, "awayTeam": {"abbrev": "TBL"}},
    {"startTimeUTC": "2026-12-27T00:00:00Z", "homeTeam": {"abbrev": "BOS"}, "awayTeam": {"abbrev": "NYI"}}]},
    {"date": "2026-12-27", "games": [{"startTimeUTC": "2026-12-27T20:00:00Z", "homeTeam": {"abbrev": "CHI"}, "awayTeam": {"abbrev": "PHI"}}]}]}


def test_last_drop_with_no_boxscores_comes_from_the_schedule(tmp_path):
    """The 12-26 11:00Z run found no boxscore for any of that day's games and logged last_drop=None."""
    (tmp_path / "nhl_source" / "data" / "ingestion_cache").mkdir(parents=True)
    S = A.S
    st = S.starts_for(tmp_path / "nhl_source" / "data" / "ingestion_cache", "2026-12-26", fetch=lambda url: SCHED)
    assert st[("2026-12-26", "tbl")] == "2026-12-26T23:00:00Z" and st[("2026-12-26", "bos")] == "2026-12-27T00:00:00Z"
    assert ("2026-12-27", "chi") not in st          # only the asked date


def test_unreachable_schedule_falls_back_to_the_old_behaviour(tmp_path):
    def boom(url):
        raise OSError("down")
    assert A.S.schedule_starts("2026-12-26", fetch=boom) == {}


def test_polymarket_club_tokens_that_differ_from_the_nhl_abbreviation_are_priced(tmp_path, monkeypatch):
    """12-26 first pass: nj, nas, was had means but were dropped as 'no_mean' because the slug token is not the abbreviation."""
    import json
    S = A.S
    root = tmp_path
    v = root / "reports" / "intelligence" / "venue_odds"; v.mkdir(parents=True)
    slugs = {f"astatc-nhl-bos-nj-2026-12-26-saves-nj-gte22": 1, "astatc-nhl-buf-nas-2026-12-26-saves-nas-gte22": 1,
             "astatc-nhl-wsh-fla-2026-12-26-saves-was-gte22": 1, "astatc-nhl-a-b-2026-12-26-saves-fla-gte22": 1}
    (v / "polymarket__nhl__2026_12_26.json").write_text(json.dumps({"markets": slugs}), encoding="utf-8")
    monkeypatch.setattr(S.G, "team_names", lambda cache: {"New Jersey Devils": "NJD", "Nashville Predators": "NSH",
                                                            "Washington Capitals": "WSH", "Florida Panthers": "FLA"})
    monkeypatch.setattr(S.F, "means", lambda r, d: {k: (28.0, 26.0) for k in
                                                     ("New Jersey Devils", "Nashville Predators", "Washington Capitals", "Florida Panthers")})
    monkeypatch.setattr(S, "starts_for", lambda cache, date, fetch=None: {("2026-12-26", c): "2026-12-27T00:00:00Z" for c in ("njd", "nsh", "wsh", "fla")})
    rows, counts = S.snapshot(root, "2026-12-26", datetime(2026, 12, 26, 17, 0, tzinfo=timezone.utc))
    assert sorted(r["club"] for r in rows) == ["fla", "nas", "nj", "was"] and counts["no_mean"] == 0
