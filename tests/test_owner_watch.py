"""Owner Watch (scripts/owner_watch/build_owner_watch.py): read-only owner dashboard for the local hub."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_owner_watch", ROOT / "scripts/owner_watch/build_owner_watch.py")
ow = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ow)

OWNERS = """# x

| area | routes | paths | owner lane | caretaker | since |
|---|---|---|---|---|---|
| mlb | `/mlb`; `/api/mlb` | `a/*` | - | evaluation | 2026-11-29 |
| college-basketball | `/ncaab` | `b/*` | college-basketball-owner | - | 2026-11-29 |
"""

LANES = """# lanes

## OPEN

### college-basketball-owner — OPEN — opened 2026-11-29 — session x
- Area: college-basketball
- QUEUE 2026-11-29 (owed): old line
- READING 2026-12-01: newest line here

### ncaab-live-edge — OPEN — opened 2026-11-30 — session y
- Area: college-basketball (`.syndicate/owners.md`)

## Archived lanes

### gone — OPEN — opened 2026-01-01 — session z
- Area: mlb
"""


def _row(t, market="totals", line=150.5, edge=4.0, qa=30.0, priceable=True, period=2, clock=600.0, seg="full",
         eid="e1", home=40, away=38):
    return {"v": 7, "recorded_at": t, "sport": "ncaab", "date": "2026-12-01", "event_id": eid,
            "home_team": "Home U", "away_team": "Away St", "segment": seg, "market": market, "line": line,
            "model_home_win_prob": 0.55, "market_fair_prob": 0.51, "edge_pp": edge, "priceable": priceable,
            "withheld_reason": None if priceable else "prob_interval_swamps_edge", "model_total_mean": 151.0,
            "model_margin_mean": 2.0, "state_home_score": home, "state_away_score": away, "state_period": period,
            "state_clock_seconds": clock, "live_state_as_of": t, "game_state": "live", "quote_age_seconds": qa}


def _ledger(root: Path, rows) -> Path:
    d = root / "ncaab_source/data/live_gameline_ledger"
    d.mkdir(parents=True, exist_ok=True)
    p = d / "live_gameline_ledger_2026-12-01.jsonl"
    with p.open("a", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return p


def test_parse_owners_reads_the_table():
    rows = ow.parse_owners(OWNERS)
    assert [r["area"] for r in rows] == ["mlb", "college-basketball"]
    assert rows[0]["owner"] == "-" and rows[0]["caretaker"] == "evaluation"
    assert rows[1]["owner"] == "college-basketball-owner"


def test_parse_lanes_open_section_only_and_newest_dated_line():
    lanes = ow.parse_lanes(LANES)
    assert set(lanes) == {"college-basketball-owner", "ncaab-live-edge"}  # archived block ignored
    assert lanes["ncaab-live-edge"]["area"] == "college-basketball"
    assert lanes["college-basketball-owner"]["last"][:2] == ("READING", "2026-12-01")


def test_elapsed_fraction_per_league():
    assert ow.elapsed_fraction("ncaab", 1, 1200) == 0.0
    assert ow.elapsed_fraction("ncaab", 2, 600) == 0.75
    assert ow.elapsed_fraction("nba", 5, 100) == 1.0  # overtime
    assert ow.elapsed_fraction("ncaab", None, 600) is None


def test_flag_rule_matches_the_rail():
    assert ow.flag_side({"edge_pp": 3.0, "quote_age_seconds": 120}) == "home"
    assert ow.flag_side({"edge_pp": -3.5, "quote_age_seconds": 10}) == "away"
    assert ow.flag_side({"edge_pp": 2.99, "quote_age_seconds": 10}) is None
    assert ow.flag_side({"edge_pp": 9.0, "quote_age_seconds": 121}) is None
    assert ow.flag_side({"edge_pp": None, "quote_age_seconds": 1}) is None


def test_scan_is_incremental_and_counts_each_flag_once(tmp_path):
    root, cache = tmp_path / "data", tmp_path / "cache"
    cache.mkdir()
    p = _ledger(root, [_row("2026-12-02T02:00:00+00:00"), _row("2026-12-02T02:01:00+00:00")])  # same flag twice
    s1 = ow.scan_sport(str(root), "ncaab", cache)
    g = s1["games"]["e1"]
    assert g["flags"] == {"totals": 1} and g["flags_priceable"] == 1
    off1 = s1["offset"]
    assert off1 == p.stat().st_size
    # a new line and a withheld flag on the other side arrive; only the new bytes are read
    _ledger(root, [_row("2026-12-02T02:02:00+00:00", line=151.5, edge=-5.0, priceable=False, home=50)])
    s2 = ow.scan_sport(str(root), "ncaab", cache)
    g = s2["games"]["e1"]
    assert s2["rows"] == 3 and s2["offset"] > off1
    assert g["flags"] == {"totals": 2} and g["flags_priceable"] == 1
    assert g["flags_withheld"] == {"prob_interval_swamps_edge": 1}
    assert g["state_home_score"] == 50 and g["latest"]["totals"]["line"] == 151.5
    assert g["first_total_line"] == 150.5


def test_scan_leaves_a_partial_last_line_for_next_run(tmp_path):
    root, cache = tmp_path / "data", tmp_path / "cache"
    cache.mkdir()
    p = _ledger(root, [_row("2026-12-02T02:00:00+00:00")])
    with p.open("a", encoding="utf-8") as fh:
        fh.write('{"half a row')
    s = ow.scan_sport(str(root), "ncaab", cache)
    assert s["rows"] == 1 and s.get("bad", 0) == 0


def test_nightly_accuracy_keeps_newest_capture_per_slate(tmp_path):
    d = tmp_path / "ncaab_source/data/live_gameline_accuracy"
    d.mkdir(parents=True)
    rows = [{"date": "2026-11-30", "captured_at": "a", "games_with_outcome": 1},
            {"date": "2026-12-01", "captured_at": "b", "games_with_outcome": 2},
            {"date": "2026-12-01", "captured_at": "c", "games_with_outcome": 3}]
    (d / "live_gameline_accuracy_ncaab.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    out = ow.nightly_accuracy(str(tmp_path), "ncaab")
    assert [(r["date"], r["captured_at"]) for r in out] == [("2026-12-01", "c"), ("2026-11-30", "a")]


def test_build_renders_every_area_and_says_context_is_not_captured(tmp_path):
    root, repo, out = tmp_path / "data", tmp_path / "repo", tmp_path / "out"
    (repo / ".syndicate").mkdir(parents=True)
    (repo / ".syndicate/owners.md").write_text(OWNERS, encoding="utf-8")
    (repo / ".syndicate/lanes.md").write_text(LANES, encoding="utf-8")
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    _ledger(root, [_row(now)])
    page, info = ow.build(str(root), repo, out)
    assert info["areas"] == 2
    assert "id='area-mlb'" in page and "id='area-college-basketball'" in page
    assert "LIVE" in page and "Away St" in page
    assert "no captured flag" in page  # FG% / bonus / foul trouble are never invented
    assert "1 open child lane: ncaab-live-edge" in page


def test_context_cells_orient_to_the_flag_and_never_invent():
    assert "no captured flag" in ow.context_cells(None)
    spread = ow.context_cells({"family": "spread", "side": "home", "efg_diff": 0.052, "in_bonus": -1,
                               "foul_trouble_diff": 1})
    assert "+5.2 eFG diff" in spread and "other side" in spread and "+1" in spread
    total = ow.context_cells({"family": "total", "side": "over", "efg_dev": -0.044, "in_bonus": "over 1"})
    assert "-4.4 eFG vs norm" in total and "over 1" in total and ">-</td>" in total  # no foul-trouble field


def test_local_feed_reads_the_out_dir_not_the_data_root(tmp_path):
    (tmp_path / "inputs").mkdir()
    (tmp_path / "inputs/live_edge_accuracy_latest.json").write_text("{}")
    st = ow.feed_status("//nowhere", "{out_dir}/inputs/live_edge_accuracy_latest.json", 48, __import__("time").time(),
                        str(tmp_path))
    assert st["state"] == "ok"
    assert ow.feed_status("//nowhere", "{out_dir}/inputs/missing.json", 48, 0, str(tmp_path))["state"] == "missing"


def test_owner_panel_slots_both_signatures_and_failures_stay_local(tmp_path):
    (tmp_path / "panels").mkdir()
    (tmp_path / "panels/college_basketball.py").write_text(
        "NEEDS = 'custom need'\nFEEDS = [('x', 'a/*', 1)]\n"
        "def render(ctx, out_dir, ct_str):\n    return '<p>cbb ' + ctx['root'] + '</p>'\n")
    (tmp_path / "mlb_panel.py").write_text("def render(data_root, now_utc):\n    return '<p>mlb ok</p>'\n")
    (tmp_path / "nhl_panel.py").write_text("def render(ctx, out_dir, ct_str):\n    raise ValueError('boom')\n")
    mods = ow.load_panels(tmp_path, ["college-basketball", "mlb", "nhl", "soccer"])
    assert set(mods) == {"college-basketball", "mlb", "nhl"}
    assert mods["college-basketball"].NEEDS == "custom need"
    ctx = {"root": "R", "now": None, "out_dir": str(tmp_path)}
    assert "cbb R" in ow.render_panel("college-basketball", mods["college-basketball"], ctx)
    assert "mlb ok" in ow.render_panel("mlb", mods["mlb"], ctx)
    assert "nhl panel failed: ValueError" in ow.render_panel("nhl", mods["nhl"], ctx)


def test_feed_status_lists_a_directory_once(tmp_path):
    (tmp_path / "d").mkdir()
    for n in ("a_1.json", "a_2.json", "b.txt"):
        (tmp_path / "d" / n).write_text("x")
    ow._DIR_CACHE.clear()
    st = ow.feed_status(str(tmp_path), "d/a_*.json", 1, __import__("time").time())
    assert st["state"] == "ok" and st["file"].startswith("a_")
    assert ow.feed_status(str(tmp_path), "d/zz*", 1, 0)["state"] == "missing"


def test_period_labels():
    assert ow.period_label("nhl", 5, 300) == "SO"
    assert ow.period_label("nhl", 4, 120) == "OT 2:00"
    assert ow.period_label("ncaab", 2, 61) == "P2 1:01"


def test_owner_block_newest_line_reads_bold_and_nested_bullets():
    text = ("## OPEN\n\n### cheat-sheets — OPEN — opened 2026-10-14 — session s\n- Area: cheat-sheets\n"
            "- **LOAN NOTE 2026-11-29 ~1:35 PM CST:** lent\n  - **RETURNED 2026-11-30 ~3 PM:** back\n"
            "- READING 2026-10-21 11:50 PM CT reconcile\n- QUEUE 2026-11-28 (owed): #1 then #2\n")
    lane = ow.parse_lanes(text)["cheat-sheets"]
    assert lane["last"][:2] == ("RETURNED", "2026-11-30")
    assert [o[1] for o in lane["owed"]] == ["2026-11-28"]


def test_fleet_copy_is_written_atomically_and_never_raises(tmp_path):
    # 2026-12-03: the app's /ops/dashboards Owners tab serves <data_root>/reports/owner_watch/index.html.
    import importlib.util, sys
    from pathlib import Path as _P
    spec = importlib.util.spec_from_file_location(
        "_ow_fleet_copy", _P(__file__).resolve().parents[1] / "scripts" / "owner_watch" / "build_owner_watch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    assert mod.write_fleet_copy("<html>x</html>", str(tmp_path)) == "ok"
    out = tmp_path / "reports" / "owner_watch" / "index.html"
    assert out.read_text(encoding="utf-8") == "<html>x</html>"
    assert not (out.parent / "index.html.tmp").exists()
    blocker = tmp_path / "file_not_dir"
    blocker.write_text("x", encoding="utf-8")
    failed = mod.write_fleet_copy("<html>y</html>", str(blocker), retry_wait_s=0)
    assert failed.startswith("FAILED(") and "@mkdir" in failed  # names the step, not just the class


def test_fleet_copy_retries_a_refused_replace_once(tmp_path, monkeypatch):
    # 2026-12-04 10:13 CST: os.replace over \\wsl.localhost refused once under host paging; the next run copied.
    import importlib.util, sys
    from pathlib import Path as _P
    spec = importlib.util.spec_from_file_location(
        "_ow_fleet_retry", _P(__file__).resolve().parents[1] / "scripts" / "owner_watch" / "build_owner_watch.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    real = mod.os.replace
    calls = []

    def flaky(a, b):
        calls.append(1)
        if len(calls) == 1:
            raise PermissionError(13, "Permission denied", str(b))
        return real(a, b)

    monkeypatch.setattr(mod.os, "replace", flaky)
    got = mod.write_fleet_copy("<html>z</html>", str(tmp_path), retry_wait_s=0)
    assert got.startswith("ok(retry after PermissionError@replace: ") and len(calls) == 2
    out = tmp_path / "reports" / "owner_watch" / "index.html"
    assert out.read_text(encoding="utf-8") == "<html>z</html>"
    assert not (out.parent / "index.html.tmp").exists()

    calls.clear()
    monkeypatch.setattr(mod.os, "replace", lambda a, b: (_ for _ in ()).throw(PermissionError(13, "Permission denied")))
    got = mod.write_fleet_copy("<html>w</html>", str(tmp_path), retry_wait_s=0)
    assert got.startswith("FAILED(PermissionError@replace: ") and out.read_text(encoding="utf-8") == "<html>z</html>"
    assert not (out.parent / "index.html.tmp").exists()


def test_soccer_game_final_in_match_box_is_neither_live_nor_stale(tmp_path):
    """12-05/06: soccer rows carry no live_state_as_of, so a finished match read as LIVE STALE until it aged out."""
    import datetime as dt
    root, cache = tmp_path / "data", tmp_path / "cache"
    cache.mkdir()
    d = root / "soccer_source/data/live_gameline_ledger"
    d.mkdir(parents=True)
    rows = []
    for eid, pk, home, away in (("h1", 701, "Ajax", "Utrecht"), ("h2", 702, "Genoa", "Lecce")):
        r = _row("2026-12-06T15:00:00+00:00", eid=eid)
        r.update(sport="soccer", home_team=home, away_team=away, game_pk=pk, live_state_as_of=None)
        rows.append(r)
    (d / "live_gameline_ledger_2026-12-06.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    ls = root / "soccer_source/ned.1/api/live_state"
    ls.mkdir(parents=True)
    (ls / "live_state_2026-12-06.json").write_text(json.dumps(
        {"match_box": {"701": {"final": True, "status_state": "post"}, "702": {"final": False, "status_state": "in"}}}))
    scan = ow.scan_sport(str(root), "soccer", cache)
    assert scan["games"]["h1"]["game_pk"] == "701"
    assert ow.soccer_final_ids(str(root)) == {"701"}
    scan["_finals"] = ow.soccer_final_ids(str(root))
    now = dt.datetime(2026, 12, 6, 15, 10, tzinfo=dt.timezone.utc)
    _, n_live, _ = ow.game_rows("soccer", "soccer", scan, now, False)
    assert n_live == 1
    assert len(scan["_stale_games"]) == 1 and "Genoa" in scan["_stale_games"][0]


def test_game_with_refused_resim_stays_live_by_its_newest_row(tmp_path):
    """12-06: WSH @ TEN kept writing game_state=live rows without live_state_as_of after its re-sim was refused
    (key_player_out); the frozen live_state_as_of dropped it from the live count."""
    import datetime as dt
    root, cache = tmp_path / "data", tmp_path / "cache"
    cache.mkdir()
    rows = [_row("2026-12-06T18:11:00+00:00", eid="g1")]
    later = _row("2026-12-06T18:39:00+00:00", eid="g1")
    later.update(live_state_as_of=None, state_home_score=None, state_away_score=None)
    rows.append(later)
    _ledger(root, rows)
    scan = ow.scan_sport(str(root), "ncaab", cache)
    assert scan["games"]["g1"]["last_row_game_state"] == "live"
    now = dt.datetime(2026, 12, 6, 18, 40, tzinfo=dt.timezone.utc)
    _, n_live, _ = ow.game_rows("ncaab", "ncaab", scan, now, False)
    assert n_live == 1 and scan["_stale_games"] == []
    # a game whose newest row is not live stays out once its state is old
    s2 = dict(scan, games={"g1": dict(scan["games"]["g1"], last_row_game_state="final")})
    _, n_live2, _ = ow.game_rows("ncaab", "ncaab", s2, now, False)
    assert n_live2 == 0


def test_game_final_on_the_board_chips_is_neither_live_nor_stale(tmp_path, monkeypatch):
    """12-06: BUF @ NE / MIL @ UTA stayed LIVE, then STALE "no ledger row", for 15 min after the final (the ledger
    stops at the final; the live state is still fresh). The board's game chips say final."""
    import datetime as dt
    root, cache = tmp_path / "data", tmp_path / "cache"
    cache.mkdir()
    rows = []
    for eid, home, away in (("g1", "Utah Jazz", "Milwaukee Bucks"), ("g2", "Houston Rockets", "Dallas Mavericks")):
        r = _row("2026-12-06T18:20:00+00:00", eid=eid)
        r.update(home_team=home, away_team=away, live_state_as_of="2026-12-06T18:20:00+00:00")
        rows.append(r)
    _ledger(root, rows)
    scan = ow.scan_sport(str(root), "ncaab", cache)
    now = dt.datetime(2026, 12, 6, 18, 30, tzinfo=dt.timezone.utc)
    _, n_live, _ = ow.game_rows("ncaab", "ncaab", scan, now, False)
    assert n_live == 2 and len(scan["_stale_games"]) == 2  # before: both read LIVE STALE
    scan["_chip_finals"] = frozenset({("ncaab", "milwaukee bucks", "utah jazz")})
    _, n_live, _ = ow.game_rows("ncaab", "ncaab", scan, now, False)
    assert n_live == 1 and len(scan["_stale_games"]) == 1 and "Houston" in scan["_stale_games"][0]


