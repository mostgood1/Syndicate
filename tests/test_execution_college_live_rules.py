"""College live entry rules C3 / C4r (todo #830): the rules, the mode switch, and reachability through the loop."""

from __future__ import annotations

import json

import pytest

from syndicate.features.shared import execution_college_live_rules as cr
from syndicate.features.shared import inplay_entries_paper as ip

T0 = 1_765_000_000.0


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(cr.MODE_ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_INPLAY_ENTRIES_PAPER", raising=False)
    monkeypatch.setenv("ODDS_API_KEY", "test-key-not-real")


# ---------------------------------------------------------------------------------------------------- the switch
@pytest.mark.parametrize("raw,mode", [(None, "off"), ("", "off"), ("off", "off"), ("paper", "paper"), ("PAPER", "paper"),
                                      ("live", "live"), ("on", "live"), ("yes", "off"), ("1", "off"), ("shadow", "off")])
def test_mode_unknown_is_off(monkeypatch, raw, mode):
    if raw is None:
        monkeypatch.delenv(cr.MODE_ENV, raising=False)
    else:
        monkeypatch.setenv(cr.MODE_ENV, raw)
    assert cr.college_mode() == mode


def test_college_sports_are_not_generic_entry_sports():
    assert not set(cr.COLLEGE_ENTRY_SPORTS) & set(ip.ENTRY_SPORTS)
    assert ip.espn_url("ncaab").endswith("scoreboard?groups=50&limit=400")
    assert "basketball_wncaab" in ip.oddsapi_url("wncaab")


# ---------------------------------------------------------------------------------------------------- the window
def test_window_state_run_and_heat():
    # NCAAB: 2400 s regulation; a 140 line paces 14 points per 240 s
    hist = [(600.0, 20, 20), (700.0, 22, 21), (840.0, 31, 21)]
    s = cr.window_state("ncaab", hist, 140.0)
    assert s["run"] == "home_run" and s["net"] == 10 and s["win_pts"] == 12 and s["heat"] == "normal"
    hot = cr.window_state("ncaab", [(600.0, 20, 20), (840.0, 32, 30)], 140.0)
    assert hot["heat"] == "hot" and hot["run"] == "none"  # 22 > 1.3 * 14
    cold = cr.window_state("ncaab", [(600.0, 20, 20), (840.0, 24, 24)], 140.0)
    assert cold["heat"] == "cold"
    assert cr.window_state("ncaab", [(100.0, 2, 2), (300.0, 9, 2)], 140.0)["run"] == "early"  # no full window
    assert cr.window_state("ncaab", [], 140.0)["run"] == "early"


def test_elapsed_is_regulation_only():
    assert cr.elapsed_s("ncaab", 2, 600) == 1800.0
    assert cr.elapsed_s("wncaab", 3, 300) == 1500.0
    assert cr.elapsed_s("ncaab", 3, 100) is None  # OT
    assert cr.elapsed_s("ncaab", "x", 100) is None


# ---------------------------------------------------------------------------------------------------- C3
def _flag(market="totals", edge=6.0, line=140.5, rec=T0 - 20, q_age=20.0, q_at=T0 - 30, priceable=True):
    iso = lambda t: ip._iso(t).replace("Z", "+00:00")  # noqa: E731
    return {"market": market, "edge_pp": edge, "line": line, "recorded_at": iso(rec), "quote_age_seconds": q_age,
            "quote_updated_at": iso(q_at), "priceable": priceable, "segment": "full"}


def test_leg_outcome_maps_kalshi_legs_to_the_ledger():
    assert cr.leg_outcome("totals", None, 140.5, "yes") == ("over", 140.5)
    assert cr.leg_outcome("totals", None, 140.5, "no") == ("under", 140.5)
    assert cr.leg_outcome("spreads", True, 4.5, "yes") == ("home", 4.5)
    assert cr.leg_outcome("spreads", True, 4.5, "no") == ("away", 4.5)
    assert cr.leg_outcome("spreads", False, 4.5, "yes") == ("away", -4.5)
    assert cr.leg_outcome("spreads", False, 4.5, "no") == ("home", -4.5)
    assert cr.leg_outcome("spreads", None, 4.5, "yes") is None  # team not placed -> refuse


def test_c3_totals_with_heat_only():
    base = dict(kind="totals", team_is_home=None, kalshi_line=140.5, ask=0.55, fair_leg=0.50, fee=0.02,
                flag=_flag(edge=6.0), flag_refusal=None)
    d = cr.decide_c3(leg="yes", state={"heat": "hot", "run": "none"}, **base)
    assert d and d["rule"] == "C3" and d["cell"] == "totals_with_heat" and d["shift"] == cr.SHIFT_C3_TOTALS
    assert d["edge"] == round(0.50 + 0.146 - 0.55 - 0.02, 4)
    assert cr.decide_c3(leg="yes", state={"heat": "cold"}, **base) is None  # over against the heat
    assert cr.decide_c3(leg="yes", state={"heat": "normal"}, **base) is None
    assert cr.decide_c3(leg="no", state={"heat": "hot"}, **base) is None  # leg is not the flag's side
    under = {**base, "flag": _flag(edge=-6.0)}
    assert cr.decide_c3(leg="no", state={"heat": "cold"}, **under)["cell"] == "totals_with_heat"
    assert cr.decide_c3(leg="yes", state={"heat": "hot"}, **{**base, "kalshi_line": 141.5}) is None  # other line
    assert cr.decide_c3(leg="yes", state={"heat": "hot"}, **{**base, "flag": _flag(edge=2.0)}) is None  # not a flag
    assert cr.decide_c3(leg="yes", state={"heat": "hot"}, **{**base, "flag_refusal": "flag_stale"}) is None
    assert cr.decide_c3(leg="yes", state={"heat": "hot"}, **{**base, "ask": 0.62}) is None  # under MIN_EDGE


def test_c3_spreads_with_run_only():
    # home flag at ledger line 4.5; Kalshi rung "Home wins by over 4.5" YES
    base = dict(kind="spreads", team_is_home=True, kalshi_line=4.5, ask=0.45, fair_leg=0.50, fee=0.02,
                flag=_flag(market="spreads", edge=5.0, line=4.5), flag_refusal=None)
    d = cr.decide_c3(leg="yes", state={"run": "home_run"}, **base)
    assert d and d["cell"] == "spreads_with_run" and d["shift"] == cr.SHIFT_C3_SPREADS
    assert cr.decide_c3(leg="yes", state={"run": "away_run"}, **base) is None  # fades the run
    assert cr.decide_c3(leg="yes", state={"run": "none"}, **base) is None
    # away flag at ledger line 4.5 == home margin < 4.5 -> the AWAY rung at -4.5's YES, or the home rung's NO
    away = {**base, "flag": _flag(market="spreads", edge=-5.0, line=4.5)}
    assert cr.decide_c3(leg="no", state={"run": "away_run"}, **away)["cell"] == "spreads_with_run"
    assert cr.decide_c3(leg="yes", state={"run": "away_run"},
                        **{**away, "team_is_home": False, "kalshi_line": -4.5}) is not None


def test_flag_freshness_is_the_study_fresh_control():
    assert cr.flag_is_fresh(_flag(), T0, T0 - 60) is None
    assert cr.flag_is_fresh(_flag(rec=T0 - 200), T0, None) == "flag_stale"
    assert cr.flag_is_fresh(_flag(q_age=90), T0, None) == "quote_stale"
    assert cr.flag_is_fresh(_flag(q_at=T0 - 30), T0, T0 - 10) == "quote_before_score"  # book had not seen the score
    assert cr.flag_is_fresh(_flag(priceable=False), T0, None) == "not_priceable"
    assert cr.flag_is_fresh({**_flag(), "quote_age_seconds": None}, T0, None) == "quote_age_unknown"


# ---------------------------------------------------------------------------------------------------- C4r
def test_c4r_home_yes_moneyline_only():
    ok = dict(kind="h2h", team_is_home=True, leg="yes", ask=0.60, fair_leg=0.60, fee=0.02)
    d = cr.decide_c4r(**ok)
    assert d and d["rule"] == "C4r" and d["edge"] == round(0.60 + 0.064 - 0.60 - 0.02, 4)
    assert cr.decide_c4r(**{**ok, "team_is_home": False}) is None
    assert cr.decide_c4r(**{**ok, "team_is_home": None}) is None
    assert cr.decide_c4r(**{**ok, "leg": "no"}) is None
    assert cr.decide_c4r(**{**ok, "kind": "spreads"}) is None
    assert cr.decide_c4r(**{**ok, "ask": 0.62}) is None  # 0.024 < MIN_EDGE


# ---------------------------------------------------------------------------------------------------- the ledger
def test_ledger_flags_read_incrementally_and_skip_a_half_line(tmp_path):
    lf = cr.LedgerFlags("ncaab", root_fn=lambda: tmp_path)
    p = lf.path("2026-12-02")
    p.parent.mkdir(parents=True)
    r1 = {"event_id": "e1", "market": "totals", "segment": "full", "edge_pp": 4, "line": 140.5}
    r2 = {"event_id": "e1", "market": "totals", "segment": "full", "edge_pp": 7, "line": 141.5}
    alt = {"event_id": "e1", "market": "totals_alt", "segment": "full", "edge_pp": 9}
    p.write_text(json.dumps(r1) + "\n" + json.dumps(alt) + "\n" + json.dumps(r2)[:20], encoding="utf-8")
    assert lf.refresh(("2026-12-01", "2026-12-02")) == 1
    assert lf.get("e1", "totals")["edge_pp"] == 4
    with open(p, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(r2)[20:] + "\n")
    assert lf.refresh(("2026-12-02",)) == 1
    assert lf.get("e1", "totals")["line"] == 141.5
    assert lf.refresh(("2026-12-02",)) == 0  # nothing new


# ---------------------------------------------------------------------------------------------------- reachability
WT = "KXNCAAWBGAME-26DEC02VILLTEM-TEM"


def _wncaab_get(seen):
    upd = ip._iso(T0 - 10)
    book = {"id": "w1", "home_team": "Temple Owls", "away_team": "Villanova Wildcats",
            "commence_time": ip._iso(T0 - 3600),
            "bookmakers": [{"key": f"b{i}", "markets": [{"key": "h2h", "last_update": upd, "outcomes": [
                {"name": "Temple Owls", "price": 1 / 0.62}, {"name": "Villanova Wildcats", "price": 1 / 0.38}]}]}
                for i in range(4)]}

    def get(url):
        seen.append(url)
        if url.startswith(ip.espn_url("wncaab").split("?")[0]):
            return {"events": [{"competitions": [{"status": {"type": {"state": "in"}, "period": 2, "clock": 300},
                                                  "competitors": [
                {"team": {"abbreviation": "TEM"}, "score": "30", "homeAway": "home"},
                {"team": {"abbreviation": "VILL"}, "score": "28", "homeAway": "away"}]}]}]}
        if url.startswith("https://site.api.espn.com"):
            return {"events": []}
        if url.startswith(ip.oddsapi_url("wncaab")):
            return [book]
        return {"markets": [{"ticker": WT, "event_ticker": "KXNCAAWBGAME-26DEC02VILLTEM", "status": "active",
                             "yes_sub_title": "Temple", "yes_ask_dollars": "0.6000", "yes_bid_dollars": "0.5900",
                             "no_ask_dollars": "0.4100", "result": ""}]}
    return get


def _run_loop(placer, seen):
    clock = {"t": T0}
    loop = ip.PaperEntryLoop(today_fn=lambda: "2026-12-02", clock=lambda: clock["t"], get=_wncaab_get(seen),
                             tickers_fn=lambda d, s: [WT] if s == "wncaab" else [],
                             load=lambda: {"entries": {}}, persist=lambda d: None,
                             sports=("nhl",) + cr.COLLEGE_ENTRY_SPORTS, on_book=placer)
    first = loop.step()  # college rules carry no Kalshi mid-stability gate, so the first pass can book
    clock["t"] = T0 + 20
    loop.books_t, loop.espn_t, loop.last_pass_t = {}, {}, None
    second = loop.step()  # and the same ticker/leg is never booked twice in a day
    return loop, {"booked": first.get("booked", 0) + second.get("booked", 0)}


def _placer(placed):
    from syndicate.features.shared.inplay_entries_live import LiveEntryPlacer

    class _Hold:
        def check(self, *a, **k):
            return {"verdict": "pass"}

    def place_fn(**kw):
        placed.append(kw)
        return {"placed": True, "key": "k1"}

    return LiveEntryPlacer(today_fn=lambda: "2026-12-02", orders_fn=lambda: [], place_fn=place_fn,
                           enabled_fn=lambda: True, gate_fn=lambda: {}, record_fn=lambda d, r: None, exit_hold=_Hold())


def test_off_never_touches_college(monkeypatch):
    seen, placed = [], []
    loop, out = _run_loop(_placer(placed), seen)
    assert not any("college-basketball" in u or "ncaab" in u for u in seen), seen
    assert loop.doc is None or not loop.doc.get("entries")
    assert placed == []


def test_paper_books_c4r_and_the_live_placer_refuses(monkeypatch):
    monkeypatch.setenv(cr.MODE_ENV, "paper")
    seen, placed = [], []
    loop, out = _run_loop(_placer(placed), seen)
    assert out["booked"] == 1, out
    (e,) = loop.doc["entries"].values()
    assert e["sport"] == "wncaab" and e["rule"] == "C4r" and e["leg"] == "yes" and e["order_side"] == "home"
    assert e["rules_version"] == cr.RULES_VERSION and e["shift"] == cr.SHIFT_C4R_HOME_ML
    assert e["live"] == {"placed": False, "reason": "college_rules_not_live", "mode": "paper"}
    assert placed == []


def test_live_mode_reaches_the_placer(monkeypatch):
    monkeypatch.setenv(cr.MODE_ENV, "live")
    monkeypatch.delenv("SYNDICATE_LIVE_PRICE_BAND", raising=False)
    monkeypatch.delenv("SYNDICATE_INPLAY_MIN_ASK", raising=False)
    monkeypatch.delenv("SYNDICATE_LIVE_CELL_GATE", raising=False)
    seen, placed = [], []
    loop, out = _run_loop(_placer(placed), seen)
    assert out["booked"] == 1 and len(placed) == 1
    assert placed[0]["sport"] == "wncaab" and placed[0]["market"] == "h2h" and placed[0]["leg"] == "yes"


def test_generic_sports_unchanged_by_college_mode(monkeypatch):
    from syndicate.features.shared.inplay_entries_live import LiveEntryPlacer

    monkeypatch.setenv(cr.MODE_ENV, "off")
    seen: list = []
    placer = LiveEntryPlacer(today_fn=lambda: "d", orders_fn=lambda: [], place_fn=lambda **kw: seen.append(kw) or {},
                             enabled_fn=lambda: True, gate_fn=lambda: {}, record_fn=lambda d, r: None,
                             exit_hold=type("H", (), {"check": lambda self, *a, **k: {"verdict": "pass"}})())
    r = placer({"ticker": "KXNBAGAME-X-MIL", "leg": "yes", "ask": 0.6, "sport": "nba", "kind": "h2h"})
    assert r.get("reason") != "college_rules_not_live"


def test_ledger_flags_fall_back_to_team_names(tmp_path):
    lf = cr.LedgerFlags("ncaab", root_fn=lambda: tmp_path)
    p = lf.path("2026-12-02")
    p.parent.mkdir(parents=True)
    r = {"event_id": "grid-id", "home_team": "Memphis Tigers", "away_team": "Jackson St Tigers", "market": "spreads",
         "segment": "full", "edge_pp": 5}
    p.write_text(json.dumps(r) + "\n", encoding="utf-8")
    lf.refresh(("2026-12-02",))
    assert lf.get("oddsapi-id", "spreads", "Memphis Tigers", "Jackson St Tigers")["edge_pp"] == 5
    assert lf.get("oddsapi-id", "spreads") is None
    assert lf.get("oddsapi-id", "totals", "Memphis Tigers", "Jackson St Tigers") is None
