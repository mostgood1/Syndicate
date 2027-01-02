import sys
sys.path.insert(0, "scripts")
import build_team_trends as b


def test_resolver_exact_alias_and_state():
    res = b.resolver("ncaab_men", ["Mississippi State Bulldogs", "LA Clippers", "App State Mountaineers", "Saint Louis Billikens"])
    assert res("Mississippi St Bulldogs") == b._raw_norm("Mississippi State Bulldogs")
    assert res("Los Angeles Clippers") == b._raw_norm("LA Clippers")
    assert res("Appalachian St Mountaineers") == b._raw_norm("App State Mountaineers")
    assert res("Nobody Anything") == "nobody anything"          # nothing fuzzy


def test_close_and_ats_sign():
    ev = {"commence": "2027-01-01T20:00:00Z", "home": "A", "away": "B", "books": {}}
    lines = ['{"kind":"game","segment":"full","market":"spreads","selection":"home","bookmaker":"fanatics","event_id":"e","commence_time":"2027-01-01T20:00:00Z","home_team":"A","away_team":"B","captured_at":"2027-01-01T10:00:00+00:00","line":-3.5}',
             '{"kind":"game","segment":"full","market":"spreads","selection":"home","bookmaker":"fanatics","event_id":"e","commence_time":"2027-01-01T20:00:00Z","home_team":"A","away_team":"B","captured_at":"2027-01-01T19:00:00+00:00","line":-4.5}',
             '{"kind":"game","segment":"full","market":"spreads","selection":"home","bookmaker":"fanatics","event_id":"e","commence_time":"2027-01-01T20:00:00Z","home_team":"A","away_team":"B","captured_at":"2027-01-01T21:00:00+00:00","line":-9.5}']
    evs = {}
    b.fold_quotes(lines, evs)
    fa = evs["e"]["books"]["fanatics"]
    assert fa["sp_open"] == -3.5 and fa["sp_close"] == -4.5 and fa["sp_last"] == -9.5   # the live (after tip) quote is not the close
