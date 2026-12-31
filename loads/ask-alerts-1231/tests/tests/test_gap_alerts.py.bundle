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
            "seg": seg, "ours": ours, "ours_label": "the live re-simulation", "rows": rows}


def test_gap_of_five_or_more_fires_and_names_everything():
    a = GA.alert_for(_item(), 1000.0)
    assert a and a["direction"] == "over" and a["gap"] == 7.5 and a["primary"] == "Fanatics" and a["level"] == "watch"
    for must in ("our number 150.0", "Fanatics line 142.5", "over -110", "7.5 points above", "no measured record yet", "Not a bet call"):
        assert must in a["text"]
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


def test_again_only_when_the_gap_grows_by_three():
    keys = [GA.alert_for(_item(ours=o), 1.0)["key"] for o in (147.6, 149.0, 150.6, 153.6)]      # gaps 5.1, 6.5, 8.1, 11.1
    assert keys[0] == keys[1] and keys[2] != keys[1] and keys[3] != keys[2]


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
    BA.set_type(tmp_path, "gap_total", True)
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
    BA.set_type(tmp_path, "gap_total", True)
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
    BA.set_type(tmp_path, "gap_total", True)
    BA.update(tmp_path, now)
    assert len(sent) == 1 and sent[0]["id"].startswith("gap_group:")
    BA.update(tmp_path, now + 15)                                                     # nothing new: nothing sent
    assert len(sent) == 1


def test_half_and_quarter_alerts_wait_inside_their_segment_have_their_own_switches_and_need_a_same_segment_line():
    r = lambda: [{"book": "draftkings", "line": 70.5, "over": -110, "under": -110, "age_s": 20, "seen_age_s": 5, "gone": False}]
    h = lambda **kw: _item(ours=77.0, rows=r(), seg="h1", **kw)
    assert GA.alert_for(h(sport="nba", per=1, left=500), 1.0) is None                    # 220 s into the half: wait for 5 minutes
    a = GA.alert_for(h(sport="nba", per=1, left=300), 1.0)                                # 420 s played
    assert a["rule"] == "gap_total_h" and a["seg"] == "h1" and "1st half total" in a["text"] and "seconds old" in a["text"]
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
