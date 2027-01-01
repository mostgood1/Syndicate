import json
from syndicate.features.shared import sport_reason as sr
from syndicate.features.shared import signal_rules as rules


def _hill(**kw):
    r = {"event_id": "e1", "team": "BAL", "team_name": "Baltimore Ravens", "player": "Justice Hill", "opponent": "CIN",
         "market": "Rushing Attempts", "side": "under", "line": 8.5, "injury": None,
         "dvp": {"stat": "carries", "per_game": 20.4, "rank_fewest": 7, "nth_most": 26, "of": 32, "games": 15},
         "check": {"p_model": 0.84, "p_market": 0.537, "price": -130, "book": "draftkings",
                   "form5": {"games": 5, "hits": 4}, "form10": {"games": 10, "hits": 8, "values": [16, 7, 4, 8, 6, 3, 9, 3, 3, 0]},
                   "reasons": ["model loses to the book in this market (measured, +4.4% worse)"]},
         "vs_opponent": {"games": 5, "hits": 4}}
    r.update(kw)
    return r


HILL_USAGE = {"exp_l5": 8.2, "exp_season": 5.1, "label": "8.2 carries a game over his last 5 games played", "games_l5": 5}


def test_hill_under_is_supported_by_all_four_and_shows_the_grade():
    out = sr.nfl_prop_reason(_hill(), game={"underdog_by": 11.0, "total": 51.5}, line_history=[5.5], usage=HILL_USAGE)
    assert out["side_supported"] is True
    kinds = {f["kind"] for f in out["facts"] if f["stance"] == "for"}
    assert {"matchup", "line_history"} <= kinds and "role" not in kinds      # usage: 8.2 last 5 is near the line, so role is neutral
    assert "script" not in kinds                       # shown, but neutral until a measured sign exists
    assert next(f for f in out["facts"] if f["kind"] == "script")["stance"] == "neutral"
    price = next(f for f in out["facts"] if f["kind"] == "against" and f["label"] == "Price")
    assert price["value"].startswith("at -130 you need 56.5%") and "53.7%" in price["value"]
    num = next(f for f in out["facts"] if f["kind"] == "number")
    assert "graded worse than the books" in num["value"]
    assert [f["label"] for f in out["facts"] if f["stance"] == "against"] == ["Price"]     # the only thing against it
    assert all(set(f) >= {"kind", "stance", "label", "value", "n"} for f in out["facts"])


def test_matchup_or_role_against_blocks_support():
    over = _hill(side="over", line=3.5)               # avg 5.9 is past 3.5, but CIN allows few carries: matchup argues against
    out = sr.nfl_prop_reason(over, game={"underdog_by": -7.0}, line_history=[2.5])
    assert out["side_supported"] is False


def test_unknown_when_fewer_than_two_kinds_have_data():
    r = _hill(dvp=None)
    r["check"]["form10"] = {"games": 2, "values": [1, 2]}
    out = sr.nfl_prop_reason(r, game=None, line_history=None)
    assert out["side_supported"] is None


def test_history_and_number_never_count():
    facts = [{"kind": "history", "stance": "for"}, {"kind": "number", "stance": "for"}, {"kind": "role", "stance": "for"}]
    assert sr.evaluate(facts) is None                  # only one counted kind has data
    facts.append({"kind": "script", "stance": "for"})
    assert sr.evaluate(facts) is True
    assert sr.evaluate(facts + [{"kind": "matchup", "stance": "against"}]) is False


def test_worst_price_uses_the_market_and_shows_ours_beside():
    w = sr.worst_price(0.537, 0.84)
    assert w["worst_price"] == -111 and w["worst_line"] is None and w["break_even_on_our_number"] == -525
    assert sr.worst_price(None) is None


def test_group_key_ties_hill_under_and_henry_over():
    a, b = _hill(), _hill(player="Derrick Henry", side="over")
    assert sr.group_key(a) == sr.group_key(b) == "e1|BAL|run"
    assert sr.group_key(_hill(market="Anytime TD")) is None


def test_stamp_is_off_by_default_and_logs_once(tmp_path, monkeypatch):
    sheet = {"date": "2026-12-31", "rows": [_hill()], "game_lines": []}
    monkeypatch.delenv(sr.ENV_SWITCH, raising=False)
    assert sr.stamp_nfl_sheet(sheet, tmp_path) == {} and "sport_reason" not in sheet["rows"][0]
    monkeypatch.setenv(sr.ENV_SWITCH, "on")
    log = tmp_path / "log.jsonl"
    c = sr.stamp_nfl_sheet(sheet, tmp_path, log_path=log)
    assert c["rows"] == 1 and "sport_reason" in sheet["rows"][0] and sheet["rows"][0]["sport_reason_real"] in (True, False)
    before = log.read_text() if log.exists() else ""
    sr.stamp_nfl_sheet(sheet, tmp_path, log_path=log)
    assert (log.read_text() if log.exists() else "") == before     # first-sighting price stays, no duplicate


