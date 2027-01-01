"""Live feed writer: default off, merge rule (stale / persistence / correction downward), atomic file, back-off, no key needed."""
import json
from pathlib import Path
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
LIVE = {"live_datas": [{"milestone_id": "m1", "details": {"away_points": 50, "home_points": 48, "period": 2, "period_remaining_time": "4:00", "status": "inprogress", "last_play": "x",
                                                           "score_last_updated_ts": 1}}]}
SB = {"events": [{"competitions": [{"competitors": [{"homeAway": "home", "score": "48", "team": {"abbreviation": "GS"}},
                                                   {"homeAway": "away", "score": "50", "team": {"abbreviation": "DEN"}}]}],
                  "status": {"type": {"state": "in"}, "period": 2, "displayClock": "4:00"}}]}


def test_writer_end_to_end_uses_kalshi_and_falls_back(tmp_path):
    t = [1000.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": LIVE, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(6):
        w.step(t[0]); t[0] += 1.0
    doc = F.read_feed("nba", tmp_path)
    assert doc["games"]["DEN@GS"]["source"] == "kalshi" and doc["games"]["DEN@GS"]["away_pts"] == 50
    # Kalshi goes away: after KALSHI_STALE_S the state comes from ESPN
    http.routes["/live_data/batch"] = urllib.error.HTTPError("u", 500, "x", {}, None)
    t[0] += 30
    for _ in range(6):
        w.step(t[0]); t[0] += 6.0
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "espn"


def test_rate_cap_and_403_stop(tmp_path):
    t = [0.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": LIVE, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(400):                      # 100 s of 0.25 s ticks
        w.step(t[0]); t[0] += 0.25
    kalshi_calls = [c for c in http.calls if "kalshi" in c]
    assert len(kalshi_calls) <= 100 * F.MAX_RPS + 5
    http.routes["/live_data/batch"] = urllib.error.HTTPError("u", 403, "no", {}, None)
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
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": err, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(200):
        w.step(t[0]); t[0] += 1.0
        w.next_list = max(w.next_list, 1e9) if w.milestones else w.next_list    # keep list calls out of it: any success would end the cool-down
    n_before = len([c for c in http.calls if "/live_data/" in c])
    assert n_before <= F.STOP_AFTER + 1 and w.cool == F.COOL_MIN_S
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "espn"   # the page still gets a score
    for _ in range(int(F.COOL_MIN_S)):                    # first probe fails: wait doubles
        w.step(t[0]); t[0] += 1.0
    assert w.cool == 2 * F.COOL_MIN_S
    assert len([c for c in http.calls if "/live_data/" in c]) == n_before + 1
    http.routes["/live_data/batch"] = LIVE         # recovery
    for _ in range(int(2 * F.COOL_MIN_S) + 5):
        w.step(t[0]); t[0] += 1.0
    assert w.cool == 0.0 and not w.probing
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "kalshi"


def test_repeated_espn_errors_cool_down(tmp_path):
    t = [0.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": LIVE, "scoreboard": urllib.error.HTTPError("u", 500, "x", {}, None)})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(600):
        w.step(t[0]); t[0] += 1.0
    calls = len([c for c in http.calls if "scoreboard" in c])
    assert w.espn_cool >= F.COOL_MIN_S and calls <= F.STOP_AFTER + 2
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["source"] == "kalshi"


def test_one_batch_call_covers_every_sport_and_cap_holds(tmp_path):
    t = [0.0]
    ms_nfl = {"milestones": [{"id": "n1", "title": "LA Rams at SEA Seahawks", "details": {"league": "NFL", "status": "inprogress"}}]}
    football = {"live_datas": [{"milestone_id": "n1", "details": {"away_points": 13, "home_points": 20, "quarter": 3, "clock": "07:15", "status": "inprogress",
                                                                  "last_play": {"description": "Pass"}, "situation": {"possession_team_id": "x"}, "last_updated_ts": 5}}]}
    class H(FakeHttp):
        def get(self, url, timeout=8.0):
            self.calls.append(url)
            if "/milestones?" in url:
                return MS if "basketball" in url else ms_nfl
            if "/live_data/batch" in url:
                return {"live_datas": LIVE["live_datas"] + football["live_datas"]}
            if "scoreboard" in url:
                return {"events": []}
            raise AssertionError(url)
    http = H({})
    shared = F.KalshiShared(http, lambda: t[0])
    wn = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0], shared=shared)
    wf = F.Writer("nfl", tmp_path, http=http, clock=lambda: t[0], shared=shared)
    for _ in range(100):
        wn.step(t[0]); wf.step(t[0]); t[0] += 1.0
    batches = [c for c in http.calls if "/live_data/batch" in c]
    assert batches and all("milestone_ids=m1" in c and "milestone_ids=n1" in c for c in batches[1:])
    kalshi_calls = [c for c in http.calls if "kalshi" in c]
    assert len(kalshi_calls) <= 100 * F.MAX_RPS + 4
    g = F.read_feed("nfl", tmp_path)["games"]["LAR@SEA"]
    assert (g["away_pts"], g["home_pts"], g["period"], g["clock"], g["last_play"], g["provider_ts"]) == (13, 20, 3, "07:15", "Pass", 5)


def test_record_saves_what_was_fetched_and_written(tmp_path):
    t = [1000.0]
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": LIVE, "scoreboard": SB})
    rec = tmp_path / "rec.jsonl"
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0], record=rec)
    for _ in range(8):
        w.step(t[0]); t[0] += 1.0
    rows = [json.loads(x) for x in rec.read_text().splitlines()]
    assert {r["src"] for r in rows} == {"kalshi", "espn", "feed"}
    assert all(r["score"] == "50-48" and r["game"] == "DEN@GS" for r in rows)
    assert len(rows) == 5                      # espn (every read: t=1000 and 1005), feed (from espn), kalshi, feed (now from kalshi); a repeat of the same kalshi or feed state is not logged again
    assert [r["source"] for r in rows if r["src"] == "feed"] == ["espn", "kalshi"]


