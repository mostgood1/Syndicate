"""Men's blowout-under flag: the registered rule, which condition failed on Fanatics, the quieter getting-close flag, and that it is display only."""
from syndicate.features.scenario import blowout as BO


def g(home=88, away=58, left=270.0, period=2, **kw):
    d = {"home": "Houston", "away": "Corpus Christi", "home_pts": home, "away_pts": away, "period": period, "clock_seconds": left, "state": "in", "final": False}
    d.update(kw)
    return d


def fan(line=170.5, under=-115, age=30):
    return {"line": line, "over": -105, "under": under, "age_s": age}


def test_qualifies_only_when_every_part_of_the_rule_holds():
    f = BO.flag(g(), fan())             # lead 30, 146 pts, 4.5 min left: (170.5-146)/4.5 = 5.4 a minute
    assert f["state"] == "qualifies" and "76% of 59" in " ".join(f["lines"]) and "small" in " ".join(f["lines"]) and "Check that your Fanatics screen" in " ".join(f["lines"]) and "never places a bet" in " ".join(f["lines"])


def test_each_fanatics_failure_is_named_when_the_game_is_in_the_spot():
    for fr, word in ((None, "no live total"), (fan(age=75), "too old"), (fan(line=158.5), "only"), (fan(under=-135), "-135"), (fan(line=None), "no live total")):
        f = BO.flag(g(), fr)
        assert f["state"] == "fails_fanatics" and word in " ".join(f["lines"]), (fr, f)
    assert BO.flag(g(), fan(under=-125))["state"] == "qualifies" and BO.flag(g(), fan(under=100))["state"] == "qualifies"


def test_a_lead_of_20_to_29_is_a_weaker_not_proven_state_with_its_own_record():
    f = BO.flag(g(home=84, away=58), fan(line=165.5))      # lead 26
    assert f["state"] == "weaker" and "not proven" in f["title"] and "53% of 97" in " ".join(f["lines"])


def test_rule_edges_lead_and_time_and_half():
    assert BO.flag(g(home=77, away=58), fan(line=157.5))["state"] == "close"       # lead 19: only the quieter flag
    assert BO.flag(g(left=190), fan())["state"] == "qualifies" and BO.flag(g(left=360), fan(line=186.5))["state"] == "qualifies"
    assert BO.flag(g(left=370), fan())["state"] == "close" and BO.flag(g(left=170), fan())["state"] == "close"
    assert BO.flag(g(period=1), fan()) is None and BO.flag(g(period=3), fan()) is None
    assert BO.flag(g(left=600.0), fan()) is None and BO.flag(g(home=70, away=60), fan()) is None
    assert BO.flag(g(final=True), fan()) is None


def test_getting_close_says_what_is_missing_and_is_not_a_bet_call():
    f = BO.flag(g(home=78, away=60, left=480.0), fan())
    assert f["state"] == "close" and "20-point lead" in f["lines"][0] and "Not a bet call" in f["lines"][0]
    f = BO.flag(g(left=480.0), fan())
    assert f["state"] == "close" and "3:00 to 6:00 left" in f["lines"][0]


def test_list_and_card_carry_the_flag_from_the_fanatics_row_only(tmp_path):
    import json, time
    from syndicate.features.scenario import slate as SL
    now = time.time()
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime(t))  # noqa: E731
    (tmp_path / "scenario").mkdir()
    bk = lambda name: [{"book": name, "line": 170.5, "over": -105, "under": -115, "at": iso(now - 20), "live": True}]  # noqa: E731
    box = {"games": {"1": dict(g(), event_id="1")}}
    (tmp_path / "scenario" / "live_box_ncaab.json").write_text(json.dumps(box))
    (tmp_path / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"1": {"g": {"books": bk("fanatics")}}}}))
    assert SL.build("ncaamb", tmp_path, now)["games"][0]["flag"]["state"] == "qualifies"
    assert SL.card("ncaamb", tmp_path, "1", now)["flag"]["state"] == "qualifies"
    (tmp_path / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"1": {"g": {"books": bk("draftkings")}}}}))
    f = SL.build("ncaamb", tmp_path, now)["games"][0]["flag"]
    assert f["state"] == "fails_fanatics" and "no live total" in " ".join(f["lines"])


