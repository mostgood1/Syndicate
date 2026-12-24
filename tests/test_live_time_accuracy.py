import importlib, json, sys, pathlib, pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
m = importlib.import_module("live_time_accuracy")


def row(game, i, hit, fair=0.5, model=0.6):
    return {"game": game, "date": "2026-12-10", "market": "total", "block": 5, "gap": 0, "sage": 10, "qage": 5,
            "hf": (1.0 if hit else 0.0) - fair, "bd": (model - (1.0 if hit else 0.0)) ** 2 - (fair - (1.0 if hit else 0.0)) ** 2,
            "bf": (fair - (1.0 if hit else 0.0)) ** 2, "roi": (1.0 if hit else 0.0) / fair - 1}


def test_cluster_mean_and_bh():
    rows = [row(f"g{i}", 0, i % 2 == 0) for i in range(10)]
    mean, se, n, games = m.cluster(rows, "hf")
    assert n == 10 and games == 10 and abs(mean) < 1e-9 and se > 0
    assert m.bh([0.001, 0.5, 0.9], 0.10) == {0}


def test_forward_cells_refused(tmp_path):
    f = tmp_path / "f.jsonl"; f.write_text("")
    with pytest.raises(SystemExit):
        m.main(["--flags", str(f), "--sport", "ncaab", "--start", "2026-12-08", "--end", "2026-12-23"])


def test_load_filters_ot_and_missing(tmp_path):
    base = {"sport": "nba", "segment": "full", "hit": True, "date": "2026-12-10", "progress": 0.5, "p_fair_side": 0.5, "p_model_side": 0.6,
            "edge_pp": 10.0, "family": "spread", "event_id": "e", "recorded_at": "2026-12-10T01:00:00+00:00", "live_state_as_of": "2026-12-10T00:59:30+00:00", "phase": "mid"}
    f = tmp_path / "f.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in (base, {**base, "phase": "ot"}, {**base, "progress": None})))
    rows = m.load(f, "nba", "2026-12-01", "2026-12-31", 4.0)
    assert len(rows) == 1 and rows[0]["sage"] == 30.0 and rows[0]["block"] == 6
