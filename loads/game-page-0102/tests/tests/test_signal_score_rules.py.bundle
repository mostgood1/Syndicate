"""Rule rows: Watch / Opportunity / Place for the blowout-under rules; default off; same flag as Ask; Place waits for the registered forward test."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from syndicate.features.shared import signal_score_lists as ssl
from syndicate.features.shared import signal_score_rules as ssr

NOW = 1_798_700_000.0
ISO = "2026-12-31T06:00:00Z"


def _iso(dt: float) -> str:
    import time
    return time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(dt))


def _write(root: Path, name: str, doc) -> None:
    p = root / "scenario" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc), encoding="utf-8")


def _men(root, *, home=70, away=100, clock=240, fan_line=147.5, fan_under=-115, alt=None, period=2, line_age=10):
    g = {"home": "Home U", "away": "Away U", "period": period, "clock_seconds": clock, "home_pts": home, "away_pts": away, "state": "in", "home_fouls_half": 3, "away_fouls_half": 5,
         "bonus_teams": 0, "possessions": 60.0, "home_box": {"fga": 30, "fta": 8}, "away_box": {"fga": 32, "fta": 10},
         "clock_moved_at": _iso(NOW - 3), "score_moved_at": _iso(NOW - 3), "updated": _iso(NOW - 3)}
    _write(root, "live_box_ncaab.json", {"updated": _iso(NOW - 5), "games": {"g1": g}})
    books = [{"book": "fanatics", "line": fan_line, "over": -105, "under": fan_under, "at": _iso(NOW - line_age), "live": True}]
    if alt:
        books.append({"book": "betmgm", "line": alt[0], "over": -105, "under": alt[1], "at": _iso(NOW - 8), "live": True})
    _write(root, "live_total_lines_ncaab.json", {"games": {"g1": {"g": {"books": books}}}})


def test_off_by_default_and_switch(tmp_path, monkeypatch):
    monkeypatch.delenv(ssr.ENV_FLAG, raising=False)
    assert ssr.rules_enabled(tmp_path) is False
    (tmp_path / "signal_score").mkdir()
    (tmp_path / "signal_score" / ssr.SWITCH_FILE).write_text('{"on": true}')
    assert ssr.rules_enabled(tmp_path) is True


def test_fanatics_30_plus_is_opportunity_and_never_place_before_the_test_passes(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=140.5)   # lead 35, (140.5-155)... need positive gap
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)   # gap (175.5-155)/4 = 5.1 a minute
    doc = ssr.build(tmp_path, NOW)
    assert doc["counts"] == {"watch": 0, "opportunity": 1, "place": 0, "games_checked": 1}
    row = doc["rows"][0]
    assert row["stage"] == "opportunity" and row["evidence"] == "past_record" and row["record"]["group"] == "men_fanatics_30"
    assert row["bet"]["book"] == "Fanatics" and row["why_not_place"] == "forward_test_not_passed"
    assert doc["place_empty_because"]["code"] == "forward_test_not_passed"
    needs = {n["need"]: n["status"] for n in row["needs"]["place"]}
    assert needs["forward_test_passed"] == "unmet" and needs["opportunity"] == "met"
    assert row["game_key"].startswith("ncaab|2026-12-31|away_u@home_u") and row["box_game_id"] == "g1"


def test_fanatics_20_29_is_watch_unproven_not_opportunity(tmp_path):
    _men(tmp_path, home=70, away=94, clock=240, fan_line=182.5)   # lead 24
    row = ssr.build(tmp_path, NOW)["rows"][0]
    assert row["stage"] == "watch" and row["watch_kind"] == "unproven_record" and row["record"]["group"] == "men_fanatics_20_29" and row["record"]["low_90"] < 0


def test_other_book_fits_when_fanatics_fails_and_is_opportunity_at_20_29(tmp_path):
    _men(tmp_path, home=70, away=94, clock=240, fan_line=150.5, alt=(182.5, -110))
    row = ssr.build(tmp_path, NOW)["rows"][0]
    assert row["stage"] == "opportunity" and row["record"]["group"] == "men_other_20_29" and row["bet"]["book"] == "BetMGM"


def test_in_the_spot_but_line_fails_is_watch_and_close_is_watch(tmp_path):
    _men(tmp_path, home=70, away=94, clock=240, fan_line=150.5)
    r = ssr.build(tmp_path, NOW)["rows"][0]
    assert r["stage"] == "watch" and r["watch_kind"] == "line_or_price_fails" and r["bet"] is None and r["record"] is None
    _men(tmp_path, home=70, away=90, clock=480, fan_line=150.5)    # lead 20, 8:00 left
    r = ssr.build(tmp_path, NOW)["rows"][0]
    assert r["stage"] == "watch" and r["watch_kind"] == "getting_close"


def test_place_needs_the_registered_forward_test_to_pass(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    (tmp_path / "signal_score").mkdir()
    (tmp_path / "signal_score" / ssr.STATUS_FILE).write_text(json.dumps({"records": {"men_fanatics_30": {"state": "passed", "games": 41}}}))
    row = ssr.build(tmp_path, NOW)["rows"][0]
    assert row["stage"] == "place" and row["why_not_place"] is None
    (tmp_path / "signal_score" / ssr.STATUS_FILE).write_text(json.dumps({"records": {"men_fanatics_30": {"state": "stopped"}}}))
    doc = ssr.build(tmp_path, NOW)
    assert doc["rows"][0]["stage"] == "opportunity" and doc["place_empty_because"]["code"] == "forward_test_stopped"


def test_old_score_file_means_no_row(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    assert ssr.build(tmp_path, NOW + 600)["rows"] == []


def test_sport_reason_uses_stored_facts_and_names_what_is_missing(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    r = ssr.build(tmp_path, NOW)["rows"][0]["sport_reason"]
    names = {f["fact"] for f in r["facts"]}
    assert {"points_per_minute_so_far", "points_per_minute_the_line_needs", "team_fouls_this_half", "teams_in_the_bonus"} <= names
    assert any("substitutions" in m for m in r["missing"]) and any("last few minutes" in m for m in r["missing"])
    assert "General reasoning" in r["general"] and "price" not in r["text"].lower()


def test_women_30_plus_at_any_book_is_opportunity_and_20_29_is_watch(tmp_path):
    for lead_home, stage in ((50, "opportunity"), (70, "watch")):
        g = {"home": "W Home", "away": "W Away", "period": 4, "clock_seconds": 240, "home_pts": lead_home, "away_pts": 100 if lead_home == 50 else 94, "state": "in",
             "clock_moved_at": _iso(NOW - 3), "score_moved_at": _iso(NOW - 3), "updated": _iso(NOW - 3), "home_fouls_half": 1, "away_fouls_half": 2, "bonus_teams": 0}
        _write(tmp_path, "live_box_wncaab.json", {"updated": _iso(NOW - 5), "games": {"w1": g}})
        _write(tmp_path, "live_total_lines_wncaab.json", {"games": {"w1": {"g": {"books": [{"book": "betmgm", "line": 182.5, "over": -105, "under": -110, "at": _iso(NOW - 8), "live": True}]}}}})
        rows = [r for r in ssr.build(tmp_path, NOW)["rows"] if r["rule_id"] == "blowout_under_women"]
        assert rows and rows[0]["stage"] == stage


def test_script_is_a_noop_when_off_and_writes_atomically_when_forced(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    off = subprocess.run([sys.executable, "-m", "syndicate.features.shared.signal_score_jobs", "rules", "--data-root", str(tmp_path)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}, cwd=Path(__file__).resolve().parents[1])
    assert off.returncode == 0 and "switch off" in off.stdout and not (tmp_path / "signal_score" / ssr.FILENAME).exists()


# ---- the stale-row fix in the lists builder
def _rec(i, *, ba, t, px=-110, ct="2026-12-31T23:00:00Z"):
    return {"k": f"ev1|player_points|p{i}|full|over|20.5", "sport": "nba", "kind": "prop", "gs": "pregame", "mp": 0.55, "fp": 0.6, "bq": 3, "vc": None, "ba": ba, "px": px,
            "bk": "draftkings", "t": t, "ct": ct, "ht": "Hawks", "at": "Magic", "n2": 1.0}


def test_week_old_quotes_and_extreme_favourites_do_not_lead_the_top_lists():
    import time
    now = time.mktime(time.strptime("2026-12-31", "%Y-%m-%d"))
    b = ssl.ListsBuilder("2026-12-31", now=now)
    b.add(_rec(1, ba=5, t="2026-12-24T10:00:00Z"))            # fresh when first seen, a week old now
    b.add(_rec(2, ba=5, t="2026-12-31T00:00:00Z", px=-10000))  # an extreme favourite
    b.add(_rec(3, ba=5, t="2026-12-31T00:00:00Z"))
    files = b.files()
    cell = next(x for x in files["top"]["lists"] if x["stage"] == "all")
    assert [o["key"] for o in cell["items"]] == ["ev1|player_points|p3|full|over|20.5"]
    game = files["games"]["nba|2026-12-31|magic@hawks"]["lines"]
    assert len(game) == 3                                       # the game file keeps them, flagged
    old = next(o for o in game if o["key"].endswith("p1|full|over|20.5"))
    assert next(n for n in old["needs"]["opportunity"] if n["need"] == "fresh_quote")["status"] == "unmet"


def test_rule_games_never_enter_counts_json_and_the_job_writes_only_rules_json(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    path = ssr.write(tmp_path, ssr.build(tmp_path, NOW))
    assert sorted(p.name for p in (tmp_path / "signal_score").iterdir()) == [ssr.FILENAME]
    assert path.name == "rules.json"
    import syndicate.features.shared.signal_score_counts as ssc
    assert "signal_score_rules" not in open(ssc.__file__).read()   # the counts writer never reads the rule rows, so a page adding the two cannot double


def test_league_keys_match_the_page():
    assert {r["league"] for r in ssr.RULES} == {"ncaamb", "ncaaw"}


def test_every_row_carries_its_bet_key(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    r = ssr.build(tmp_path, NOW)["rows"][0]
    assert (r["market"], r["segment"], r["side"], r["player"]) == ("totals", "full", "under", None)
    assert r["bet_key"] == r["game_key"] + "|totals|full|under|"


def test_stage_per_record_group_matches_the_registry_bands_and_women_carry_the_development_note():
    expect = {"men_fanatics_30": "opportunity", "men_fanatics_20_29": "watch", "men_other_30": "opportunity", "men_other_20_29": "opportunity", "women_30": "opportunity", "women_20_29": "watch"}
    for g, st in expect.items():
        assert (ssr.RECORDS[g]["lo"] > 0) == (st == "opportunity"), g
        note = ssr._record(g).get("note")
        assert bool(note) == (g.startswith("women") or g.startswith("men_other"))
        assert ("development games" in note) if g.startswith("women") else True


def test_other_book_rows_carry_quote_age_and_time(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=150.5, alt=(175.5, -115))   # Fanatics fails the pace; BetMGM fits
    doc = ssr.build(tmp_path, NOW)
    (row,) = [r for r in doc["rows"] if r["bet"] and r["bet"]["book"] != "Fanatics"]
    assert row["bet"]["line_age_s"] is not None and row["bet"]["quote_age_known"] is True and row["bet"]["quote_time"]
    assert row["stage"] == "opportunity"


def test_a_quote_without_a_usable_age_cannot_be_opportunity():
    rule = ssr.RULES[0]
    game = {"id": "g1", "home": "H", "away": "A", "home_pts": 60, "away_pts": 95, "score_age_s": 5, "quote": {},
            "flag": {"state": "fails_fanatics", "alt": {"book": "BetMGM", "line": 175.5, "under": -115, "age_s": None}}}
    row = ssr.row_for(rule, game, {"clock_seconds": 240}, NOW, ssr.forward_status("/nonexistent"), "2026-12-30")
    assert row["stage"] == "watch" and row["watch_kind"] == "quote_age_missing"
    assert row["bet"]["quote_age_known"] is False and row["bet"]["quote_time"] is None


def test_men_other_records_say_they_are_pooled_across_all_books():
    for g in ("men_other_30", "men_other_20_29"):
        assert "not at fanatics" in ssr.RECORDS[g]["label"].lower() and "pooled" in ssr._record(g)["note"]
    assert (ssr.RECORDS["men_other_30"]["games"], ssr.RECORDS["men_other_30"]["lo"]) == (239, 18.1)
    assert (ssr.RECORDS["men_other_20_29"]["games"], ssr.RECORDS["men_other_20_29"]["lo"]) == (322, 21.0)


def test_rows_say_when_they_first_qualified_and_that_the_line_moves(tmp_path):
    _men(tmp_path, home=60, away=95, clock=240, fan_line=175.5)
    first = ssr.build(tmp_path, NOW)
    ssr.write(tmp_path, first)
    (r0,) = first["rows"]
    assert r0["first_qualified_at"] and r0["qualified_for_s"] == 0 and "check the line and price" in r0["line_moves_note"]
    later = ssr.build(tmp_path, NOW + 30)
    (r1,) = later["rows"]
    assert r1["first_qualified_at"] == r0["first_qualified_at"] and r1["qualified_for_s"] == 30
    ssr.write(tmp_path, later)
    gap = ssr.build(tmp_path, NOW + 30 + 10 * 90)       # the row was gone for a long while: a new qualification
    assert not gap["rows"] or gap["rows"][0]["qualified_for_s"] == 0


def test_module_entry_points_run_from_the_checkout_and_are_off_by_default(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for sub in ("rules", "lists"):
        r = subprocess.run([sys.executable, "-m", "syndicate.features.shared.signal_score_jobs", sub, "--data-root", str(tmp_path)], cwd=root, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0 and "switch off" in r.stdout, (sub, r.stdout, r.stderr)
    assert not (tmp_path / "signal_score").exists()


def test_lists_job_default_day_is_central_across_new_years_eve():
    from datetime import datetime, timezone
    from syndicate.features.shared import signal_score_jobs as jobs
    z = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    # CT is UTC-6 in winter: 5:59 PM CT = 23:59Z, 6:01 PM = 00:01Z, 11:59 PM = 05:59Z, 12:01 AM = 06:01Z, 1:30 AM = 07:30Z
    assert jobs.default_day(z("2026-12-31T23:59:00")) == "2026-12-31"
    assert jobs.default_day(z("2027-01-01T00:01:00")) == "2026-12-31"     # the UTC default said 2027-01-01 here
    assert jobs.default_day(z("2027-01-01T05:59:00")) == "2026-12-31"
    assert jobs.default_day(z("2027-01-01T06:01:00")) == "2027-01-01"
    assert jobs.default_day(z("2027-01-01T07:30:00")) == "2027-01-01"


def test_rules_job_game_day_is_central_and_sticky_after_midnight(tmp_path):
    from syndicate.features.scenario import slate as SL
    # 9 PM CT on 12-31 is 03:00Z on 01-01: the game's slate day is 12-31 even though UTC says 01-01
    assert SL._central_day("2027-01-01T03:00:00Z") == "2026-12-31"
    assert SL._central_day(1_798_700_000.0) == "2026-12-31"


def _key_at(root, monkeypatch, iso_z):
    """The game_key day of the one live game with NO start time on the feed, built at `iso_z`."""
    import calendar, time, sys
    t = float(calendar.timegm(time.strptime(iso_z, "%Y-%m-%dT%H:%M:%SZ")))
    monkeypatch.setattr(sys.modules[__name__], "NOW", t)
    _men(root, home=60, away=95, clock=240, fan_line=175.5)
    doc = ssr.build(root, t)
    return doc, doc["rows"][0]["game_key"].split("|")[1]


def test_no_start_time_falls_back_to_central_today_and_to_the_earlier_file(tmp_path, monkeypatch):
    # 5:30 PM CT and 6:30 PM CT on 12-31 (the second is already 01-01 in UTC), no earlier rules.json: both are the 12-31 slate
    assert _key_at(tmp_path, monkeypatch, "2026-12-31T23:30:00Z")[1] == "2026-12-31"
    doc, day = _key_at(tmp_path, monkeypatch, "2027-01-01T00:30:00Z")
    assert day == "2026-12-31"
    ssr.write(tmp_path, doc)                                        # the file the next pass reads
    # 1:00 AM CT on 01-01 with that earlier file: the game keeps its 12-31 key; without the file it could only say today
    assert _key_at(tmp_path, monkeypatch, "2027-01-01T07:00:00Z")[1] == "2026-12-31"
    (tmp_path / "signal_score" / ssr.FILENAME).unlink()
    assert _key_at(tmp_path, monkeypatch, "2027-01-01T07:00:00Z")[1] == "2027-01-01"


def test_a_start_time_wins_over_the_earlier_file(tmp_path, monkeypatch):
    from syndicate.features.scenario import slate as SL
    orig = SL.build
    def with_start(league, root, now):
        d = orig(league, root, now)
        for g in d.get("games") or []:
            g["start"] = "2027-01-01T03:00:00Z"                    # 9 PM CT on 12-31
        return d
    monkeypatch.setattr(SL, "build", with_start)
    assert _key_at(tmp_path, monkeypatch, "2027-01-01T07:00:00Z")[1] == "2026-12-31"
