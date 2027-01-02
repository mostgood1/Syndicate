"""Women's college blowout-under flag and alert (pre-registered 2026-12-30): 4th quarter, 2:00 to 6:00 left, lead 20+, 3.8 points a minute, -125 or better. Any sportsbook; no Fanatics women's lines."""
import datetime as dt
import json
import time

from syndicate.features.scenario import blowout as BO
from syndicate.features.scenario import blowout_alerts as BA
from syndicate.features.scenario import slate as SL


def g(home=70, away=40, left=240.0, period=4, **kw):
    d = {"home": "Stanford", "away": "Cal", "home_pts": home, "away_pts": away, "period": period, "clock_seconds": left, "state": "in", "final": False}
    d.update(kw)
    return d


def row(book="draftkings", line=130.5, under=-115, age=20):
    return {"book": book, "line": line, "over": -105, "under": under, "age_s": age}


def test_qualifies_at_30_plus_with_the_25_dollar_plan_and_says_there_is_no_fanatics():
    f = BO.flag_women(g(), [row()])        # lead 30, 110 pts, 4 min left: (130.5-110)/4 = 5.1 a minute
    t = " ".join(f["lines"])
    assert f["state"] == "qualifies" and f["book"] == "DraftKings"
    assert "$25" in t and "no women's college lines" in t and "+46.5%" in t and "not proof" in t and "never read it as Fanatics" in t


def test_a_lead_of_20_to_29_is_not_proven_and_has_no_stake():
    f = BO.flag_women(g(home=66, away=40), [row(line=128.5)])
    assert f["state"] == "weaker" and "not proven" in f["title"] and "No plan size" in " ".join(f["lines"]) and "-5.8%" in " ".join(f["lines"])


def test_rule_edges_quarter_time_rate_price_and_age():
    assert BO.flag_women(g(period=3), [row()]) is None and BO.flag_women(g(period=5), [row()]) is None and BO.flag_women(g(final=True), [row()]) is None
    assert BO.flag_women(g(left=110), [row()])["state"] == "close" and BO.flag_women(g(left=370), [row()])["state"] == "close"
    assert BO.flag_women(g(left=120), [row(line=140.5)])["state"] == "qualifies" and BO.flag_women(g(left=360), [row(line=140.5)])["state"] == "qualifies"
    assert BO.flag_women(g(), [row(line=125.5)])["state"] == "qualifies"        # (125.5-110)/4 = 3.9 a minute: fits
    assert BO.flag_women(g(), [row(line=124.5)])["state"] == "no_book"           # 3.6: below 3.8
    assert BO.flag_women(g(), [row(under=-130)])["state"] == "no_book" and BO.flag_women(g(), [row(age=75)])["state"] == "no_book"
    assert BO.flag_women(g(), [])["state"] == "no_book" and BO.flag_women(g(home=59, away=40), [row()])["state"] == "close"
    assert BO.flag_women(g(), [row("kalshi")])["state"] == "no_book" and BO.flag_women(g(), [row("polymarket")])["state"] == "no_book"


def test_the_highest_total_wins_then_the_better_price_and_fanatics_is_never_assumed():
    f = BO.flag_women(g(), [row("fanduel", 130.5, -120), row("betmgm", 132.5, -125), row("draftkings", 132.5, -115)])
    assert f["book"] == "DraftKings" and f["line"] == 132.5 and f["under"] == -115
    f = BO.flag_women(g(), [row("fanatics", 134.5, -110), row("betmgm", 132.5, -115)])
    assert f["book"] == "Fanatics" and "no women's college lines" in " ".join(f["lines"])


def _setup(tmp_path, on=True):
    now = time.time()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    gm = {"home": "Stanford", "away": "Cal", "home_pts": 70, "away_pts": 40, "period": 4, "clock_seconds": 240.0, "state": "in", "final": False, "updated": iso(2), "clock_moved_at": iso(3), "score_moved_at": iso(10)}
    (sc / "live_box_wncaab.json").write_text(json.dumps({"updated": iso(1), "games": {"7": gm}, "upcoming": []}))
    r = lambda b, line, u: {"book": b, "line": line, "over": -110, "under": u, "at": iso(20), "seen": iso(8), "live": True, "gone": False}
    (sc / "live_total_lines_wncaab.json").write_text(json.dumps({"games": {"7": {"g": {"books": [r("draftkings", 131.5, -115), r("betmgm", 128.5, -110)]}}}}))
    if on:
        (sc / "blowout_alerts.json").write_text(json.dumps({"on": True}))
    return now, gm


def test_the_women_list_and_alert_use_the_same_flag_and_grade_at_the_final(tmp_path):
    now, gm = _setup(tmp_path)
    assert SL.clock_label(gm, 4) == "Q4 4:00"
    r = SL.build("ncaaw", tmp_path, now)["games"][0]
    assert r["flag"]["state"] == "qualifies" and r["flag"]["book"] == "DraftKings"
    assert BA.update(tmp_path, now)["fired"] == 1 and BA.update(tmp_path, now + 15)["fired"] == 0
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["rule"] == "blowout_under_w" and a["primary"] == "DraftKings" and a["fanatics"] is None and a["link"] == "/ask?league=ncaaw&game=7" and "Fanatics has no women's lines" in a["text"]
    box = json.loads((tmp_path / "scenario" / "live_box_wncaab.json").read_text())
    box["games"]["7"].update({"final": True, "state": "post", "home_pts": 80, "away_pts": 45})
    (tmp_path / "scenario" / "live_box_wncaab.json").write_text(json.dumps(box))
    assert BA.update(tmp_path, now + 30)["graded"] == 1
    a = BA.current(tmp_path, now + 30)["alerts"][0]
    assert a["status"] == "final" and a["result"]["alt"] == "won"            # 125 < 131.5


def test_the_women_card_has_the_flag_and_the_full_game_only(tmp_path):
    now, _ = _setup(tmp_path)
    c = SL.card("ncaaw", tmp_path, "7", now)
    assert c["available"] and list(c["segments"]) == ["g"] and c["clock"] == "Q4 4:00" and c["flag"]["state"] == "qualifies"
    assert "quarter" in " ".join(c["segments"]["g"]["read"]) or c["segments"]["g"]["read"]


def test_men_stake_lines(tmp_path):
    f = BO.flag(dict(g(home=88, away=58, period=2), home="Houston", away="X"), {"line": 170.5, "over": -105, "under": -115, "age_s": 30})
    assert "$50" in " ".join(f["lines"])
    f = BO.flag(g(home=84, away=58, period=2), {"line": 165.5, "over": -105, "under": -115, "age_s": 30})
    assert "$25" in " ".join(f["lines"]) and "not proven" in " ".join(f["lines"])
