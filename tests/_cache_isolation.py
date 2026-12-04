"""Cache resets shared by the pytest conftest AND the unittest entrypoints.

**Why this file exists rather than living only in `conftest.py`.** The WNBA and
NBA cards caches are keyed on `(selected_date, ...)` plus a wall-clock TTL
bucket -- not on any content fingerprint -- so two tests that use the same date
literal within one TTL window silently share a result. `conftest.py` already
handled that with autouse fixtures, and under `pytest tests/` it works.

But **CI does not run pytest.** `.github/workflows/ci.yml` runs
`python -m unittest tests.test_archives`, and `daily-update.yml` runs a list of
thirteen modules the same way. `conftest.py` is a pytest plugin file: `unittest`
never imports it, so under those two workflows the isolation simply is not
there. Measured 2026-08-19: `tests/test_wnba_cards_merge_aliases.py` passed
under pytest and failed two tests under `python -m unittest`, because
`test_source_cards_payload_hydrates_betting_from_live_lines_artifact` runs first
alphabetically and leaves its `("2026-07-02", True)` payload in
`build_source_cards_payload`'s cache for the two tests after it -- which then
assert against a fixture they never got (`1 != 4`, and a `startTime` of
`2026-07-02T23:00:00Z` that belongs to the *earlier* test's `commence_time`).
That is not a flake and it did not need a race: it is deterministic and it had
been failing the Daily Update workflow every morning.

Putting the reset here and calling it from BOTH places means there is one
definition to keep correct. A test module that runs under `unittest` should
mix in `WallClockCacheIsolationMixin` below; `conftest.py` calls the same
functions from its autouse fixtures.
"""

from __future__ import annotations


def clear_wnba_wall_clock_caches() -> None:
    """Reset the WNBA cards + soccer market board wall-clock-TTL caches."""
    from syndicate.features.wnba.cards import build_cards_page_context
    from syndicate.features.wnba.cards import build_live_player_lens_payload
    from syndicate.features.wnba.cards import build_live_state_payload
    from syndicate.features.wnba.cards import build_source_cards_payload
    from syndicate.features.soccer.market_board import clear_soccer_market_board_cache

    for cache_owner in (
        build_live_state_payload,
        build_source_cards_payload,
        build_cards_page_context,
        build_live_player_lens_payload,
    ):
        cache_owner.cache_clear()
    clear_soccer_market_board_cache()


def clear_nba_cards_caches() -> None:
    """Reset the NBA cards caches -- same hazard, same shape as WNBA's."""
    from syndicate.features.nba.cards import _NBA_CARDS_CONTEXT_CACHE
    from syndicate.features.nba.cards import _live_projection_calibration_index
    from syndicate.features.nba.cards import _local_live_snapshot_payload_cached
    from syndicate.features.nba.cards import _local_live_state_payload_cached
    from syndicate.features.nba.cards import _nba_team_branding_index

    from syndicate.features.nba.cards import _ESPN_LIVE_STATE_FAILURE_NOTED
    from syndicate.features.nba.cards import _ESPN_LIVE_STATE_MEMO

    for cache_owner in (
        _nba_team_branding_index,
        _local_live_state_payload_cached,
        _local_live_snapshot_payload_cached,
        _live_projection_calibration_index,
    ):
        cache_owner.cache_clear()
    _NBA_CARDS_CONTEXT_CACHE.clear()
    # Wall-clock TTL, keyed on the date only: two tests reading the same date literal within 10 s would share it.
    _ESPN_LIVE_STATE_MEMO.clear()
    _ESPN_LIVE_STATE_FAILURE_NOTED.clear()


