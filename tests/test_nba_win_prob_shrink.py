import pandas as pd
import pytest

from syndicate.features.nba.source_cli import cli


def _res():
    return pd.DataFrame({"home_win_prob": [0.9, 0.5, 0.1]})


def test_off_by_default_and_bad_values(monkeypatch):
    monkeypatch.delenv(cli.NBA_WIN_PROB_SHRINK_ENV, raising=False)
    assert cli.shrink_home_win_prob(_res()).equals(_res())
    for bad in ("abc", "0", "-1", "1", "1.5", ""):
        monkeypatch.setenv(cli.NBA_WIN_PROB_SHRINK_ENV, bad)
        assert cli.shrink_home_win_prob(_res()).equals(_res())


def test_on_shrinks_toward_half_keeps_raw_and_order(monkeypatch):
    monkeypatch.setenv(cli.NBA_WIN_PROB_SHRINK_ENV, "0.1")
    out = cli.shrink_home_win_prob(_res())
    assert out["home_win_prob_raw"].tolist() == [0.9, 0.5, 0.1]
    assert out["home_win_prob"].iloc[1] == pytest.approx(0.5)
    assert 0.5 < out["home_win_prob"].iloc[0] < 0.56 and 0.44 < out["home_win_prob"].iloc[2] < 0.5
    assert out["home_win_prob"].iloc[0] + out["home_win_prob"].iloc[2] == pytest.approx(1.0)