def test_age_rule_is_last_move_within_60_s_of_our_check_and_our_check_recent_when_the_writer_records_it():
    ok = BO.flag(g(), dict(fan(age=150), seen_age_s=30))         # moved 120 s before our check? no: 150-30 = 120 -> fails
    assert ok["state"] == "fails_fanatics" and "before our check" in " ".join(ok["lines"])
    q = BO.flag(g(), dict(fan(age=80), seen_age_s=30))           # moved 50 s before our check, checked 30 s ago -> qualifies even though page age is 80 s
    assert q["state"] == "qualifies" and "checked 30 s ago" in " ".join(q["lines"])
    old = BO.flag(g(), dict(fan(age=100), seen_age_s=75))
    assert old["state"] == "fails_fanatics" and "last check" in " ".join(old["lines"])
    gone = BO.flag(g(), dict(fan(age=100), seen_age_s=30, gone=True))
    assert gone["state"] == "fails_fanatics" and "not offering" in " ".join(gone["lines"])


# ---- second line: another sportsbook fits when Fanatics fails; clock stall ----
def bk(book="betmgm", line=172.5, under=-110, age=20, seen=10, gone=False):
    return {"book": book, "line": line, "over": -110, "under": under, "age_s": age, "seen_age_s": seen, "gone": gone}


def test_another_book_that_fits_is_the_second_line_with_the_pooled_record_not_the_fanatics_one():
    f = BO.flag(g(), fan(line=158.5), 0, [bk(), bk("draftkings", 165.5)])          # Fanatics fails on pace; BetMGM fits (172.5-146)/4.5 = 5.9
    assert f["state"] == "fails_fanatics" and f["alt"]["book"] == "BetMGM"
    assert f["alt"]["title"] == "Fits at BetMGM: under 172.5 at -110"
    t = " ".join(f["alt"]["lines"])
    assert "73% of 190" in t and "76% of 59" not in t and "Fanatics comes first" in t and "never places a bet" in t and "whole group of books" in t
    assert f["lines"][0].endswith("but:") and "only" in " ".join(f["lines"])          # Fanatics' own failure still comes first


def test_the_second_line_uses_the_20_to_29_record_for_a_smaller_lead():
    f = BO.flag(g(home=84, away=58), fan(line=150.5), 0, [bk(line=170.5)])             # lead 26: Fanatics 4.5 below the pace needed
    assert f["alt"] and "66% of 333" in " ".join(f["alt"]["lines"])


def test_no_second_line_when_fanatics_qualifies_or_no_book_fits():
    assert "alt" not in BO.flag(g(), fan(), 0, [bk()])
    assert "alt" not in BO.flag(g(), fan(line=158.5), 0, [bk(line=158.5), bk("fanduel", 172.5, under=-135), bk("bovada", 172.5, age=90, seen=5), bk("betrivers", 172.5, gone=True)])


def test_second_line_is_sportsbooks_only_and_the_best_total_wins():
    rows = [bk("kalshi", 180.5), bk("polymarket", 181.5), bk("mybookie.ag", 179.5), bk("betrivers", 171.5), bk("fanduel", 174.5, under=-120)]
    f = BO.flag(g(), fan(line=158.5), 0, rows)
    assert f["alt"]["book"] == "FanDuel" and f["alt"]["line"] == 174.5


def test_a_book_three_points_above_the_others_may_move_soon():
    f = BO.flag(g(), fan(line=158.5), 0, [bk("betmgm", 175.5), bk("draftkings", 171.5)])
    assert f["alt"]["outlier"] and "may move soon" in " ".join(f["alt"]["lines"])
    f = BO.flag(g(), fan(line=158.5), 0, [bk("betmgm", 175.5), bk("draftkings", 173.5)])
    assert not f["alt"]["outlier"] and "may move soon" not in " ".join(f["alt"]["lines"])


