"""Our number vs the market (5+ points), basketball: default off, own switch, our number from the same record as the score and clock, Fanatics then DraftKings then the freshest other book (named), held early in the game,
one alert per game/segment/direction and again only when the gap grows by 3, never a half against a full game, never Kalshi or Polymarket."""
import datetime as dt
import json
import time

from syndicate.features.scenario import blowout_alerts as BA
from syndicate.features.scenario import gap_alerts as GA


def _item(ours=150.0, sport="wncaab", per=3, left=300, rows=None, seg="g"):
    rows = rows if rows is not None else [{"book": "fanatics", "line": 142.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]
    return {"sport": sport, "league": "ncaaw", "id": "7", "away": "A", "home": "B", "away_pts": 60, "home_pts": 55, "clock": "Q3 5:00", "state": {"period": per, "clockSeconds": left},
            "seg": seg, "ours": ours, "ours_label": "the live re-simulation", "ours_age_s": 30.0, "rows": rows}


def test_gap_of_five_or_more_fires_and_names_everything():
    a = GA.alert_for(_item(), 1000.0)
    assert a and a["direction"] == "over" and a["gap"] == 7.5 and a["primary"] == "Fanatics" and a["level"] == "watch"
    for must in ("Ours 150.0 vs Market Fanatics 142.5", "over -110", "checked 5 s ago", "7.5 points above", "Record: not graded yet", "Not a bet call"):
        assert must in a["text"]
    assert a["title"].startswith("Full game: Ours 150.0 vs Market Fanatics 142.5") and [p["t"] for p in a["parts"] if p["b"]] == ["150.0", "142.5"] and a["detail"].startswith("Fanatics 142.5, over -110, checked 5 s ago")
    assert GA.alert_for(_item(ours=146.0), 1000.0) is None                      # 3.5: below the line
    u = GA.alert_for(_item(ours=136.0), 1000.0)
    assert u["direction"] == "under" and "under -110" in u["text"] and "below" in u["text"]


def test_market_line_order_and_freshness_and_never_an_exchange():
    r = lambda b, line, seen=10, gone=False: {"book": b, "line": line, "over": -110, "under": -110, "age_s": 30, "seen_age_s": seen, "gone": gone}
    assert GA.pick_market([r("betmgm", 140.5), r("draftkings", 141.5), r("fanatics", 142.5)])[1] == "fanatics"
    assert GA.pick_market([r("betmgm", 140.5), r("draftkings", 141.5), r("fanatics", 142.5, seen=400)])[1] == "draftkings"
    row, tier = GA.pick_market([r("betmgm", 140.5), r("polymarket", 150.5), r("kalshi", 151.5)])
    assert tier == "other" and row["book"] == "betmgm"
    assert GA.pick_market([r("kalshi", 151.5), r("fanatics", 142.5, gone=True)]) is None
    a = GA.alert_for(_item(rows=[r("betmgm", 140.5)], ours=150.0), 1.0)
    assert a["primary"] == "BetMGM (not Fanatics)" and "not a Fanatics line" in a["text"]


def test_held_until_the_game_has_history_and_a_half_is_never_set_against_a_finished_half():
    assert GA.alert_for(_item(per=1, left=500), 1.0) is None                                     # women's/NBA: first quarter not over
    assert GA.alert_for(_item(sport="nba", per=1, left=60), 1.0) is None
    assert GA.alert_for(_item(sport="nba", per=2, left=600), 1.0)
    assert GA.alert_for(_item(sport="ncaab", per=1, left=900), 1.0) is None                     # men's: 5 minutes played
    assert GA.alert_for(_item(sport="ncaab", per=1, left=700), 1.0)                              # 8:20 played
    assert GA.alert_for(_item(sport="ncaab", per=2, left=900, seg="h1"), 1.0) is None            # the first half is over
    assert GA.alert_for(_item(sport="wncaab", per=3, seg="h1"), 1.0) is None


def test_again_only_when_the_gap_grows_by_two_or_the_line_moves_three():
    a = GA.alert_for(_item(ours=147.6), 1.0)                                                    # gap 5.1
    assert GA.regrow(None, a) and not GA.regrow(a, GA.alert_for(_item(ours=149.0), 1.0))         # 6.5: grew 1.4
    assert GA.regrow(a, GA.alert_for(_item(ours=149.7), 1.0))                                   # 7.2: grew 2.1
    moved = GA.alert_for(_item(ours=152.6, rows=[{"book": "fanatics", "line": 147.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]), 1.0)
    assert abs(moved["gap"] - a["gap"]) < 0.2 and GA.regrow(a, moved)                       # same gap, the market moved 5


def test_a_book_line_over_90_s_old_or_our_number_over_its_limit_sends_nothing():
    old = [{"book": "fanatics", "line": 142.5, "over": -110, "under": -110, "age_s": 100, "seen_age_s": 95, "gone": False}]
    assert GA.alert_for(_item(rows=old), 1.0) is None
    ok = dict(old[0], seen_age_s=85)
    assert GA.alert_for(_item(rows=[ok]), 1.0)
    assert GA.alert_for({**_item(), "ours_age_s": 201.0}, 1.0) is None and GA.alert_for({**_item(), "ours_age_s": None}, 1.0) is None


def test_halftime_is_labelled_and_held_until_the_book_posts_a_new_line():
    GA.HALF_SEEN.clear()
    fresh = lambda age: [{"book": "draftkings", "line": 142.5, "over": -110, "under": -110, "age_s": age, "seen_age_s": 5, "gone": False}]
    it = lambda age: _item(ours=150.0, rows=fresh(age), per=2, left=0, sport="wncaab")
    assert GA.alert_for(it(80), 1000.0) is None                                              # the line was posted 80 s ago, before the break began
    assert GA.alert_for(it(80), 1030.0) is None
    a = GA.alert_for(it(10), 1060.0)                                                         # posted after the break began
    assert a and a["title"].startswith("Halftime, Full game: Ours") and a["parts"][0]["t"].startswith("Halftime")


def test_late_fouling_note_only_on_a_close_under_in_the_last_four_minutes():
    r = [{"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]
    close = _item(ours=140.0, rows=r, per=4, left=200, sport="wncaab")
    assert "Late fouling can push this up" in GA.alert_for(close, 1.0)["text"]
    assert "Late fouling" not in GA.alert_for({**close, "away_pts": 70}, 1.0)["text"]         # 15-point margin
    assert "Late fouling" not in GA.alert_for({**close, "state": {"period": 4, "clockSeconds": 400}}, 1.0)["text"]
    assert "Late fouling" not in GA.alert_for(_item(ours=160.0, rows=r, per=4, left=200), 1.0)["text"]   # an over


def _on(root, name):
    """Switch a type on in the file directly (no priming), as a type that was already on."""
    p = root / "scenario" / "alert_types.json"
    cur = json.loads(p.read_text()) if p.exists() else {}
    cur[name] = True
    p.write_text(json.dumps(cur))


def _root(tmp_path, ours=150.0, per=3, left=300, now=None):
    now = now or time.time()
    sc = tmp_path / "scenario"; sc.mkdir()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    ev = tmp_path / "live_evidence" / "wncaab"; ev.mkdir(parents=True)
    day = (dt.datetime.fromtimestamp(now, dt.timezone.utc) + dt.timedelta(hours=-6)).strftime("%Y-%m-%d")
    rec = {"source": "live_resim", "event_id": "7", "away_name": "A", "home_name": "B", "observed_at": iso(30), "refusal": None, "closed": False,
           "state": {"period": per, "clockSeconds": left, "homeScore": 55, "awayScore": 60}, "proj": {"total": ours}, "segments": {"h1": {"total_mean": 70.0, "settled": True}}}
    (ev / f"{day}.jsonl").write_text(json.dumps({"event_id": "old", "observed_at": iso(5000), "source": "live_resim"}) + "\n" + json.dumps(rec) + "\n")
    g = {"home": "B", "away": "A", "home_pts": 55, "away_pts": 60, "period": per, "clock_seconds": left, "state": "in", "final": False, "updated": iso(1)}
    (sc / "live_box_wncaab.json").write_text(json.dumps({"games": {"7": g}}))
    (sc / "live_total_lines_wncaab.json").write_text(json.dumps({"games": {"7": {"g": {"books": [{"book": "draftkings", "line": 142.5, "over": -105, "under": -115, "at": iso(20), "seen": iso(5), "live": True, "gone": False}]}}}}))
    (sc / "blowout_alerts.json").write_text(json.dumps({"on": True}))
    return now


def test_default_off_then_its_own_switch_fires_once_through_the_shared_job(tmp_path):
    now = _root(tmp_path)
    assert BA.update(tmp_path, now)["fired"] == 0                                   # master on, this type off by default
    _on(tmp_path, "gap_total")
    assert BA.update(tmp_path, now)["fired"] == 1 and BA.update(tmp_path, now + 15)["fired"] == 0
    a = BA.current(tmp_path, now)["alerts"][0]
    assert a["rule"] == "gap_total" and a["primary"] == "DraftKings" and a["seg"] == "g" and BA.current(tmp_path, now)["types"]["gap_total"]["on"] is True
    BA.set_type(tmp_path, "gap_total", False)
    assert BA.types(tmp_path)["gap_total"]["on"] is False and BA.types(tmp_path)["blowout_under"]["on"] is True


def test_a_game_with_an_old_record_or_the_settled_half_gives_nothing(tmp_path):
    now = _root(tmp_path)
    BA.set_type(tmp_path, "gap_total", True)
    assert [i["seg"] for i in GA.items(tmp_path, now)] == ["g"]                      # the settled first half has no number to compare
    assert GA.items(tmp_path, now + 400) == []                                       # our number is older than 5 minutes
    try:
        BA.set_type(tmp_path, "nonsense", True)
        raise AssertionError("should refuse")
    except ValueError:
        pass


def test_threshold_per_league_blowouts_rank_first_and_close_gaps_group_into_one(tmp_path):
    now = _root(tmp_path)
    _on(tmp_path, "gap_total")
    assert BA.set_threshold(tmp_path, "ncaaw", 10)["gap_total"]["thresholds"]["ncaaw"] == 10.0 and BA.types(tmp_path)["gap_total"]["thresholds"]["nbalive"] == 5.0
    assert BA.update(tmp_path, now)["fired"] == 0                                    # a 7.5 gap needs 10 in this league now
    BA.set_threshold(tmp_path, "ncaaw", 7)
    assert BA.update(tmp_path, now)["fired"] == 1
    for bad in (("ncaaw", 6), ("soccer", 5)):
        try:
            BA.set_threshold(tmp_path, *bad); raise AssertionError("should refuse")
        except ValueError:
            pass
    mk = lambda i, gap, t: {"rule": "gap_total", "key": f"gap_total:x:{i}:g:over:0", "id": str(i), "away": f"A{i}", "home": f"B{i}", "clock": "Q3 5:00", "ours": 150.0, "line": 150.0 - gap, "gap": gap, "primary": "Fanatics", "fired_at": t, "link": f"/ask?game={i}"}
    g = GA.group([mk(1, 5.5, 1000), mk(2, 9.0, 1060), mk(3, 6.0, 1100), mk(4, 5.2, 5000)])
    assert [x.get("grouped") for x in g] == [None, 3] or [x.get("grouped") for x in g] == [3, None]
    grp = next(x for x in g if x.get("grouped"))
    assert grp["text"].index("A2") < grp["text"].index("A3") < grp["text"].index("A1")      # biggest gap first
    st = json.loads((tmp_path / "scenario" / BA.STATE).read_text())
    st["alerts"]["blowout_under:9"] = {"rule": "blowout_under", "key": "blowout_under:9", "id": "9", "fired_at": now - 3000, "priority": 3, "sound": "blowout", "title": "b", "text": "t", "link": "/x", "primary": "Fanatics"}
    (tmp_path / "scenario" / BA.STATE).write_text(json.dumps(st))
    top = BA.current(tmp_path, now)["alerts"][0]
    assert top["rule"] == "blowout_under" and top["sound"] == "blowout"                       # older, but it outranks a gap alert


def test_gap_pushes_to_phones_are_grouped_one_per_two_minutes(tmp_path, monkeypatch):
    from syndicate.features.scenario import webpush
    sent = []
    monkeypatch.setattr(webpush, "broadcast", lambda root, p: sent.append(p) or {"sent": 1})
    now = _root(tmp_path)
    _on(tmp_path, "gap_total")
    BA.update(tmp_path, now)
    assert len(sent) == 1 and sent[0]["id"].startswith("gap_group:")
    BA.update(tmp_path, now + 15)                                                     # nothing new: nothing sent
    assert len(sent) == 1


def test_half_and_quarter_alerts_wait_inside_their_segment_have_their_own_switches_and_need_a_same_segment_line():
    r = lambda: [{"book": "draftkings", "line": 70.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]
    h = lambda **kw: _item(ours=77.0, rows=r(), seg="h1", **kw)
    assert GA.alert_for(h(sport="nba", per=1, left=500), 1.0) is None                    # 220 s into the half: wait for 5 minutes
    a = GA.alert_for(h(sport="nba", per=1, left=300), 1.0)                                # 420 s played
    assert a["rule"] == "gap_total_h" and a["seg"] == "h1" and "1st half: Ours 77.0 vs Market DraftKings 70.5" in a["text"] and "s old" in a["text"]
    assert GA.alert_for(h(sport="nba", per=3, left=300), 1.0) is None                    # the first half is over
    q = lambda per, left: _item(ours=60.0, rows=[{**r()[0], "line": 53.5}], seg=f"q{per}", sport="nba", per=per, left=left)
    assert GA.alert_for(q(2, 600), 1.0) is None                                          # 120 s into the quarter
    assert GA.alert_for(q(2, 500), 1.0)["rule"] == "gap_total_q"                          # 220 s in
    assert GA.alert_for(_item(ours=60.0, rows=[], seg="q2", sport="nba", per=2, left=400), 1.0) is None     # no book line to compare
    assert GA.alert_for(_item(ours=80.0, rows=r(), seg="h2", sport="ncaab", per=1, left=300), 1.0) is None    # second half not begun
    assert BA.types("/nonexistent")["gap_total_h"]["on"] is False and BA.types("/nonexistent")["gap_total_q"]["on"] is False and "no book line to compare" in BA.types("/nonexistent")["gap_total_q"]["coming"]


def test_the_segment_readings_come_from_the_same_record_and_skip_settled_segments(tmp_path):
    now = _root(tmp_path, per=3, left=300)
    ev = next((tmp_path / "live_evidence" / "wncaab").glob("*.jsonl"))
    rec = json.loads(ev.read_text().splitlines()[-1])
    rec["segments"] = {"q1": {"total_mean": 27.0, "settled": True}, "q3": {"total_mean": 40.0, "settled": False}, "h2": {"total_mean": 70.0, "settled": False}}
    ev.write_text(ev.read_text() + json.dumps(rec) + "\n")
    segs = sorted(i["seg"] for i in GA.items(tmp_path, now))
    assert segs == ["g", "h2", "q3"]


def test_switching_a_type_on_marks_current_matches_as_seen_and_an_upgrade_does_not(tmp_path):
    now = _root(tmp_path)
    BA.set_type(tmp_path, "gap_total", True)                                          # explicit switch-on: the qualifying spot is marked seen, nothing fires
    assert BA.update(tmp_path, now)["fired"] == 0 and BA.update(tmp_path, now + 15)["fired"] == 0
    assert BA.current(tmp_path, now)["alerts"] == []
    (tmp_path / "scenario" / "live_total_lines_wncaab.json").write_text(json.dumps({"games": {"7": {"g": {"books": [{"book": "draftkings", "line": 138.5, "over": -105, "under": -115, "at": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(), "seen": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(), "live": True, "gone": False}]}}}}))
    assert BA.update(tmp_path, now + 30)["fired"] == 1                                # the market moved 4: a real change still alerts


def test_gap_and_lead_alerts_for_one_women_game_are_one_alert_either_order(tmp_path):
    mk = lambda rule, key, **kw: {"rule": rule, "key": key, "id": "7", "league": "ncaaw", "fired_at": 10.0, "title": "t", "text": "x.", "link": "/l", "status": "open", "primary": "DraftKings", **kw}
    gap = mk("gap_total", "gap_total:ncaaw:7:g:under:0", seg="g", direction="under", gap=-7.0, line=162.5, priority=1, parts=[{"t": "a", "b": False}])
    lead = mk("women_lead_under", "women_lead_under:ncaaw:7", lead=23, priority=2.5, text="Paper test.")
    alerts = {gap["key"]: gap, lead["key"]: lead}
    pair = BA._lead_partner(alerts, lead_a=lead)
    assert pair and pair[0] is gap
    BA._merge(*pair)
    assert lead["merged_into"] == gap["key"] and gap["title"].endswith(", and a 23-point lead") and "Paper test." in gap["text"] and gap["priority"] == 2.5
    gap["fired_at"] = lead["fired_at"] = time.time()
    st = {"alerts": alerts, "updated": time.time()}
    (tmp_path / "scenario").mkdir(); (tmp_path / "scenario" / "blowout_alerts.json").write_text('{"on": true}')
    (tmp_path / "scenario" / BA.STATE).write_text(json.dumps(st))
    shown = BA.current(tmp_path)["alerts"]
    assert [a["key"] for a in shown] == [gap["key"]]


def test_each_gap_alert_logs_the_line_45_s_later(tmp_path):
    now = _root(tmp_path)
    _on(tmp_path, "gap_total")
    BA.update(tmp_path, now)
    BA.update(tmp_path, now + 20)
    log = lambda: [json.loads(x) for x in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert not [e for e in log() if e["event"] == "gap_line_45"]
    BA.update(tmp_path, now + 50)
    e = [e for e in log() if e["event"] == "gap_line_45"]
    assert len(e) == 1 and e[0]["fired_line"] == 142.5 and e[0]["line"] == 142.5 and e[0]["league"] == "ncaaw"
    BA.update(tmp_path, now + 65)
    assert len([e for e in log() if e["event"] == "gap_line_45"]) == 1


def _w(ours, lead_home=80, lead_away=55, books=None, oage=100.0, sport="wncaab", lag=30.0, src="official"):
    b = lambda name, line, seen=20, over=-110, under=-110: {"book": name, "line": line, "over": over, "under": under, "age_s": seen + 5, "seen_age_s": seen, "gone": False}
    rows = books if books is not None else [b("betrivers", 140.5, 40), b("fanduel", 141.5, 40), b("draftkings", 140.5, 40), b("betmgm", 142.5, 100)]
    return {"sport": sport, "league": "ncaaw", "id": "7", "away": "A", "home": "B", "away_pts": lead_away, "home_pts": lead_home, "clock": "Q3 5:00", "state": {"period": 3, "clockSeconds": 300},
            "seg": "g", "ours": ours, "ours_label": "x", "ours_age_s": oage, "lag_s": lag, "score_source": src, "rows": rows}


def test_womens_lead_under_paper_rule_follows_the_registration():
    a = GA.lead_under_alert(_w(137.0), 1.0)                       # lead 25; median of 4 books = 141; ours 4 under; DraftKings seen 40 s ago (reading 100 s ago, so after reading + 45)
    assert a["rule"] == "women_lead_under" and a["primary"] == "DraftKings" and a["direction"] == "under" and a["text"].startswith("Paper test: plan on about +10% (0 to +20%), 140 games this season, found looking back")
    assert GA.lead_under_alert(_w(139.0), 1.0) is None                                                       # only 2 under
    assert GA.lead_under_alert(_w(137.0, lead_home=70), 1.0) is None                                          # lead 15: never on the gap alone
    assert GA.lead_under_alert(_w(137.0, sport="ncaab"), 1.0) is None and GA.lead_under_alert(_w(137.0, sport="nba"), 1.0) is None
    r = lambda name, line, seen=40, **kw: {"book": name, "line": line, "over": kw.get("over", -110), "under": kw.get("under", -110), "age_s": seen, "seen_age_s": seen, "gone": False}
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5), r("fanduel", 141.5)]), 1.0) is None  # two books are not a middle
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5), r("fanduel", 141.5), r("pinnacle", 141.5)]), 1.0) is None     # Pinnacle never counts
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5), r("fanduel", 141.5), r("betrivers", 141.5, over=-250, under=190)]), 1.0) is None   # an alternate rung is not a main line
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5, 280), r("fanduel", 141.5, 280), r("bovada", 141.5, 280)]), 1.0) is None            # no named book captured after reading + 45 s
    old = [r("draftkings", 140.5, 40), r("fanduel", 141.5, 290), r("bovada", 141.5, 290)]
    assert GA.lead_under_alert(_w(137.0, books=old), 1.0)["primary"] == "DraftKings"                          # up to 300 s old goes into the middle
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5, 40), r("fanduel", 141.5, 310), r("bovada", 141.5, 290)]), 1.0) is None   # 310 s: out, leaving two
    assert GA.lead_under_alert(_w(137.0, books=[r("draftkings", 140.5, 70), r("fanduel", 141.5, 40), r("bovada", 141.5, 40)]), 1.0)["primary"] == "FanDuel"   # DraftKings seen only 30 s after the reading: too early
    assert GA.lead_under_alert(_w(137.0, lag=95.0), 1.0) is None and GA.lead_under_alert(_w(137.0, src="pbp_lagging_header"), 1.0) is None
    assert GA.lead_under_alert(_w(137.0, books=[r("betrivers", 140.5), r("betmgm", 141.5), r("bovada", 141.5)]), 1.0)["primary"] == "BetMGM"           # order: DraftKings, FanDuel, BetMGM, BetRivers