def test_replay_of_a_recording_shows_every_score(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_feed_replay", Path(__file__).resolve().parents[1] / "scripts" / "live_feed_replay.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rows = [{"t": 100.0, "src": "kalshi", "title": "LA Rams at SEA Seahawks", "score": "0-0", "q": 1, "clock": "15:00"},
            {"t": 100.0, "src": "espn_sb", "id": "1", "teams": "LAR@SEA", "score": "0-0", "per": 1, "clock": "15:00"},
            {"t": 160.0, "src": "kalshi", "title": "LA Rams at SEA Seahawks", "score": "0-7", "q": 1, "clock": "12:00"},
            {"t": 175.0, "src": "espn_sb", "id": "1", "teams": "LAR@SEA", "score": "0-7", "per": 1, "clock": "12:00"}]
    out = mod.replay(rows, "nfl")
    assert out["espn_scores_never_in_feed"] == [] and out["feed_scores_not_on_espn_or_kalshi"] == []
    assert out["feed_minus_espn_s"][-1] < 0       # the feed showed 0-7 before the scoreboard did


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("SYNDICATE_LIVE_FEED_WRITER", raising=False)
    assert not F.enabled()
    monkeypatch.setenv("SYNDICATE_LIVE_FEED_WRITER", "1")
    assert F.enabled()


def test_halftime_status_is_kept_and_polled(tmp_path):
    t = [0.0]
    ms = {"milestones": [{"id": "m1", "title": "DEN Nuggets at GS Warriors", "details": {"league": "NBA", "status": "halftime"}}]}
    live = {"live_datas": [{"milestone_id": "m1", "details": {"away_points": 55, "home_points": 59, "period": 2, "period_remaining_time": "0:00", "status": "halftime"}}]}
    http = FakeHttp({"/milestones?": ms, "/live_data/batch": live, "scoreboard": {"events": []}})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(6):
        w.step(t[0]); t[0] += 1.0
    assert F.read_feed("nba", tmp_path)["games"]["DEN@GS"]["status"] == "halftime"


def test_heartbeat_rewrites_unchanged_feed_with_same_seq(tmp_path, monkeypatch):
    g = {"DEN@GS": {"away": "DEN", "home": "GS", "away_pts": 1, "home_pts": 0, "status": "inprogress", "source": "kalshi", "read_at": 1.0}}
    d1 = F.write_feed("nba", tmp_path, g, None)
    assert F.write_feed("nba", tmp_path, g, d1) is None                      # too soon
    monkeypatch.setattr(F.time, "time", lambda: d1["updated_at"] + F.HEARTBEAT_S + 1)
    d2 = F.write_feed("nba", tmp_path, g, d1)
    assert d2["seq"] == d1["seq"] and d2["updated_at"] > d1["updated_at"]


def test_football_fields_poss_team_down_distance_yards_to_goal_and_status_words():
    ids = {"id-lar": "LAR", "id-sea": "SEA"}
    d = {"details": {"away_points": 13, "home_points": 20, "quarter": 5, "clock": "07:15", "status": "inprogress",
                     "situation": {"down": 2, "yfd": 11, "yardline": 46, "possession_team_id": "id-lar", "side_team_id": "id-sea"}}}
    k = F._kalshi_state("nfl", "SEA", "LAR", d, 1.0, ids)
    assert (k["period"], k["clock_s"], k["status"]) == (5, 435.0, "inprogress")
    assert (k["poss_team"], k["down"], k["distance"]) == ("LAR", 2, 11)
    assert k["yards_to_goal"] == 46                 # LAR has the ball on SEA's 46: 46 yards from the SEA goal
    done = F._kalshi_state("nfl", "SEA", "LAR", {"details": dict(d["details"], status="closed")}, 1.0, ids)
    assert done["status"] == "final" and (done["poss_team"], done["down"], done["yards_to_goal"]) == (None, None, None)   # stale situation of a finished game
    d["details"]["situation"]["side_team_id"] = "id-lar"
    assert F._kalshi_state("nfl", "SEA", "LAR", d, 1.0, ids)["yards_to_goal"] == 54     # on its own 46
    d["details"]["situation"]["possession_team_id"] = "unknown"
    k2 = F._kalshi_state("nfl", "SEA", "LAR", d, 1.0, ids)
    assert k2["poss_team"] is None and k2["yards_to_goal"] is None
    assert F._kalshi_state("nba", "GS", "DEN", {"details": {"away_points": 1, "home_points": 2, "period": 3, "period_remaining_time": "4:00", "status": "halftime"}}, 1.0)["down"] is None
    assert [F.norm_status(x) for x in ("closed", "halftime", "inprogress", "created", "live")] == ["final", "halftime", "inprogress", "scheduled", "inprogress"]


def test_espn_possession_down_distance_halftime():
    payload = {"events": [{"competitions": [{"competitors": [{"homeAway": "home", "id": "26", "score": "20", "team": {"abbreviation": "SEA"}},
                                                             {"homeAway": "away", "id": "14", "score": "13", "team": {"abbreviation": "LAR"}}],
                                             "situation": {"down": 3, "distance": 4, "possession": "14", "downDistanceText": "3rd & 4 at SEA 31"}}],
                           "status": {"type": {"state": "in", "name": "STATUS_HALFTIME"}, "period": 2, "displayClock": "0:00"}}]}
    g = F._espn_states("nfl", payload, 1.0)["LAR@SEA"]
    assert (g["status"], g["poss_team"], g["down"], g["distance"], g["yards_to_goal"], g["period"]) == ("halftime", "LAR", 3, 4, 31, 2)


def test_finished_game_leaves_the_batch_and_espn_rows_are_every_read(tmp_path):
    t = [1000.0]
    done = {"live_datas": [{"milestone_id": "m1", "details": dict(LIVE["live_datas"][0]["details"], status="closed")}]}
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": done, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(40):
        w.step(t[0]); t[0] += 1.0
    assert len([c for c in http.calls if "/live_data/batch" in c]) == 1     # polled once, saw "closed", then never again
    rec = tmp_path / "r.jsonl"
    http2 = FakeHttp({"/milestones?": MS, "/live_data/batch": LIVE, "scoreboard": SB})
    w2 = F.Writer("nba", tmp_path, http=http2, clock=lambda: t[0], record=rec)
    for _ in range(30):
        w2.step(t[0]); t[0] += 1.0
    espn_rows = [json.loads(x) for x in rec.read_text().splitlines() if '"src": "espn"' in x]
    assert len(espn_rows) >= 5 and len({r["t"] for r in espn_rows}) == len(espn_rows)     # one row per 5 s read, unchanged score or not
    assert {"poss_team", "down", "distance", "yards_to_goal", "clock_s"} <= set(espn_rows[0])


def test_basketball_possession_words_timeout_and_clock_as_of():
    d = {"details": {"away_points": 21, "home_points": 24, "period": 1, "period_remaining_time": "2:25", "period_type": "quarter", "possession": "home", "status": "inprogress",
                     "last_event_is_timeout": True, "last_event_created_ts": 1798506107, "last_updated_ts": 1798506124, "score_last_updated_ts": 1798506107}}
    k = F._kalshi_state("nba", "TOR", "NO", d, 5.0)
    assert (k["poss_team"], k["period_type"], k["timeout"], k["clock_as_of"], k["provider_ts"]) == ("TOR", "quarter", True, 1798506107, 1798506107)


def test_college_pairs_only_certain_matches_with_the_game_id_map_matcher(tmp_path, monkeypatch):
    import types
    mod = types.SimpleNamespace(parse_ts=lambda s: s)
    def attach(spine, items):          # one certain, one uncertain, one unmatched
        return [items[2]], {0: {"item": items[0], "verdict": "certain", "extra": []}, 1: {"item": items[1], "verdict": "uncertain", "extra": []}}
    mod.attach = attach
    monkeypatch.setattr(F, "_MAP_MOD", mod)
    t = [0.0]
    ms = {"milestones": [{"id": f"c{i}", "title": f"Away{i} at Home{i}", "start_date": "x", "details": {"league": "NCAAMB", "status": "inprogress", "away_team_id": f"a{i}", "home_team_id": f"h{i}"}} for i in range(3)]}
    sb = {"events": [{"id": str(i), "date": "x", "competitions": [{"competitors": [{"homeAway": "home", "score": "1", "team": {"abbreviation": f"H{i}", "displayName": f"Home{i}"}},
                                                                                  {"homeAway": "away", "score": "2", "team": {"abbreviation": f"A{i}", "displayName": f"Away{i}"}}]}],
                      "status": {"type": {"state": "in"}, "period": 1, "displayClock": "5:00"}} for i in range(2)]}
    live = {"live_datas": [{"milestone_id": "c0", "details": {"away_points": 2, "home_points": 1, "period": 1, "period_remaining_time": "5:00", "status": "inprogress", "possession": "away"}}]}
    http = FakeHttp({"/milestones?": ms, "/live_data/batch": live, "scoreboard": sb})
    w = F.Writer("ncaamb", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(12):
        w.step(t[0]); t[0] += 1.0
    assert set(w.milestones) == {"c0"}                       # the uncertain pair and the unmatched game are never used
    assert w.milestones["c0"][:2] == ("A0", "H0")
    g = F.read_feed("ncaamb", tmp_path)["games"]["A0@H0"]
    assert g["source"] == "kalshi" and g["poss_team"] == "A0" and (g["away_pts"], g["home_pts"]) == (2, 1)


def test_college_stays_off_without_the_matcher(tmp_path, monkeypatch):
    monkeypatch.setattr(F, "_MAP_MOD", None)
    t = [0.0]
    http = FakeHttp({"/milestones?": {"milestones": []}, "/live_data/batch": {"live_datas": []}, "scoreboard": {"events": []}})
    w = F.Writer("ncaaf", tmp_path, http=http, clock=lambda: t[0])
    for _ in range(10):
        w.step(t[0]); t[0] += 1.0
    assert not [c for c in http.calls if "kalshi" in c]


def test_men_college_takes_the_newer_score_at_once_others_wait_two_reads():
    k = {"away_pts": 10, "home_pts": 12, "status": "inprogress", "source": "kalshi", "read_at": 100.0}
    e = {"away_pts": 10, "home_pts": 14, "status": "inprogress", "source": "espn", "read_at": 100.0}
    assert F.merge(k, e, 101.0, 1, 1)["source"] == "espn"             # men's college: ESPN ahead on one read
    assert F.merge(k, e, 101.0, 1, F.AHEAD_READS)["source"] == "kalshi"   # NBA/NFL: one read is not enough
    assert F.merge(k, e, 101.0, 2, F.AHEAD_READS)["source"] == "espn"


def test_a_429_doubles_the_request_interval_and_it_recovers(tmp_path):
    t = [0.0]
    err = urllib.error.HTTPError("u", 429, "slow", {"Retry-After": "0"}, None)
    http = FakeHttp({"/milestones?": MS, "/live_data/batch": err, "scoreboard": SB})
    w = F.Writer("nba", tmp_path, http=http, clock=lambda: t[0])
    sh = w.shared
    base = sh.interval
    for _ in range(30):
        w.step(t[0]); t[0] += 1.0
    assert sh.interval > base and sh.interval <= F.MAX_INTERVAL_S
    http.routes["/live_data/batch"] = LIVE
    sh.wait_until, sh.errors, sh.cool, sh.probing = 0.0, 0, 0.0, False
    for _ in range(int(F.INTERVAL_RECOVER_S * 4)):
        w.step(t[0]); t[0] += 1.0
    assert sh.interval == base


def test_deadman_dead_stale_and_healthy(tmp_path):
    now = 10_000.0
    assert F.deadman(tmp_path, now)[0]["finding"] == "writer_dead"            # no heartbeat file at all
    live = tmp_path / "live"
    live.mkdir()
    (live / "writer_heartbeat.json").write_text(json.dumps({"pid": 1, "started_at": 1.0, "at": now - 5, "sports": ["nba"], "kalshi_cooldown_s": 0}))
    assert F.deadman(tmp_path, now) == []
    (live / "writer_heartbeat.json").write_text(json.dumps({"pid": 1, "started_at": 1.0, "at": now - 120, "sports": ["nba"]}))
    f = F.deadman(tmp_path, now)
    assert f[0]["finding"] == "writer_dead" and f[0]["severity"] == "fail"
    (live / "writer_heartbeat.json").write_text(json.dumps({"pid": 1, "started_at": 1.0, "at": now - 5, "sports": ["nba"], "kalshi_cooldown_s": 300}))
    (live / "feed_nba.json").write_text(json.dumps({"updated_at": now - 100, "seq": 3, "games": {"DEN@GS": {"status": "inprogress"}}}))
    names = {x["finding"] for x in F.deadman(tmp_path, now)}
    assert names == {"kalshi_cooldown", "feed_stale:nba"}