def test_a_still_clock_warns_and_a_long_stop_is_sent_marked_and_hides_only_with_a_dead_feed():
    import datetime as dt
    now = 1_800_000_000.0
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    f = BO.flag(g(clock_moved_at=iso(5)), fan(), now)
    assert f["state"] == "qualifies" and "still_s" not in f and "has not moved" not in " ".join(f["lines"])
    f = BO.flag(g(clock_moved_at=iso(25)), fan(), now)                       # a foul or a free throw: keep the flag, say so
    assert f["state"] == "qualifies" and f["still_s"] == 25 and "has not moved for 25 seconds" in f["lines"][1] and "check your screen" in f["lines"][1]
    f = BO.flag(g(clock_moved_at=iso(200)), fan(), now)                      # a media timeout: still shown
    assert f["state"] == "qualifies" and "3 min 20 s" in f["lines"][1]
    assert BO.flag(g(clock_moved_at=iso(299)), fan(), now)["state"] == "qualifies"
    f = BO.flag(g(clock_moved_at=iso(300), updated=iso(2)), fan(), now)      # a long stop is no longer swallowed: sent at once, marked
    assert f["state"] == "qualifies" and f["clock_stopped"] and f["lines"][1].startswith("Clock stopped for 5 min 0 s, check the score")
    assert BO.flag(g(clock_moved_at=iso(900), updated=iso(200), home=78, away=60, left=480.0), fan(), now) is None      # the whole game record is 3+ min old: the feed is down
    # the score changed 60+ s after the clock froze and the clock is still 120+ s: the feed is moving, its clock is not: sent, marked
    assert BO.flag(g(clock_moved_at=iso(130), score_moved_at=iso(50), updated=iso(2)), fan(), now)["clock_stopped"]
    assert BO.flag(g(clock_moved_at=iso(130), score_moved_at=iso(100)), fan(), now)["state"] == "qualifies"      # free throws right after the stop
    assert BO.flag(g(clock_moved_at=iso(100), score_moved_at=iso(10)), fan(), now)["state"] == "qualifies"       # not still long enough yet
    assert BO.flag(g(updated=iso(30)), fan(), now)["state"] == "qualifies"      # no clock record: only a game record older than 90 s hides it
    assert BO.flag(g(updated=iso(120)), fan(), now) is None


def test_the_second_line_carries_the_still_clock_warning_too():
    import datetime as dt
    now = 1_800_000_000.0
    f = BO.flag(g(clock_moved_at=dt.datetime.fromtimestamp(now - 60, dt.timezone.utc).isoformat()), fan(line=158.5), now, [bk()])
    assert "has not moved for 60 seconds" in f["alt"]["lines"][0]


def test_slate_list_and_card_carry_the_second_line_and_a_stopped_clock_hides_it(tmp_path):
    import json, time, datetime as dt
    from syndicate.features.scenario import slate as SL
    now = time.time(); iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir()
    box = {"updated": iso(2), "games": {"9": {**g(), "updated": iso(2), "clock_moved_at": iso(3)}}, "upcoming": []}
    row = lambda b, line, u: {"book": b, "line": line, "over": -110, "under": u, "at": iso(20), "seen": iso(8), "live": True, "gone": False}
    lines = {"games": {"9": {"g": {"books": [row("fanatics", 158.5, -115), row("betmgm", 172.5, -110), row("kalshi", 190.5, -100)]}}}}
    (sc / "live_box_ncaab.json").write_text(json.dumps(box)); (sc / "live_total_lines_ncaab.json").write_text(json.dumps(lines))
    r = SL.build("ncaamb", tmp_path, now)["games"][0]
    assert r["flag"]["state"] == "fails_fanatics" and r["flag"]["alt"]["book"] == "BetMGM"
    assert SL.card("ncaamb", tmp_path, "9", now)["flag"]["alt"]["line"] == 172.5
    box["games"]["9"]["clock_moved_at"] = iso(400); (sc / "live_box_ncaab.json").write_text(json.dumps(box))
    assert SL.build("ncaamb", tmp_path, now)["games"][0]["flag"]["clock_stopped"]      # sent, marked, not hidden
    box["games"]["9"]["updated"] = iso(200); (sc / "live_box_ncaab.json").write_text(json.dumps(box))
    assert SL.build("ncaamb", tmp_path, now)["games"][0]["flag"] is None and SL.card("ncaamb", tmp_path, "9", now)["flag"] is None      # feed down
