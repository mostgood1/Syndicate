"""Where a board's inputs come from: the live readers (worker) or a recorded fixture (replay)."""
from __future__ import annotations

import json
import time
from pathlib import Path

from syndicate.features.scenario import answer as A
from syndicate.features.scenario import market as mk
from syndicate.features.scenario import state as st
from syndicate.features.scenario.board import Sources


def live_sources(sport: str = "nfl", fetch_tonight: bool = False) -> Sources:
    """Worker-side: the in-play grid, ESPN game state through the app's own reader, nflverse pregame line."""
    from syndicate.features.scenario.pregame import lookup
    grid, meta = mk.latest_inplay_grid(sport)
    if sport == "nba":
        if not fetch_tonight:       # web path: the app's own stored NBA live state, no network
            from syndicate.features.scenario import nba_live
            return Sources(grid=grid, state_for=nba_live.stored_state_for, pregame_for=lambda g: None, index=A._index(sport), now=time.time())
        from syndicate.features.scenario import nba_live
        return Sources(grid=grid, state_for=nba_live.state_for, pregame_for=nba_live.pregame_for, index=A._index(sport), now=time.time())

    def state_for(game):
        raw = st.nfl_game_state(game["home"], game["away"])
        return st.summarize(raw) if raw else None

    def pregame_for(game):
        return lookup(game["home"], game["away"], game.get("commence"))
    def box_for(game):
        raw = st.nfl_game_state(game["home"], game["away"])
        eid = (raw or {}).get("event_id")
        if not eid:
            return None
        from syndicate.features.nfl.live_player_box import nfl_player_box_index
        return (nfl_player_box_index([(str(eid), False)]) or {}).get(str(eid))
    def tonight_for(game):
        raw = st.nfl_game_state(game["home"], game["away"])
        eid = (raw or {}).get("event_id")
        if not eid:
            return None
        from syndicate.features.scenario import tonight as tn
        return tn.fetch(str(eid))
    return Sources(grid=grid, state_for=state_for, pregame_for=pregame_for, index=A._index(sport), now=time.time(), box_for=box_for,
                   tonight_for=tonight_for if fetch_tonight else None)


def replay_sources(fixture_path: str, sport: str = "nfl") -> Sources:
    fx = json.loads(Path(fixture_path).read_text())

    def state_for(game):
        return fx["states"].get(game["event_id"])

    def pregame_for(game):
        return fx["pregame"].get(game["event_id"])
    def box_for(game):
        return fx.get("box", {}).get(game["event_id"])
    def tonight_for(game):
        return fx.get("tonight", {}).get(game["event_id"])
    return Sources(grid=fx["grid"], state_for=state_for, pregame_for=pregame_for, index=A._index(sport), now=time.time(), box_for=box_for, tonight_for=tonight_for)