def test_registry_has_the_rule_registered_first():
    d = rules.load()["definitions"]["sport_reason_rule"]
    assert d["forward_paper_test"]["min_graded_plays_per_sport_and_kind"] == sr.MIN_GRADED_PLAYS
    assert d["thresholds"]["role_margin_of_line"] == sr.ROLE_MARGIN and d["display_only"] is True


def test_take_up_to_price_allowance_and_next_line_only_if_still_backed():
    row = {**_hill(), "book_prices": {"draftkings": -130, "fanatics": -125}}
    out = sr.take_up_to(row, lambda r: sr.nfl_prop_reason(r, game={"underdog_by": 11.0}, line_history=[5.5]), [6.5, 7.5, 8.5, 9.5])
    assert out["best_price_now"] == -125 and out["price"] == -135 and out["book"] == "fanatics"
    assert out["line"] == 7.5                           # next worse line for an under is lower, and it is still backed
    out2 = sr.take_up_to(row, lambda r: {"side_supported": False}, [7.5])
    assert out2["line"] == 8.5
    assert sr._worse_by(105, 10) == -105 and sr._worse_by(-105, 10) == -115


def test_role_is_usage_never_the_stats_own_average():
    out = sr.nfl_prop_reason(_hill(), game=None, line_history=None, usage=None)
    assert not [f for f in out["facts"] if f["kind"] == "role"]
    assert any(m["what"] == "role" for m in out["missing"])
    hist = next(f for f in out["facts"] if f["kind"] == "history")      # the average and hit rates live here, uncounted
    assert "average 5.9" in hist["value"]


def test_a_line_move_supports_only_on_one_outlier_and_against_the_play_is_not_support():
    over = _hill(side="over", line=0.5)
    over["check"]["form10"] = {"games": 10, "hits": 10, "values": [2, 2, 3, 2, 2, 3, 2, 2, 2, 2]}
    out = sr.nfl_prop_reason(over, game=None, line_history=[1.5], usage={"exp_l5": 2.2, "exp_season": 2.2, "label": "x", "games_l5": 5})
    lh = next(f for f in out["facts"] if f["kind"] == "line_history")
    assert lh["stance"] == "neutral" and "not on one outlier" in lh["value"]          # moved our way, no outlier
    out2 = sr.nfl_prop_reason(over, game=None, line_history=[0.25], usage={"exp_l5": 0.1, "exp_season": 0.1, "label": "x", "games_l5": 5})
    assert next(f for f in out2["facts"] if f["kind"] == "line_history")["stance"] == "against"   # moved against the play, usage does not explain it


def test_usage_index_and_label_for_a_back():
    uj = {"player_game_lines": [{"player_name": "J.Hill", "team": "BAL", "week": w, "carries": c, "rush_yards": c * 4, "targets": 2, "receptions": 1, "rec_yards": 8}
                                for w, c in ((1, 3), (2, 4), (3, 5), (4, 6), (5, 16))] +
                               [{"player_name": "D.Henry", "team": "BAL", "week": w, "carries": 15, "rush_yards": 60, "targets": 1, "receptions": 1, "rec_yards": 3} for w in range(1, 6)],
          "team_game_lines": [{"team": "BAL", "week": w, "carries": 30, "targets": 30} for w in range(1, 6)]}
    u = sr.nfl_usage_for({"player": "Justice Hill", "team": "BAL", "market": "Rushing Attempts"}, sr.nfl_usage_index(uj))
    assert round(u["exp_l5"], 1) == 6.8 and "D.Henry" in u["label"] and "23%" in u["label"]


def test_line_history_is_per_game_not_per_weekly_file(tmp_path):
    d = tmp_path / "nfl_source" / "tracking"
    d.mkdir(parents=True)
    head = "event_key,player_name,market,book,line,over_price,under_price,snapshot_ts\n"
    (d / "odds_nfl_player_props_opening_2026_wk16.csv").write_text(head +
        "CLE @ BAL,Justice Hill,Rushing Attempts,dk,5.5,-110,-110,2026-12-27T10:00:00Z\n"
        "BAL @ CIN,Justice Hill,Rushing Attempts,dk,8.5,-110,-110,2026-12-28T10:00:00Z\n")
    (d / "odds_nfl_player_props_opening_2026_wk15.csv").write_text(head + "BAL @ PIT,Justice Hill,Rushing Attempts,dk,5.5,-110,-110,2026-12-20T10:00:00Z\n")
    h = sr.nfl_line_history(tmp_path)[("justice hill", "rushing attempts")]
    assert [e for e, _, _ in h] == ["BAL @ PIT", "CLE @ BAL", "BAL @ CIN"]
    assert sr.previous_lines(h, "BAL @ CIN") == [5.5, 5.5]


def test_an_outlier_game_that_was_far_more_efficient_than_the_lead_back_is_neutral_and_flagged():
    u = dict(HILL_USAGE, last_game_shift={"week": 16, "me": [16, 102, 6.4], "mate": "D.Henry", "mate_line": [17, 24, 1.4]})
    out = sr.nfl_prop_reason(_hill(), game=None, line_history=[5.5], usage=u)
    lh = next(f for f in out["facts"] if f["kind"] == "line_history")
    assert lh["stance"] == "neutral" and "role change" in lh["value"]
    shift = next(f for f in out["facts"] if f["label"] == "Work may have shifted")
    assert shift["stance"] == "against" and "D.Henry" in shift["value"]


