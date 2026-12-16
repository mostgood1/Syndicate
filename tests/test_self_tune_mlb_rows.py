import json

import pytest

from scripts.self_tune import mlb_rows


def _obs(key, prop="hits", sel="over", line=0.5, at="2026-09-30T18:00:00-05:00", actual_so_far=0.0, date="2026-09-30",
         owner="Test Player", pk=1):
    return {"date": date, "key": key, "gamePk": pk, "owner": owner, "market": "hitter_props", "prop": prop,
            "selection": sel, "teamSide": "home", "recordedAt": at,
            "gameState": {"inning": 7, "outs": 1, "progressFraction": 0.7, "score": {"away": 1, "home": 3}},
            "snapshot": {"selection": sel, "marketLine": line, "odds": -110, "liveEdge": 0.3, "modelMean": 1.2,
                         "actualSoFar": actual_so_far}}


def _write(root, rel, day, obs):
    d = root / rel
    d.mkdir(parents=True, exist_ok=True)
    (d / f"live_prop_observations_{day.replace('-', '_')}.jsonl").write_text(
        "".join(json.dumps(o) + "\n" for o in obs), encoding="utf-8")


def _box(players):
    """players: name -> hits (batting), as the statsapi boxscore payload."""
    out = {}
    for side in ("away", "home"):
        out[side] = {"players": {}, "batters": [], "pitchers": []}
    for i, (name, hits) in enumerate(players.items()):
        out["home"]["players"][f"ID{i}"] = {
            "person": {"id": i, "fullName": name}, "position": {"abbreviation": "RF"},
            "stats": {"batting": {"hits": hits, "runs": 0, "rbi": 0, "totalBases": hits, "homeRuns": 0, "atBats": 4},
                      "pitching": {}}}
        out["home"]["batters"].append(i)
    return {"teams": out}


def _fetch(players):
    return lambda url: _box(players) if "boxscore" in url else None


def test_first_sighting_across_both_trees_and_final_outcome(tmp_path):
    a, b = mlb_rows.REGISTRY_RELS
    _write(tmp_path, a, "2026-09-30", [_obs("k1", at="2026-09-30T19:00:00-05:00", actual_so_far=9.0)])
    # earlier sighting lives in the other tree and must win; actualSoFar 0 vs final 2 hits
    _write(tmp_path, b, "2026-09-30", [_obs("k1", at="2026-09-30T18:00:00-05:00", actual_so_far=0.0)])
    res = mlb_rows.export(tmp_path, "2026-03-26", "2026-10-31", out=tmp_path / "o", cache_dir=tmp_path / "c",
                          fetch=_fetch({"Test Player": 2}))
    rows = [json.loads(x) for x in (tmp_path / "o" / "mlb_live_prop_ranking.jsonl").read_text().splitlines()]
    assert res["rows"] == 1 and len(rows) == 1
    assert rows[0]["row"]["actual_so_far"] == 0.0  # first sighting, not the later one
    assert rows[0]["y"] == 1  # final 2 hits > 0.5, regardless of actualSoFar
    assert rows[0]["game"] == "1" and rows[0]["row"]["gameState"]["inning"] == 7


def test_final_boxscore_decides_not_actual_so_far(tmp_path):
    a, _ = mlb_rows.REGISTRY_RELS
    _write(tmp_path, a, "2026-09-30", [_obs("k1", actual_so_far=3.0)])
    res = mlb_rows.export(tmp_path, "2026-03-26", "2026-10-31", out=tmp_path / "o", cache_dir=tmp_path / "c",
                          fetch=_fetch({"Test Player": 0}))
    rows = [json.loads(x) for x in (tmp_path / "o" / "mlb_live_prop_ranking.jsonl").read_text().splitlines()]
    assert res["rows"] == 1 and rows[0]["y"] == 0


def test_refusals(tmp_path):
    a, _ = mlb_rows.REGISTRY_RELS
    _write(tmp_path, a, "2026-09-30", [
        _obs("push", line=2.0, owner="Pushy"),
        _obs("gone", owner="Nobody"),
        _obs("weird", prop="stolen_bases", owner="Pushy"),
    ])
    res = mlb_rows.export(tmp_path, "2026-03-26", "2026-10-31", out=tmp_path / "o", cache_dir=tmp_path / "c",
                          fetch=_fetch({"Pushy": 2}))
    assert res["rows"] == 0
    assert res["refusals"] == {"push": 1, "player_not_in_boxscore": 1, "prop_unmapped": 1}


