"""College basketball sport reasons: about the game never the price; a reason supports the picked side or is shown against it; the projection is never the only reason."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from syndicate.features.shared import college_reasons as cr
from syndicate.features.shared import signal_score_lists as ssl


def _ctx(lg="ncaab", *, home_pace=72.0, away_pace=72.0, home_net=10.0, away_net=-4.0, live=None):
    c = cr.Context.__new__(cr.Context)
    c.root, c.date, c.now, c.live_asof = Path("."), "2026-12-31", 0.0, "2026-12-31T20:00:00+00:00"
    team = lambda pace, net, efg: {"games": 12, "pace": pace, "ortg": 100 + net / 2, "drtg": 100 - net / 2, "efg": efg, "opp_efg": 0.50, "net": net, "opp_net": 0.0, "last_dates": ["2026-12-28", "2026-12-30"]}
    c.profiles = {lg: {"teams": {"1": team(home_pace, home_net, 0.50), "2": team(away_pace, away_net, 0.50)}, "league": {"pace": 68.0, "efg": 0.50, "opp_efg": 0.50}, "through": "2026-12-30"}}
    c.profiles.update({o: {} for o in cr.LEAGUES if o != lg})
    sim = {"home": {"name": "Appalachian St Mountaineers", "espn_id": "1"}, "away": {"name": "Cal Baptist Lancers", "espn_id": "2"}, "total_mean": 150.0, "home_margin_mean": 6.0, "computed_at": "2026-12-31T11:00:00Z"}
    c.sims = {o: {} for o in cr.LEAGUES}
    c.sims[lg] = {(cr.school_key(lg, "Appalachian St Mountaineers"), cr.school_key(lg, "Cal Baptist Lancers")): sim}
    c.sim_files = {o: f"{o}_source/data/pregame_sim/pregame_sim_2026-12-31.json" for o in cr.LEAGUES}
    c.box_files = {o: f"{o}_source/data/processed/player_game_box_2027.csv" for o in cr.LEAGUES}
    c.live = {o: {} for o in cr.LEAGUES}
    if live:
        c.live[lg] = {(cr.school_key(lg, "Appalachian St Mountaineers"), cr.school_key(lg, "Cal Baptist Lancers")): live}
    c.live_files = {o: f"scenario/live_box_{o}.json" for o in cr.LEAGUES}
    return c


def _meta(**kw):
    return {"sport": "ncaab", "ht": "App State Mountaineers", "at": "Cal Baptist Lancers", "market": "totals", "side": "over", "line": 150.5, "phase": "pregame", **kw}


def test_fast_teams_support_the_over_and_are_shown_against_the_under():
    c = _ctx(home_pace=74.0, away_pace=74.0)
    over, under = cr.reason_for(c, _meta(side="over")), cr.reason_for(c, _meta(side="under"))
    assert over["real"] and any(f["kind"] == "tempo" for f in over["for"])
    assert not under["real"] and under["text"].startswith(cr.NO_REASON) and any(f["kind"] == "tempo" for f in under["against"])
    assert over["for"][0]["file"] and over["for"][0]["as_of"] == "2026-12-30"          # every fact names its file and date


def test_the_projection_is_never_the_only_reason():
    c = _ctx(home_pace=68.0, away_pace=68.0)                                           # nothing directional stored
    r = cr.reason_for(c, _meta(side="over"))
    assert not r["real"] and r["text"] == cr.NO_REASON
    proj = [f for f in r["context"] if f["kind"] == "projection"]
    assert proj and "our projection alone and not a reason" in proj[0]["text"]


def test_the_better_team_is_for_its_side_and_against_the_other():
    c = _ctx(home_net=15.0, away_net=-5.0)
    home = cr.reason_for(c, _meta(market="h2h", side="home", line=None))
    away = cr.reason_for(c, _meta(market="spreads", side="away", line=8.5))
    near = cr.reason_for(c, _meta(market="spreads", side="away", line=11.5))              # 14 points implied vs 11.5 given: not clearly beaten
    assert not near["real"] and not near["against"] and any(f["kind"] == "strength" for f in near["context"])
    big = cr.reason_for(c, _meta(market="spreads", side="home", line=-9.5))               # favourite giving 9.5, room 4.5 -> counts
    assert big["real"]
    tight = cr.reason_for(c, _meta(market="spreads", side="home", line=-13.5))            # giving 13.5 of ~14 -> context only
    assert not tight["real"] and any(f["kind"] == "strength" for f in tight["context"])
    assert home["real"] and home["for"][0]["kind"] == "strength"
    assert not away["real"] and away["against"][0]["kind"] == "strength"


def test_rest_is_context_only_and_missing_is_always_listed_and_a_new_game_says_so():
    r = cr.reason_for(_ctx(), _meta())
    assert any(f["kind"] == "rest" and f["direction"] == "neutral" for f in r["context"])
    assert {m["what"] for m in r["missing"]} >= {"injuries", "travel and minutes", "referee crew"}
    r2 = cr.reason_for(_ctx(), _meta(ht="Nobody U Owls", at="Else Tech Bears"))
    assert not r2["real"] and any(m["what"] == "game" for m in r2["missing"])
    assert cr.reason_for(_ctx(), {**_meta(), "sport": "nba"}) is None


def test_live_blowout_and_the_bonus_argue_in_opposite_directions():
    live = {"home": "Appalachian St Mountaineers", "away": "Cal Baptist Lancers", "home_pts": 90, "away_pts": 60, "period": 2, "clock_seconds": 240, "bonus_teams": 1, "home_fouls_half": 8, "away_fouls_half": 7}
    c = _ctx(live=live)
    under = cr.reason_for(c, _meta(phase="live", side="under", line=170.5))
    over = cr.reason_for(c, _meta(phase="live", side="over", line=170.5))
    assert {f["kind"] for f in under["for"]} >= {"blowout"} and any(f["kind"] == "fouls" for f in under["against"])
    assert any(f["kind"] == "fouls" for f in over["for"]) and any(f["kind"] == "blowout" for f in over["against"])


def test_women_use_four_quarters_and_the_same_rules():
    live = {"home": "Appalachian St Mountaineers", "away": "Cal Baptist Lancers", "home_pts": 40, "away_pts": 30, "period": 3, "clock_seconds": 300}
    c = _ctx("wncaab", live=live)
    r = cr.reason_for(c, {**_meta(sport="wncaab", phase="live", side="under", line=100.5)})
    assert r is not None and r["phase"] == "live"          # elapsed = 4 x 600 - 300 = 2,100 s
    assert cr.PERIODS["wncaab"] == 4 and cr.PERIOD_S["wncaab"] == 600.0


def test_both_feeds_spellings_join():
    pairs = (("Appalachian St Mountaineers", "App State Mountaineers"), ("Cal Baptist Lancers", "California Baptist Lancers"), ("CSU Fullerton Titans", "Cal State Fullerton Titans"),
             ("Long Beach St 49ers", "Long Beach State Beach"), ("Florida Int'l Golden Panthers", "Florida International Panthers"),
             ("SE Missouri St Redhawks", "Southeast Missouri State Redhawks"), ("Sam Houston St Bearkats", "Sam Houston Bearkats"))
    for lg in ("ncaab", "wncaab"):
        for a, b in pairs:
            assert cr.school_key(lg, a) == cr.school_key(lg, b), (lg, a, b)
        assert cr.school_key(lg, "Georgia State Panthers") != cr.school_key(lg, "Georgia Bulldogs")
    assert cr.school_key("wncaab", "Georgia Bulldogs") == cr.school_key("wncaab", "Georgia Lady Bulldogs")


def test_lists_attach_the_reason_and_rank_a_line_without_one_last():
    c = _ctx(home_pace=74.0, away_pace=74.0)
    find = cr.lookup(c)
    def rec(side, line):
        return {"k": f"ev1|totals||full|{side}|{line}", "sport": "ncaab", "kind": "game", "gs": "pregame", "mp": None, "fp": 0.5, "bq": 3, "ba": 10, "px": -110, "bk": "fanduel",
                "t": "2026-12-31T15:00:00Z", "ct": "2026-12-31 21:00:00+00:00", "ht": "App State Mountaineers", "at": "Cal Baptist Lancers", "vc": None, "n2": None}
    b = ssl.ListsBuilder("2026-12-31", reasons=find)
    b.add(rec("under", 150.5)); b.add(rec("over", 150.5))
    items = b.files()["top"]["lists"][0]["items"]
    assert [i["side"] for i in items] == ["over", "under"]                     # the line with a real reason first
    assert items[0]["sport_reason"]["real"] and items[1]["sport_reason"]["text"].startswith(cr.NO_REASON)
    plain = ssl.ListsBuilder("2026-12-31"); plain.add(rec("over", 150.5))
    assert plain.files()["top"]["lists"][0]["items"][0]["sport_reason"] is None        # off = unchanged


def test_job_switch_is_off_by_default(tmp_path):
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-m", "syndicate.features.shared.signal_score_jobs", "lists", "--data-root", str(tmp_path)], cwd=root, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "switch off" in r.stdout and not (tmp_path / "signal_score").exists()


def test_slightly_above_average_tempo_is_context_and_a_clearly_faster_one_is_a_reason():
    # league pace sd 3.7 -> a matchup must be about 2.6 possessions above the league to count (floor 1.0)
    def over(p):
        c = _ctx(home_pace=p, away_pace=p)
        c.profiles["ncaab"]["league"].update({"pace": 68.0, "pace_sd": 3.7})
        return cr.reason_for(c, _meta(side="over"))
    slight, clear = over(69.5), over(71.0)
    assert not slight["real"] and any(f["kind"] == "tempo" and f["direction"] == "neutral" for f in slight["context"])
    assert clear["real"] and any(f["kind"] == "tempo" for f in clear["for"])
    assert clear["title"] == "Why we're looking" and "not proof" in clear["note"]


def test_every_above_or_below_claim_matches_each_number_it_quotes():
    import re
    # one side of the shooting claim is clearly low, the other roughly average: only the low part may be named
    c = _ctx(home_pace=72.0, away_pace=72.0)
    for t in c.profiles["ncaab"]["teams"].values():
        t["efg"], t["opp_efg"] = 0.46, 0.505
    c.profiles["ncaab"]["league"].update({"pace": 68.0, "efg": 0.51, "shoot_mean": 0.51, "shoot_sd": 0.022, "pace_sd": 3.7})
    r = cr.reason_for(c, _meta(side="under", line=150.5))
    shoot = [f for f in r["for"] if f["kind"] == "shooting"]
    assert shoot and "poorly" in shoot[0]["text"] and "allowed" not in shoot[0]["text"]
    pcts = [int(x) for x in re.findall(r"(\d+)% ", shoot[0]["text"])]
    assert pcts[0] < pcts[-1]                                  # the quoted team number is below the quoted typical number
    tempo = [f for f in r["for"] + r["against"] + r["context"] if f["kind"] == "tempo"][0]["text"]
    assert "fast" in tempo and "150.5" in tempo or "typical" in tempo
    nums = [float(x) for x in re.findall(r"about (\d+) possessions .*? against (\d+)", tempo)[0]]
    assert nums[0] > nums[1] and "play fast" in tempo
