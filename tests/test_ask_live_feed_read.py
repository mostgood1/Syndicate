"""Ask's read of the live feed file: off = unchanged; fresh = score/clock/situation from the feed; stale, behind or missing = ESPN; notes when they differ."""
import json
import time

import pytest

from syndicate.features.scenario import live_feed_read as LF

NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(LF.ENV, raising=False)
    LF._last.clear()


def _box(**kw):
    g = {"event_id": "e1", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars", "period": 3, "clock_seconds": 600.0, "home_pts": 24, "away_pts": 20,
         "final": False, "situation": {"poss": "away", "yards_to_goal": 40, "text": "1st and 10"}, "updated": "2026-12-28T03:00:00+00:00"}
    g.update(kw)
    return g


def _feed(root, updated=NOW - 2, read_at=NOW - 3, **kw):
    g = {"away": "JAX", "home": "DAL", "away_pts": 27, "home_pts": 24, "period": 3, "clock_s": 540, "poss_team": "JAX", "down": 2, "distance": 7,
         "yards_to_goal": 33, "status": "inprogress", "source": "kalshi", "read_at": read_at}
    g.update(kw)
    (root / "live").mkdir(exist_ok=True)
    (root / "live" / "feed_nfl.json").write_text(json.dumps({"updated_at": updated, "seq": 1, "games": {"JAX@DAL": g}}))


def _on(root):
    (root / "scenario").mkdir(exist_ok=True)
    (root / "scenario" / "ask_live_feed.json").write_text('{"on": true}')


def test_off_by_default_returns_the_same_game(tmp_path):
    _feed(tmp_path)
    box = _box()
    assert LF.overlay(box, "nfl", tmp_path, NOW) is box


def test_fresh_feed_takes_score_clock_and_situation_and_says_the_box_is_behind(tmp_path):
    _on(tmp_path); _feed(tmp_path)
    out = LF.overlay(_box(), "nfl", tmp_path, NOW)
    assert (out["away_pts"], out["home_pts"], out["period"], out["clock_seconds"]) == (27, 24, 3, 540.0)
    assert out["situation"] == {"poss": "away", "yards_to_goal": 33, "text": "2nd and 7"}
    assert "ahead of the player box" in out["feed_note"]
    assert out["updated"] == "2026-12-28T03:00:00+00:00"          # the age shown is still the player box's


def test_same_score_no_note(tmp_path):
    _on(tmp_path); _feed(tmp_path, away_pts=20)
    assert "feed_note" not in LF.overlay(_box(), "nfl", tmp_path, NOW)


def test_stale_file_or_stale_game_means_espn(tmp_path):
    _on(tmp_path)
    box = _box()
    _feed(tmp_path, updated=NOW - 16)
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box
    _feed(tmp_path, read_at=NOW - 21)
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box
    (tmp_path / "live" / "feed_nfl.json").unlink()
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box


def test_feed_never_takes_the_game_backwards(tmp_path):
    _on(tmp_path); _feed(tmp_path, away_pts=17)                  # less total than the box
    box = _box()
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box
    _feed(tmp_path, period=2)
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box


def test_feed_going_stale_mid_game_falls_back_and_explains_the_lower_score(tmp_path):
    _on(tmp_path); _feed(tmp_path)
    first = LF.overlay(_box(), "nfl", tmp_path, NOW)
    assert first["away_pts"] == 27
    _feed(tmp_path, updated=NOW + 30 - 40)                         # 40 s later the file is 40 s old
    later = LF.overlay(_box(), "nfl", tmp_path, NOW + 30)
    assert later["away_pts"] == 20 and "behind what I showed a moment ago" in later["feed_note"] and "27 to 24" in later["feed_note"]
    caught_up = LF.overlay(_box(away_pts=27), "nfl", tmp_path, NOW + 31)
    assert "feed_note" not in caught_up                              # ESPN caught up: nothing to explain
    long_after = LF.overlay(_box(), "nfl", tmp_path, NOW + 1000)
    assert "feed_note" not in long_after                             # the memory is short


def test_missing_fields_are_null_and_never_mix_sources_for_a_drive(tmp_path):
    _on(tmp_path)
    _feed(tmp_path, yards_to_goal=None, down=None, distance=None)  # score ahead of box, no yards: the box's play may be an older one
    assert LF.overlay(_box(), "nfl", tmp_path, NOW)["situation"] is None
    _feed(tmp_path, yards_to_goal=None, away_pts=20)                # same score, same side with the ball: the box's own situation is kept
    assert LF.overlay(_box(), "nfl", tmp_path, NOW)["situation"] == _box()["situation"]
    _feed(tmp_path, yards_to_goal=None, away_pts=20, poss_team="DAL")   # the feed has the other team with the ball: no drive number
    assert LF.overlay(_box(), "nfl", tmp_path, NOW)["situation"] is None
    _feed(tmp_path, clock_s=None)                                   # no clock: the whole feed is not used
    box = _box()
    assert LF.overlay(box, "nfl", tmp_path, NOW) == box


def test_abbreviation_spellings_match_and_final_box_is_left_alone(tmp_path):
    _on(tmp_path); _feed(tmp_path, away="JAC", home="DAL")
    assert LF.overlay(_box(), "nfl", tmp_path, NOW)["away_pts"] == 27
    fin = _box(final=True)
    assert LF.overlay(fin, "nfl", tmp_path, NOW) is fin


def test_env_switch_turns_it_on(tmp_path, monkeypatch):
    _feed(tmp_path)
    monkeypatch.setenv(LF.ENV, "1")
    assert LF.overlay(_box(), "nfl", tmp_path, NOW)["away_pts"] == 27


def test_answer_ends_with_the_note_when_the_score_leads_the_box(tmp_path, monkeypatch):
    """Through the real talk route: a status question on a live game with the feed ahead says so under the answer."""
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nfl.json").write_text(json.dumps({"games": {"e1": _box(updated="2026-12-28T03:00:00+00:00", state="in", players=[{"name": "Trevor Lawrence", "side": "away", "team": "JAX", "att": 20, "pass_yds": 120, "pass_td": 1}])}}))
    _on(tmp_path)
    now = time.time()
    _feed(tmp_path, updated=now, read_at=now)
    c = app.test_client()
    r = c.post("/api/ask/talk", json={"text": "live ticket jaguars cowboys, Lawrence 2 passing touchdowns", "state": None, "tap": None, "dry": True}).get_json()
    txt = " ".join(b.get("text", "") for b in r.get("blocks", []) if isinstance(b, dict))
    assert "27" in txt and "ahead of the player box" in txt