def clear_mlb_wall_clock_caches() -> None:
    """Reset the MLB cards caches and home's feed-live single-flight cache.

    Two hazards, same shape as WNBA's and NBA's above:

    * `_MLB_CARDS_CONTEXT_CACHE` / `_MLB_TODAY_CACHE` now store
      `(last_used, payload)` and drop entries that go idle. Nothing serves a
      stale value, but a test that reaches into either container directly wants
      a known starting state.
    * `home._MLB_FEED_LIVE_STATE_CACHE` IS a wall-clock-TTL cache in the exact
      sense this file exists for: it is keyed on `(selected_date, game_pks)`
      with no content fingerprint, so two tests using the same date literal
      inside one 20s window would silently share a result -- and the second
      would never reach the statsapi fan-out it was written to exercise.
    """
    from syndicate.blueprints import home as home_module
    from syndicate.features.mlb import cards as mlb_cards

    mlb_cards._MLB_CARDS_CONTEXT_CACHE.clear()
    mlb_cards._MLB_TODAY_CACHE.clear()
    home_module._MLB_FEED_LIVE_STATE_CACHE.clear()
    home_module._MLB_FEED_LIVE_STATE_REFRESH_LOCKS.clear()
    # Keyed on the report's (mtime_ns, size), so it cannot serve a stale value
    # -- but a test that writes two different reports to one tmp path inside the
    # same filesystem mtime granularity could still collide. Cheap to clear.
    home_module._MLB_LIVE_LENS_STATES_CACHE.clear()


class WallClockCacheIsolationMixin:
    """Mix into a `unittest.TestCase` that builds WNBA/NBA cards payloads.

    Clears before the test and again after it, mirroring the autouse fixtures'
    yield-both-sides behaviour, so the module is safe to run under `unittest`,
    under `pytest`, and in either order relative to other modules.
    """

    def setUp(self) -> None:  # noqa: D102 - unittest hook
        super().setUp()
        clear_wnba_wall_clock_caches()
        clear_nba_cards_caches()
        clear_mlb_wall_clock_caches()
        self.addCleanup(clear_mlb_wall_clock_caches)
        self.addCleanup(clear_nba_cards_caches)
        self.addCleanup(clear_wnba_wall_clock_caches)


def clear_ncaaf_team_registry_caches() -> None:
    """Reset the NCAAF team-registry caches (`oddsapi_lines`).

    `_alias_map`, `_mascot_tails` and `fbs_canonical_names` are `lru_cache`d on NO
    argument, but each reads `team_registry_snapshot_path()`, which follows
    `SYNDICATE_NCAAF_SOURCE_ROOT` / `SYNDICATE_DATA_ROOT`. The first test in a process to
    resolve a team under a scratch data root caches an EMPTY map
    (`TEAM_REGISTRY_EMPTY`) for every test after it. Measured 2026-11-29 (lane
    `ci-full-suite-green`): one such call ahead of `test_ncaaf_game_projections.py`
    fails exactly the 12 tests the CI `pytest-baseline` job failed there, where
    `--dist=loadscope` put some earlier file on the same worker.
    """
    from syndicate.features.ncaaf import oddsapi_lines

    for cache_owner in (oddsapi_lines._alias_map, oddsapi_lines._mascot_tails, oddsapi_lines.fbs_canonical_names):
        cache_owner.cache_clear()

    # `team_aliases` caches its OWN maps built from the ones above, so clearing only
    # `oddsapi_lines` left an empty `_ncaaf_alias_to_name` (warmed under a scratch root)
    # beside a fresh, non-empty `fbs_canonical_names`. Measured 2026-12-04 (fleet
    # ci-suite, 12-03 and 12-04): `test_ncaaf_offers_the_CLUB_but_never_the_word_its_sport_shares`
    # failed in chunk 1 and passed alone on the same SHA; reproduced by one scratch-root
    # resolve before it. The two sport-keyed caches are cleared whole (test-only cost).
    from syndicate.features.shared import team_aliases

    for cache_owner in (
        team_aliases._ncaaf_alias_to_name,
        team_aliases._nickname_alias_map,
        team_aliases.unambiguous_club_tokens,
    ):
        cache_owner.cache_clear()
