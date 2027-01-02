import sys
sys.path.insert(0, "scripts")
import build_team_trends as b


def test_resolver_exact_alias_and_state():
    res = b.resolver("ncaab_men", ["Mississippi State Bulldogs", "LA Clippers", "App State Mountaineers", "Saint Louis Billikens"])
    assert res("Mississippi St Bulldogs") == b._raw_norm("Mississippi State Bulldogs")
    assert res("Los Angeles Clippers") == b._raw_norm("LA Clippers")
    assert res("Appalachian St Mountaineers") == b._raw_norm("App State Mountaineers")
    assert res("Nobody Anything") == "nobody anything"          # nothing fuzzy


def _q(sel, line, price, t, market="spreads", book="fanatics", commence="2027-01-01T20:00:00Z"):
    import json
    return json.dumps({"kind": "game", "segment": "full", "market": market, "selection": sel, "bookmaker": book, "event_id": "e",
                       "commence_time": commence, "home_team": "A", "away_team": "B", "captured_at": t, "line": line, "price": price}, separators=(",", ":"))


def _pair(line, pa, pb, t, market="spreads", sel=("home", "away"), **kw):
    return [_q(sel[0], line, pa, t, market, **kw), _q(sel[1], -line if market == "spreads" else line, pb, t, market, **kw)]


def test_close_is_main_line_before_the_tip():
    lines = (_pair(-3.5, -110, -110, "2027-01-01T10:00:00+00:00")
             + _pair(-4.5, -108, -112, "2027-01-01T19:00:00+00:00")
             + _pair(-9.5, -300, 240, "2027-01-01T19:30:00+00:00")       # alternate line: prices far from even
             + _pair(-12.5, -110, -110, "2027-01-01T21:00:00+00:00"))    # after the tip: in play
    evs = {}
    b.fold_quotes(lines, evs)
    fa = evs["e"]["books"]["fanatics"]
    assert fa["sp_open"] == -3.5 and fa["sp_close"] == -4.5


def test_puck_line_keeps_lopsided_prices_and_stale_feed_has_no_line():
    evs = {}
    b.fold_quotes(_pair(-1.5, 170, -200, "2027-01-01T10:00:00+00:00"), evs, "nhl")
    assert evs["e"]["books"]["fanatics"]["sp_close"] == -1.5
    evs2 = {}
    b.fold_quotes(_pair(-3.5, -110, -110, "2027-01-01T10:00:00+00:00"), evs2, "nba")
    assert b.lines_for(evs2["e"])["spread"] == {}                          # nothing logged in the 2 hours before the tip
    evs3 = {}
    b.fold_quotes(_pair(-3.5, -110, -110, "2027-01-01T18:30:00+00:00"), evs3, "nba")
    assert b.lines_for(evs3["e"])["spread"]["fanatics"]["close"] == -3.5
