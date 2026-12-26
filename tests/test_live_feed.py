"""Live feed writer: default off, merge rule (stale / persistence / correction downward), atomic file, back-off, no key needed."""
import json
import urllib.error

import pytest

from syndicate.features.live_feed import feed as F


def _k(away, home, a, h, read_at, status="inprogress"):
    return {"away": away, "home": home, "away_pts": a, "home_pts": h, "status": status, "source": "kalshi", "read_at": read_at}


def _e(away, home, a, h, read_at, status="inprogress"):
    return {"away": away, "home": home, "away_pts": a, "home_pts": h, "status": status, "source": "espn", "read_at": read_at}


def test_title_teams():
    assert F._title_teams("DEN Nuggets at GS Warriors", "nba") == ("DEN", "GS")
    assert F._title_teams("LA Rams at SEA Seahawks", "nfl") == ("LAR", "SEA")


def test_merge_prefers_fresh_kalshi_and_ignores_one_read_of_espn_ahead():
    k, e = _k("DEN", "GS", 50, 48, 100.0), _e("DEN", "GS", 52, 48, 100.0)
    assert F.espn_ahead(k, e)
    assert F.merge(k, e, 101.0, ahead_reads=1)["source"] == "kalshi"       # one read: a correction can still come
    assert F.merge(k, e, 101.0, ahead_reads=F.AHEAD_READS)["source"] == "espn"  # persisted
    assert not F.espn_ahead(k, _e("DEN", "GS", 48, 48, 100.0))             # ESPN behind is normal, never flips


def test_merge_falls_back_when_kalshi_stale_or_missing():
    k, e = _k("DEN", "GS", 50, 48, 100.0), _e("DEN", "GS", 50, 48, 130.0)
    assert F.merge(k, e, 130.0)["source"] == "espn"        # Kalshi older than KALSHI_STALE_S
    assert F.merge(None, e, 130.0)["source"] == "espn"
    assert F.merge(None, None, 1.0) is None


def test_write_feed_atomic_seq_and_no_rewrite_when_unchanged(tmp_path):
    g = {"DEN@GS": _k("DEN", "GS", 1, 2, 5.0)}
    d1 = F.write_feed("nba", tmp_path, g, None)
    assert d1["seq"] == 1 and F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["home_pts"] == 2
    g2 = {"DEN@GS": dict(g["DEN@GS"], read_at=9.0)}                       # only read_at moved: nothing to say
    assert F.write_feed("nba", tmp_path, g2, d1) is None
    g3 = {"DEN@GS": dict(g["DEN@GS"], home_pts=5)}
    assert F.write_feed("nba", tmp_path, g3, d1)["seq"] == 2
    assert not list((tmp_path / "live").glob("*.tmp"))


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def get(self, url, timeout=8.0):
        self.calls.append(url)
        for key, val in self.routes.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val
        raise AssertionError(url)


MS = {"milestones": [{"id": "m1", "title": "DEN Nuggets at GS Warriors", "details": {"league": "NBA", "status": "inprogress"}}]}
LIVE = {"live_data": {"details": {"away_points": 50, "home_points": 48, "period": 2, "period_remaining_time": "4:00", "status": "inprogress", "last_play": "x",
                                   "score_last_updated_ts": 1}}}
SB = {"events": [{"competitions": [{"competitors": [{"homeAway": "home", "score": "48", "team": {"abbreviation": "GS"}},
                                                   {"homeAway": "away", "score": "50", "team": {"abbreviation": "DEN"}}]}],
                  "status": {"type": {"state": "in"}, "period": 2, "displayClock": "4:00"}}]}


def test_writer_end_to_end_uses_kalshi_and_falls_back(tmp_path):
    t = [1000.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/milestone/m1": LIVE, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(6):
        w.step(t[0]); t[0] += 1.0
    doc = F.read_feed("nba", tmp_path)
    assert doc["games"]["DEN@GS"]["source"] == "kalshi" and doc["games"]["DEN@GS"]["away_pts"] == 50
    # Kalshi goes away: after KALSHI_STALE_S the state comes from ESPN
    http.routes["/live_data/milestone/m1"] = urllib.error.HTTPError("u", 500, "x", {}, None)
    t[0] += 30
    for _ in range(6):
        w.step(t[0]); t[0] += 6.0
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "espn"


def test_rate_cap_and_403_stop(tmp_path):
    t = [0.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/milestone/m1": LIVE, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(400):                      # 100 s of 0.25 s ticks
        w.step(t[0]); t[0] += 0.25
    kalshi_calls = [c for c in http.calls if "kalshi" in c]
    assert len(kalshi_calls) <= 100 * F.MAX_RPS + 5
    http.routes["/live_data/milestone/m1"] = urllib.error.HTTPError("u", 403, "no", {}, None)
    for _ in range(40):
        w.step(t[0]); t[0] += 1.0
    assert w.kalshi_blocked
    n = len(http.calls)
    for _ in range(20):
        w.step(t[0]); t[0] += 1.0
    assert not any("kalshi" in c for c in http.calls[n:])


def test_repeated_429_cools_down_then_probes_and_recovers(tmp_path):
    t = [0.0]
    err = urllib.error.HTTPError("u", 429, "slow", {"Retry-After": "7"}, None)
    http = FakeHttp({"/milestones?": MS, "/live_data/milestone/m1": err, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(200):
        w.step(t[0]); t[0] += 1.0
    n_before = len([c for c in http.calls if "/live_data/" in c])
    assert n_before <= F.STOP_AFTER + 1 and w.cool == F.COOL_MIN_S
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "espn"   # the page still gets a score
    for _ in range(int(F.COOL_MIN_S)):                    # first probe fails: wait doubles
        w.step(t[0]); t[0] += 1.0
    assert w.cool == 2 * F.COOL_MIN_S
    assert len([c for c in http.calls if "/live_data/" in c]) == n_before + 1
    http.routes["/live_data/milestone/m1"] = LIVE         # recovery
    for _ in range(int(2 * F.COOL_MIN_S) + 5):
        w.step(t[0]); t[0] += 1.0
    assert w.cool == 0.0 and not w.probing
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "kalshi"


def test_repeated_espn_errors_cool_down(tmp_path):
    t = [0.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/milestone/m1": LIVE, "scoreboard": urllib.error.HTTPError("u", 500, "x", {}, None)})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(600):
        w.step(t[0]); t[0] += 1.0
    calls = len([c for c in http.calls if "scoreboard" in c])
    assert w.espn_cool >= F.COOL_MIN_S and calls <= F.STOP_AFTER + 2
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "kalshi"


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("SYNDICATE_LIVE_FEED_WRITER", raising=False)
    assert not F.enabled()
    monkeypatch.setenv("SYNDICATE_LIVE_FEED_WRITER", "1")
    assert F.enabled()


def test_halftime_status_is_kept_and_polled(tmp_path):
    t = [0.0]
    ms = {"milestones": [{"id": "m1", "title": "DEN Nuggets at GS Warriors", "details": {"league": "NBA", "status": "halftime"}}]}
    live = {"live_data": {"details": {"away_points": 55, "home_points": 59, "period": 2, "period_remaining_time": "0:00", "status": "halftime"}}}
    http = FakeHttp({"/milestones?": ms, "/live_data/milestone/m1": live, "scoreboard": {"events": []}})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(6):
        w.step(t[0]); t[0] += 1.0
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["status"] == "halftime"