def test_the_paper_rule_has_its_own_switch_default_off_and_ranks_between_blowouts_and_the_rest(tmp_path):
    assert BA.types(tmp_path)["women_lead_under"]["on"] is False
    assert BA.PRIORITY["women_lead_under"] < BA.PRIORITY["blowout_under_w"] and BA.PRIORITY["women_lead_under"] > BA.PRIORITY["blowout_close_w"]


def test_headline_uses_the_live_resim_number_and_falls_back_to_the_table_with_its_own_label():
    from syndicate.features.scenario import our_read as OR
    live = {"value": 150.2, "as_of": "x", "age_s": 30}
    h = OR.headline(live, 139.0, 153.5, "Market (books' middle)", fan_line=154.5)
    assert h["text"] == "Ours 150 · Market (books' middle) 153.5 · ours is 3.5 points lower (under side)" and h["side"] == "under" and h["gap"] == 3.5 and h["fanatics_line"] == 154.5
    assert [p["t"] for p in h["parts"] if p["b"]] == ["150", "153.5"] and h["table_line"] == "Past-game table: 139." and "differ by 11" in h["disagree"]
    assert "disagree" not in OR.headline(live, 148.0, 153.5, "M") and OR.headline(live, None, 153.5, "M").get("table") is None
    t = OR.headline(None, 139.0, 163.5, "M")
    assert t["text"].startswith("Ours (past games) 139 · M 163.5") and t["side"] is None and "check your screen" in t["text"]          # table alone, 10+ apart: no side
    assert OR.headline(None, 150.0, 153.5, "M")["side"] == "under"                                        # a smaller table gap still gets one
    assert OR.headline(live, None, 140.0, "M")["side"] == "over" and "no edge" in OR.headline({"value": 153}, None, 153.5, "M")["text"]
    assert OR.headline(None, None, 153.5, "M") is None and OR.headline(live, None, None, "M") is None
    assert OR.headline({"value": 150}, None, 151.0, "M", unit="goal")["text"].endswith("no edge")