def test_fetch_failure_is_a_refusal_not_a_crash(tmp_path):
    a, _ = mlb_rows.REGISTRY_RELS
    _write(tmp_path, a, "2026-09-30", [_obs("k1")])
    res = mlb_rows.export(tmp_path, "2026-03-26", "2026-10-31", out=tmp_path / "o", cache_dir=tmp_path / "c",
                          fetch=lambda url: None)
    assert res["rows"] == 0 and res["refusals"] == {"boxscore_unavailable": 1}


@pytest.fixture
def cfg():
    side = {"over": {"n": 100, "prob": 0.8}, "under": {"n": 100, "prob": 0.2}}
    sub = {"enabled": True, "mode": "logistic_linear", "intercept": 0.0, "feature_names": ["live_edge"],
           "weights": {"live_edge": 0.0}, "side_priors": side, "prior_blend_k": 25.0, "prior_blend_cap": 0.75,
           "probability_floor": 0.03, "probability_ceiling": 0.97}
    mlb_rows.set_cfg({"enabled": True, "default": dict(sub), "props": {"hits": dict(sub)}})
    yield
    mlb_rows.set_cfg(None)


def _rows():
    r = mlb_rows.flatten(_obs("k"))
    return [{"game": "1", "date": "2026-09-30", "y": 1, "prop": "hits", "row": r},
            {"game": "1", "date": "2026-09-30", "y": 0, "prop": "hits_runs_rbis", "row": r}]


def test_value_reaches_every_resolved_subconfig(cfg, monkeypatch):
    """The predictor resolves props[<prop>] first and default as the fallback: both must carry the value."""
    import syndicate.features.mlb.sim_engine.live_prop_ranking as lpr

    seen = []
    monkeypatch.setattr(lpr, "predict_live_prop_win_probability",
                        lambda row, cfg, prop_key=None, side_prior=None: seen.append(cfg) or 0.6)
    for fn, key, val in ((mlb_rows.predict_blend_k, "prior_blend_k", 77.0),
                         (mlb_rows.predict_blend_cap, "prior_blend_cap", 0.31)):
        seen.clear()
        assert fn(_rows(), val) == [0.6, 0.6]
        cfg = seen[0]
        assert cfg["default"][key] == val and cfg["props"]["hits"][key] == val
    # the injected cfg itself is never mutated
    assert mlb_rows._cfg()["default"]["prior_blend_k"] == 25.0


def test_hooks_deterministic(cfg):
    rows = _rows()
    assert mlb_rows.predict_blend_k(rows, 10.0) == mlb_rows.predict_blend_k(rows, 10.0)
    assert mlb_rows.predict_blend_cap(rows, 0.3) == mlb_rows.predict_blend_cap(rows, 0.3)


def test_side_prior_reaches_the_output_only_with_the_switch(cfg, monkeypatch):
    """12-16 reach fix: absent switch = the old (inert side prior) output; on = the blend tunables move the output."""
    from syndicate.features.mlb.sim_engine import live_prop_ranking as lpr
    rows = _rows()
    monkeypatch.delenv(lpr.SIDE_PRIOR_ENV, raising=False)
    c = mlb_rows._cfg()
    off = [lpr.predict_live_prop_win_probability(r["row"], c, prop_key=r["prop"]) for r in rows]
    legacy = [lpr.predict_live_prop_win_probability_from_features(lpr.build_live_prop_feature_map(r["row"]),
              lpr.resolve_live_prop_ranking_cfg(c, r["prop"], market_key=str(r["row"].get("market") or "")))
              for r in rows]
    assert off == legacy
    monkeypatch.setenv(lpr.SIDE_PRIOR_ENV, "on")
    on = [lpr.predict_live_prop_win_probability(r["row"], c, prop_key=r["prop"]) for r in rows]
    assert on != off
    assert mlb_rows.predict_blend_k(rows, 1.0) != mlb_rows.predict_blend_k(rows, 400.0)
    assert mlb_rows.predict_blend_cap(rows, 0.1) != mlb_rows.predict_blend_cap(rows, 0.5)


def test_hook_falls_back_to_half_when_unscoreable():
    mlb_rows.set_cfg({"enabled": False})
    try:
        before = mlb_rows.FALLBACKS["prior_blend_k"]
        assert mlb_rows.predict_blend_k(_rows(), 25.0) == [0.5, 0.5]
        assert mlb_rows.FALLBACKS["prior_blend_k"] == before + 2
    finally:
        mlb_rows.set_cfg(None)
