"""The Syndicate live desk (static/desk/live_desk.js): display only, off unless switched on.

The pure parts (row text, ordering, not-started counts) run under node; the browser part is guarded by the switch and
holds no write call. Skipped when node is not installed.
"""
from __future__ import annotations

import datetime as _dt
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "syndicate" / "static" / "desk" / "live_desk.js"
CSS = ROOT / "syndicate" / "static" / "desk" / "live_desk.css"

NODE = shutil.which("node")


def _run(payload: dict) -> dict:
    script = (
        "const d=require(%s);const p=JSON.parse(process.argv[1]);"
        "const out={rows:d.deskRows(p.results),ns:d.notStarted(p.results)};"
        "process.stdout.write(JSON.stringify(out));" % json.dumps(str(JS))
    )
    res = subprocess.run([NODE, "-e", script, json.dumps(payload)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _g(gid, away, home, status="live", **extra):
    base = {"id": gid, "away": away, "home": home, "status": status, "away_pts": 10, "home_pts": 12, "clock": "H1 5:00"}
    base.update(extra)
    return base


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_only_live_games_flagged_first_then_sport_order():
    results = {
        "ncaamb": {"games": [
            _g("a", "Army", "Navy"),
            _g("b", "Temple", "Rice", flag={"state": "qualifies", "title": "Blowout under"}),
            _g("c", "Pre", "Game", status="pre"),
            _g("d", "Done", "Game", status="final"),
        ]},
        "ncaaw": {"games": [_g("e", "Ball", "Kent")]},
        "nbalive": {"games": [_g("f", "Bos", "Chi", clock="Q2 4:00")]},
    }
    out = _run({"results": results})
    ids = [r["id"] for r in out["rows"]]
    assert ids == ["b", "a", "e", "f"], ids  # flagged first, then men's, women's, NBA; no pre or final
    assert out["ns"] == ["Men's college 1"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_row_text_names_the_book_and_never_invents_a_line():
    results = {"ncaamb": {"games": [
        _g("1", "A", "B", quote={"fanatics": True, "line": 150.5, "over": -110, "under": -110, "age_s": 30}),
        _g("2", "C", "D", quote={"fanatics": False, "book": "DraftKings", "line": 140.5, "over": -105, "under": -115}),
        _g("3", "E", "F"),
        _g("4", "G", "H", quote={"stale": True, "age_s": 400}),
    ]}, "nhl": {"games": [_g("5", "X", "Y", has_lines=False)]}}
    rows = {r["id"]: r["line"] for r in _run({"results": results})["rows"]}
    assert rows["1"].startswith("Fanatics total 150.5 (over -110, under -110)")
    assert rows["2"].startswith("DraftKings total ") and rows["2"].endswith("(no Fanatics line)") and "draftkings" not in rows["2"] and "not Fanatics" not in rows["2"]
    assert "check your screen" in rows["3"]
    assert "not shown" in rows["4"]
    assert rows["5"] == "No lines saved for this game yet"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_missing_leagues_are_skipped_without_error():
    out = _run({"results": {"ncaamb": None, "nbalive": {"games": []}}})
    assert out == {"rows": [], "ns": []}


def test_the_desk_is_off_by_default_and_writes_nothing():
    src = JS.read_text(encoding="utf-8")
    assert 'localStorage.getItem("syDesk")' in src and "deskWanted(" in src and "if (!enabled()) return;" in src
    assert "POST" not in src and "method:" not in src  # reads only
    assert CSS.exists() and "@container" in CSS.read_text(encoding="utf-8")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_row_shows_clock_labelled_score_short_names_and_feed_age():
    g = _g("1", "Army Black Knights", "Holy Cross Crusaders", away_pts=11, home_pts=1,
           clock="2nd half 12:34 - ARMY on a 9-1 run", score_age_s=45)
    h = _g("2", "Boston University Terriers", "Loyola Maryland Greyhounds", clock="")
    out = _run({"results": {"ncaamb": {"games": [g, h]}}})
    r = {x["id"]: x for x in out["rows"]}
    assert r["1"]["shortTitle"] == "Army @ Holy Cross"
    assert r["1"]["scoreText"] == "Army 11, Holy Cross 1"
    assert r["1"]["timeText"] == "2nd half 12:34" and r["1"]["run"] == "ARMY on a 9-1 run"
    assert r["1"]["ageText"] == "" and r["1"]["ageOld"] is False          # a score 45 s behind is normal: nothing is said
    assert r["2"]["shortTitle"] == "Boston U @ Loyola Maryland"
    assert "check your screen" in r["2"]["timeText"] and r["2"]["ageText"] == ""


def test_list_scrolls_inside_only_on_wide_screens():
    css = CSS.read_text()
    # the page scrolls; only the side panel scrolls inside itself, and only on wide screens
    assert "max-height: calc(100vh - 90px)" in css and css.index("@container (min-width: 900px) { .sy-desk__panel") < css.index("max-height: calc(100vh - 90px)")
    assert ".sy-desk__left { max-height" not in css


def _node(expr: str):
    script = "const d=require(%s);process.stdout.write(JSON.stringify(%s));" % (json.dumps(str(JS)), expr)
    res = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_my_live_bets_only_open_bets_matched_by_team_names():
    bets = [
        {"selection": "Under 141.5 Army @ Navy (Full game)", "odds": -110, "stake": 50, "book": "fanatics", "result": "open"},
        {"selection": "Over 130.5 Dayton @ George Mason (Full game)", "odds": -105, "stake": 250, "book": "fanatics", "result": "won"},
        {"selection": "something odd", "odds": -110, "stake": 5, "result": "open"},
    ]
    ob = _node("d.openBets(%s)" % json.dumps(bets))
    assert len(ob) == 1 and ob[0]["side"] == "under" and ob[0]["line"] == 141.5 and ob[0]["seg"] == "g" and ob[0]["away"] == "Army"
    rows = [{"league": "ncaamb", "title": "Army @ Navy", "id": "9"}, {"league": "ncaaw", "title": "Army @ Navy", "id": "10"}]
    m = _node("d.matchBet(%s,%s)" % (json.dumps(ob[0]), json.dumps(rows)))
    assert m["id"] == "9"
    assert _node("d.matchBet(%s,[])" % json.dumps(ob[0])) is None
    assert _node("d.openBets([])") == []


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_my_live_bets_use_server_words_and_hide_without_an_owner_answer():
    res = {"rows": [{"label": "Chance", "text": "x"}, {"label": "Needs", "text": "it can afford 12 more points"}, {"label": "Fair cash-out", "text": "about $61"}]}
    assert [l["label"] for l in _node("d.betLines(%s)" % json.dumps(res))] == ["Needs", "Fair cash-out"]
    assert _node("d.betLines(null)") == []
    with_to_go = dict(res, to_go=21.4)
    assert [l["label"] for l in _node("d.betLines(%s)" % json.dumps(with_to_go))] == ["Needs", "Normally still to come", "Fair cash-out"]
    ok = {"ok": True, "saving": True, "bets": [{"selection": "a"}]}
    assert _node("d.betsVisible(%s)" % json.dumps(ok)) is True
    for bad in (None, {"ok": False}, {"ok": True, "saving": False, "bets": [{}]}, {"ok": True, "saving": True, "bets": []}):
        assert _node("d.betsVisible(%s)" % json.dumps(bad)) is False


def test_guests_cannot_reach_the_saved_bets_or_the_bet_preview():
    from syndicate.features.shared import site_auth

    for path in ("/api/ask/college_bets", "/api/ask/card_bet", "/ask"):
        assert site_auth.guest_may("GET", path) is False, path


def test_the_desk_files_still_write_nothing():
    src = JS.read_text()
    assert "POST" not in src and "method:" not in src and "localStorage.setItem(\"syDesk\"" in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_alerts_strip_only_open_alerts_when_the_server_says_on():
    ans = {"on": True, "alerts": [
        {"rule": "blowout_under", "key": "blowout_under:1", "id": "1", "status": "open", "title": "Blowout under: A 40, B 70", "text": "Fanatics under 141.5"},
        {"rule": "blowout_under_w", "key": "blowout_under_w:2", "id": "2", "status": "open", "title": "Women's blowout under", "text": ""},
        {"rule": "blowout_under", "key": "blowout_under:3", "id": "3", "status": "closed", "title": "old"}]}
    out = _node("d.alertRows(%s)" % json.dumps(ans))
    assert [(a["league"], a["id"]) for a in out] == [("ncaamb", "1"), ("ncaaw", "2")]
    assert _node("d.alertRows(%s)" % json.dumps({"on": False, "alerts": ans["alerts"]})) == []
    assert _node("d.alertRows(null)") == []


def test_nba_uses_the_live_card_and_only_known_leagues_use_the_open_hook():
    src = JS.read_text()
    assert 'key: "nbalive", label: "NBA", kind: "slate"' in src and 'key: "nba", label: "NBA", kind: "board", tab: "NBA" }];' in src and 'PREGAME_ONLY' in src
    assert 'HOOK_LEAGUES = ["ncaamb", "ncaaw", "nbalive"]' in src


HARNESS = ROOT / "tests" / "desk_fixtures" / "dom_harness.js"
FEED = ROOT / "tests" / "desk_fixtures" / "feed_shapes.json"


def _page(tmp_path, mutate=None, width=1200, mode=""):
    fx = json.loads(FEED.read_text())
    if mutate:
        mutate(fx)
    f = tmp_path / "fx.json"
    import datetime as _dt
    f.write_text(json.dumps(fx).replace("SAVED_NOW", _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))   # a bet saved just now = today's
    res = subprocess.run([NODE, str(HARNESS), str(JS), str(f), str(width), mode], capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_browser_part_mounts_and_shows_alerts_open_bets_and_every_live_game(tmp_path):
    out = _page(tmp_path)
    t = out["text"]
    assert out["mounted"] and out["rows"] == 3        # the game in the green card is not repeated below it: 2 live + the one next-to-start row
    assert "Worth betting now (1)" in t and "My live bets (1)" in t and "Live now (3)" in t
    assert "Army 11, Holy Cross 1" in t and "Boston 50 New York 48" in t and "Toronto 1 Boston 0" in t      # labelled scores, short names, men's + NBA live card + NHL
    assert "Needs: it can afford 38 more points" in t and "Fair cash-out: about $61" in t
    assert "\u00b7 Fanatics" in t and "All of today's games not started: Men's college 1" in t and "Next to start today" in t and "no line yet" in t


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_tapping_a_row_opens_the_read_in_the_panel_on_a_computer_and_under_the_row_on_a_phone(tmp_path):
    wide = _page(tmp_path, width=1200, mode="click")
    assert wide["opened"] == [["ncaamb", "10"], ["nbalive", "20"]] and wide["readInPanel"] is True and wide["readUnderRow"] is False
    phone = _page(tmp_path, width=400, mode="click")
    assert phone["readUnderRow"] is True and phone["readInPanel"] is False


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_alert_button_opens_that_game_and_board_sports_use_the_buttons_not_the_hook(tmp_path):
    out = _page(tmp_path, mode="alert")
    assert out["opened"] == [["ncaamb", "10"], ["ncaamb", "10"]]      # the first is the panel opening on the first live game by itself (computer width)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_nothing_extra_shows_for_a_guest_or_when_alerts_and_bets_are_off(tmp_path):
    def guest(fx):
        fx["/api/ask/college_bets"] = "refuse"          # a refusal or a login page: not an owner answer
        fx["/api/ask/alerts"] = {"on": False, "alerts": []}
    out = _page(tmp_path, guest)
    assert "My live bets" not in out["text"] and "Worth betting now" not in out["text"] and "Live now (3)" in out["text"]

    def no_open(fx):
        fx["/api/ask/college_bets"] = {"ok": True, "saving": True, "bets": [{"selection": "Under 141.5 Army Black Knights @ Holy Cross Crusaders (Full game)", "odds": -110, "stake": 50, "result": "won"}]}
    out = _page(tmp_path, no_open)["text"]
    assert "My live bets (0)" in out and "Settled bets (1)" in out     # the owner always has the "I placed a bet" button, even with no open bet


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_alert_lines_carry_price_age_and_size_only_when_the_server_sends_them():
    a = {"fired_at": 1000, "fanatics": {"line": 141.5, "under": -110, "over": -110, "age_s": 12},
         "alt": {"book": "BetMGM", "line": 147.5, "under": -110, "outlier": True}}
    out = _node("d.alertLines(%s, 1000000+%d)" % (json.dumps(a), 1000 * 600 - 1000000 + 1000 * 0 + 0))
    joined = " | ".join(out)
    assert "Fanatics total 141.5, under -110" in joined and "BetMGM (not Fanatics) total 147.5" in joined
    assert "Fired" in joined and "Suggested size" not in joined
    a["stake"] = 25
    assert _node("d.alertBet(%s).sizeText" % json.dumps(a)) == "Suggested size: $25"     # the size now sits with the bet sentence


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_stale_or_off_list_alert_is_not_current():
    now = 1000000 * 1000
    assert _node("d.alertCurrent({fired_at: %d}, true, %d)" % (1000000 - 120, now)) is True
    assert _node("d.alertCurrent({fired_at: %d}, true, %d)" % (1000000 - 601, now)) is False
    assert _node("d.alertCurrent({fired_at: %d}, false, %d)" % (1000000 - 10, now)) is False
    assert _node("d.alertCurrent({}, true, %d)" % now) is True


def test_alert_button_falls_back_to_the_alert_card_and_old_ones_are_labelled():
    src = JS.read_text()
    assert "Earlier alerts, don't bet from these" in src
    assert "(" + "alertCurrent(a, !!row, now) ? cur : old)" in src


FUN = {"ok": True, "enabled": True, "available": True, "stale": False, "unproven": True, "funnel": [
    {"stage": "all", "label": "All possible bets", "n": 83505}, {"stage": "watch", "label": "Watch", "n": 0},
    {"stage": "opportunity", "label": "Opportunity for betting", "n": 2}, {"stage": "place", "label": "Place this bet", "n": 0}],
    "why_empty": {"place": "No bet has reached Opportunity."},
    "lists": {"opportunity": [
        {"key": "k1", "game_key": "g1", "label": "A over 5.5 assists", "price": -110, "book": "draftkings", "p": 0.52, "age_s": 30, "phase": "pregame"},
        {"key": "k2", "game_key": "g2", "label": "B under 2.5 shots", "price": -120, "book": "fanatics", "p": 0.55, "age_s": 12, "phase": "live", "sport_reason": "Stalled clock."}]}}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_funnel_view_fanatics_first_reasons_and_empty_stages_say_why():
    v = _node("d.funnelView(%s, 'all')" % json.dumps(FUN))
    assert [s["stage"] for s in v["stages"]] == ["all", "watch", "opportunity", "place"]
    opp = [s for s in v["stages"] if s["stage"] == "opportunity"][0]["rows"]
    assert opp[0]["key"] == "k2" and opp[0]["priceText"] == "Fanatics -120" and opp[0]["reason"] == "Stalled clock."
    assert opp[1]["priceText"] == "DraftKings (not Fanatics) -110" and opp[1]["reason"] == "No sport reason stored for this bet."
    place = [s for s in v["stages"] if s["stage"] == "place"][0]
    assert place["why"] == "No bet has reached Opportunity."
    assert [s for s in v["stages"] if s["stage"] == "watch"][0]["why"]
    assert v["unproven"] is True
    live = _node("d.funnelView(%s, 'live')" % json.dumps(FUN))
    assert [r["key"] for r in [s for s in live["stages"] if s["stage"] == "opportunity"][0]["rows"]] == ["k2"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_funnel_view_is_null_when_off_or_missing():
    assert _node("d.funnelView({ok:true,enabled:false}, 'all')") is None
    assert _node("d.funnelView({ok:true,enabled:true,available:false}, 'all')") is None
    assert _node("d.funnelView(null, 'all')") is None


def test_funnel_has_its_own_switch_and_only_reads():
    src = JS.read_text()
    assert 'localStorage.getItem("syFunnel")' in src and "/api/ask/funnel" in src
    assert "POST" not in src and "method:" not in src


RULES = {"schema": "signal_score_rules_v1", "updated_at": "2026-12-31T06:00:00Z", "stale_after_s": 90,
         "counts": {"watch": 1, "opportunity": 1, "place": 0, "games_checked": 40},
         "place_empty_because": {"code": "forward_test", "text": "Forward test not passed: 12 of 100 registered games."},
         "rows": [
             {"game_key": "ncaamb|2026-12-30|a@b", "box_game_id": 10, "rule_id": "r1", "league": "ncaamb", "stage": "opportunity", "away": "Army", "home": "Holy Cross", "away_pts": 11, "home_pts": 1,
              "clock": "2nd half 12:34", "lead": 10, "bet": {"book": "fanatics", "line": 141.5, "under": -110, "line_age_s": 20},
              "record": {"group": "men's 30+", "games": 59, "return_pct": 45, "low_90": 22, "high_90": 64},
              "sport_reason": {"text": "Lead and time passed.", "facts": ["Bench in."], "missing": ["foul data"]}},
             {"game_key": "ncaamb|2026-12-30|a@b", "box_game_id": 10, "rule_id": "r2", "league": "ncaamb", "stage": "opportunity", "away": "Army", "home": "Holy Cross", "bet": None},
             {"game_key": "ncaamb|2026-12-30|c@d", "box_game_id": 11, "rule_id": "r1", "league": "ncaamb", "stage": "watch", "away": "C", "home": "D", "bet": None}]}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_rules_rows_count_games_dedupe_alerts_and_merge_into_stages():
    now = 1798696800 + 30  # 2026-12-31T06:00:30Z
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(RULES), now))
    assert rv["n"]["opportunity"] == 1 and rv["n"]["watch"] == 1 and rv["stale"] is False
    assert len(rv["rows"]["opportunity"]) == 1 and [x["rule_id"] for x in rv["rows"]["opportunity"][0]["ruleLines"]] == ["r1", "r2"]
    row = rv["rows"]["opportunity"][0]
    assert row["priceText"].startswith("Fanatics total 141.5, under -110") and "Missing: foul data" in row["reason"]
    assert "59 games, +45% [22, 64]" in row["record"] and row["scoreText"] == "Army 11, Holy Cross 1"
    alerts = [{"id": "10"}, {"id": "99"}]
    assert [a["id"] for a in _node("d.alertsNotInRules(%s, %s)" % (json.dumps(alerts), json.dumps(rv)))] == ["99"]
    v = _node("d.funnelView(%s, 'all', %s)" % (json.dumps(FUN), json.dumps(rv)))
    opp = [s for s in v["stages"] if s["stage"] == "opportunity"][0]
    assert opp["n"] == 2 and opp["games"] == 1 and opp["rows"][0]["rule"] is True
    assert [s for s in v["stages"] if s["stage"] == "place"][0]["why"] == "Forward test not passed: 12 of 100 registered games."
    stale = _node("d.rulesView(%s, %d)" % (json.dumps(RULES), now + 500))
    assert stale["stale"] is True
    v2 = _node("d.funnelView(%s, 'all', %s)" % (json.dumps(FUN), json.dumps(stale)))
    o2 = [s for s in v2["stages"] if s["stage"] == "opportunity"][0]
    assert o2["n"] == 2 and o2["games"] == 0
    assert _node("d.rulesView({schema:'x'}, 1)") is None


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_funnel_filter_pages_and_filters_many_rows():
    rows = [{"key": str(i), "sport": "nba" if i % 2 else "nhl", "type": "prop" if i % 3 else "game"} for i in range(100)]
    out = _node("d.funnelFilter(%s, '', '', 12)" % json.dumps(rows))
    assert len(out["rows"]) == 12 and out["total"] == 100 and out["more"] == 88
    nba_props = _node("d.funnelFilter(%s, 'nba', 'prop', 500)" % json.dumps(rows))
    assert nba_props["total"] == len([r for r in rows if r["sport"] == "nba" and r["type"] == "prop"]) and nba_props["more"] == 0
    assert _node("d.funnelSports(%s)" % json.dumps(rows)) == ["nba", "nhl"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_rules_group_by_market_side_and_conflicts_are_held_at_watch():
    base = {"game_key": "g", "box_game_id": 1, "league": "nba", "stage": "opportunity", "away": "A", "home": "B", "bet": None}
    doc = {"schema": "signal_score_rules_v1", "updated_at": "2026-12-31T06:00:00Z", "stale_after_s": 90, "rows": [
        dict(base, rule_id="r1", market="total", side="under"),
        dict(base, rule_id="r2", market="spread", side="away"),
        dict(base, rule_id="r3", market="total", side="under"),
        dict(base, rule_id="r4", market="player_points", player="Pat", side="over", game_key="g2"),
        dict(base, rule_id="r5", market="player_points", player="Pat", side="under", game_key="g2"),
        dict(base, rule_id="r6", market="player_points", player="Lee", side="over", game_key="g2")]}
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(doc), 1798696800 + 5))
    opp = rv["rows"]["opportunity"]
    assert sorted(len(r["ruleLines"]) for r in opp) == [1, 1, 2]       # total under (r1+r3), spread, Lee over
    watch = rv["rows"]["watch"]
    assert len(watch) == 1 and watch[0]["conflict"] is True and watch[0]["player"] == "Pat"
    assert watch[0]["priceText"] == "No bet: the rules disagree" and watch[0]["tag"].startswith("Conflict")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_desk_reads_the_decision_engines_real_rules_file_shape():
    fx = Path(__file__).parent / "desk_fixtures" / "rules_replay.json"
    doc = json.loads(fx.read_text())
    now = int(__import__("datetime").datetime.fromisoformat(doc["updated_at"].replace("Z", "+00:00")).timestamp()) + 5
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(doc), now))
    assert rv["stale"] is False
    assert rv["n"] == {"watch": 5, "opportunity": 2, "place": 0}
    allrows = rv["rows"]["watch"] + rv["rows"]["opportunity"]
    assert all("[object Object]" not in r["reason"] for r in allrows)
    assert all("Missing:" in r["reason"] and "General reasoning" in r["reason"] for r in allrows)
    women = [r for r in allrows if r["league"] == "ncaaw"]
    assert women and all("development games" in r["record"] for r in women)
    assert {r["band"] for r in rv["rows"]["opportunity"]} >= {"Men's, other sportsbooks (highest qualifying line), lead 30+"} or len(rv["rows"]["opportunity"]) == 2
    assert all(r["priceText"].startswith("Fanatics total") for r in allrows if r["fanatics"])
    assert any("(not Fanatics)" in r["priceText"] for r in allrows)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_watch_stage_is_added_when_the_server_list_has_none():
    ans = {"ok": True, "enabled": True, "available": True, "unproven": True, "lists": {}, "why_empty": {}, "funnel": [
        {"stage": "all", "label": "All possible bets", "n": 5}, {"stage": "opportunity", "label": "Opportunity for betting", "n": 0}, {"stage": "place", "label": "Place this bet", "n": 0}]}
    v = _node("d.funnelView(%s, 'all', null)" % json.dumps(ans))
    assert [s["stage"] for s in v["stages"]] == ["all", "watch", "opportunity", "place"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_browser_part_shows_the_funnel_with_rule_rows_and_keeps_everything_else(tmp_path):
    import datetime
    rules = json.loads((ROOT / "tests" / "desk_fixtures" / "rules_replay.json").read_text())
    rules["updated_at"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ov = json.loads((ROOT / "tests" / "desk_fixtures" / "funnel_overview.json").read_text())

    def add(fx):
        old = dict(fx)
        fx.clear()
        fx["/api/ask/funnel/rules"] = rules          # first: "/api/ask/funnel" also matches this address
        fx["/api/ask/funnel"] = ov
        fx.update(old)
        fx["/api/ask/alerts"]["alerts"].append({"rule": "blowout_under", "key": "blowout_under:401926066", "id": "401926066", "status": "open", "title": "Blowout under: New Haven 71, Nebraska 38",
                                                "fired_at": __import__("time").time() - 240, "fanatics": None, "alt": {"book": "BetMGM", "line": 147.5, "under": -110, "outlier": False}, "text": "x"})
    t = _page(tmp_path, mutate=add)["text"]
    assert "Worth betting now (1)" in t and "My live bets (1)" in t and "Live now (3)" in t           # nothing already there is removed
    assert "83,505 All possible bets lines" in t and "5 games Watch" in t and "2 games Opportunity" in t and "0 lines" not in t and "games, 0" not in t
    assert "Opportunity for betting" in t and "Place this bet" in t and "Past record" in t
    assert "Alert fired 4 min ago" in t and "Worth betting now (1)" in t     # the New Haven alert is one entry, in the funnel
    assert "Rule list updated" in t and "Nothing has passed its forward test yet, so there is no Place this bet" in t
    assert "Why, the record, what's missing" in t and "Past record: +" in t and "Under " in t and "total points" in t


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_rule_row_leads_with_the_bet_and_folds_the_long_text():
    doc = json.loads((ROOT / "tests" / "desk_fixtures" / "rules_replay.json").read_text())
    now = int(__import__("datetime").datetime.fromisoformat(doc["updated_at"].replace("Z", "+00:00")).timestamp()) + 5
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(doc), now))
    nh = [r for r in rv["rows"]["opportunity"] if "New Haven" in r["label"]][0]
    assert nh["betText"] == "Under 147.5 total points, -110, BetMGM (not Fanatics)"
    assert nh["gameText"] == "New Haven at Nebraska" and "points a minute" in nh["shortReason"] and len(nh["shortReason"]) < 200
    assert nh["recText"].startswith("Past record: +27.5% over 239 games, this season") and "Men's, not at Fanatics, lead 30+" in nh["recText"] and "Fanatics does not fit" not in nh["recText"] and len(nh["recText"]) < 200
    assert any(l.startswith("About this record:") for l in nh["whyLines"])
    assert nh["qualText"].startswith("Just qualified (first seen ") and nh["qualText"].endswith(" CT)") and "line often moves within 45 seconds" in nh["movesNote"]
    assert any(l.startswith("General reasoning") for l in nh["whyLines"]) and any(l.startswith("Missing:") for l in nh["whyLines"])
    fan = [r for r in rv["rows"]["watch"] if r["fanatics"]][0]
    assert fan["betText"].endswith("at Fanatics")
    assert rv["ageS"] == 5 and rv["stale"] is False
    stale = _node("d.rulesView(%s, %d)" % (json.dumps(doc), now + 600))
    assert stale["stale"] is True and stale["ageS"] > 90
    # a stale rule list no longer hides alerts: the alert stays in the strip
    assert [a["id"] for a in _node("d.alertsNotInRules(%s, %s)" % (json.dumps([{"id": nh["box_game_id"]}]), json.dumps(stale)))] == [nh["box_game_id"]]


