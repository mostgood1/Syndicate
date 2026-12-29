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
