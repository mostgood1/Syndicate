"""Self-tuning loop framework (plan row 13a): registered rule, shrink fit, promotion paths, auto-revert probe."""
from __future__ import annotations

import json
import random
from pathlib import Path

from scripts.self_tune import adapters, rule
from scripts.self_tune import run as st


def _state(n_dates=20, games_per_date=6, true_k=0.5, seed=1):
    """Optimizer-state games whose least-squares shrink is ~true_k: r = true_k * d + noise."""
    rng = random.Random(seed)
    games = {}
    for di in range(n_dates):
        date = f"2026-11-{di + 1:02d}"
        for gi in range(games_per_date):
            rows, dd, dr = 0, 0.0, 0.0
            for _ in range(30):
                d = rng.uniform(-0.15, 0.15)
                r = true_k * d + rng.gauss(0, 0.02)
                rows += 1; dd += d * d; dr += d * r
            games[f"g{di}-{gi}"] = {"sport": "nba", "date": date, "cal": {"nba|totals|full|live": [rows, dd, dr]}}
    return {"games": games}


DECL = {"id": "nba.test.shrink", "sport": "nba", "impact": "display", "kind": "shrink",
        "data": {"adapter": "optimizer_state", "cell_prefix": "nba|totals|"},
        "current": {"source": "applied", "default": 1.0}, "bounds": [0.0, 1.0], "min_step": 0.02,
        "target": {"overlay_key": "nba_totals_shrink"}}


def test_rule_hash_is_stable_and_split_holds_out_newest_dates():
    assert len(rule.RULE_HASH) == 12
    fit, held = rule.split_dates([f"2026-11-{d:02d}" for d in range(1, 11)])
    assert held == [f"2026-11-{d:02d}" for d in range(4, 11)] and fit[-1] == "2026-11-03"


def test_shrink_loss_matches_brier_identity():
    g = adapters.optimizer_state_games({"games": {"a": {"date": "2026-11-01", "cal": {"x|y": [2, 0.02, 0.01]}}}},
                                       {"cell_prefix": "x|"})[0]
    assert g["loss"](1.0) == 0.0
    assert abs(g["loss"](0.5) - ((0.25 - 1) * 0.02 - 2 * (-0.5) * 0.01)) < 1e-12


def test_evaluate_promotes_a_real_gain_and_holds_noise():
    games = adapters.optimizer_state_games(_state(true_k=0.5), DECL["data"])
    res = st.evaluate(DECL, games, 1.0, "2026-12-01")
    assert res["verdict"] == "PROMOTE" and 0.4 < res["candidate"] < 0.6
    same = st.evaluate(DECL, games, res["candidate"], "2026-12-01")
    assert same["verdict"] == "HOLD"


def test_insufficient_when_thin():
    games = adapters.optimizer_state_games(_state(n_dates=6, games_per_date=2), DECL["data"])
    assert st.evaluate(DECL, games, 1.0, "2026-12-01")["verdict"] == "INSUFFICIENT"


def _setup(tmp_path, decl, state):
    tdir = tmp_path / "tunables"; tdir.mkdir()
    (tdir / "nba.json").write_text(json.dumps({"tunables": [decl]}), encoding="utf-8")
    root = tmp_path / "data"
    p = root / st.STATE_REL; p.parent.mkdir(parents=True)
    p.write_text(json.dumps(state), encoding="utf-8")
    return root, tdir


def test_report_only_writes_nothing(tmp_path):
    root, tdir = _setup(tmp_path, DECL, _state())
    rep = st.run(root=root, home=None, sport="nba", today="2026-12-01", apply=False, directory=tdir)
    assert rep["results"][0]["verdict"] == "PROMOTE"
    assert not (root / st.OUT_REL).exists()


def test_display_promotion_applies_and_probe_reverts(tmp_path):
    root, tdir = _setup(tmp_path, DECL, _state())
    st.run(root=root, home=None, sport="nba", today="2026-12-01", apply=True, directory=tdir)
    ov = json.loads((root / st.OUT_REL / "overlays" / "nba.json").read_text())
    k = ov["values"]["nba_totals_shrink"]
    assert 0.4 < k < 0.6
    applied = json.loads((root / st.OUT_REL / "applied.json").read_text())
    assert applied["nba.test.shrink"]["status"] == "applied" and applied["nba.test.shrink"]["previous"] == 1.0
    # forward games where the truth is k = 1 (the model was right after all): the probe must revert
    fwd = _state(n_dates=8, games_per_date=8, true_k=1.0, seed=7)
    fwd = {"games": {f"f{k_}": dict(v, date=v["date"].replace("2026-11-", "2026-12-")) for k_, v in fwd["games"].items()}}
    merged = {"games": {**_state()["games"], **fwd["games"]}}
    (root / st.STATE_REL).write_text(json.dumps(merged), encoding="utf-8")
    rep = st.run(root=root, home=None, sport="nba", today="2026-12-10", apply=True, directory=tdir)
    assert rep["results"][0]["probe"]["verdict"] == "REVERT"
    ov = json.loads((root / st.OUT_REL / "overlays" / "nba.json").read_text())
    assert ov["values"]["nba_totals_shrink"] == 1.0
    assert json.loads((root / st.OUT_REL / "applied.json").read_text())["nba.test.shrink"]["status"] == "reverted"


