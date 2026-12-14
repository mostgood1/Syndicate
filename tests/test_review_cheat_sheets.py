"""The cheat sheets' daily review (user 2026-10-15: "monitoring/optimizations ... via a daily skill run based on
section trends"): pipeline health first, then section trends -- flagged only beyond noise, as proposals."""
from __future__ import annotations

import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

DAY = "2026-10-15"


def _script():
    spec = importlib.util.spec_from_file_location(
        "review_cheat_sheets", Path(__file__).resolve().parents[1] / "scripts" / "review_cheat_sheets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_a_trend_is_flagged_only_beyond_noise():
    m = _script()
    assert m.verdict({"w": 2, "l": 8, "n": 10, "units": -6.2}).startswith("reading only")      # 10 bets: never a flag
    assert m.verdict({"w": 10, "l": 30, "n": 40, "units": -21.0}).startswith("FLAG: losing")   # 40 bets, -52% ROI
    assert m.verdict({"w": 21, "l": 19, "n": 40, "units": 0.1}).startswith("within noise")
    assert "do not size up" in m.verdict({"w": 32, "l": 8, "n": 40, "units": 21.0})
    assert m.price_band(-250) == "big favourite (-200 or shorter)" and m.price_band(150) == "dog (+101..+199)"
    assert m.ev_band(3.1) == "EV 2-5%" and m.ev_band(None) == "no fair line"


def _write(root: Path, sport: str, day: str, rows, results, *, counts=None, void=None):
    folder = root / "cheatsheets" / sport
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{day}.json").write_text(json.dumps({"sport": sport, "date": day, "rows": rows}), encoding="utf-8")
    rec = {"sport": sport, "date": day, "props": {cs.prop_result_key(r): {"y": y} for r, y in zip(rows, results) if y is not None},
           "lines": {}, "void": void or {}, "counts": counts or {"props": len(rows), "props_graded": len(rows), "props_valued": len(rows)}}
    (folder / f"{day}.reconciled.json").write_text(json.dumps(rec), encoding="utf-8")


def _value_row(player, price=-110, ev=3.0):
    return {"event_id": "e1", "player": player, "market": "Receptions", "line": 2.5, "side": "over", "books_quoting": 4,
            "headshot_url": "x", "check": {"verdict": "value", "ev_market": ev, "price": price, "p_market": 0.55}}


def test_the_review_reports_health_and_trends_and_writes_its_mirror(tmp_path, monkeypatch):
    m = _script()
    monkeypatch.setattr(m, "central_today", lambda: DAY)
    rows = [_value_row(f"P{i}") for i in range(4)]
    _write(tmp_path, "nfl", "2026-10-14", rows, [1.0, 0.0, 0.0, None],
           counts={"props": 4, "props_graded": 3, "props_valued": 1},
           void={cs.prop_result_key(rows[3]): "player_not_in_box"})
    (tmp_path / "cheatsheets" / "nhl").mkdir()
    (tmp_path / "cheatsheets" / "nhl" / "2026-10-14.json").write_text(json.dumps({"sport": "nhl", "date": "2026-10-14", "rows": [{"player": "x"}]}), encoding="utf-8")
    log = tmp_path / "reconcile.log"
    log.write_text("RECONCILE_RUN start old\nvalue hooks MISSING ['x']\nRECONCILE_RUN start new\nRECONCILE ok\n", encoding="utf-8")
    mirror = tmp_path / "mirror"
    assert m.main(["--data-root", str(tmp_path), "--log", str(log), "--mirror", str(mirror)]) == 0
    review = json.loads((mirror / "latest.json").read_text(encoding="utf-8"))
    checks = {c["check"]: c for c in review["health"]}
    assert checks["season record"]["level"] == "fail"                                   # no record.json yet
    assert checks["nhl 2026-10-14 reconcile"]["level"] == "fail"                        # published, never reconciled
    assert checks["nfl 2026-10-14 graded"]["level"] == "warn"                           # 3 of 4 = 75%
    assert checks["nfl 2026-10-14 actual stats"]["level"] == "warn"                     # values on 1 of 3
    assert "actual-stat tap" not in checks                                              # the OLD run's MISSING is not read
    value = review["trends"]["value"]
    assert review["scope"] == "beta" and value["season"]["n"] == 3 and value["season"]["verdict"].startswith("reading only")
    assert set(value["slices"]) == {"price", "ev", "sport"} and review["flags"] == []
    assert (tmp_path / "cheatsheets" / "reviews" / f"{DAY}.md").read_text(encoding="utf-8").startswith("# Cheat-sheet review 2026-10-15")
    assert (mirror / "latest.md").read_text(encoding="utf-8") == (tmp_path / "cheatsheets" / "reviews" / "latest.md").read_text(encoding="utf-8")


def test_a_large_losing_section_is_flagged_as_a_proposal_only_under_the_rules_in_force(tmp_path, monkeypatch):
    # 2026-12-03 (todo #862): flags judge bets since FLAG_FROM (11-13); before it, the same losses are a season reading.
    m = _script()
    monkeypatch.setattr(m, "central_today", lambda: "2026-11-21")
    rows = [_value_row(f"P{i}", price=-110) for i in range(20)]           # a section shows 25 a sheet: two days of 20
    results = [1.0] * 4 + [0.0] * 16
    (tmp_path / "cheatsheets").mkdir()
    (tmp_path / "cheatsheets" / "record.json").write_text(json.dumps({"generated_at": datetime.now(timezone.utc).isoformat()}), encoding="utf-8")

    def run():
        m.main(["--data-root", str(tmp_path), "--log", str(tmp_path / "none.log")])
        return json.loads((tmp_path / "cheatsheets" / "reviews" / "latest.json").read_text(encoding="utf-8"))

    for day in (DAY, "2026-10-16"):
        _write(tmp_path, "nfl", day, rows, results)
    review = run()
    value = review["trends"]["value"]
    assert review["scope"] == "official" and value["season"]["n"] == 40
    assert value["season"]["verdict"].startswith("losing beyond noise")              # a reading: no "FLAG"
    assert value["since"]["n"] == 0 and review["flags"] == []                        # off: nothing in the era
    for day in ("2026-11-20", "2026-11-21"):
        _write(tmp_path, "nfl", day, rows, results)
    review = run()
    assert review["trends"]["value"]["since"]["n"] == 40 and review["trends"]["value"]["season"]["n"] == 80
    assert review["trends"]["value"]["since"]["verdict"].startswith("FLAG: losing")   # on: the same losses, in the era
    assert any(f.startswith("Value at the best price: since 11-13 FLAG") for f in review["flags"])
    text = (tmp_path / "cheatsheets" / "reviews" / "latest.md").read_text(encoding="utf-8")
    assert "Never remove a sport, a market or a market family" in text
    assert "- **Value at the best price** since 11-13 8-32 (40 bets)" in text


def _bets(section, n, won, day="2026-11-20"):
    return [{"section": section, "sport": "nba", "date": day, "price": -110, "ev": 3.0, "y": 1.0 if i < won else 0.0,
             "units": 0.909 if i < won else 0.0, "p_market": 0.52, "event_id": f"{section}-{i % 10}", "rules": 9}
            for i in range(n)]


def test_a_retired_section_is_a_reading_listed_last_and_never_a_flag():
    m = _script()
    trend = m.trends(_bets("consistency", 40, 8) + _bets("value", 40, 8), today="2026-11-21")
    assert list(trend) == ["value", "consistency"]                                  # featured first, retired last
    assert trend["consistency"]["retired"] == cs.RETIRED_SECTIONS["consistency"] and trend["value"]["retired"] is None
    assert trend["value"]["since"]["verdict"].startswith("FLAG: losing")
    assert trend["consistency"]["since"]["verdict"].startswith("losing beyond noise")   # the same record: a reading
    flagged = lambda t: [v for g in t["slices"].values() for v in g.values() if v["verdict"].startswith("FLAG")]
    assert flagged(trend["value"]) and not flagged(trend["consistency"])
    text = m.render({"date": "2026-11-21", "scope": "official", "generated_ct": "x", "health": [], "trends": trend,
                     "against_price": {}, "flags": [], "price_flags": []})
    assert (text.index("- **Value at the best price** since 11-13") < text.index("Retired sections")
            < text.index(f"- **Consistency** (retired {cs.RETIRED_SECTIONS['consistency'][5:]}) since 11-13"))
    excess = {"call": "trails", "n": 40, "pts": -5.0, "ci": [-9.0, -1.0], "games": 10}
    got = m.price_flags({"against_price": {"consistency": {"excess": excess}, "value": {"excess": excess}}})
    assert len(got) == 1 and got[0].startswith("Value at the best price trails its own fair")


def test_the_flags_judge_the_same_era_as_the_scorecards_decision_cells():
    from tests.test_cheat_sheet_scorecard import _script as scorecard

    assert _script().FLAG_FROM == scorecard().CLOSE_POOLED_FROM


def test_against_the_price_reads_excess_and_lift_by_game_and_calls_only_beyond_noise():
    # 2026-11-13: a section is judged against the fair it was shown with and against matched non-members, with a 95%
    # interval over GAMES. Synthetic: section "value" members hit every time at a 50% fair; non-members of the same
    # stratum hit half the time. 40 games, one member and two non-members each.
    m = _script()
    bets, population = [], []
    for g in range(40):
        bets.append({"section": "value", "y": 1.0, "p_market": 0.5, "event_id": f"g{g}"})
        population.append({"stratum": ("nba", "over", "near even", False), "event_id": f"g{g}", "ex": 0.5, "sections": {"value"}})
        population += [{"stratum": ("nba", "over", "near even", False), "event_id": f"g{g}", "ex": ex, "sections": set()}
                       for ex in (0.5, -0.5)]
    got = m.against_the_price(bets, population)["value"]
    assert got["excess"]["pts"] == 50.0 and got["excess"]["call"] == "beats" and got["excess"]["games"] == 40
    assert got["lift"]["pts"] == 50.0 and got["lift"]["ci"] == [50.0, 50.0]          # control mean 0: lift = +50 pts
    assert m.against_the_price(bets, population) == m.against_the_price(bets, population)   # seeded: reproducible
    review = {"against_price": {"value": got}}
    assert m.price_flags(review)[0].startswith("Value at the best price beats its own fair: +50.0 pts")
    # A coin-flip section is "not separable", and 10 bets never make a flag.
    flip = [{"section": "consistency", "y": float(g % 2), "p_market": 0.5, "event_id": f"g{g}"} for g in range(40)]
    assert m.against_the_price(flip, [])["consistency"]["excess"]["call"] == "not separable from"
    few = {"against_price": {"value": {"excess": dict(got["excess"], n=10)}}}
    assert m.price_flags(few) == []


def test_the_population_is_the_primary_rows_under_the_sheets_own_rules():
    m = _script()
    def row(side, projected, ev, verdict="neutral"):
        f = {"games": 10, "hits": 5, "rate": 0.5}
        return {"player": "Big", "market": "player_points", "side": side, "line": 20.5, "projected": projected,
                "event_id": "e", "check": {"verdict": verdict, "ev_market": ev, "price": -110, "p_market": 0.5,
                                           "form5": f, "form10": f}}
    rows = [row("under", 16.0, -1.0), row("over", 16.0, 3.0, "value")]
    rec = {"props": {cs.prop_result_key(r): {"y": y} for r, y in zip(rows, (1.0, 0.0))}}
    v1 = m.sheet_population({"sport": "nba", "date": DAY, "rows": rows}, rec)
    v2 = m.sheet_population({"sport": "nba", "date": DAY, "rows": rows, "section_rules": 2}, rec)
    assert [(p["stratum"][1], p["sections"]) for p in v1] == [("over", {"value"})]
    assert [(p["stratum"][1], p["sections"]) for p in v2] == [("under", {"sim_edge"})]


def test_each_section_reports_its_record_under_each_rules_version(tmp_path, monkeypatch):
    # todo #862: the season line mixes days built under retired rules, so the review also splits every section by the
    # rules version its sheets were built with (2026-11-27: Consistency season -0.5% while its v3 days were -4.5%).
    m = _script()
    monkeypatch.setattr(m, "central_today", lambda: "2026-11-27")
    rows = [{**_value_row(f"P{i}"), "projected": 3.5} for i in range(4)]     # the sim backs the over: Value from v2
    for day, rules, results in (("2026-11-10", None, [1.0, 1.0, 1.0, 0.0]), ("2026-11-20", 3, [0.0, 0.0, 0.0, 1.0])):
        _write(tmp_path, "nhl", day, rows, results)
        if rules is not None:
            p = tmp_path / "cheatsheets" / "nhl" / f"{day}.json"
            sheet = json.loads(p.read_text(encoding="utf-8"))
            sheet["section_rules"] = rules
            p.write_text(json.dumps(sheet), encoding="utf-8")
    bets = [b for s, r in m.load_days(tmp_path / "cheatsheets") for b in m.featured_bets(s, r)]
    assert {b["rules"] for b in bets} == {1, 3}
    trend = m.trends(bets, today="2026-11-27")
    by_rules = {k: (v["w"], v["l"], v["first"]) for k, v in trend["value"]["by_rules"].items()}
    assert by_rules == {"v1": (3, 1, "2026-11-10"), "v3": (1, 3, "2026-11-20")}
    text = m.render({"date": "2026-11-27", "scope": "official", "generated_ct": "x", "health": [], "trends": trend,
                     "against_price": {}, "flags": [], "price_flags": []})
    assert "by section rules: v1 (from 2026-11-10) 3-1" in text and "v3 (from 2026-11-20) 1-3" in text


def test_soccer_warns_on_not_in_the_box_only_above_its_own_base_rate(tmp_path, monkeypatch):
    m = _script()
    monkeypatch.setattr(m, "central_today", lambda: DAY)
    day = "2026-10-14"

    def run(sport, n_void, n_props):
        root = tmp_path / f"{sport}{n_void}"
        rows = [_value_row(f"P{i}") for i in range(n_props)]
        void = {cs.prop_result_key(r): "player_not_in_box" for r in rows[:n_void]}
        _write(root, sport, day, rows, [None] * n_void + [1.0] * (n_props - n_void),
               counts={"props": n_props, "props_graded": n_props - n_void, "props_valued": n_props - n_void}, void=void)
        assert m.main(["--data-root", str(root), "--log", str(root / "none.log"), "--mirror", str(root / "mirror")]) == 0
        review = json.loads((root / "mirror" / "latest.json").read_text(encoding="utf-8"))
        return f"{sport} {day} not in the box score" in {c["check"] for c in review["health"]}

    assert not run("soccer", 9, 182)      # 4.9%: the 12-07 sheet, inside soccer's base rate
    assert run("soccer", 50, 361)         # 13.9%: above p90, worth a look
    assert run("nfl", 3, 182)             # every other sport keeps the count
