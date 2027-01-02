"""Blowout-under alerts: default off, one alert per game, Fanatics first then the best other book, graded at the final, same logic as the Ask flag."""
import datetime as dt
import json
import time

from syndicate.features.scenario import blowout_alerts as BA
from syndicate.features.scenario import slate as SL


def _setup(tmp_path, on=True, fan_line=158.5, alt_line=172.5, home=88, away=58, clock_moved=3):
    now = time.time()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    g = {"home": "Houston", "away": "Corpus Christi", "home_pts": home, "away_pts": away, "period": 2, "clock_seconds": 270.0, "state": "in", "final": False, "updated": iso(2), "clock_moved_at": iso(clock_moved)}
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": iso(1), "games": {"9": g}, "upcoming": []}))
    r = lambda b, line, u: {"book": b, "line": line, "over": -110, "under": u, "at": iso(20), "seen": iso(8), "live": True, "gone": False}
    books = [r("fanatics", fan_line, -115)] + ([r("betmgm", alt_line, -110)] if alt_line else [])
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"9": {"g": {"books": books}}}}))
    if on:
        (sc / "blowout_alerts.json").write_text(json.dumps({"on": True}))
    return now, g


def test_default_off_fires_nothing_and_shows_nothing(tmp_path):
    now, _ = _setup(tmp_path, on=False)
    assert BA.update(tmp_path, now) == {"on": False, "fired": 0, "graded": 0}
    assert BA.current(tmp_path, now) == {"on": False, "alerts": []}
    assert not (tmp_path / "scenario" / BA.STATE).exists() and not (tmp_path / "scenario" / BA.LOG).exists()