def test_chip_finals_fetch_failure_hides_nothing(monkeypatch):
    import urllib.request

    def boom(*a, **k):
        raise OSError("down")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    ow.chip_final_matchups.cache_clear()
    assert ow.chip_final_matchups("2026-12-06") == frozenset()
    ow.chip_final_matchups.cache_clear()


# ---- OWNER_WATCH_NO_GAME_DAY_CLOCK (default off) ----
import datetime as _dt


def _ngd_fixture(tmp_path, dates):
    d = tmp_path / "nba_source" / "data" / "processed"
    d.mkdir(parents=True)
    (d / "schedule_2026_27.csv").write_text("date_est,home\n" + "".join(f"{x},A\n" for x in dates), encoding="utf-8")
    ow._schedule_game_dates.cache_clear()
    now = _dt.datetime(2026, 12, 10, 15, 0, tzinfo=_dt.timezone.utc).timestamp()
    st = {"state": "stale", "age_h": 34.0, "file": "x", "clock": 30.0}
    return str(tmp_path), now, st


def test_no_game_day_off_is_unchanged(tmp_path, monkeypatch):
    root, now, st = _ngd_fixture(tmp_path, ["2026-12-08", "2026-12-10"])
    monkeypatch.delenv("OWNER_WATCH_NO_GAME_DAY_CLOCK", raising=False)
    assert ow.no_game_day_credit(st, "NBA live ledger", root, now) is st