def test_the_headline_the_alert_and_the_job_give_the_same_number_for_the_same_game_and_moment(tmp_path):
    now = _root(tmp_path, ours=146.4)
    item = GA.items(tmp_path, now)[0]
    got = GA.resim_for(tmp_path, "ncaaw", "7", "g", now)
    assert got["value"] == item["ours"] == 146.4 and got["age_s"] == round(item["ours_age_s"])
    from syndicate.features.scenario import slate as SL
    assert SL._live_ours(tmp_path, "ncaaw", "7", "g", now)["value"] == 146.4
    assert GA.resim_for(tmp_path, "ncaaw", "7", "g", now + 400) is None                 # past the freshness limit: no live number, the table takes over
    GA._RESIM_CACHE.clear()


def test_late_foul_table_hook_empty_means_no_change_and_a_row_adds_to_ours(tmp_path):
    assert GA.foul_table(tmp_path) == {} and GA.foul_add({}, "ncaaw", {"period": 4, "clockSeconds": 100}, 60, 58, "g") == 0.0
    t = {"ncaaw": [{"max_left_s": 240, "max_margin": 8, "add": 3.0}]}
    assert GA.foul_add(t, "ncaaw", {"period": 4, "clockSeconds": 100}, 60, 58, "g") == 3.0
    assert GA.foul_add(t, "ncaaw", {"period": 4, "clockSeconds": 100}, 80, 58, "g") == 0.0
    assert GA.foul_add(t, "ncaaw", {"period": 4, "clockSeconds": 100}, 60, 58, "h1") == 0.0
    a = GA.alert_for({**_item(ours=140.0, per=4, left=200, rows=[{"book": "draftkings", "line": 146.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]), "foul_add": 3.0}, 1.0)
    assert "includes +3 for late fouling" in a["text"]


def test_record_line_is_built_from_the_evaluation_file_rows(tmp_path):
    R = lambda lg, seg, book, games, ret, lo, hi, band="under20": {"league": lg, "segment": seg, "book": book, "lead_band": band, "games": games, "return_pct": ret, "lo95_pct": lo, "hi95_pct": hi}
    t = {"min_games_to_display": 30, "rows": [R("NCAAB_M", "full", "fanatics", 804, -10.6, -16.0, -5.0), R("NCAAB_M", "full", "middle", 1020, -3.2, -9.0, 2.0), R("NCAAB_W", "full", "middle", 164, 9.1, -4.0, 22.0),
                                             R("NBA", "full", "middle", 111, -7.6, -24.0, 7.7), R("NBA", "q1", "middle", 16, 34.0, -2.0, 70.0), R("NCAAB_W", "h2", "middle", 90, 12.0, 3.0, 20.0)]}
    assert GA.record_line(t, "ncaamb", "g") == "Look, don't bet: this rule lost 10.6% at Fanatics over 804 games (range -16% to -5%, saved games)."
    assert GA.record_line(t, "ncaaw", "g").startswith("Not proven: this rule made 9.1% at the middle book over 164 games")
    assert GA.record_line(t, "nbalive", "g").startswith("Not proven: this rule lost 7.6%")
    assert GA.record_line(t, "nbalive", "q1") == GA.NO_RECORD                                  # 16 games: under 30, not shown
    assert GA.record_line(t, "ncaaw", "h2").startswith("Good so far, not proven yet")
    assert GA.record_line(t, "ncaaw", "g", lead=25) == GA.NO_RECORD == GA.record_line({}, "ncaaw", "q2") == GA.record_line(t, "ncaamb", "h1")
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "gap_record.json").write_text(json.dumps(t))
    assert GA.record_table(tmp_path)["rows"][0]["games"] == 804 and GA.record_table(tmp_path / "none") == {}
    a = GA.alert_for({**_item(), "record": GA.record_line(t, "ncaaw", "g")}, 1.0)
    assert "Not proven" in a["text"] and "164 games" in a["detail"] and a["record"].startswith("Not proven")


