import pandas as pd

from syndicate.features.shared import basketball_props_edges as be


def _odds():
    return pd.DataFrame({
        "snapshot_ts": ["2026-12-22T22:00:00+00:00", "2026-12-23T02:29:05+00:00", "2026-12-23T00:30:00+00:00", None],
        "commence_time": ["2026-12-23T00:10:00Z", "2026-12-23T00:10:00Z", "2026-12-23T01:11:00Z", "2026-12-23T00:10:00Z"],
        "player_name": ["a", "b", "c", "d"],
    })


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(be.DROP_STARTED_ENV, raising=False)
    assert not be.drop_started_enabled()
    for v in ("", "0", "off", "no"):
        assert not be.drop_started_enabled({be.DROP_STARTED_ENV: v})
    assert be.drop_started_enabled({be.DROP_STARTED_ENV: "on"})


def test_drops_only_quotes_taken_after_their_own_tip_off():
    kept, dropped = be._drop_started_quotes(_odds())
    assert dropped == 1
    assert list(kept["player_name"]) == ["a", "c", "d"]  # missing snapshot time: cannot be shown to be in play


def test_columns_missing_is_a_no_op():
    odds = pd.DataFrame({"player_name": ["a"]})
    kept, dropped = be._drop_started_quotes(odds)
    assert dropped == 0 and len(kept) == 1


# --- through the real compute/export path (all started / some started / off identical) ---------------------------------

import pytest  # noqa: E402

_HEAD = "snapshot_ts,event_id,commence_time,bookmaker,bookmaker_title,market,outcome_name,player_name,point,price,home_team,away_team\n"
_PREDS = ("player_id,player_name,team,mean_pts,mean_reb,mean_ast,mean_threes,mean_pra,mean_stl,mean_blk,mean_tov\n"
          "1,LeBron James,HOM,26.4,5.1,4.2,2.1,30.7,1.1,0.6,2.2\n")
_TIP = "2026-09-17T23:00:00Z"
_PRE, _LIVE = "2026-09-17T18:00:00Z", "2026-09-18T00:30:00Z"


def _files(tmp_path, snapshots):
    raw = tmp_path / "odds.csv"
    raw.write_text(_HEAD + "".join(
        f"{snap},evt1,{_TIP},{book},{book},player_points,{side},LeBron James,19.5,{price},Home Team,Away Team\n"
        for snap, book in snapshots for side, price in (("Over", -110), ("Under", -110))), encoding="utf-8")
    preds = tmp_path / "preds.csv"
    preds.write_text(_PREDS, encoding="utf-8")
    return raw, preds


def _export(tmp_path, raw, preds):
    out = tmp_path / "props_edges.csv"
    return be.export_props_edges_local(source_root=tmp_path, date_str="2026-09-17", raw_path=raw, predictions_path=preds,
                                       out_path=out, league=None), out


def test_off_is_identical_with_or_without_the_key(tmp_path, monkeypatch):
    raw, preds = _files(tmp_path, [(_PRE, "fanduel"), (_LIVE, "betmgm")])
    kw = dict(source_root=tmp_path, date_str="2026-09-17", raw_path=raw, predictions_path=preds, calibrate_prob=False)
    monkeypatch.delenv(be.DROP_STARTED_ENV, raising=False)
    absent = be._compute_props_edges_file_only_local(**kw)
    monkeypatch.setenv(be.DROP_STARTED_ENV, "off")
    off = be._compute_props_edges_file_only_local(**kw)
    assert absent.equals(off) and set(absent["bookmaker"]) == {"fanduel", "betmgm"}


def test_some_started_keeps_only_pregame_quotes(tmp_path, monkeypatch):
    raw, preds = _files(tmp_path, [(_PRE, "fanduel"), (_LIVE, "betmgm")])
    monkeypatch.setenv(be.DROP_STARTED_ENV, "on")
    (n, path), out = _export(tmp_path, raw, preds)
    assert n >= 1 and pd.read_csv(out)["bookmaker"].unique().tolist() == ["fanduel"]


def test_all_started_keeps_the_last_good_file_and_does_not_raise(tmp_path, monkeypatch, capsys):
    raw, preds = _files(tmp_path, [(_PRE, "fanduel")])
    monkeypatch.setenv(be.DROP_STARTED_ENV, "on")
    (n_good, _), out = _export(tmp_path, raw, preds)
    good = out.read_text(encoding="utf-8")
    assert n_good >= 1
    raw2, _ = _files(tmp_path, [(_LIVE, "betmgm"), ("2026-09-18T01:00:00Z", "fanduel")])  # later capture: all in play
    (n, path), _ = _export(tmp_path, raw2, preds)
    assert path == out and n == n_good and out.read_text(encoding="utf-8") == good  # file untouched
    assert "PROPS_EDGES_KEEP_LAST_GOOD" in capsys.readouterr().out
    # the compute itself still says why, as a ValueError subclass
    with pytest.raises(be.AllQuotesStarted):
        be._compute_props_edges_file_only_local(source_root=tmp_path, date_str="2026-09-17", raw_path=raw2,
                                                predictions_path=preds, calibrate_prob=False)


def test_all_started_with_no_earlier_file_writes_nothing(tmp_path, monkeypatch):
    raw, preds = _files(tmp_path, [(_LIVE, "betmgm")])
    monkeypatch.setenv(be.DROP_STARTED_ENV, "on")
    (n, path), out = _export(tmp_path, raw, preds)
    assert n == 0 and not out.exists()


def test_all_started_with_the_key_off_is_unchanged(tmp_path, monkeypatch):
    raw, preds = _files(tmp_path, [(_LIVE, "betmgm")])
    monkeypatch.delenv(be.DROP_STARTED_ENV, raising=False)
    (n, _), out = _export(tmp_path, raw, preds)
    assert n >= 1 and out.exists()
