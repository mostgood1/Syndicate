"""State-age label and hold-back (lane live-rail-state-age). Default off; off != on is the reachability test."""
from datetime import datetime, timedelta, timezone

from syndicate.features.shared import live_green_state_age as sa
from syndicate.features.shared.live_stale_hold import apply_holds, apply_state_age

NOW = datetime(2026, 12, 24, 20, 0, 0, tzinfo=timezone.utc)


def _snap(age_s, source="live_resim"):
    as_of = (NOW - timedelta(seconds=age_s)).isoformat()
    return {"ncaab": {"games": [{"away_name": "Away U", "home_name": "Home U",
                                  "gameLens": [{"key": "live", "source": source, "liveStateAsOf": as_of,
                                                "projection": {"period": 1, "clockSeconds": 900}}]}]}}


def _row(sport="ncaab"):
    return {"sport": sport, "away_team": "Away U", "home_team": "Home U"}


def test_mode_and_ceiling():
    assert sa.mode({}) == "off" and sa.mode({sa.FLAG: "on"}) == "on" and sa.mode({sa.FLAG: "typo"}) == "shadow"
    assert sa.max_age_s({}) == 120.0 and sa.max_age_s({sa.MAX_FLAG: "90"}) == 90.0 and sa.max_age_s({sa.MAX_FLAG: "-1"}) == 120.0


def test_green_ok_unknown_is_not_ok():
    assert sa.green_ok(100) and not sa.green_ok(121) and not sa.green_ok(None) and not sa.green_ok(float("nan"))


def test_plain_words():
    assert sa.plain(45) == "The score data is 45 seconds old"
    assert sa.plain(135) == "The score data is 2 min 15 s old"
    assert "unknown" in sa.plain(None)


def test_off_stamps_nothing():
    rows = [_row()]
    assert apply_state_age(rows, now=NOW, env={}, snapshots=_snap(300)) == {}
    assert rows == [_row()]


def test_shadow_stamps_age_but_never_holds():
    rows = [_row()]
    counts = apply_state_age(rows, now=NOW, env={sa.FLAG: "shadow"}, snapshots=_snap(300))
    assert rows[0]["live_state_age_s"] == 300.0 and rows[0]["live_state_age_old"] is True
    assert "live_state_age_hold" not in rows[0] and counts == {"ncaab:state_age_over_ceiling": 1}


def test_on_holds_old_and_unknown_not_young():
    env = {sa.FLAG: "on"}
    old, young, other = [_row()], [_row()], [_row()]
    apply_state_age(old, now=NOW, env=env, snapshots=_snap(300))
    apply_state_age(young, now=NOW, env=env, snapshots=_snap(60))
    apply_state_age(other, now=NOW, env=env, snapshots={})
    assert old[0]["live_state_age_hold"] is True
    assert "live_state_age_hold" not in young[0] and young[0]["live_state_age_s"] == 60.0
    assert other[0]["live_state_age_hold"] is True and other[0]["live_state_age_unknown"] is True


def test_non_resim_lane_and_unlisted_sport_untouched():
    rows = [_row()]
    apply_state_age(rows, now=NOW, env={sa.FLAG: "on"}, snapshots=_snap(300, source="pregame_only"))
    assert rows[0]["live_state_age_unknown"] is True  # no live number: nothing to label as young
    nhl = [_row("nhl")]
    assert apply_state_age(nhl, now=NOW, env={sa.FLAG: "on"}, snapshots=_snap(300)) == {}


def test_apply_holds_still_works_and_adds_counts():
    rows = [_row()]
    counts = apply_holds(rows, now=NOW, env={sa.FLAG: "shadow", "SYNDICATE_LIVE_RAIL_STALE_HOLD": "off"}, snapshots=_snap(60))
    assert counts == {"ncaab:state_age_ok": 1}