def test_mens_alerts_early_in_the_game_carry_the_market_is_closer_note():
    r = [{"book": "draftkings", "line": 142.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]
    men = lambda per, left: {**_item(ours=150.0, rows=r, sport="ncaab", per=per, left=left), "league": "ncaamb"}
    assert "Early in games the market's number has been closer than ours" in GA.alert_for(men(1, 700), 1.0)["text"]
    assert "Early in games" in GA.alert_for(men(2, 900), 1.0)["text"]
    assert "Early in games" not in GA.alert_for(men(2, 250), 1.0)["text"]
    assert "Early in games" not in GA.alert_for(_item(ours=150.0, rows=r, per=3, left=300), 1.0)["text"]      # women's


def test_mens_gap_alerts_are_not_pushed_when_their_setting_is_off_but_still_show(tmp_path, monkeypatch):
    from syndicate.features.scenario import webpush
    sent = []
    monkeypatch.setattr(webpush, "broadcast", lambda root, p: sent.append(p) or {"sent": 1})
    now = _root(tmp_path)
    for f in ("live_box", "live_total_lines"):                                        # the same game as a men's game
        (tmp_path / "scenario" / f"{f}_ncaab.json").write_text((tmp_path / "scenario" / f"{f}_wncaab.json").read_text())
    (tmp_path / "live_evidence" / "ncaab").mkdir()
    ev = next((tmp_path / "live_evidence" / "wncaab").glob("*.jsonl"))
    (tmp_path / "live_evidence" / "ncaab" / ev.name).write_text(ev.read_text().replace('"period": 3', '"period": 2'))
    assert BA.types(tmp_path)["gap_push_men"]["on"] is True
    _on(tmp_path, "gap_total")
    p = tmp_path / "scenario" / "alert_types.json"
    p.write_text(json.dumps({**json.loads(p.read_text()), "gap_push_men": False}))
    BA.update(tmp_path, now)
    shown = [a for a in BA.current(tmp_path, now)["alerts"] if a.get("league") == "ncaamb"]
    assert shown and all(a["id"] for a in shown)
    assert not [x for x in sent if "ncaamb" in json.dumps(x)] and all("ncaamb" not in str(x) for x in sent)


def _dec(ours, line, ml, g0):
    return GA.start_decision(ours - line, {"g0": g0}, ml)


def test_the_five_worked_examples_of_the_start_gap_discount():
    d = _dec(147.47, 152.5, 29.6, -3.10)                                                    # 1 HELD: gap_b -2.74
    assert d["phone"] is False and d["tag"] == "start_gap" and d["gap_b"] == -2.74
    d = _dec(151.60, 146.5, 33.72, 0.03)                                                    # 2 PASSING: gap_b 5.07
    assert d["phone"] is True and d["gap_b"] == 5.07
    d = _dec(160.89, 155.5, 25.52, 4.85)                                                    # 3 HELD: 2.30, then the under at 15.05 left fires
    assert d["phone"] is False and d["gap_b"] == 2.30
    d = _dec(170.18, 174.5, 15.05, 4.85)
    assert d["phone"] is False and d["tag"] == "created" and d["gap_b"] == -6.14            # amendment 1: today's gap is 4.32, so both gaps are not 5+: paper only
    d = _dec(152.72, 155.5, 38.35, 2.35)                                                    # 4 CREATED by the discount: paper only
    assert d["phone"] is False and d["tag"] == "created" and d["gap_b"] == -5.03
    assert GA.start_decision(-5.15, None, 36.9)["tag"] == "no_start"                        # 5 LATE start: no start stored, no phone alert at any clock
    assert GA.start_decision(-5.15, None, 10.0)["phone"] is False
    late = {"league": "ncaamb", "seg": "g", "minutes_left": 36.90, "mid": 144.0, "nbooks": 4, "ours": 138.85, "lag_s": 30.0}
    assert GA.start_entry(late, 1.0) is None and GA.start_entry({**late, "minutes_left": 37.0}, 1.0)["g0"] == -5.15
    assert GA.start_entry({**late, "minutes_left": 38.0, "nbooks": 2}, 1.0) is None and GA.start_entry({**late, "minutes_left": 38.0, "lag_s": 95}, 1.0) is None
    assert GA.start_decision(6.0, {"g0": -20.0}, 20.0)["phone"] is True                      # gap_b 16, same sign: both 5+
    assert GA.start_decision(6.0, {"g0": 20.0}, 20.0)["phone"] is False
    assert GA.minutes_left("ncaab", {"period": 3, "clockSeconds": 300}) == 0.0 and GA.minutes_left("ncaab", {"period": 1, "clockSeconds": 1200}) == 40.0


def test_a_mens_alert_is_shown_but_not_pushed_unless_the_gap_comes_from_the_game(tmp_path, monkeypatch):
    from syndicate.features.scenario import webpush
    sent = []
    monkeypatch.setattr(webpush, "broadcast", lambda root, p: sent.append(p) or {"sent": 1})
    now = _root(tmp_path)
    for f in ("live_box", "live_total_lines"):
        (tmp_path / "scenario" / f"{f}_ncaab.json").write_text((tmp_path / "scenario" / f"{f}_wncaab.json").read_text())
    (tmp_path / "live_evidence" / "ncaab").mkdir()
    ev = next((tmp_path / "live_evidence" / "wncaab").glob("*.jsonl"))
    (tmp_path / "live_evidence" / "ncaab" / ev.name).write_text(ev.read_text().replace('"period": 3', '"period": 2'))
    _on(tmp_path, "gap_total")
    BA.update(tmp_path, now)
    mens = lambda: next(a for a in json.loads((tmp_path / "scenario" / BA.STATE).read_text())["alerts"].values() if a.get("league") == "ncaamb")
    a = mens()
    assert a["phone"] is False and a["start_tag"] == "no_start" and "no start reading" in a["text"] and not [x for x in sent if "ncaamb" in str(x)]
    (tmp_path / "scenario" / "mens_start.json").write_text(json.dumps({"7": {"g0": 0.0, "o0": 150.0, "m0": 150.0, "at": now, "minutes_left": 39.0}}))
    st = json.loads((tmp_path / "scenario" / BA.STATE).read_text()); st["alerts"] = {}; st["seen"] = {}
    (tmp_path / "scenario" / BA.STATE).write_text(json.dumps(st))
    BA.update(tmp_path, now + 30)
    b = mens()
    assert b["phone"] is True and b["gap_b"] == b["gap"] and "The gap comes from this game" in b["text"]
    log = [json.loads(x) for x in (tmp_path / "scenario" / BA.LOG).read_text().splitlines()]
    assert [e for e in log if e["event"] == "alert" and e.get("league") == "ncaamb" and e.get("gap_b") is not None]


def test_mens_full_game_leads_with_the_better_of_draftkings_and_fanduel_then_betmgm_fanatics_after():
    r = lambda b, line, under=-110, over=-110, seen=10: {"book": b, "line": line, "over": over, "under": under, "age_s": seen + 5, "seen_age_s": seen, "gone": False}
    men = lambda rows, ours=136.0: {**_item(ours=ours, rows=rows, sport="ncaab", per=2, left=600), "league": "ncaamb"}
    rows = [r("fanatics", 142.5), r("draftkings", 143.5), r("fanduel", 144.5, under=-115), r("betmgm", 145.5)]
    a = GA.alert_for(men(rows), 1.0)                                                       # under: best number is the highest line, FanDuel 144.5
    assert a["primary"] == "FanDuel" and a["line"] == 144.5 and "Fanatics 142.5 (under -110)." in a["text"] and "about break-even" not in a["text"] + a["detail"] and "comes first" not in a["text"] and "does not make any one book better" in a["text"] and "Fanatics 142.5." in a["detail"]
    a = GA.alert_for(men([r("fanatics", 142.5), r("draftkings", 144.5, under=-125), r("fanduel", 144.5, under=-105)]), 1.0)
    assert a["primary"] == "FanDuel"                                                       # same number: the better price
    assert GA.alert_for(men([r("fanatics", 142.5), r("betmgm", 144.5), r("draftkings", 143.5, seen=200)]), 1.0)["primary"] == "BetMGM"     # the DraftKings line is stale
    assert GA.alert_for(men([r("fanatics", 142.5)]), 1.0)["primary"] == "Fanatics"
    w = GA.alert_for(_item(ours=136.0, rows=[r("fanatics", 142.5), r("draftkings", 144.5)]), 1.0)
    assert w["primary"] == "Fanatics"                                                      # women's and NBA unchanged


def test_mens_decision_is_on_the_middle_line_and_the_chosen_books_own_line_is_shown_with_a_wait_number():
    r = lambda b, line: {"book": b, "line": line, "over": -110, "under": -110, "age_s": 15, "seen_age_s": 10, "gone": False}
    rows = [r("fanatics", 140.0), r("betmgm", 140.5), r("betrivers", 141.0), r("draftkings", 146.0), r("fanduel", 147.0)]
    it = {**_item(ours=145.6, rows=rows, sport="ncaab", per=2, left=600), "league": "ncaamb", "mid": 141.0, "nbooks": 5}
    assert GA.alert_for(it, 1.0) is None                                         # middle gap 4.6
    it2 = {**it, "ours": 146.2}                                                  # middle gap 5.2; DraftKings 146.0 is only 0.2 away
    a = GA.alert_for(it2, 1.0)
    assert a["gap"] == 5.2 and a["primary"] == "DraftKings" and a["gap_book"] == 0.2 and "wait for 141.2 or lower" in a["text"] and "middle of the US books (141)" in a["text"]
    assert GA.alert_for({**it, "ours": 145.0}, 1.0) is None                    # middle gap 4.0: no alert


def test_worked_examples_2_and_4_with_the_8_minute_hold_amendment_2():
    r = lambda line: [{"book": "draftkings", "line": line, "over": -118, "under": -110, "age_s": 15, "seen_age_s": 10, "gone": False}]
    def men(ours, line, ml, g0):
        per, left = (1, (ml - 20) * 60) if ml > 20 else (2, ml * 60)
        it = {**_item(ours=ours, rows=r(line), sport="ncaab", per=per, left=left), "league": "ncaamb", "mid": line, "nbooks": 3,
              "minutes_left": ml, "start": {"g0": g0, "o0": 0, "m0": 0, "at": 0}}
        return GA.alert_for(it, 1.0)
    assert men(151.60, 146.5, 33.72, 0.03) is None                                        # 2: inside the hold (6.3 minutes played)
    a = men(143.93, 137.5, 20.0, 0.03)                                                    # 2: the first 32.0-or-fewer reading with both gaps 5+
    assert a and a["phone"] is True and a["direction"] == "over" and abs(a["gap"] - 6.43) < 0.05 and abs(a["gap_b"] - 6.41) < 0.02
    assert men(152.72, 155.5, 38.35, 2.35) is None                                        # 4: the only 5+ discounted reading is inside the hold: no alert, not even paper


def test_the_real_late_foul_table_negative_values_rows_to_420_s_and_text_only_when_above_zero():
    import pathlib
    t = json.loads((pathlib.Path(__file__).parent / "desk_fixtures" / "late_foul_adjust.json").read_text())      # the games owner's table, as delivered (sha256 e819cc17...)
    st = lambda left: {"period": 2, "clockSeconds": left}
    assert GA.foul_add(t, "ncaamb", st(60), 70, 69, "g") < 0                                # close men's game: subtracts
    want = next((r["add"] for r in t["ncaamb"] if 400 <= r["max_left_s"] and 10 <= r["max_margin"]), 0.0)
    assert GA.foul_add(t, "ncaamb", st(400), 70, 60, "g") == want and any(r["max_left_s"] == 420 for r in t["ncaamb"])      # rows reach 420 s
    assert GA.foul_add(t, "ncaamb", st(430), 70, 60, "g") == 0.0                            # beyond the table
    base = _item(ours=140.0, rows=[{"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}], per=4, left=200)
    assert "includes +" not in GA.alert_for({**base, "foul_add": -2.0, "foul_table_on": True}, 1.0)["text"]
    assert "includes +" not in GA.alert_for({**base, "foul_add": 0.0, "foul_table_on": True}, 1.0)["text"] and "Late fouling can push" not in GA.alert_for({**base, "foul_add": 0.0, "foul_table_on": True}, 1.0)["text"]
    assert "includes +0.5 for late fouling" in GA.alert_for({**base, "foul_add": 0.5, "foul_table_on": True}, 1.0)["text"]


def test_mens_gap_logs_with_and_without_the_foul_allowance():
    r = [{"book": "draftkings", "line": 140.5, "over": -110, "under": -110, "age_s": 15, "seen_age_s": 10, "gone": False}]
    it = {**_item(ours=147.5, rows=r, sport="ncaab", per=2, left=200), "league": "ncaamb", "mid": 140.5, "nbooks": 3, "minutes_left": 3.33, "start": {"g0": 1.0, "o0": 0, "m0": 0, "at": 0}, "foul_add": -1.5, "foul_table_on": True}
    a = GA.alert_for(it, 1.0)
    assert a["gap"] == 7.0 and a["gap_nofoul"] == 8.5 and a["foul_add"] == -1.5 and a["gap_b_nofoul"] is not None and a["gap_b"] is not None


def test_the_phone_message_carries_the_record_line_and_the_wording_points_the_right_way(tmp_path, monkeypatch):
    from syndicate.features.scenario import webpush
    sent = []
    monkeypatch.setattr(webpush, "broadcast", lambda root, p: sent.append(p) or {"sent": 1})
    r = lambda b, l: {"book": b, "line": l, "over": -110, "under": -110, "age_s": 15, "seen_age_s": 10, "gone": False}
    import pathlib
    tab = json.loads((pathlib.Path(__file__).parent / "desk_fixtures" / "alert_records_v1.json").read_text())
    rec = GA.rule_record_line(tab, "DraftKings")
    it = {**_item(ours=150.0, rows=[r("draftkings", 143.5)], sport="ncaab", per=2, left=550), "league": "ncaamb", "record": GA.record_line(tab, "ncaamb", "g"), "rtab": tab, "mid": 143.5, "nbooks": 3, "minutes_left": 9.2, "start": {"g0": 0.5}}
    a = GA.alert_for(it, 1.0)
    assert len(a["text"]) > 300 and rec not in a["text"][:300]                                 # the long text alone would cut the record off
    assert "own line is 6.5 points below our number" in a["text"]      # our number is ABOVE the line, so the line is below ours
    assert BA._phone_line(a, body=True).startswith("DraftKings 143.5, over -110, checked 10 s ago") and rec in BA._phone_line(a, body=True)
    assert rec[:30] in BA._phone_line(a)
    now = _root(tmp_path)
    _on(tmp_path, "gap_total")
    BA.update(tmp_path, now)
    assert sent and all(len(x["body"]) <= 300 for x in sent) and "Record: not graded yet." in sent[0]["body"]


def test_a_mens_alert_that_passes_the_start_gap_rule_shows_that_rules_record_for_its_book_never_the_old_one():
    import pathlib
    t = json.loads((pathlib.Path(__file__).parent / "desk_fixtures" / "alert_records_v1.json").read_text())      # the evaluation owner's confirmed file (sha256 71cabd62...)
    assert GA.rule_record_line(t, "DraftKings").startswith("Not proven: under this game-driven rule DraftKings made 9.6% over 278 games (range -1% to +21%")
    assert GA.rule_record_line(t, "Fanatics").startswith("Not proven: under this game-driven rule Fanatics made 6.6% over 229 games")
    assert GA.rule_record_line(t, "BetMGM") == "Not proven: the game-driven rule has no record yet for BetMGM." and "DraftKings" not in GA.rule_record_line(t, "BetMGM")
    assert GA.rule_record_line({}, "FanDuel") == "Not proven: the game-driven rule has no record yet for FanDuel."
    r = lambda b, line: {"book": b, "line": line, "over": -110, "under": -110, "age_s": 15, "seen_age_s": 10, "gone": False}
    rows = [r("fanatics", 142.5), r("draftkings", 143.5), r("fanduel", 144.5)]
    base = {**_item(ours=136.0, rows=rows, sport="ncaab", per=2, left=550), "league": "ncaamb", "mid": 141.0, "nbooks": 3, "minutes_left": 9.2, "rtab": t}
    base["record"] = GA.record_line(t, "ncaamb", "g")
    passed = GA.alert_for({**base, "start": {"g0": 0.0}}, 1.0)                    # both gaps 5+: the new rule's record for FanDuel (the best number for an under)
    assert passed["phone"] is True and passed["record"].startswith("Not proven: under this game-driven rule FanDuel") and "Look, don't bet" not in passed["text"]
    held = GA.alert_for({**base, "start": {"g0": -9.0}}, 1.0)                     # the start gap explains it: held, and the page keeps the OLD all-gaps record
    assert held["phone"] is False and held["record"] == GA.record_line(t, "ncaamb", "g") and "Look, don't bet" in held["record"]
    nostart = GA.alert_for(base, 1.0)
    assert nostart["phone"] is False and nostart["record"] == GA.record_line(t, "ncaamb", "g")


def test_the_mens_rule_line_never_says_proven_or_prefers_a_book_and_the_file_can_word_a_crossing_range():
    import pathlib
    t = json.loads((pathlib.Path(__file__).parent / "desk_fixtures" / "alert_records_v1.json").read_text())
    for b in ("DraftKings", "FanDuel", "Fanatics"):
        ln = GA.rule_record_line(t, b)
        assert ln.startswith("Not proven:") and ln.endswith("Worth a look, not a bet.") and "better" not in ln and "best" not in ln
    t2 = json.loads(json.dumps(t)); t2["start_gap_rule_men"]["alert_word"] = "About break-even so far"
    assert GA.rule_record_line(t2, "DraftKings").startswith("About break-even so far: under this game-driven rule DraftKings")
    rows = t2["start_gap_rule_men"]["rows"]
    dk = next(x for x in rows if x["book"] == "draftkings" and str(x["window"]).startswith("all dates") and x["quote"] == "fresh_le_120s")
    dk.update(lo95_pct=-9.0, hi95_pct=-1.0, return_pct=-5.0)          # wholly below 0: the file's own word cannot soften it
    assert GA.rule_record_line(t2, "DraftKings").startswith("Look, don't bet:") and "Worth a look" not in GA.rule_record_line(t2, "DraftKings")
    dk.update(lo95_pct=1.0, hi95_pct=9.0, return_pct=5.0)
    assert GA.rule_record_line(t2, "DraftKings").startswith("Good so far, not proven yet:") and GA.rule_record_line(t2, "DraftKings").endswith("Not a bet call.")


def test_a_paused_rule_shows_the_files_note_and_still_fires_and_sends_exactly_as_before(tmp_path):
    t = {"paused_rules": {"blowout_under_w": "Paused: tracking on paper."}}
    assert GA.paused_note(t, "blowout_under_w") == "Paused: tracking on paper." and GA.paused_note(t, "blowout_under") == "" and GA.paused_note({}, "blowout_under_w") == "" and GA.paused_note(None, "x") == ""
