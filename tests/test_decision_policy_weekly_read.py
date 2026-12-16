"""decision_policy_weekly_read: a pure read of the paper store. Fixtures only; no fleet access."""
from __future__ import annotations

import importlib
import json
from pathlib import Path

import pytest

from scripts import decision_policy_weekly_read as wr
from syndicate.features.shared import decision_policy_paper as paper

D = "2026-12-16"


def _store(root: Path) -> Path:
    s = paper.store_dir(root)
    (s / "reads").mkdir(parents=True)
    return s


def _bet(i: int, strategy: str, sport: str, day: str, *, sharp: bool, game: str | None = None) -> tuple[dict, dict]:
    bid = f"{strategy}-{i}"
    bet = {"bet_id": bid, "strategy": strategy, "sport": sport, "event_id": game or f"g{i}", "axis": "h2h|full",
           "booked_at": f"{day}T17:00:00Z", "market": "h2h", "segment": "full", "venue": "kalshi", "in_band": True,
           "sigma_source": "S2_dispersion", "stake_units": 1.0}
    grade = {"bet_id": bid, "graded_at": f"{day}T14:00:00Z", "clv_consensus_pct": 0.5,
             "clv_sharp_pct": (1.0 if i % 2 else -0.5) if sharp else None,
             "sharp_reason": None if sharp else "no_pinnacle_close_at_this_line", "return_flat": None}
    return bet, grade


def _fixture(root: Path, looks: dict | None = None) -> Path:
    s = _store(root)
    bets, grades = [], {}
    i = 0
    for strategy in ("ev_lb", "net_floor_719", "suggested_2pct"):
        for k in range(30):
            day = f"2026-12-{16 - (k % 5):02d}"
            sport = "ncaab" if k % 6 == 0 else "nba"
            b, g = _bet(i, strategy, sport, day, sharp=sport != "ncaab")
            bets.append(b)
            grades[b["bet_id"]] = g
            i += 1
    (s / "bets.jsonl").write_text("\n".join(json.dumps(b) for b in bets) + "\n", encoding="utf-8")
    (s / "grades.json").write_text(json.dumps(grades), encoding="utf-8")
    (s / "looks.json").write_text(json.dumps(looks if looks is not None else {
        "ev_lb": {"looks": [], "passed": None, "closed": None},
        "net_floor_719": {"looks": [{"look": "L1", "date": "2026-12-15", "n": 410, "games": 120, "mean": -1.0,
                                     "se": 0.3, "z": -3.3, "boundary": 3.935, "pass": False}],
                          "passed": None, "closed": None}}), encoding="utf-8")
    (s / "reads" / f"{D}.json").write_text(json.dumps({"read_date": D, "strategies": {}}), encoding="utf-8")
    return s


def _snapshot(store: Path) -> dict[str, bytes]:
    return {str(p.relative_to(store)): p.read_bytes() for p in store.rglob("*") if p.is_file()}


def test_build_numbers_and_ncaab_split(tmp_path):
    _fixture(tmp_path)
    out = wr.build(D, tmp_path)
    ev = out["strategies"]["ev_lb"]
    assert ev["bets"] == 30
    assert ev["sharp_n"] == 25 and ev["sharp_games"] == 25          # 5 of 30 are NCAAB: no sharp close
    assert ev["no_sharp_close"] == 5
    assert ev["no_sharp_close_reasons"] == {"no_pinnacle_close_at_this_line": 5}
    assert ev["next_look"]["look"] == "L1" and ev["next_look"]["short_n"] == 375
    assert out["strategies"]["net_floor_719"]["next_look"]["look"] == "L2"
    assert "next_look" not in out["strategies"]["suggested_2pct"]
    nc = out["ncaab_consensus_only"]
    assert nc["ev_lb"]["bets"] == 5 and nc["ev_lb"]["sharp_graded_n"] == 0 and nc["ev_lb"]["games"] == 5
    assert "NOT in any look" in nc["note"]
    assert out["omitted"] and out["generated_at"].endswith("Z")


def test_bets_per_central_day_window(tmp_path):
    _fixture(tmp_path)
    days = wr.build(D, tmp_path)["strategies"]["ev_lb"]["bets_per_central_day"]
    assert len(days) == 7 and list(days)[-1] == D
    assert sum(days.values()) == 30
    assert days["2026-12-16"] == 6