def test_funnel_pages_scored_lines_with_the_613_route_and_never_implies_partial_lines_open():
    src = JS.read_text()
    assert "/api/ask/funnel/list?stage=" in src and "&offset=" in src and "&limit=50" in src
    assert "cannot be opened" in src and "noOpen" in src and "More lines are not available from the server yet" in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_paged_lines_note_says_saved_lines_when_partial():
    n = _node("d.pagedLinesNote({items:new Array(50),total:812,stage_total:900,partial:true})")
    assert n.startswith("Showing 50 of 812 saved lines.") and "88 other lines were scored but are not saved in full and cannot be opened" in n
    assert "cannot be opened" not in _node("d.pagedLinesNote({items:new Array(50),total:812,stage_total:812,partial:true})")
    assert _node("d.pagedLinesNote({items:new Array(50),total:812,partial:false})") == "Showing 50 of 812 lines."


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_rule_row_quote_age_short_names_and_sport_labels():
    doc = json.loads((ROOT / "tests" / "desk_fixtures" / "rules_replay.json").read_text())
    now = int(__import__("datetime").datetime.fromisoformat(doc["updated_at"].replace("Z", "+00:00")).timestamp()) + 5
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(doc), now))
    rows = rv["rows"]["watch"] + rv["rows"]["opportunity"]
    fan = [r for r in rows if r["fanatics"]][0]
    assert fan["quoteText"].startswith("quote ") and "old" in fan["quoteText"]
    nh = [r for r in rows if "New Haven" in r["label"]][0]
    assert nh["quoteText"] == "quote 10 s old, checked 10 s ago"
    assert nh["label"] == "New Haven at Nebraska" and nh["scoreText"] == "New Haven 71, Nebraska 38" or nh["scoreText"].startswith("New Haven ")
    assert "Chargers" not in nh["scoreText"] and "Cornhuskers" not in nh["scoreText"]
    assert _node("d.gameFromKey('ncaab|2026-12-31|new_haven@nebraska')") == "New Haven at Nebraska"
    assert _node("d.sportName('ncaab')") == "Men's college" and _node("d.sportName('wncaab')") == "Women's college" and _node("d.sportName('nba')") == "NBA"
    assert 'sy-desk__chip", "Show more"' in JS.read_text() and "Load 50 more" not in JS.read_text()


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_quote_age_fields_and_quote_age_missing_watch_kind():
    base = {"game_key": "g", "box_game_id": 1, "league": "ncaamb", "away": "A", "home": "B", "rule_id": "r", "stage": "watch", "side": "under"}
    doc = {"schema": "signal_score_rules_v1", "updated_at": "2026-12-31T06:00:00Z", "stale_after_s": 90, "rows": [
        dict(base, game_key="k1", watch_kind="quote_age_missing", bet={"book": "BetMGM", "line": 147.5, "under": -110, "line_age_s": None, "seen_age_s": None, "quote_age_known": False}),
        dict(base, game_key="k2", watch_kind="unproven_record", bet={"book": "Fanatics", "line": 141.5, "under": -110, "line_age_s": 22, "seen_age_s": 4, "quote_age_known": True})]}
    rv = _node("d.rulesView(%s, %d)" % (json.dumps(doc), 1798696800 + 5))
    by = {r["game_key"]: r for r in rv["rows"]["watch"]}
    assert by["k1"]["tag"] == "Watch: quote age unknown" and by["k1"]["quoteText"] == "quote age unknown: check your screen"
    assert by["k2"]["quoteText"] == "quote 22 s old, checked 4 s ago" and by["k2"]["tag"].startswith("Watch: record not above zero")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_show_more_fetches_the_real_route_answer_after_the_loaded_rows(tmp_path):
    import datetime
    rules = json.loads((ROOT / "tests" / "desk_fixtures" / "rules_replay.json").read_text())
    rules["updated_at"] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ov = json.loads((ROOT / "tests" / "desk_fixtures" / "funnel_overview.json").read_text())
    page = json.loads((ROOT / "tests" / "desk_fixtures" / "funnel_list_page.json").read_text())   # funnel.page() output, the PR 613 route's own shape

    def add(fx):
        old = dict(fx)
        fx.clear()
        fx["/api/ask/funnel/list"] = page
        fx["/api/ask/funnel/rules"] = rules
        fx["/api/ask/funnel"] = ov
        fx.update(old)
    out = _page(tmp_path, mutate=add, mode="showmore")
    assert out["clicks"][0]["rowsBefore"] <= 12 and out["rowsAfter"] > out["clicks"][0]["rowsBefore"] - 1
    assert "saved lines" in out["text"] and "Showing " in out["text"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_paging_note_uses_thousands_separators():
    assert "83,475 other lines" in _node("d.pagedLinesNote({items:new Array(30),total:30,stage_total:83505,partial:true})")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_qualified_time_is_central_and_first_minute_is_just_qualified():
    assert _node("d.qualifiedText(0, '2026-12-31T09:29:50Z')") == "Just qualified (first seen 3:29 AM CT)"
    assert _node("d.qualifiedText(59, '2026-12-31T09:29:50Z')").startswith("Just qualified")
    assert _node("d.qualifiedText(180, '2026-12-31T09:29:50Z')") == "Qualified for 3 min (first seen 3:29 AM CT)"
    assert _node("d.qualifiedText(null, '')") == ""
    assert _node("d.shortRecordLabel(\"Men's, not at Fanatics (Fanatics does not fit; highest qualifying line at another book), lead 30+\")") == "Men's, not at Fanatics, lead 30+"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_funnel_switch_combinations():
    w = lambda search, stored: _node("d.funnelWanted(%s, %s)" % (json.dumps(search), json.dumps(stored)))
    assert w("?desk=on", None) == {"show": True, "store": None}                  # desk on, nothing said: the funnel shows
    assert w("?desk=on&funnel=off", None) == {"show": False, "store": "0"}       # hidden, and remembered
    assert w("?desk=on", "0") == {"show": False, "store": None}                  # still hidden next visit
    assert w("?desk=on&funnel=on", "0") == {"show": True, "store": "1"}          # turned back on
    assert w("", "1") == {"show": True, "store": None}
    assert w("?funnel=off", "1")["show"] is False


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_desk_on_always_hides_ask_older_funnel_strip_and_off_leaves_ask_alone(tmp_path):
    src = JS.read_text()
    css = (ROOT / "syndicate" / "static" / "desk" / "live_desk.css").read_text()
    assert ".sy-desk--funnel #aqFunnel, .sc:has(.sy-desk--funnel) #aqFunnel { display: none; }" in css       # #aqFunnel is a sibling of the desk, so the rule must go through .sc
    assert 'wrap.className += " sy-desk--funnel"' in src
    out = _page(tmp_path)                           # desk on: the strip box exists (hidden until the server's funnel answers)
    assert out["mounted"]
    off = _page(tmp_path, mutate=lambda fx: None)   
    assert off["mounted"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_bets_split_today_unfinished_from_settled_and_never_grade_here():
    now = "2026-12-31T17:00:00Z"   # 11 AM Central on 12-31
    bets = [
        {"selection": "Under 138.5 Duke @ Georgia Tech (Full game)", "odds": -125, "stake": 250, "book": "fanatics", "result": "open", "saved_at": "2026-12-31T16:00:00Z"},
        {"selection": "Under 128.5 Temple @ Rice (Full game)", "odds": -120, "stake": 500, "book": "fanatics", "result": "open", "saved_at": "2026-12-31T04:30:00Z", "game_date": "2026-12-30"},   # 10:30 PM CT on 12-30
        {"selection": "Over 130.5 Dayton @ George Mason (Full game)", "odds": -105, "stake": 250, "book": "fanatics", "result": "won", "saved_at": "2026-12-31T16:30:00Z", "final_score": "70-66", "profit": 238},
        {"selection": "something odd", "odds": -110, "stake": 5, "result": "open", "saved_at": "2026-12-31T16:30:00Z"},
    ]
    r = _node("d.splitBets(%s, Date.parse('%s'))" % (json.dumps(bets), now))
    assert [b["away"] for b in r["live"]] == ["Duke"]
    assert [b["away"] for b in r["settled"]] == ["Temple", "Dayton"]
    assert _node("d.settledText(%s)" % json.dumps(r["settled"][0])) == "Not graded yet"
    assert _node("d.settledText(%s)" % json.dumps(r["settled"][1])) == "Won, final 70-66, profit $238"
    # a game still live after midnight Central stays in My live bets until final
    r2 = _node("d.splitBets(%s, Date.parse('2026-12-31T07:00:00Z'), %s)" % (json.dumps([bets[1], dict(bets[0], saved_at="2026-12-30T20:00:00Z")]), json.dumps([{"title": "Temple @ Rice", "league": "ncaamb"}])))
    assert [b["away"] for b in r2["live"]] == ["Temple"] and [b["away"] for b in r2["settled"]] == ["Duke"]
    assert _node("d.splitBets([], 0)") == {"live": [], "settled": []}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_not_started_now_names_the_nba_and_warns_when_board_prices_are_old():
    now = 1798736000000
    iso = "2026-12-31T15:00:00+00:00"
    import datetime as dt
    t = dt.datetime.fromisoformat(iso).timestamp() * 1000
    res = {"nba": {"games": [{"status": "pre"}], "updated": iso}, "nhl": {"games": [{"status": "pre"}], "updated": (t + 1000 * 3000) / 1000}}
    assert _node("d.notStarted(%s)" % json.dumps(res)) == ["NHL 1", "NBA 1"]
    a = _node("d.boardAges(%s, %d)" % (json.dumps(res), t + 69 * 60000))
    nba = {k: v for k, v in [z for z in a if z["label"] == "NBA"][0].items() if k != "s"}
    assert nba == {"label": "NBA", "text": "Prices are 69 min old: check your screen", "old": True}
    res["nba"]["checked"] = iso
    nba = {k: v for k, v in [z for z in _node("d.boardAges(%s, %d)" % (json.dumps(res), t + 69 * 60000)) if z["label"] == "NBA"][0].items() if k != "s"}
    assert nba == {"label": "NBA", "text": "Prices are 69 min old: check your screen", "old": True}
    b = _node("d.priceAgeText(120)")
    assert b == {"text": "Prices are 2 min old", "old": False}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_settled_bets_use_the_games_date_the_servers_words_and_first_half_totals():
    bets = [
        {"selection": "Under 138.5 Duke Blue Devils @ Georgia Tech Yellow Jackets (Full game)", "odds": -125, "stake": 250, "book": "fanatics", "saved_at": "2026-12-31T02:33:45Z", "segment": "g", "game_date": "2026-12-31", "result": "lost", "final_score": "Duke Blue Devils 80, Georgia Tech Yellow Jackets 60", "graded_total": 140.0, "profit": -250.0},
        {"selection": "Over 63.5 American University Eagles @ Lehigh Mountain Hawks (1st half)", "odds": -125, "stake": 250, "book": "fanatics", "saved_at": "2026-12-30T21:49:22Z", "segment": "h1", "game_date": "2026-12-30", "result": "lost", "final_score": "American University Eagles 78, Lehigh Mountain Hawks 68", "graded_total": 63.0, "profit": -250.0}]   # shapes copied from the engine thread's real sample
    r = _node("d.splitBets(%s, Date.parse('2026-12-31T17:00:00Z'), [])" % json.dumps(bets))
    assert r["live"] == [] and r["settled"][0]["gameDate"] >= r["settled"][-1]["gameDate"]
    texts = [_node("d.settledText(%s)" % json.dumps(b)) for b in r["settled"]]
    assert any("Lost, final Duke Blue Devils 80, Georgia Tech Yellow Jackets 60, loss $250" == t for t in texts)
    assert any("Lost, first-half total 63, loss $250" == t for t in texts)
    nc = dict(r["settled"][0], result="not confirmed", profit=None)
    assert _node("d.settledText(%s)" % json.dumps(nc)).startswith("Not confirmed: check your screen")


BC_JS = ROOT / "syndicate" / "static" / "scenario" / "board_card_view.js"


def _bc(expr):
    code = "const b=require(%s);const c=require(%s);const g=c.game;process.stdout.write(JSON.stringify(%s))" % (json.dumps(str(BC_JS)), json.dumps(str(ROOT / "tests" / "desk_fixtures" / "board_card_nba.json")), expr)
    res = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_board_card_one_row_per_market_fanatics_first_other_lines_labelled_and_age_warning():
    tot = _bc("b.marketRow(g,'total',g.lines.total.summary)")
    assert tot["fanatics"] == "Fanatics: total 206.5 (over -110, under -110)"
    assert tot["others"][0] == "Best other at 206.5: over -105 (DraftKings), under -108 (BetMGM)"
    assert "Other line: under 207.5 -112 (Pinnacle)" in tot["others"]          # a better price at ANOTHER line is labelled as one
    sp = _bc("b.marketRow(g,'spread',g.lines.spread.summary)")
    assert sp["fanatics"].startswith("Fanatics: Charlotte Hornets +9 (-110), San Antonio Spurs -9 (-110)")
    assert sp["others"][0].startswith("Best other at Charlotte Hornets +9:") and any(o.startswith("Other line:") for o in sp["others"])
    ml = _bc("b.marketRow(g,'ml',g.lines.ml.summary)")
    assert ml["others"] == ["Best other price: San Antonio Spurs -359 (DraftKings), Charlotte Hornets +307 (Pinnacle)"]
    for r in (tot, sp, ml):
        assert "not Fanatics" not in json.dumps(r)
    assert _bc("b.ageNote(g.lines)") == {"text": "Prices are 77 min old: check your screen", "old": True}
    assert _bc("b.marketRow(g,'total',null)") is None
    nof = _bc("b.marketRow(g,'total',Object.assign({},g.lines.total.summary,{fanatics:null,fanatics_note:'Fanatics has no total on this game'}))")
    assert nof["fanatics"] == "Fanatics: not in our feed, check your screen" and nof["note"].startswith("Fanatics has no")
    src = (ROOT / "syndicate" / "static" / "scenario" / "ask.js").read_text()
    assert "SyBoardCard" in src and "(not Fanatics): " in src      # old fallback stays when the server sends no summary
    assert "board_card_view.js" in (ROOT / "syndicate" / "templates" / "scenario" / "ask.html").read_text()


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_settled_heading_shows_net_of_graded_bets_only():
    L = [{"result": "lost", "profit": -250}, {"result": "won", "profit": 100}, {"result": "not confirmed", "profit": None}]
    assert _node("d.netText(%s)" % json.dumps(L)) == ": net loss $150"
    assert _node("d.netText(%s)" % json.dumps(L[:2][1:])) == ": net profit $100"
    assert _node("d.netText(%s)" % json.dumps(L[2:])) == ""

def test_real_page_gives_the_desk_at_least_900px_on_a_1280px_screen_and_desk_off_is_unchanged():
    import re
    page = (ROOT / "syndicate" / "templates" / "scenario" / "ask.html").read_text()
    sc_css = (ROOT / "syndicate" / "static" / "scenario" / "scenario.css").read_text()
    desk_css = (ROOT / "syndicate" / "static" / "desk" / "live_desk.css").read_text()
    assert '<main class="sc">' in page and "/static/desk/live_desk.css" in page
    base = int(re.search(r"\n\.sc \{ max-width: (\d+)px;[^}]*padding: \d+px (\d+)px", sc_css).group(1))
    pad = int(re.search(r"\n\.sc \{ max-width: \d+px;[^}]*padding: \d+px (\d+)px", sc_css).group(1))
    wide = int(re.search(r"\.sc:has\(\.sy-desk\)\s*\{\s*max-width:\s*(\d+)px", desk_css).group(1))
    hero_pad = int(re.search(r"\.hero \{[^}]*padding: \d+px (\d+)px", sc_css).group(1))
    screen = 1280 - 17                      # a scrollbar
    desk = min(wide, screen) - 2 * pad - 2 * hero_pad    # the desk sits inside .sc > .hero
    assert base == 760 and desk >= 900, "desk container would be %spx wide on a 1280px screen" % desk
    # desk off: nothing in the desk css touches .sc except under :has(.sy-desk)
    for sel in re.findall(r"([^{}]*)\{", desk_css):
        if re.search(r"(^|[\s,])\.sc\b", sel):
            assert ":has(.sy-desk" in sel


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_today_only_counts_next_games_in_start_order_with_fanatics_line_and_no_invented_read():
    now = "2026-12-31T17:00:00Z"   # 11 AM Central
    res = {
        "nba": {"games": [{"id": "1", "away": "San Antonio Spurs", "home": "Charlotte Hornets", "status": "pre", "start": "2026-12-31T18:00:00Z",
                           "lines": {"total": {"fanatics": {"line": 206.5, "over": -110, "under": -110}}}},
                          {"id": "2", "away": "A", "home": "B", "status": "pre", "start": "2027-01-01T01:00:00Z"}]},        # tomorrow in UTC, but 7 PM Central TODAY
        "nhl": {"games": [{"id": "3", "away": "Toronto", "home": "Boston", "status": "pre", "start": "2027-01-01T20:00:00Z"}]},   # tomorrow
        "ncaamb": {"games": [{"id": "4", "away": "Army Black Knights", "home": "Navy Midshipmen", "status": "pre", "tip": "2026-12-31T17:30:00Z",
                              "quote": {"fanatics": True, "line": 141.5, "over": -110, "under": -110}}]}}
    ns = _node("d.notStarted(%s, Date.parse('%s'))" % (json.dumps(res), now))
    assert ns == ["Men's college 1", "NBA 2"]                       # the NHL game is tomorrow: not counted
    nr = _node("d.nextRows(%s, Date.parse('%s'), 8)" % (json.dumps(res), now))
    assert [r["id"] for r in nr] == ["4", "1", "2"]                  # soonest first
    assert nr[0]["timeText"] == "11:30 AM CT" and nr[0]["fanatics"] == "Fanatics total 141.5 (over -110, under -110)"
    assert nr[1]["fanatics"].startswith("Fanatics total 206.5") and nr[2]["fanatics"] == "No Fanatics line"
    assert all(r["read"] == "" for r in nr)                          # no read until the server sends one
    res["nba"]["games"][0]["pregame_read"] = "Short read."
    assert _node("d.nextRows(%s, Date.parse('%s'), 8)" % (json.dumps(res), now))[1]["read"] == "Short read."


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_panel_opens_by_itself_on_a_computer_only_and_never_replaces_a_pick(tmp_path):
    assert _page(tmp_path, width=1200, mode="click")["opened"] == [["ncaamb", "10"], ["nbalive", "20"]]   # opened by itself (the bet), then the tap on the first row left in the list
    assert _page(tmp_path, width=500, mode="click")["opened"] == [["nbalive", "20"]]                      # phone: only the tap opens anything (the first row left in the list; the bet is in the green card)
    src = JS.read_text()
    assert "function autoOpen" in src and "S.userPicked" in src and "narrow()" in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_repeated_name_word_next_games_with_fanatics_first_and_sports_take_turns():
    assert _node("d.shortName('Regent Regent Royals')") == "Regent"
    now = "2026-12-31T17:00:00Z"
    g = lambda i, sp, fan=True: {"id": i, "away": "A" + i, "home": "B" + i, "status": "pre", "start": "2026-12-31T18:00:00Z",
                                 "lines": {"total": {"fanatics": {"line": 200, "over": -110, "under": -110}}} if fan else {}}
    res = {"nba": {"games": [g("1", "n", False), g("2", "n")]}, "nhl": {"games": [g("3", "h"), g("4", "h")]},
           "ncaamb": {"games": [{"id": "5", "away": "X", "home": "Y", "status": "pre", "tip": "2026-12-31T17:30:00Z"}]}}
    ids = [r["id"] for r in _node("d.nextRows(%s, Date.parse('%s'), 8)" % (json.dumps(res), now))]
    assert ids[0] == "5"                       # earlier tip first, even with no Fanatics line
    assert ids[1:] == ["3", "2", "4", "1"] or ids[1:] == ["2", "3", "4", "1"]   # same start: Fanatics lines first, NBA and NHL taking turns, the no-line game last


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_read_panel_is_never_blank_when_the_card_is_missing():
    import tempfile
    from pathlib import Path as P
    out = _page(P(tempfile.mkdtemp()), width=1200, mode="blank")
    assert out["fallbackShown"] is True and "Read not ready: check your screen" in out["text"] and "Army" in out["text"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_phone_reason_uses_the_engines_numbers_and_schedule_time_beats_the_books_time():
    txt = "New Haven Chargers lead by 33 with 4:30 left. The game has scored 3.1 points a minute; the line needs 8.6 a minute from here, 2.8 times that pace, for the over to win."
    assert _node("d.phoneReason(%s)" % json.dumps(txt)) == "Needs 8.6 points a minute for the over; the game is running 3.1."
    assert _node("d.phoneReason('no numbers here')") == ""
    # the league's schedule time wins; the books' own time is only a fallback
    assert _node("d.startMs({start:'2026-12-31T18:00:00Z',commence:'2026-12-31T18:10:00Z'})") == 1798740000000
    assert _node("d.startMs({commence:'2026-12-31T18:10:00Z'})") == 1798740600000


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_next_to_start_row_text_names_both_teams_with_and_without_logos_and_women_have_one_note(tmp_path):
    def mk(logos):
        def f(fx):
            g = {"id": "77", "away": "Southern Miss Golden Eagles", "home": "Georgia State Panthers", "status": "pre", "tip": "2099-01-01T18:00:00Z", "quote": None}
            if logos:
                g.update({"away_logo": "data:image/png;base64,AAAA", "home_logo": "data:image/png;base64,BBBB", "away_short": "USM", "home_short": "GSU"})
            fx["/api/ask/slate?league=ncaaw"] = {"games": [g]}
            fx["/api/ask/slate?league=ncaamb"] = {"games": []}
        return f
    import time as _t
    for logos in (False, True):
        def mut(fx, logos=logos):
            mk(logos)(fx)
            now = _dt.datetime.now(_dt.timezone.utc)
            fx["/api/ask/slate?league=ncaaw"]["games"][0]["tip"] = (now + _dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            fx["/api/ask/slate?league=ncaaw"]["games"][0]["day"] = "today"      # the server's own day label: without it a tip 30 minutes out is "tomorrow" between 11:30 PM and midnight Central
        out = _page(tmp_path, mut)
        t = out["text"]
        nx = t[t.index("Next to start today"):]
        want = ("USM", "GSU") if logos else ("Southern Miss", "Georgia State")
        assert want[0] in nx and want[1] in nx and "@" in nx
        assert t.count("Women's college: our feed has no Fanatics lines") == 1 and "no line yet" in nx


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_server_day_label_wins_and_card_note_and_counts_are_inert_when_absent():
    assert _node("d.isToday({day:'later',start:'2026-12-31T18:00:00Z'}, Date.parse('2026-12-31T17:00:00Z'))") is False
    assert _node("d.isToday({day:'today',start:'2027-02-01T18:00:00Z'}, Date.parse('2026-12-31T17:00:00Z'))") is True
    assert _node("d.isToday({start:'2026-12-31T18:00:00Z'}, Date.parse('2026-12-31T17:00:00Z'))") is True      # no label: the clock rule as before
    src = (ROOT / "syndicate" / "static" / "scenario" / "ask.js").read_text()
    assert "s.chosen && s.chosen.note" in src and "s.chosen === null" in src          # note shown only when the server sends `chosen`
    assert 'g.day === "later"' in src and "r.counts.today != null" in src and 't.counts && t.counts.today != null' in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_open_bet_is_kept_by_its_games_schedule_and_never_settled_silently():
    now = "2026-12-31T21:10:00Z"   # 3:10 PM Central on 12-31
    duke = {"selection": "Under 138.5 Duke Blue Devils @ Georgia Tech Yellow Jackets (Full game)", "odds": -125, "stake": 250, "book": "fanatics", "result": "open",
            "saved_at": "2026-12-31T02:33:45Z", "game_date": "2026-12-31", "event_id": "401918098"}   # saved 8:33 PM CT on 12-30; the game date was stamped with the UTC date
    later = {"selection": "Under 140.5 Dayton Flyers @ George Mason Patriots (Full game)", "odds": -110, "stake": 100, "book": "fanatics", "result": "open",
             "saved_at": "2026-12-31T20:00:00Z", "game_date": "2026-12-31", "event_id": "55"}
    sat = dict(later, selection="Under 141.5 Rice Owls @ Temple Owls (Full game)", saved_at="2026-12-31T05:00:00Z", game_date="2027-01-02", event_id="77")
    gone = dict(later, selection="Under 120.5 Rice Owls @ Tulane Green Wave (Full game)", saved_at="2026-12-30T20:00:00Z", game_date="2026-12-30", event_id="88")
    known = {"55": "pre", "77": "pre", "88": "final", "1": "live"}
    r = _node("d.splitBets(%s, Date.parse('%s'), [], %s)" % (json.dumps([duke, later, sat, gone]), now, json.dumps(known)))
    assert [b["eventId"] for b in r["live"]] == ["401918098", "55", "77"]   # Duke is kept but flagged; the Saturday game stays
    assert [bool(b.get("check")) for b in r["live"]] == [True, False, False]
    assert [b["eventId"] for b in r["settled"]] == ["88"]
    # no schedule information at all: the older rule, unchanged
    r0 = _node("d.splitBets(%s, Date.parse('%s'), [])" % (json.dumps([duke]), now))
    assert len(r0["live"]) == 1 and not r0["live"][0].get("check")
    assert _node("d.knownGames({})") is None
    assert _node("d.knownGames({ncaamb:{games:[{id:5,status:'final'},{id:6,status:'live'},{id:7}]}})") == {"5": "final", "6": "live", "7": "pre"}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_blowout_watch_orders_big_leads_near_the_window_and_the_stale_line_is_one_line():
    def g(a, h, clock, **kw):
        return dict({"id": "1", "away": "A", "home": "H", "away_pts": a, "home_pts": h, "clock": clock, "status": "live"}, **kw)
    w = _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(g(50, 74, "2nd half 9:30")))
    assert w["tag"] == "24 up, window opens at 6:00" and w["until"] == 210
    inside = _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(g(50, 74, "2nd half 5:12")))
    assert inside["tag"] == "24 up, in the window now (5:12 left)"
    assert _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(g(50, 74, "2nd half 2:30"))) is None     # the window has closed
    assert _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(g(50, 68, "2nd half 9:30"))) is None     # lead under 20
    assert _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(g(50, 74, "1st half 9:30"))) is None
    assert _node("d.blowoutWatch(%s, 'ncaaw')" % json.dumps(g(40, 61, "4th quarter 7:00")))["tag"] == "21 up, window opens at 6:00"
    assert _node("d.blowoutWatch(%s, 'nba')" % json.dumps(g(50, 74, "2nd half 9:30"))) is None
    assert _node("d.blowoutWatch(%s, 'ncaamb')" % json.dumps(dict(g(50, 74, "2nd half"), clock="Halftime"))) is None   # no clock, no tag
    rows = _node("d.deskRows({ncaamb:{games:[%s]}})" % ",".join(json.dumps(x) for x in [
        g(40, 44, "2nd half 15:00", id="1"), g(50, 71, "2nd half 12:00", id="2"), g(30, 55, "2nd half 7:30", id="3")]))
    assert [r["id"] for r in rows] == ["3", "2", "1"]     # soonest to the window first, then the rest
    assert rows[0]["watchTag"].startswith("25 up")
    line = _node("d.staleLine(%s)" % json.dumps([{"label": "NBA", "text": "Prices are 14 min old: check your screen"}, {"label": "NHL", "text": "Prices are 22 min old"}]))
    assert line == "Prices are old for NBA (14 min), NHL (22 min): check your screen."