def test_betting_promotion_only_writes_a_kit_line_then_waits_for_the_load(tmp_path):
    decl = dict(DECL, id="nba.test.bet", impact="betting",
                current={"source": "env", "key": "SYNDICATE_NBA_TEST_K", "role": "refresh-worker", "default": 1.0},
                target={"env_key": "SYNDICATE_NBA_TEST_K", "role": "refresh-worker"})
    root, tdir = _setup(tmp_path, decl, _state())
    home = tmp_path / "home"; (home / "fleet_env").mkdir(parents=True)
    (home / "local_production.env").write_text("OTHER_SECRET=x\n", encoding="utf-8")
    st.run(root=root, home=home, sport="nba", today="2026-12-01", apply=True, directory=tdir)
    assert not (root / st.OUT_REL / "overlays").exists()
    kit = [json.loads(l) for l in (root / st.OUT_REL / "kit_lines.jsonl").read_text().splitlines()]
    assert len(kit) == 1 and "REFRESH_WORKER__SYNDICATE_NBA_TEST_K=" in kit[0]["line"] and "LOAD YES" in kit[0]["line"]
    entry = json.loads((root / st.OUT_REL / "applied.json").read_text())["nba.test.bet"]
    assert entry["status"] == "pending_load"
    # not loaded yet: no second kit line
    st.run(root=root, home=home, sport="nba", today="2026-12-02", apply=True, directory=tdir)
    assert len((root / st.OUT_REL / "kit_lines.jsonl").read_text().splitlines()) == 1
    # Amyn loads it: the env now carries the value, so the probe starts
    (home / "local_production.env").write_text(f"REFRESH_WORKER__SYNDICATE_NBA_TEST_K={entry['value']}\n", encoding="utf-8")
    st.run(root=root, home=home, sport="nba", today="2026-12-03", apply=True, directory=tdir)
    entry = json.loads((root / st.OUT_REL / "applied.json").read_text())["nba.test.bet"]
    assert entry["status"] == "applied" and entry["probe_from"] == "2026-12-03"


def test_validate_and_the_repo_declarations_are_valid():
    assert st.validate({"id": "x", "impact": "betting", "kind": "shrink", "data": {"adapter": "optimizer_state"},
                        "current": {"source": "constant", "value": 1}, "target": {"env_key": "FOO"}})
    for decl in st.load_declarations():
        assert st.validate(decl) == [], decl.get("id")


def test_nightly_finds_exporters_picks_their_root_flag_and_apply_defaults_off(tmp_path):
    from scripts.self_tune import nightly
    names = [p.name for p in nightly.exporters()]
    assert "nhl_rows.py" in names and "nba_rows.py" in names
    a = tmp_path / "x_rows.py"; a.write_text('p.add_argument("--data-root")', encoding="utf-8")
    b = tmp_path / "y_rows.py"; b.write_text('p.add_argument("--root")', encoding="utf-8")
    assert "--data-root" in nightly.export_argv(a, "R", "2026-12-14")
    assert nightly.export_argv(b, "R", "2026-12-14")[3:] == ["--root", "R", "--end", "2026-12-14"]
    assert nightly.apply_on({}) is False and nightly.apply_on({nightly.APPLY_ENV: "on"}) is True


def test_self_tune_nightly_is_a_scheduled_job():
    from scripts import local_production as lp
    jobs = {j.name: j for j in lp.SCHEDULED_JOBS}
    assert jobs["self-tune-nightly"].argv == ("scripts/self_tune/nightly.py",)


def test_file_target_reads_current_from_json_and_kit_line_names_the_file(tmp_path):
    decl = dict(DECL, id="mlb.test.file", sport="mlb", impact="betting",
                current={"source": "file", "path": "t/cfg.json", "json_path": "default.prior_blend_k", "default": 25},
                target={"file": "t/cfg.json", "json_path": "default.prior_blend_k"})
    assert st.validate(decl) == []
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "cfg.json").write_text(json.dumps({"default": {"prior_blend_k": 40}}), encoding="utf-8")
    assert st.current_value(decl, {}, None, tmp_path) == 40.0
    assert st.current_value(dict(decl, current=dict(decl["current"], json_path="default.missing")), {}, None,
                            tmp_path) == 25.0
    line = st.kit_line(decl, 30.0, 40.0, {"score": {"gain": 0.01, "lo95": 0.001, "hi95": 0.02, "games": 50}},
                       revert=False)
    assert "<data root>/t/cfg.json default.prior_blend_k=30" in line and "LOAD YES" in line