def test_projection_is_labelled_and_none_without_rate(tmp_path):
    _fixture(tmp_path)
    proj = wr.build(D, tmp_path)["strategies"]["ev_lb"]["next_look"]["projection"]
    assert proj["label"].startswith("PROJECTION")
    assert proj["rate_n_per_day"] > 0 and proj["date"] > D
    # a far-future date: nothing graded in the trailing window, so no projection date
    far = wr.build("2027-03-01", tmp_path)["strategies"]["ev_lb"]["next_look"]["projection"]
    assert far["date"] is None and far["days_needed"] is None


def test_new_look_flag_with_and_without_prev(tmp_path):
    _fixture(tmp_path)
    first = wr.build(D, tmp_path)
    assert first["looks"]["new_look"] is True            # no --prev: dated within 7 days
    assert "no --prev" in first["looks"]["new_look_basis"]
    again = wr.build(D, tmp_path, prev=first)
    assert again["looks"]["new_look"] is False
    assert again["diff_vs_prev"]["ev_lb"]["bets"] == 0
    older = {"looks": {"rows": []}, "date": "2026-12-09", "strategies": {"ev_lb": {"bets": 10, "sharp_n": 5}}}
    assert wr.build(D, tmp_path, prev=older)["looks"]["new_look"] is True
    assert wr.build(D, tmp_path, prev=older)["diff_vs_prev"]["ev_lb"]["bets"] == 20


def test_nightly_section_reads_log(tmp_path):
    _fixture(tmp_path)
    log = tmp_path / "nightly.log"
    log.write_text(f"x [decision_policy_paper] GATE_READ date={D} strategy=ev_lb bets=1\n"
                   f"x [decision_policy_paper] GATE_READ date={D} strategy=net_floor_719 bets=1\n"
                   "x [decision_policy_paper] GATE_READ date=2026-12-15 strategy=ev_lb bets=1\n"
                   "x [decision_policy_paper] PAPER_GRADED bets=10 sharp_close=4 outcome=2\n", encoding="utf-8")
    n = wr.build(D, tmp_path, log_path=log)["nightly"]
    assert n["ran"] is True and n["gate_read_lines_for_date"] == 2
    assert n["paper_graded_log_totals"] == {"bets": 10, "sharp_close": 4, "outcome": 2}
    assert wr.build("2026-12-17", tmp_path, log_path=log)["nightly"]["ran"] is False


def test_main_never_writes_looks_or_anything_in_the_store(tmp_path):
    store = _fixture(tmp_path)
    before = _snapshot(store)
    out = tmp_path / "o" / "paper_weekly.json"
    assert wr.main(["--date", D, "--data-root", str(tmp_path), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["date"] == D
    assert _snapshot(store) == before                      # looks.json (and every other store file) byte-identical
    src = Path(wr.__file__).read_text(encoding="utf-8")
    assert "run_evaluate" not in src.replace("`run_evaluate`", "") and "_atomic_json" not in src


def test_main_exit_1_on_failure(tmp_path):
    assert wr.main(["--date", D, "--data-root", str(tmp_path), "--out", str(tmp_path / "x.json")]) == 1   # no bets
    assert wr.main(["--date", "nope", "--data-root", str(tmp_path), "--out", str(tmp_path / "x.json")]) == 1
    assert not (tmp_path / "x.json").exists()


def test_panel_section_absent_is_byte_identical_and_present_is_escaped(tmp_path, monkeypatch):
    panel = importlib.import_module("scripts.owner_watch.decision_engine_panel")
    monkeypatch.setattr(panel, "ENGINE_OUT", str(tmp_path))
    base = panel.render(None)
    assert "Weekly read" not in base
    _fixture(tmp_path / "d")
    out = wr.build(D, tmp_path / "d")
    out["strategies"]["ev_lb"]["next_look"]["look"] = "<script>x</script>"
    (tmp_path / "paper_weekly.json").write_text(json.dumps(out), encoding="utf-8")
    shown = panel.render(None)
    assert "Weekly read 2026-12-16" in shown and "NEW LOOK net_floor_719 L1" in shown
    assert "<script>" not in shown and "&lt;script&gt;" in shown
    (tmp_path / "paper_weekly.json").unlink()
    assert panel.render(None) == base
