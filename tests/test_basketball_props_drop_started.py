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
