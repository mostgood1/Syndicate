import pytest

from syndicate.features.live_reader import reader as R


def _read(**kw):
    a = dict(kind="h1", line=18.5, score_now=6, T=831, total=50.5, yards_to_goal=72, price=-105, spread=-1)
    a.update(kw)
    return R.read(a.pop("kind"), a.pop("line"), a.pop("score_now"), a.pop("T"), a.pop("total"), a.pop("yards_to_goal"), **a)


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("SYNDICATE_LIVE_READER", raising=False)
    assert _read() is None


def test_on_differs_from_off(monkeypatch):
    monkeypatch.delenv("SYNDICATE_LIVE_READER", raising=False)
    off = _read()
    monkeypatch.setenv("SYNDICATE_LIVE_READER", "1")
    assert off is None and _read() is not None


def test_branches_sum_and_order(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_READER", "1")
    r = _read()
    assert sum(b["prob"] for b in r["branches"].values()) == pytest.approx(1.0)
    assert r["branches"]["empty"]["p"] > r["branches"]["fg"]["p"] > r["branches"]["td"]["p"]
    assert r["fair_total_move_if_empty"] < 0 < r["fair_total_move_if_td"]


def test_closer_to_goal_scores_more(monkeypatch):
    far, near = R.drive_probs(80), R.drive_probs(25)
    assert near["td"] + near["fg"] > far["td"] + far["fg"]


def test_prices_not_invented_without_book_lines(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_READER", "1")
    a = _read()["act_now"]
    assert a["decision"] is None and a["wait_edge"] is None and "recorded" in a["why"]


def test_book_lines_after_give_a_decision(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_READER", "1")
    a = _read(book_lines_after={"empty": 17.5, "fg": 21.5, "td": 25.5})["act_now"]
    assert a["decision"] in ("act now", "wait") and a["wait_edge"] is not None


def test_over_side_is_complement(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_READER", "1")
    u, o = _read(), _read(side="over")
    assert u["p_now"] + o["p_now"] == pytest.approx(1.0)


def test_field_read_describes_only():
    plays = [{"pass": i % 2, "epa": 0.1, "success": True, "yards": 6, "down": 1 + i % 3, "converted": True} for i in range(16)]
    f = R.field_read(plays)
    assert f["plays"] == 16 and f["tested_predictive"] is False and f["moves_the_ball_but_stalls"] is True
    assert R.field_read([]) is None