def test_usage_for_detects_the_shift_from_the_usage_file():
    games = lambda n, c, y: [{"player_name": n, "team": "BAL", "week": w, "carries": cc, "rush_yards": yy, "targets": 1, "receptions": 1, "rec_yards": 3}
                             for w, cc, yy in ((1, 5, 20), (2, 4, 15), (3, 6, 24), (4, 5, 20), (5, c, y))]
    uj = {"player_game_lines": games("J.Hill", 16, 102) + games("D.Henry", 17, 24), "team_game_lines": [{"team": "BAL", "week": w, "carries": 30, "targets": 30} for w in range(1, 6)]}
    u = sr.nfl_usage_for({"player": "Justice Hill", "team": "BAL", "market": "Rushing Attempts"}, sr.nfl_usage_index(uj))
    assert u["last_game_shift"]["mate"] == "D.Henry" and u["last_game_shift"]["me"] == [16, 102, 6.4]


def test_score_stages_and_gaps():
    f = lambda k, st, **kw: {"kind": k, "stance": st, **kw}
    s = sr.score([f("role", "for"), f("matchup", "for"), f("script", "neutral", measured=False)], price_ok=True)
    assert s["score"] == 2.0 and s["stage"] == "opportunity" and "script" in s["gaps"]
    assert sr.score([f("role", "for"), f("matchup", "for")], price_ok=False)["stage"] == "watch"
    assert sr.score([f("role", "against"), f("matchup", "for"), f("line_history", "for")])["stage"] == "all"


def test_nba_role_needs_minutes_not_down():
    row = {"side": "over", "line": 10.5, "market": "player_points", "adv": {"exp_min": {"value": 28.0, "games": 5}, "history": {"windows": {"L20": {"games": 20, "average": 14.0, "average_usage": 31.0}}}}, "check": {}}
    r = sr.nba_prop_reason(row)
    assert next(f for f in r["facts"] if f["label"] == "Usage")["stance"] == "neutral"


def test_tonight_facts():
    rt = {"back_to_back": "True", "rest_adv": "-1", "rest_days": "0", "games_in_4": "3", "travel_km": "800"}
    assert sr.rest_fact(rt, +1)["stance"] == "against" and sr.rest_fact(rt, -1)["stance"] == "for"
    bp = {"ready": "True", "mean_blowout_win": "-5.0", "mean_close": "0.0", "n_blowouts": "10"}
    game = {"spread_home": "-10", "blowout_rate": "0.4", "home": "ATL", "away": "MIL"}
    assert sr.blowout_fact(game, "ATL", bp, -1, None)["stance"] == "for"   # favourite loses minutes in blowouts: under helped
    assert sr.blowout_fact(game, "ATL", {"ready": "False"}, -1, None)["stance"] == "neutral"
    ww = [{"teammate_status": "Out", "teammate": "X", "ready": "True", "n_without": "5", "n_with": "9", "pts_diff": "4.0", "minutes_diff": "3", "reb_diff": "0", "ast_diff": "0"}]
    assert sr.with_without_fact(ww, "player_points", 15.5, 1)["stance"] == "for"


def test_all_32_nhl_names_map_to_distinct_codes():
    from syndicate.features.shared import sport_reason as sr
    names = ["Anaheim Ducks", "Boston Bruins", "Buffalo Sabres", "Calgary Flames", "Carolina Hurricanes", "Chicago Blackhawks", "Colorado Avalanche",
             "Columbus Blue Jackets", "Dallas Stars", "Detroit Red Wings", "Edmonton Oilers", "Florida Panthers", "Los Angeles Kings", "Minnesota Wild",
             "Montréal Canadiens", "Nashville Predators", "New Jersey Devils", "New York Islanders", "New York Rangers", "Ottawa Senators",
             "Philadelphia Flyers", "Pittsburgh Penguins", "San Jose Sharks", "Seattle Kraken", "St. Louis Blues", "Tampa Bay Lightning",
             "Toronto Maple Leafs", "Utah Mammoth", "Vancouver Canucks", "Vegas Golden Knights", "Washington Capitals", "Winnipeg Jets"]
    codes = [sr.nhl_team_code(n) for n in names]
    assert len(names) == 32 and None not in codes and len(set(codes)) == 32
    assert sr.nhl_team_code("CGY") == "CGY" and sr.nhl_team_code("Nowhere") is None


def test_nhl_with_without_fixture_from_the_real_file(tmp_path):
    import shutil
    from pathlib import Path
    from syndicate.features.shared import sport_reason as sr
    shutil.copy(Path(__file__).parent / "fixtures" / "ww_nhl_sample.csv", tmp_path / "ww_nhl.csv")
    t = sr.load_tonight_nhl(str(tmp_path))
    assert t["ww_unmapped"] == set()
    assert {k[1] for k in t["ww_name"] if len(k[1]) == 3} >= {"CGY", "MTL", "DAL", "NYR", "OTT", "PIT", "TBL", "VGK", "WSH", "WPG"}