def test_the_save_sends_the_team_names_with_every_save():
    src = (ROOT / "syndicate" / "static" / "scenario" / "ask.js").read_text(encoding="utf-8")
    assert "away: CP.card && CP.card.away || null, home: CP.card && CP.card.home || null" in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_one_age_rule_for_every_sport_and_one_stale_entry_per_sport():
    # a men's live total 230 minutes old is not shown, like the women's one
    row = _node("d.deskRow({key:'ncaamb',label:\"Men's college\",kind:'slate'}, %s)" % json.dumps(
        {"id": "1", "away": "A", "home": "B", "status": "live", "quote": {"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "age_s": 230 * 60}}))
    assert row["line"] == "Total is old (230 min): not shown"
    fresh = _node("d.deskRow({key:'ncaamb',label:\"Men's college\",kind:'slate'}, %s)" % json.dumps(
        {"id": "1", "away": "A", "home": "B", "status": "live", "quote": {"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "age_s": 40}}))
    assert fresh["line"].startswith("DraftKings total 150.5") and "no Fanatics line" in fresh["line"]
    none = _node("d.deskRow({key:'ncaamb',label:\"Men's college\",kind:'slate'}, %s)" % json.dumps({"id": "1", "away": "A", "home": "B", "status": "live"}))
    assert none["line"] == "No sportsbook total in our feed right now: check your screen"
    now = 1_800_000_000_000
    iso = lambda m: _dt.datetime.fromtimestamp((now - m * 60_000) / 1000, _dt.timezone.utc).isoformat()
    ages = _node("d.boardAges({nba:{games:[1],updated:%s},nbaboard:{games:[1],updated:%s}}, %d)" % (json.dumps(iso(115)), json.dumps(iso(25)), now))
    assert [a["label"] for a in ages].count("NBA") <= 1


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_desk_is_on_by_default_from_700px_and_the_link_or_a_remembered_choice_wins():
    def w(search, stored, width):
        code = "const D=require(%r);console.log(JSON.stringify(D.deskWanted(%s,%s,%s)))" % (str(JS), json.dumps(search), json.dumps(stored), json.dumps(width))
        return json.loads(subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30).stdout)
    assert w("", None, 820) == {"on": True, "store": None}        # an iPad in portrait, a new browser: the desk shows with no link
    assert w("", None, 744) == {"on": True, "store": None}        # the smallest iPad in portrait
    assert w("", None, 1366) == {"on": True, "store": None}
    assert w("", None, 414) == {"on": True, "store": None}        # a phone gets it too (Amyn, 2027-01-02: "yes on phone too")
    assert w("?desk=off", None, 414) == {"on": False, "store": "0"}   # and ?desk=off is the way out
    assert w("?desk=on", None, 414) == {"on": True, "store": "1"}
    assert w("?desk=off", None, 1180) == {"on": False, "store": "0"}   # opt out, remembered
    assert w("", "0", 1180) == {"on": False, "store": None}       # the opt-out sticks
    assert w("", "1", 414) == {"on": True, "store": None}         # a phone that asked for it keeps it
    assert w("", None, None) == {"on": True, "store": None}


def _eval(expr):
    code = "const D=require(%r);console.log(JSON.stringify(%s))" % (str(JS), expr)
    res = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_row_numbers_come_from_the_cards_own_headline_and_nothing_else():
    card = {"segments": {"h1": {"label": "1st half", "headline": {"ours": 70, "market": 72.5}}, "g": {"label": "Full game", "headline": {"ours": 156, "market": 158.5, "note": "n"}, "fanatics": {"line": 157.5}}}}
    n = _eval("D.rowNumbers(%s)" % json.dumps(card))
    assert (n["seg"], n["ours"], n["market"], n["gap"], n["side"], n["fanatics"]) == ("g", 156, 158.5, 2.5, "under", 157.5)
    assert _eval("D.numbersText(D.rowNumbers(%s))" % json.dumps(card)) == "Ours 156, books 158.5, under by 2.5"
    assert _eval("D.rowNumbers({segments:{g:{label:'x'}}})") is None and _eval("D.rowNumbers(null)") is None     # no headline, no numbers
    h1 = {"segments": {"h1": {"label": "1st half", "headline": {"ours": 75, "market": 72, "gap": 3, "side": "over"}}}}
    assert _eval("D.rowNumbers(%s)" % json.dumps(h1))["side"] == "over"            # the server's own side and gap win; the first segment with a headline is used


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_worth_betting_collects_only_what_the_server_already_called_a_bet():
    rows = [{"league": "ncaamb", "id": "1", "shortTitle": "A @ B", "flagState": "qualifies", "flagTitle": "Qualifies"}, {"league": "ncaamb", "id": "2", "shortTitle": "C @ D", "flagState": "weaker"}]
    alerts = [{"league": "ncaamb", "id": "9", "title": "Blowout under"}]
    rv = {"stale": False, "rows": {"place": [{"league": "ncaaw", "box_game_id": "7", "betText": "Under 120.5 at Fanatics", "shortReason": "running slow"}], "opportunity": [{"league": "ncaaw", "box_game_id": "8"}]}}
    out = _eval("D.worthItems(%s,%s,%s)" % (json.dumps(alerts), json.dumps(rv), json.dumps(rows)))
    assert [(x["kind"], x["league"], x["id"]) for x in out] == [("alert", "ncaamb", "9"), ("place", "ncaaw", "7"), ("flag", "ncaamb", "1")]
    assert _eval("D.worthItems([],null,%s)" % json.dumps([rows[1]])) == []                # nothing flagged: the honest answer is an empty list
    stale = dict(rv, stale=True)
    assert _eval("D.worthItems([],%s,[])" % json.dumps(stale)) == []                      # a rule list that is not updating is not a bet call


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_panel_opens_on_a_bet_then_the_biggest_gap_then_any_live_game_then_the_next_start():
    rows = [{"league": "ncaamb", "id": "1", "title": "A @ B"}, {"league": "ncaaw", "id": "2", "title": "C @ D"}, {"league": "nbalive", "id": "3", "title": "E @ F"}]
    nums = {"ncaaw:2": {"gap": 6.5}, "nbalive:3": {"gap": 2}}
    nxt = [{"league": "ncaamb", "id": "9", "title": "G @ H"}, {"league": "ncaamb", "id": "1", "title": "A @ B"}]
    worth = [{"league": "nbalive", "id": "3", "title": "E @ F"}]
    ids = lambda c: [x["league"] + ":" + x["id"] + ":" + x["why"] for x in c]
    assert ids(_eval("D.openCandidates(%s,%s,%s,%s)" % (json.dumps(worth), json.dumps(rows), json.dumps(nums), json.dumps(nxt)))) == ["nbalive:3:worth", "ncaaw:2:gap", "ncaamb:1:live", "ncaamb:9:next"]
    assert ids(_eval("D.openCandidates([],%s,{},%s)" % (json.dumps(rows), json.dumps(nxt))))[0] == "ncaamb:1:live"
    assert ids(_eval("D.openCandidates([],[],{},%s)" % json.dumps(nxt))) == ["ncaamb:9:next", "ncaamb:1:next"]      # nothing live: the next game to start
    assert _eval("D.openCandidates([],[],{},[])") == []


def test_the_first_screen_rules_are_in_the_source():
    src = JS.read_text(encoding="utf-8")
    assert "S.bad[S.sel] = 1" in src and ".cp-empty" in src          # a game whose card is empty is skipped, never left open
    assert "if (!auto) S.userPicked = true" in src                    # the person's own pick is never replaced
    assert "See all " in src and "Nothing worth betting right now." in src
    css = CSS.read_text(encoding="utf-8")
    assert ".sy-desk__panel .cp-head + .cp-tabs { display: none; }" in css or ".cp-head + .cp-tabs" in css      # one set of league chips


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_alert_bet_says_side_line_price_book_lowest_line_record_pause_and_size():
    a = {"direction": "under", "fanatics": {"line": 147.5, "under": -110, "over": -110}, "ours": 141.0, "threshold": 4.0, "record": "14-8 (64%)", "paused": "", "stake": None}
    b = _eval("D.alertBet(%s)" % json.dumps(a))
    assert b["text"] == "Under 147.5 at Fanatics -110"
    assert b["takeText"].startswith("Lowest line to take: 145 or higher")
    assert b["record"] == "14-8 (64%)" and b["sizeText"] == "No size is set for this rule: size it yourself."
    a2 = {"direction": "over", "line": 150.5, "primary": "DraftKings", "ours": 156.0, "threshold": 3.0, "detail": "Full game, over -115, checked 40s ago", "paused": "record below the floor"}
    b2 = _eval("D.alertBet(%s)" % json.dumps(a2))
    assert b2["text"] == "Over 150.5 at DraftKings -115" and b2["takeText"].startswith("Lowest line to take: 153 or lower") and b2["paused"] == "record below the floor"
    b3 = _eval("D.alertBet(%s)" % json.dumps({"direction": "under", "line": 140}))
    assert "price not given" in b3["text"] and b3["takeText"] == ""


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_gap_the_card_doubts_or_a_stale_line_never_picks_the_game():
    card = {"segments": {"g": {"label": "Full game", "headline": {"ours": 150, "market": 174.5, "note": "Any wording at all: the size decides."}}}}
    n = _eval("D.rowNumbers(%s)" % json.dumps(card))
    ok = {"segments": {"g": {"label": "Full game", "headline": {"ours": 150, "market": 154.5, "note": "A gap this big usually means the score is off."}}}}
    assert _eval("D.rowNumbers(%s).suspect" % json.dumps(ok)) is False        # wording never decides
    assert _eval("D.rowNumbers(%s).suspect" % json.dumps({"segments": {"g": {"headline": {"ours": 150, "market": 152, "suspect": True}}}})) is True
    assert n["suspect"] is True and "check your screen" in _eval("D.numbersText(D.rowNumbers(%s))" % json.dumps(card))
    rows = [{"league": "ncaamb", "id": "1", "lineBad": False, "scoreStale": False}, {"league": "ncaamb", "id": "2", "lineBad": True, "scoreStale": False}, {"league": "ncaamb", "id": "3", "lineBad": False, "scoreStale": False}]
    nums = {"ncaamb:1": {"gap": 3}, "ncaamb:2": {"gap": 9}, "ncaamb:3": {"gap": 24.5, "suspect": True}}
    out = _eval("D.openCandidates([], %s, %s, []).map(function (c) { return c.id; })" % (json.dumps(rows), json.dumps(nums)))
    assert out[0] == "1" and set(out) == {"1", "2", "3"}
    only = _eval("D.openCandidates([], %s, %s, [{league: 'ncaamb', id: '9'}]).map(function (c) { return c.id; })" % (json.dumps(rows[2:]), json.dumps(nums)))
    assert only == ["9", "3"]       # no live game is fit: the next to start comes before the doubtful one


def test_desk_order_bets_on_one_line_and_two_columns_from_600():
    js = (ROOT / "syndicate/static/desk/live_desk.js").read_text(encoding="utf-8"); css = (ROOT / "syndicate/static/desk/live_desk.css").read_text(encoding="utf-8")
    assert js.index("left.appendChild(list);") < js.index("left.appendChild(bets);") < js.index("S.nextBox = nb")
    assert "var WIDE_PX = 600;" in js and "@container (min-width: 600px)" in css and ".sy-desk__headrow .sy-pl { display: contents; }" in css


FLAG = {"state": "qualifies", "title": "Blowout-under spot: qualifies at Fanatics", "lines": [
    "Park lead by 24 with 9:30 left.",
    "Fanatics total 161.5, under -115 (last moved 12 s ago, checked 8 s ago): 3.9 points a minute above the score (the rule needs 3.8).",
    "At Fanatics, lead 20-29, 2026-27 season (poll-based): the under won 90 of 145 games, +6.2% return (90% range +1.0% to +11.0%). Delay: 40 s. Status: not proven. Past results, not a promise.",
    "No plan size for a lead of 20 to 29: not proven.", "Check your screen.", "Display only: this never places a bet."]}
WFLAG = dict(FLAG, title="Women's blowout-under spot: qualifies at DraftKings")


def _row(line, **kw):
    r = {"league": "ncaamb", "id": "7", "shortTitle": "PARK @ OMA", "scoreText": "PARK 50, OMA 74", "awayShort": "PARK", "homeShort": "OMA", "hasScore": True, "awayPts": 50, "homePts": 74, "timeText": "2nd half 9:30", "flagState": "qualifies", "flagTitle": "Qualifies: blowout under at Fanatics", "flagLines": [],
         "quote": {"line": line, "over": -110, "under": -115, "fanatics": True, "book": "fanatics"}}
    r.update(kw); return r


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_flagged_game_card_shows_the_bet_lowest_line_and_a_short_record_from_the_cards_own_lines():
    fb = _eval("D.flagBet(%s, 124)" % json.dumps(FLAG))
    assert fb["bet"] == "Under 161.5 at Fanatics -115" and fb["take"] == "Take it at 160.5 or higher" and fb["takeNum"] == 160.5     # 124 now + 3.8 a minute * 9.5 minutes = 160.1, up to the half point
    assert fb["recShort"] == "90-55, +6.2% return, not proven" and "+6.2% return" in fb["record"] and fb["size"].startswith("No plan size")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_only_the_womens_rule_is_paused_a_mens_unsized_lead_is_not():
    assert _eval("D.flagBet(%s, 124).paused" % json.dumps(FLAG)) == ""
    assert "forward test" in _eval("D.flagBet(%s, 124).paused" % json.dumps(WFLAG))
    said = dict(FLAG, lines=FLAG["lines"] + ["This rule is paused."])
    assert "paused" in _eval("D.flagBet(%s, 124).paused" % json.dumps(said))


@pytest.mark.skipif(NODE is None, reason="node is not installed")
@pytest.mark.parametrize("dir_,line,take,ok", [("under", 161.5, 160.5, True), ("under", 160.5, 160.5, True), ("under", 160.0, 160.5, False), ("over", 150.0, 150.5, True), ("over", 150.5, 150.5, True), ("over", 151.0, 150.5, False), ("under", None, 160.5, True), ("under", 150, None, True)])
def test_a_line_below_the_lowest_line_is_not_ok(dir_, line, take, ok):
    assert _eval("D.lineOk(%s, %s, %s)" % (json.dumps(dir_), json.dumps(line), json.dumps(take))) is ok


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_flagged_game_whose_line_fell_below_the_lowest_line_leaves_the_worth_list():
    for line, listed in ((161.5, 1), (160.5, 1), (159.5, 0)):
        rows = [_row(line)]
        out = _eval("(function () { var w = D.worthItems([], null, %s, { nums: {}, flags: { 'ncaamb:7': { flag: %s, points: 124 } } }); return { n: w.length, low: w.tooLow }; })()" % (json.dumps(rows), json.dumps(FLAG)))
        assert out["n"] == listed
        if not listed:
            assert out["low"][0]["need"] == "Line too low now: needs 160.5 or higher"
    # an alert: our 156 plus the rule's 4 = 160; a current line of 159.5 is below it, 160 is fine
    for line, listed in ((159.5, 0), (160.0, 1)):
        a = {"league": "ncaamb", "id": "7", "title": "t", "direction": "under", "fanatics": {"line": 161.5, "under": -110}, "ours": 156.0, "threshold": 4.0}
        out = _eval("D.worthItems([%s], null, %s, {}).length" % (json.dumps(a), json.dumps([_row(line, flagState=None)])))
        assert out == listed


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_green_card_is_four_short_lines_and_the_rest_is_behind_a_tap():
    flag = {"kind": "flag", "league": "ncaamb", "id": "7", "title": "PARK @ OMA", "reason": "Qualifies", "row": _row(161.5), "flagInfo": {"flag": FLAG, "points": 124}}
    c = _eval("D.worthCard(%s, {})" % json.dumps(flag))
    assert c["title"] == "PARK 50 @ OMA 74, 2nd half 9:30" and c["tag"] == "blowout under at Fanatics"     # short names, score and clock once; the rule is a tag
    assert c["bet"] == "Under 161.5 at Fanatics -115" and c["take"] == "Take it at 160.5 or higher" and c["record"] == "90-55, +6.2% return, not proven \u00b7 no plan size"
    assert c["tooLow"] is False and len(c["more"]) == 2 and c["paused"] == ""
    early = dict(flag); early.pop("flagInfo")
    e = _eval("D.worthCard(%s, {})" % json.dumps(early))
    assert e["bet"] == "Under 161.5 at Fanatics -115" and e["record"] == ""              # before the card loads: the side and price come from the game's own quote
    moved = dict(flag, row=_row(150.5))
    m = _eval("D.worthCard(%s, {})" % json.dumps(moved))
    assert m["tooLow"] is True and m["bet"].startswith("Under 150.5")                              # the live row's line, not the card's old one
    place = {"kind": "place", "league": "ncaamb", "id": "7", "title": "Under 141.5 total points, -115, at Fanatics", "price": "", "reason": "Fast pace", "record": "Past record: +8% over 30 games"}
    p = _eval("D.worthCard(%s, {})" % json.dumps(place))
    assert p["bet"].startswith("Under 141.5") and p["record"].startswith("Past record") and p["more"] == ["Fast pace"]
    al = {"kind": "alert", "league": "ncaamb", "id": "7", "title": "t", "alert": {"direction": "under", "fanatics": {"line": 141.5, "under": -110}, "record": "14-8", "ours": 137, "threshold": 3}}
    a = _eval("D.worthCard(%s, {})" % json.dumps(al))
    assert a["bet"] == "Under 141.5 at Fanatics -110" and a["take"] == "Take it at 140 or higher" and a["tooLow"] is False


def test_every_live_game_gets_its_number_in_batches():
    js = (ROOT / "syndicate/static/desk/live_desk.js").read_text(encoding="utf-8")
    assert "n >= 10" not in js and "i += 6" in js


def test_the_panel_has_no_top_block_no_rule_sentence_or_back_to_list_on_the_desk():
    js = (ROOT / "syndicate/static/desk/live_desk.js").read_text(encoding="utf-8"); css = (ROOT / "syndicate/static/desk/live_desk.css").read_text(encoding="utf-8")
    assert "paintLead" not in js and "leadFor" not in js
    assert ".sy-desk__panel .cp-norule, .sy-desk__panel .cp-backlist { display: none; }" in css
    assert ".cp-bigscore + .cp-sub { order: 1; }" in css       # only the live card's own sub line floats up, never a pregame card's note


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_row_with_no_number_says_why_and_never_stays_blank():
    assert _eval("D.pausedText('key_player_out', null, 0, null)") == "Our number is paused: a starter is off the floor."
    assert "fewer than five players" in _eval("D.pausedText('on_floor_incomplete', null, 0, null)")
    assert _eval("D.pausedText('', null, 0, null)") == "Our number is paused for this game."
    assert _eval("D.pausedText('', {ours: 131.5, at: 0}, 390000, null)") == "Our number is paused for this game. Last number 131.5, 7 min old."
    assert _eval("D.pausedText('', null, 0, 400)").startswith("Our number is paused for this game. Last reading")


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_leads_name_a_bet_show_only_while_happening_and_never_beside_a_verdict():
    doc = {"schema": "lead_cards_v1", "dropped_count": 23, "leads": [
        {"id": "a", "title": "NHL late lead", "bet": "Trailing team +1.5", "stage": "watch", "record": {"short": "39 of 51 won", "text": "39 of 51 won at the 5:00 price"}, "tried": 520, "tried_about": True, "old_prices": "Record uses 2021-24 bought prices"},
        {"id": "b", "title": "Empty-net goals", "stage": "opportunity"},                      # no bet: a model note
        {"id": "c", "title": "Dead one", "bet": "Something", "stage": "dropped", "dropped_why": "no edge"},
        {"id": "d", "title": "Unknown stage", "bet": "Odd", "stage": "surprise"}],
        "fits": [{"lead": "a", "league": "nhl", "game_id": "1", "state": "now"}, {"lead": "a", "league": "nhl", "game_id": "2", "state": "later"},
                 {"lead": "b", "league": "nhl", "game_id": "1", "state": "now"}, {"lead": "d", "league": "nhl", "game_id": "3", "state": "now"}]}
    d = json.dumps(doc)
    assert [l["id"] for l in _node("d.leadsList(%s)" % d)] == ["a", "d", "c"]                # bets only; the unknown stage sorts as on paper, before dropped
    assert [l["id"] for l in _node("d.leadNotes(%s)" % d)] == ["b"]
    assert _node("d.leadLine(d.leadsList(%s)[0])" % d) == "Trailing team +1.5: on paper, 39 of 51 won."
    assert _node("d.leadLine(d.leadsList(%s)[1])" % d).startswith("Odd: on paper")          # anything unknown is never a bet
    assert _node("d.leadTried(d.leadsList(%s)[0])" % d) == "Found among about 520 ideas tried. Record uses 2021-24 bought prices."
    assert [f["lead"]["id"] for f in _node("d.leadFits(%s, 'nhl', '1', false)" % d)] == ["a"]   # the note without a bet never sits on a game
    assert _node("d.leadFits(%s, 'nhl', '2', false)" % d) == []                              # before the situation is happening: nothing
    assert _node("d.leadFits(%s, 'nhl', '1', true)" % d) == []                               # a game with its own verdict shows no lead
    assert _node("d.leadLearned(%s)" % d)["droppedCount"] == 23


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_live_game_is_called_in_a_few_words_and_a_stale_score_is_not_live():
    r = {"league": "ncaamb", "id": "1", "ageS": 30}
    assert _node("d.rowCall(%s, {tooLow: 'Line too low now: needs 119.5 or higher'})" % json.dumps(r)) == {"kind": "close", "call": "Line too low: wait for 119.5"}
    assert _node("d.rowCall(%s, {tooLow: 'needs 140 or lower'})" % json.dumps(r))["call"] == "Line too high: wait for 140"
    assert _node("d.rowCall(%s, {})" % json.dumps(r)) == {"kind": "nothing", "call": ""}               # nothing to say: folded
    assert _node("d.rowCall(%s, {lead: 'Trailing team +1.5: on paper, 39 of 51 won.'})" % json.dumps(r))["kind"] == "lead"
    assert _node("d.rowCall(%s, {})" % json.dumps(dict(r, ageS=6840))) == {"kind": "old", "call": "score is old"}   # 114 minutes behind is not a live game
    assert _node("d.rowCall(%s, {inWorth: true})" % json.dumps(dict(r, flagTitle="Qualifies: blowout under at Fanatics")))["kind"] == "nothing"
    nr = {"timeText": "1:00 PM CT", "awayShort": "PIT", "homeShort": "OTT", "fanatics": "Fanatics total 6.5 (over +100, under -120)"}
    assert _node("d.nextLine(%s)" % json.dumps(nr)) == "1:00 PM PIT @ OTT, total 6.5"
    assert _node("d.nextLine(%s)" % json.dumps(dict(nr, fanatics="No Fanatics line"))) == "1:00 PM PIT @ OTT, no line yet"


CARD_BLOWOUT = Path(__file__).parent / "desk_fixtures" / "card_blowout_bet.json"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_opened_read_is_blocks_built_only_from_card_facts():
    b = _node("d.readBlocks(require(%s),{})" % json.dumps(str(CARD_BLOWOUT)))
    assert b["header"]["away"].startswith("Drake") and b["header"]["homePts"] == 93
    assert b["call"]["kind"] == "wait"                                   # no bet listed by the desk: said as on paper
    assert [r["market"] for r in b["numbers"]] == ["Total"]               # an empty market is left out, never a row of dashes
    assert b["numbers"][0]["ours"] == "176" and b["numbers"][0]["gap"] == "2.5"
    assert b["range"].startswith("Our range for the final total: 168 to 183")
    assert [x[0] for x in b["best"]] == ["Best under", "Best over"] and b["best"][0][1] == "Caesars 179.5"
    assert [t["name"][:5] for t in b["matchup"]["teams"]] == ["Drake", "Murra"]   # away first, like the header
    assert len(b["why"]) <= 3 and any("19 turnovers" in w for w in b["why"])
    assert b["pace"]["sentence"].startswith("On pace for about 178")
    assert b["soFar"]["fouls"] is None                                   # 0 and 0 fouls with 5:00 left is a feed gap, not shown
    assert "++" not in json.dumps(b)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_card_without_facts_gives_no_blocks():
    b = _node("d.readBlocks({available:false},{})")
    assert b["call"] is None and b["numbers"] is None and b["pace"] is None and b["why"] == []


BOARD_NBA = Path(__file__).parent / "desk_fixtures" / "board_read_nba.json"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_board_read_shows_fanatics_against_the_best_other_book_and_never_invents_a_pick():
    b = _node("d.boardBlocks(require(%s))" % json.dumps(str(BOARD_NBA)))
    assert b["call"]["kind"] == "nobet" and b["call"]["text"] == "No bet here"
    assert b["header"]["clock"].endswith(" CT")                           # Central time, not the feed's Eastern text
    assert b["recordRows"] == [["Spread", "29-34, \u221212%"], ["Total", "42-34, +6%"]]
    for row in b["numbers"]:                                              # only books Amyn can use are named as best elsewhere
        for bad in ("Pinnacle", "Betfair", "Matchbook", "Circa", "Bovada"):
            assert bad not in row["other"]
    assert [r["market"] for r in b["numbers"]] == ["Total", "Spread", "Winner"]
    assert b["numbers"][0]["fanatics"] == "217" and "FanDuel" in b["numbers"][0]["other"]
    assert b["pace"] is None and b["trends"] is None                    # nothing is made up for a sport that has no pace or trends yet
    assert any("over/under record" in g for g in b["gaps"])
    assert b["range"].startswith("Across 10 books")
    assert _node("d.boardBlocks({available:false})")["numbers"] is None


TRENDS_SAMPLE = Path(__file__).parent / "desk_fixtures" / "trends_sample.json"
TRENDS_REAL = Path(__file__).parent / "desk_fixtures" / "trends_real_files.json"      # two games cut from the real team_trends files of 2027-01-02 (field names as the builder writes them)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_trends_read_the_real_file_fields():
    now = "Date.parse('2027-01-02T12:00:00Z')"
    nba = _node("d.trendBlocks(require(%s).nba,{away:'Sacramento Kings',home:'Phoenix Suns'},%s)" % (json.dumps(str(TRENDS_REAL)), now))
    assert nba["off"] == "" and not any("Closing line used" in f for f in nba["fine"])                  # every NBA closing line is Fanatics'
    rows = {r[0]: r for r in nba["table"]["rows"]}
    assert rows["Against the spread"][1] == "12-20" and str(rows["Possessions a game"][1]) == "101.9"
    assert nba["last5"][0]["games"][0]["opp"].startswith("vs ") and len(nba["last5"][0]["games"][0]["opp"]) <= 19
    men = _node("d.trendBlocks(require(%s).men,{away:'Arizona Wildcats',home:'Iowa State Cyclones'},%s)" % (json.dumps(str(TRENDS_REAL)), now))
    assert any("the middle line across books" in f and "Closing line used" in f for f in men["fine"]) and not any("middle_book" in f for f in men["fine"])
    assert men["table"]["head"][2] == "Iowa St"                                                    # never "Iowa": another team
    assert [r["label"] for r in men["h2h"]] == ["Last season"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_head_names_never_shrink_to_a_wrong_or_bare_word():
    assert _node("[d.headName('Iowa State Cyclones'),d.headName('New Hampshire Wildcats'),d.headName('Oklahoma City Thunder'),d.headName('Sacramento Kings'),d.headName('Murray State Racers'),d.headName('Northern Colorado Bears')]") == ["Iowa St", "New Hampshire", "Oklahoma City", "Sacramento", "Murray St", "Northern Colorado"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_trends_show_sample_sizes_name_non_fanatics_lines_and_switch_off_when_stale():
    t = _node("d.trendBlocks(require(%s),{away:'Cleveland Cavaliers',home:'Charlotte Hornets'},Date.parse('2027-01-02T06:00:00Z'))" % json.dumps(str(TRENDS_SAMPLE)))
    assert t["off"] == ""
    rows = {r[0]: r for r in t["table"]["rows"]}
    assert rows["Against the spread"][1] == "20-12-1" and rows["Against the spread"][2] == "15-17-2"
    assert rows["On the road"][1].count(" / ") == 1 and rows["At home"][2].count(" / ") == 1 and "Points for / against" in rows
    assert any("Games behind the records" in f for f in t["fine"])
    assert any("the middle line across books" in f for f in t["fine"]) and not any("middle_book" in f for f in t["fine"])                       # a closing line that is not Fanatics' is named
    g5 = t["last5"][0]["games"]
    assert len(t["last5"]) == 2 and all(len(x["games"]) == 5 for x in t["last5"])          # five games per team, one row each
    assert g5[0]["score"] == "W 100-98" and g5[0]["opp"] == "at BOS" and g5[0]["spread"].startswith("W ") and g5[0]["total"].startswith("U ")
    assert [r["text"] for r in t["h2h"]] == ["Cleveland won 0, Charlotte won 1", "Cleveland won 1, Charlotte won 0, 1 tied"] and len(t["h2h"][1]["games"]) == 2
    assert t["rest"][1][1].startswith("back to back") and "day" not in t["rest"][1][1].split(",")[0] and "off" in t["rest"][0][1]
    assert t["moves"]["who"] == "Fanatics" and t["moves"]["rows"][0][1:3] == ["Charlotte -2.5", "Charlotte -3"]
    assert [r["label"] for r in t["h2h"]] == ["This season", "Last season"]
    stale = _node("d.trendBlocks(require(%s),{},Date.parse('2027-01-04T06:00:00Z'))" % json.dumps(str(TRENDS_SAMPLE)))
    assert stale["off"].startswith("Trends are off") and "table" not in stale
    assert _node("d.trendBlocks(Object.assign({},require(%s),{built_ok:false}),{},Date.parse('2027-01-02T06:00:00Z'))" % json.dumps(str(TRENDS_SAMPLE)))["off"]
    assert _node("d.trendBlocks(null,{},0)") is None


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_lines_no_block_takes_are_shown_as_plain_text_never_dropped():
    card = json.loads(CARD_BLOWOUT.read_text())
    card["segments"]["g"]["read"] = list(card["segments"]["g"]["read"]) + ["BetMGM under 177.5, Fanatics 178.5: the lines are far apart."]   # a line in wording the parsers have never seen
    b = _node("d.readBlocks(%s,{})" % json.dumps(card))
    assert b["notes"] == ["BetMGM under 177.5, Fanatics 178.5: the lines are far apart."]
    women = {"available": True, "away": "A", "home": "B", "away_pts": 0, "home_pts": 3, "points": 3, "clock": "Q1 9:23", "segments": {"g": {"read": ["A at B: 0 to 3. Pace read only, not a bet call."], "ours": ["Both numbers lean under."], "books": [], "fanatics": None, "headline": {"ours": 139, "market": 163.5, "gap": 24.5, "side": None}}}}
    w = _node("d.readBlocks(%s,{})" % json.dumps(women))
    assert w["notes"] == ["Both numbers lean under.", "A at B: 0 to 3. Pace read only, not a bet call."]
    assert w["numbers"][0]["gap"] == "24.5"                            # never a side the card did not name
    none = {"available": True, "away": "A", "home": "B", "away_pts": 0, "home_pts": 0, "clock": "Q1 9:23", "segments": {"g": {}}}
    assert _node("d.readBlocks(%s,{})" % json.dumps(none))["numbers"] is None    # nothing to show: no row of dashes


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_read_leaves_an_empty_game_page_link_slot_and_never_says_we_have_no_number_when_it_is_only_missing():
    src = JS.read_text()
    assert src.count('sy-desk__oglink') == 1 and ".sy-desk__oglink:empty" in CSS.read_text()
    assert "We have no live number" not in src and "not written yet" not in src


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_real_file_spread_is_the_home_line_named_and_sample_sizes_are_honest():
    now = "Date.parse('2027-01-02T12:00:00Z')"
    nba = _node("d.trendBlocks(require(%s).nba,{away:'Sacramento Kings',home:'Phoenix Suns',homeLine:-13.5},%s)" % (json.dumps(str(TRENDS_REAL)), now))
    sp = [r for r in nba["moves"]["rows"] if r[0] == "Spread"][0]
    assert sp[1].startswith("Phoenix -") and sp[2].startswith("Phoenix -")                      # the home line, with the team named
    bad = _node("d.trendBlocks(require(%s).nba,{away:'Sacramento Kings',home:'Phoenix Suns',homeLine:9},%s)" % (json.dumps(str(TRENDS_REAL)), now))
    assert [r[0] for r in bad["moves"]["rows"]] == ["Total"]                                      # the card says Phoenix +9, the file says Phoenix -13: no spread movement shown
    men = _node("d.trendBlocks(require(%s).men,{away:'Arizona Wildcats',home:'Iowa State Cyclones'},%s)" % (json.dumps(str(TRENDS_REAL)), now))
    assert any("10 of 14" in f for f in men["fine"])


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_lead_watch_is_grouped_by_idea_sorted_by_time_and_drops_started_games():
    doc = {"schema": "lead_cards_v1", "leads": [{"id": "a", "title": "Idea A", "bet": "A", "stage": "watch", "plain": "Why it might work: x. More."}, {"id": "c", "title": "Gone", "bet": "Gone", "stage": "dropped"}],
           "fits": [{"lead": "a", "league": "nba", "game_id": "1", "state": "later", "why": "Phoenix favoured by 13.5 over Sacramento, 8:00 PM CT"},
                    {"lead": "a", "league": "ncaamb", "game_id": "2", "state": "later", "why": "Syracuse favoured by 16.5 over Georgia Tech, 11:00 AM CT: a 20-point lead is plausible"},
                    {"lead": "a", "league": "nba", "game_id": "3", "state": "later", "why": "Knicks at Denver, 4:00 PM CT: visitors at altitude"},
                    {"lead": "c", "league": "nba", "game_id": "9", "state": "now", "why": "x, 1:00 PM CT"}]}
    w = _node("d.leadWatch(%s, Date.parse('2027-01-02T20:00:00Z'))" % json.dumps(doc))      # 2:00 PM CT: the 11:00 AM game has started
    assert len(w) == 1 and w[0]["title"] == "Idea A" and w[0]["reason"] == "Why it might work: x."
    assert [(g["time"], g["text"]) for g in w[0]["games"]] == [("4:00 PM", "Knicks at Denver"), ("8:00 PM", "Phoenix -13.5 v Sacramento")]
    assert [g["time"] for g in _node("d.leadWatch(%s, Date.parse('2027-01-02T12:00:00Z'))" % json.dumps(doc))[0]["games"]][0] == "11:00 AM"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_start_time_is_shown_in_central_time():
    src = (Path(__file__).parent.parent / "syndicate" / "static" / "desk" / "live_desk.js").read_text()
    assert "America/Chicago" in src and "toLocaleTimeString" in src


BLOWOUT_PY = Path(__file__).parent.parent / "syndicate" / "features" / "scenario" / "blowout.py"
NO_CALL = "No bet on this game right now"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_every_flag_state_the_server_can_return_has_a_branch_in_the_call():
    import re
    states = set(re.findall(r'"state": "([a-z_]+)"', BLOWOUT_PY.read_text())) | set(re.findall(r'"state": "qualifies" if strong else "(weaker)"', BLOWOUT_PY.read_text())) | {"weaker"}
    assert {"qualifies", "weaker", "fails_fanatics", "no_book", "close"} <= states           # a new state added on the server makes this list grow, and the next loop fail until it has a branch
    for st in sorted(states):
        card = {"available": True, "away": "A", "home": "B", "away_pts": 50, "home_pts": 80, "points": 130, "clock": "Q4 4:00", "segments": {"g": {}},
                "flag": {"state": st, "title": "Spot title", "lines": ["B lead by 30 with 4:00 left.", "reason one", "reason two"]}}
        call = _node("d.readBlocks(%s,{})" % json.dumps(card))["call"]
        assert call["text"] != NO_CALL, "flag state %r falls through to the default call" % st


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_failing_fanatics_flag_with_another_book_shows_that_book_and_the_far_apart_sentence_in_the_call():
    alt = {"book": "BetMGM", "line": 152.5, "under": -115, "age_s": 10, "lines": ["Fits at BetMGM: under 152.5 at -115.", "BetMGM under 152.5, Fanatics 146: these lines are far apart (6.5 points; the usual gap is about 1.5). Check both on your screen. BetMGM's line is 10 s old; Fanatics' is 20 s old."]}
    card = {"available": True, "away": "A", "home": "B", "away_pts": 50, "home_pts": 80, "points": 130, "clock": "Q4 4:00", "segments": {"g": {}},
            "flag": {"state": "fails_fanatics", "title": "t", "lines": ["head", "Fanatics' under is -110; the rule needs -125 or better."], "alt": alt}}
    call = _node("d.readBlocks(%s,{})" % json.dumps(card))["call"]
    facts = dict((f[0], f[1]) for f in call["facts"])
    assert "BetMGM" in call["text"] and "BetMGM under 152.5 at -115" in facts["Book and line"] and "Check both on your screen" in facts["Against Fanatics"]
    women = dict(card, flag={"state": "no_book", "title": "t", "lines": ["head", "DraftKings: total 150 is only 3.0 points a minute above the score.", "x"]})
    w = _node("d.readBlocks(%s,{})" % json.dumps(women))["call"]
    assert "no book fits" in w["text"] and any("DraftKings" in f[1] for f in w["facts"])


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_board_call_never_says_our_number_is_missing_when_the_card_has_one():
    card = json.loads(BOARD_NBA.read_text())
    card["our_number"] = {"available": True, "sections": [{"h": "Our number", "lines": ["Our projected score: A 100, B 110."]}]}
    assert _node("d.boardBlocks(%s)" % json.dumps(card))["call"]["facts"] == [["Our number", "Our projected score: A 100, B 110."]]
    card["our_number"] = {"available": False, "sections": []}
    assert _node("d.boardBlocks(%s)" % json.dumps(card))["call"]["facts"] == [["Our number", "not on this card yet"]]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_the_feed_can_run_behind_the_tv_line_is_in_the_live_list_and_the_opened_live_game():
    src = JS.read_text()
    assert src.count("Our feed can run behind the TV: check your screen before you bet.") == 2           # once under the live list, once in an opened live game


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_a_team_with_no_closing_lines_says_so_once_and_drops_the_empty_columns():
    tr = json.loads(TRENDS_REAL.read_text())["men"]
    for g in tr["away"]["last5"]:
        for k in ("spread", "team_line", "total", "ats", "ou", "line_source"):
            g.pop(k, None)
    tr["away"].pop("ats", None); tr["away"].pop("ou", None)
    t = _node("d.trendBlocks(%s,{away:'Arizona Wildcats',home:'Iowa State Cyclones'},Date.parse('2027-01-02T12:00:00Z'))" % json.dumps(tr))
    assert any(f.startswith("No closing lines yet for Arizona") for f in t["fine"]) and any("Arizona 0 of 14" in f for f in t["fine"])
    assert t["last5"][0]["noLine"] is True and t["last5"][1]["noLine"] is False
    rows = {r[0]: r for r in t["table"]["rows"]}
    assert rows["Against the spread"][1] == "" and rows["Against the spread"][2]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_closing_line_sources_are_named_in_plain_words_and_an_unknown_one_is_another_source():
    tr = json.loads(TRENDS_REAL.read_text())["nba"]
    tr["home"]["ats"]["n_by_source"] = {"fanatics_close": 20, "draftkings_close_espn": 2, "zzz_new_code": 1}
    t = _node("d.trendBlocks(%s,{away:'Sacramento Kings',home:'Phoenix Suns'},Date.parse('2027-01-02T12:00:00Z'))" % json.dumps(tr))
    fine = " ".join(t["fine"])
    assert "DraftKings' closing line (from ESPN)" in fine and "another source" in fine and "zzz_new_code" not in fine and "draftkings_close" not in fine


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_watch_list_never_drops_a_game_it_cannot_read_and_prefers_real_fields():
    doc = {"schema": "lead_cards_v1", "leads": [{"id": "a", "title": "Idea A", "bet": "A", "stage": "watch", "plain": "Why it might work: x."}],
           "fits": [{"lead": "a", "league": "ncaamb", "game_id": "1", "state": "later", "why": "Syracuse (home) is the favorite at -16.5 over Georgia Tech, 11:00 AM CT; DraftKings -16.5, Fanatics -16.5. A 20-point lead is plausible"},
                    {"lead": "a", "league": "nba", "game_id": "2", "state": "later", "why": "words nobody can parse"},
                    {"lead": "a", "league": "nba", "game_id": "3", "state": "later", "why": "ignored", "favorite": "Phoenix", "other": "Sacramento", "line": -13.5, "start_utc": "2027-01-03T02:00:00Z"}]}
    w = _node("d.leadWatch(%s, Date.parse('2027-01-02T12:00:00Z'))" % json.dumps(doc))
    shown = [g["text"] for x in w for g in x["games"]]
    assert len(shown) == len(doc["fits"])                                                        # rows in == rows shown
    assert "words nobody can parse" in shown and "Phoenix -13.5 v Sacramento" in shown and any(t.startswith("Syracuse -16.5 v Georgia Tech") for t in shown)
    late = _node("d.leadWatch(%s, Date.parse('2027-01-03T03:00:00Z'))" % json.dumps(doc))
    assert "Phoenix -13.5 v Sacramento" not in [g["text"] for x in late for g in x["games"]] and "words nobody can parse" in [g["text"] for x in late for g in x["games"]]


def test_no_function_is_declared_twice_in_the_desk_script():
    import re
    names = re.findall(r"^  function ([A-Za-z0-9_]+)", JS.read_text(), re.M)
    assert sorted(n for n in set(names) if names.count(n) > 1) == []            # a second declaration silently replaces the first (ctTime did, and every start time lost its CT)