def test_no_game_day_on_credits_empty_date(tmp_path, monkeypatch):
    root, now, st = _ngd_fixture(tmp_path, ["2026-12-08", "2026-12-10"])
    monkeypatch.setenv("OWNER_WATCH_NO_GAME_DAY_CLOCK", "1")
    out = ow.no_game_day_credit(st, "NBA live ledger", root, now)
    assert out["state"] == "ok" and out["no_game_days"] == 1


def test_no_game_day_on_game_day_stays_stale(tmp_path, monkeypatch):
    root, now, st = _ngd_fixture(tmp_path, ["2026-12-08", "2026-12-09", "2026-12-10"])
    monkeypatch.setenv("OWNER_WATCH_NO_GAME_DAY_CLOCK", "1")
    assert ow.no_game_day_credit(st, "NBA live ledger", root, now)["state"] == "stale"


def test_no_game_day_missing_schedule_stays_stale(tmp_path, monkeypatch):
    ow._schedule_game_dates.cache_clear()
    now = _dt.datetime(2026, 12, 10, 15, 0, tzinfo=_dt.timezone.utc).timestamp()
    st = {"state": "stale", "age_h": 34.0, "file": "x", "clock": 30.0}
    monkeypatch.setenv("OWNER_WATCH_NO_GAME_DAY_CLOCK", "1")
    assert ow.no_game_day_credit(st, "NBA live ledger", str(tmp_path), now)["state"] == "stale"