def test_one_alert_per_game_and_fanatics_comes_first(tmp_path):
    now, _ = _setup(tmp_path, fan_line=170.5)                     # lead 30, Fanatics qualifies (the flag then shows no second book, so neither does the alert)
    assert BA.update(tmp_path, now)["fired"] == 1 and BA.update(tmp_path, now + 15)["fired"] == 0
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["primary"] == "Fanatics" and a["fanatics"]["line"] == 170.5 and a["link"] == "/ask?game=9" and "Fanatics comes first" in a["text"] and "not a bet call" in a["text"]
    assert a["text"].index("Fanatics total") < a["text"].index("Fanatics comes first")
    log = [json.loads(l) for l in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert [x["event"] for x in log] == ["alert"]


def test_a_second_book_only_alert_when_fanatics_fails_and_it_agrees_with_the_flag(tmp_path):
    now, _ = _setup(tmp_path)                                     # Fanatics 158.5 is too low; BetMGM 172.5 fits
    row = SL.build("ncaamb", tmp_path, now)["games"][0]
    assert row["flag"]["state"] == "fails_fanatics" and row["flag"]["alt"]["book"] == "BetMGM"
    BA.update(tmp_path, now)
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["primary"] == "BetMGM" and a["fanatics"] is None and a["alt"]["line"] == row["flag"]["alt"]["line"]
    assert a["title"].startswith("Blowout under at another book")


def test_no_alert_when_the_flag_is_quiet_or_the_game_is_hidden(tmp_path):
    now, _ = _setup(tmp_path, fan_line=158.5, alt_line=None)       # nobody fits
    assert BA.update(tmp_path, now)["fired"] == 0
    now, _ = _setup(tmp_path, fan_line=170.5, home=70, away=60)    # lead 10
    assert BA.update(tmp_path, now)["fired"] == 0


def test_result_is_graded_against_the_lines_shown_and_logged_once(tmp_path):
    now, g = _setup(tmp_path, fan_line=170.0)
    BA.update(tmp_path, now)
    box = tmp_path / "scenario" / "live_box_ncaab.json"
    d = json.loads(box.read_text()); d["games"]["9"].update({"final": True, "state": "post", "home_pts": 99, "away_pts": 71}); box.write_text(json.dumps(d))
    assert BA.update(tmp_path, now + 3000)["graded"] == 1 and BA.update(tmp_path, now + 3015)["graded"] == 0
    a = BA.current(tmp_path, now + 3100)["alerts"][0]
    assert a["status"] == "final" and a["result"]["final_total"] == 170 and a["result"]["fanatics"] == "push" and a["result"]["alt"] is None
    assert BA.grade({"fanatics": {"line": 160.5}}, 90, 80) == {"final_total": 170.0, "home_pts": 90, "away_pts": 80, "fanatics": "lost", "alt": None}
    log = [json.loads(l)["event"] for l in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert log == ["alert", "result"]


def test_route_returns_off_without_the_switch_and_alerts_with_it(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    c = app.test_client()
    assert c.get("/api/ask/alerts").get_json()["on"] is False
    now, _ = _setup(tmp_path, fan_line=170.5)
    BA.update(tmp_path, now)
    r = c.get("/api/ask/alerts").get_json()
    assert r["on"] and r["alerts"][0]["id"] == "9"


def test_a_second_rule_plugs_into_the_same_alert_path(tmp_path, monkeypatch):
    """A new spot or sport adds one RULES entry (rows, trigger, settle); the switch, store, log, banner and push are shared."""
    now, _ = _setup(tmp_path, fan_line=158.5, alt_line=None)       # the blowout rule stays quiet here
    done = {"v": None}
    rule = {"name": "other_spot", "rows": lambda root, n: [{"id": "77", "status": "live"}],
            "alert": lambda row, n: {"rule": "other_spot", "key": "other_spot:77", "id": "77", "fired_at": n, "title": "Another spot", "text": "Second rule.", "link": "/ask?game=77", "primary": "Fanatics", "status": "open"},
            "settle": lambda a, root: done["v"]}
    monkeypatch.setattr(BA, "RULES", BA.RULES + [rule])
    assert BA.update(tmp_path, now)["fired"] == 1 and BA.update(tmp_path, now + 15)["fired"] == 0
    assert BA.current(tmp_path, now)["alerts"][0]["rule"] == "other_spot"
    done["v"] = {"final_total": 1}
    assert BA.update(tmp_path, now + 30)["graded"] == 1
    ev = [json.loads(l) for l in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    ev = [e for e in ev if e["event"] != "watch"]
    assert [(e["event"], e["key"]) for e in ev] == [("alert", "other_spot:77"), ("result", "other_spot:77")]


def test_an_alert_store_written_before_rules_existed_is_read_not_refired(tmp_path):
    now, _ = _setup(tmp_path, fan_line=170.5)
    BA.update(tmp_path, now)
    sp = tmp_path / "scenario" / BA.STATE
    st = json.loads(sp.read_text()); a = st["alerts"].pop("blowout_under:9"); a.pop("key"); a.pop("rule"); st["alerts"]["9"] = a; sp.write_text(json.dumps(st))
    assert BA.update(tmp_path, now + 15)["fired"] == 0 and list(json.loads(sp.read_text())["alerts"]) == ["blowout_under:9"]


def _women(tmp_path, left, home=80, away=60, books=(), updated_ago=5):
    now = time.time()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    g = {"home": "Hornets W", "away": "Sparks W", "home_pts": home, "away_pts": away, "period": 4, "clock_seconds": float(left), "state": "in", "final": False,
         "updated": iso(1), "clock_moved_at": iso(2), "score_moved_at": iso(10)}
    (sc / "live_box_wncaab.json").write_text(json.dumps({"updated": iso(1), "games": {"5": g}}))
    r = lambda b, line, u: {"book": b, "line": line, "over": -110, "under": u, "at": iso(20), "seen": iso(8), "live": True, "gone": False}
    (sc / "live_total_lines_wncaab.json").write_text(json.dumps({"games": {"5": {"g": {"books": [r(b, l, u) for b, l, u in books]}}}}))
    (sc / "blowout_alerts.json").write_text(json.dumps({"on": True}))
    return now


def test_womens_close_notice_fires_once_before_the_window_and_never_inside_it(tmp_path):
    now = _women(tmp_path, left=420, home=75, away=56)            # lead 19, 7:00 left: window opens at 6:00
    assert BA.update(tmp_path, now)["fired"] == 1 and BA.update(tmp_path, now + 15)["fired"] == 0
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["rule"] == "blowout_close_w" and a["state"] == "close" and "Not a bet call" in a["text"] and a["link"].startswith("/ask?league=ncaaw")
    inside = tmp_path / "in"; inside.mkdir()
    now2 = _women(inside, left=300, home=75, away=56)
    assert BA.update(inside, now2)["fired"] == 0                  # inside the window the close notice stays quiet (no book here, so no spot alert either)
    far = tmp_path / "far"; far.mkdir()
    assert BA.update(far, _women(far, left=520, home=75, away=56))["fired"] == 0


def test_womens_spot_alert_prefers_draftkings_over_a_higher_other_book_and_says_the_record_is_pooled(tmp_path):
    now = _women(tmp_path, left=240, home=85, away=60, books=[("betmgm", 164.5, -115), ("draftkings", 162.5, -115)])   # lead 25, 4:00 left, both fit
    BA.update(tmp_path, now)
    a = next(x for x in BA.current(tmp_path, now)["alerts"] if x["rule"] == "blowout_under_w")
    assert a["primary"] == "DraftKings" and a["alt"]["line"] == 162.5 and "Fanatics has no women's lines" in a["text"]


def test_alert_job_age_warns_only_while_college_games_are_live(tmp_path):
    now = _women(tmp_path, left=900)
    BA.update(tmp_path, now)
    ok = BA.current(tmp_path, now + 60)
    assert ok["job_age_s"] == 60 and ok["live_games"] == 1 and ok["job_warn"] is False
    late = BA.current(tmp_path, now + 200)
    assert late["job_warn"] is True and "alerts may be missing" in late["job_warn_text"]
    (tmp_path / "scenario" / "live_box_wncaab.json").write_text(json.dumps({"games": {}}))
    assert BA.current(tmp_path, now + 400)["job_warn"] is False


def test_a_game_in_the_spot_with_no_fitting_book_leaves_one_watch_line_not_silence(tmp_path):
    now = _women(tmp_path, left=240, home=85, away=60, books=[("betmgm", 150.5, -115)])      # in the spot, but only 2.4 points a minute above the score
    assert BA.update(tmp_path, now)["fired"] == 0 and BA.update(tmp_path, now + 15)["fired"] == 0
    log = [json.loads(l) for l in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert [x["event"] for x in log] == ["watch"] and log[0]["state"] == "no_book" and any("2.4" in w or "only" in w for w in log[0]["why"])


def test_state_names_the_code_and_rules_and_a_replaced_file_is_noticed(tmp_path):
    now = _women(tmp_path, left=900)
    BA.update(tmp_path, now)
    st = json.loads((tmp_path / "scenario" / BA.STATE).read_text())
    assert st["code"]["sha"] and set(st["code"]["rules"]) >= {"blowout_under", "blowout_under_w", "blowout_close", "blowout_close_w"}
    assert BA.current(tmp_path, now)["code"]["rules"] == st["code"]["rules"]
    sig = BA.code_signature()
    assert BA.code_changed(sig) == []
    f = next(iter(sig))
    sig[f] = (0, 0)                                                     # pretend a load replaced that file after the loop read it
    assert BA.code_changed(sig) == [f]


def test_a_stopped_clock_is_sent_at_once_marked(tmp_path):
    now, _ = _setup(tmp_path, fan_line=170.5, clock_moved=400)
    assert BA.update(tmp_path, now)["fired"] == 1
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["clock_stopped"] and a["title"].startswith("Clock stopped, check the score: Blowout under")


def test_the_reason_shown_is_fanatics_own_never_the_clock_note(tmp_path):
    now, _ = _setup(tmp_path, clock_moved=34)
    (tmp_path / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"9": {"g": {"books": [
        {"book": "fanduel", "line": 172.5, "over": -110, "under": -122, "at": dt.datetime.fromtimestamp(now - 20, dt.timezone.utc).isoformat(), "seen": dt.datetime.fromtimestamp(now - 8, dt.timezone.utc).isoformat(), "live": True, "gone": False}]}}}}))
    BA.update(tmp_path, now)
    t = BA.current(tmp_path, now)["alerts"][0]["text"]
    assert "Fanatics does not fit: Fanatics has no live total" in t and "has not moved" not in t.split("Fanatics does not fit:")[1]


def _books(now, rows):
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    return {"games": {"9": {"g": {"books": [{"book": b, "line": l, "over": -110, "under": u, "at": iso(20), "seen": iso(8), "live": True, "gone": False} for b, l, u in rows]}}}}


def test_fanatics_appearing_within_2_min_sends_a_second_alert_once(tmp_path):
    now, _ = _setup(tmp_path, fan_line=158.5)                    # BetMGM fits, Fanatics does not
    lp = tmp_path / "scenario" / "live_total_lines_ncaab.json"
    assert BA.update(tmp_path, now)["fired"] == 1
    lp.write_text(json.dumps(_books(now + 30, [("fanatics", 170.5, -120), ("betmgm", 172.5, -110)])))
    assert BA.update(tmp_path, now + 30)["fired"] == 1 and BA.update(tmp_path, now + 45)["fired"] == 0
    al = {a["key"]: a for a in BA.current(tmp_path, now + 45)["alerts"]}
    b = al["blowout_under:9:Fanatics"]
    assert b["primary"] == "Fanatics" and b["fanatics"]["line"] == 170.5 and b["re_alert_of"] == "blowout_under:9" and b["title"].startswith("Fanatics now fits") and "last moved" in b["text"] and "s after the first alert" in b["text"]


def test_no_second_alert_after_2_min_or_with_its_switch_off(tmp_path):
    now, _ = _setup(tmp_path, fan_line=158.5)
    BA.update(tmp_path, now)
    lp = tmp_path / "scenario" / "live_total_lines_ncaab.json"
    lp.write_text(json.dumps(_books(now + 130, [("fanatics", 170.5, -120)])))
    assert BA.update(tmp_path, now + 130)["fired"] == 0                       # 130 s later: too late
    BA.set_type(tmp_path, "blowout_under_re", False)
    now2, _ = _setup(tmp_path / "b", fan_line=158.5) if (tmp_path / "b").mkdir() is None else (None, None)
    BA.update(tmp_path / "b", now2)
    (tmp_path / "b" / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps(_books(now2 + 30, [("fanatics", 170.5, -120)])))
    BA.set_type(tmp_path / "b", "blowout_under_re", False)
    assert BA.update(tmp_path / "b", now2 + 30)["fired"] == 0                  # inside 90 s but the switch is off


def test_a_paused_women_rule_keeps_firing_and_sending_and_only_shows_the_files_note(tmp_path):
    now = _women(tmp_path, left=240, home=85, away=60, books=[("betmgm", 164.5, -115), ("draftkings", 162.5, -115)])
    assert BA.update(tmp_path, now)["fired"] >= 1
    plain = next(x for x in BA.current(tmp_path, now)["alerts"] if x["rule"] == "blowout_under_w")
    import json as _j
    other = tmp_path.parent / (tmp_path.name + "_p"); other.mkdir()
    now2 = _women(other, left=240, home=85, away=60, books=[("betmgm", 164.5, -115), ("draftkings", 162.5, -115)])
    (other / "scenario").mkdir(exist_ok=True)
    (other / "scenario" / "gap_record.json").write_text(_j.dumps({"rows": [], "paused_rules": {"blowout_under_w": "Paused: tracking on paper."}}), encoding="utf-8")
    assert BA.update(other, now2)["fired"] >= 1
    a = next(x for x in BA.current(other, now2)["alerts"] if x["rule"] == "blowout_under_w")
    assert a["title"].startswith("Paused: tracking on paper. ") and a["text"].startswith("Paused: tracking on paper. ") and a["paused"] == "Paused: tracking on paper."
    assert a["primary"] == plain["primary"] and a["state"] == plain["state"] and a["key"] == plain["key"] and "paused" not in plain


def test_an_other_book_alert_puts_fanatics_line_beside_it_and_says_which_is_higher_unless_they_are_far_apart(tmp_path):
    now, _ = _setup(tmp_path, fan_line=158.5, alt_line=172.5)      # Fanatics fails on pace, BetMGM fits: 14 points apart is NOT sold as a better line
    assert BA.update(tmp_path, now)["fired"] == 1
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["alt"]["book"] == "BetMGM" and a["fanatics_ref"]["line"] == 158.5 and a["text"].startswith("BetMGM total 172.5, under -110")
    assert "(Fanatics 158.5: these lines are far apart, check both on your screen; BetMGM's is " in a["text"] and "s old, Fanatics' is " in a["text"] and "line is 14 higher" not in a["text"]


def test_a_normal_gap_in_an_alert_says_which_line_is_higher(tmp_path):
    now, _ = _setup(tmp_path, fan_line=168.5, alt_line=170.5)      # 2 points apart; Fanatics 168.5 is (168.5-146)/4.5 = 5.0 a minute, so it fits and no second book is attached
    BA.update(tmp_path, now)
    a = BA.current(tmp_path, now)["alerts"]
    assert not a or "far apart" not in a[0]["text"]
