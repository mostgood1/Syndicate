"""Owner Watch panel for area `basketball` (NBA, WNBA), owner lane basketball-owner. Read-only; betting change: no.

FEEDS are the inputs the NBA pregame sim actually READS (self-contained plan row 19, lane nba-self-tune-anchor,
2026-12-15). The builder adds them to the area's feed list and its needs-attention summary: amber when the newest
file is older than the hours given, red when none exists. Why these: the engine's gating checklist over 27 production
calls (12-10/12/13, `scripts/basketball_engine_input_checklist.py --corpus`) found every consumed data input fed
(player priors, minutes, starters, team adjustments, quarter targets, lineup pools). What can still go wrong is a feed
that STOPS, which no checklist sees. Thresholds sit a little over each feed's game-day cadence (measured 2026-12-14);
NBA has an off day now and then, so a single amber is a prompt to look, not a fault. WNBA is out of season until May,
so no WNBA input is listed.
"""
from __future__ import annotations

import html

FEEDS = [
    ("NBA team advanced stats (daily as-of)", "nba_source/data/processed/team_advanced_stats_*_asof_*.csv", 36),
    ("NBA expected minutes", "nba_source/data/processed/pregame_expected_minutes_*", 36),
    ("NBA injuries", "nba_source/data/raw/injuries.csv", 12),
    ("NBA rotation stints (regular season)", "nba_source/data/processed/rotation_stints_2027_regular.csv", 48),
    ("NBA game odds (pregame lines)", "nba_source/data/processed/game_odds_*", 36),
    ("NBA player-prop odds", "nba_source/data/processed/oddsapi_player_props_*", 36),
    ("NBA engine inputs (per game)", "nba_source/data/processed/engine_inputs/*/*.pkl", 36),
    ("NBA pregame sims", "nba_source/data/processed/smart_sim_*.json", 36),
    ("NBA finals (recon)", "nba_source/data/processed/recon_games_*.csv", 36),
]


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    return ("<p class='muted'>" + html.escape(
        "NBA sim-input feeds are in this area's feed table (amber = older than its cadence). Self-tune: the NBA "
        "pregame anchor weights are declared in scripts/self_tune/tunables/basketball.json.") + "</p>")
