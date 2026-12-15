"""Owner Watch panel for area `college-basketball` (NCAAB, WNCAAB), owner lane college-basketball-owner.
Read-only; betting change: no.

FEEDS are the inputs the college pregame and live sims actually READ (self-contained plan row 20, 2026-12-14).

Row 20 said "WNCAAB has no ratings/priors job". That was wrong, measured 2026-12-14 on the fleet: WNCAAB gets them
daily, not from the scheduled jobs `ncaab-team-ratings` / `ncaab-player-priors` (those run without `--league`, so
NCAAB only), but from `scripts/build_college_pregame_sims.py refresh_womens_inputs`, which runs both producers with
`--league wncaab` once a day after 11:00Z. 41 dated ratings and 40 priors tables, one per day since the opener.

The readers (2026-12-14):
  * team ratings      -> `syndicate/features/ncaab/live_team_model.py:130` (newest asof before the game date)
  * player priors     -> `syndicate/features/ncaab/live_resim.py:270`
  * prior calibration -> `syndicate/features/college_basketball/prior_calibration.py:365`
  * totals calibration (#816) -> `syndicate/features/college_basketball/total_prob_calibration.py:442`
  * rotation stints   -> `syndicate/features/basketball_engine/orchestrator/smart_sim.py:946`
  * pregame sims, book quotes, odds history -> the board's college rows and the live pricing anchor.

What no checklist sees is a feed that STOPS: every reader takes the newest dated table, so a stopped producer
silently prices from an old one. Thresholds sit a little over each feed's cadence: the dated tables are written once
a day around 11:00Z, so 36 h means one missed day; quotes are written all game day, and 30 h covers a day with no
slate.
"""
from __future__ import annotations

import html

_DAILY = 36

FEEDS = [
    (f"{lg.upper()} {label}", f"{lg}_source/{glob}", hours)
    for lg in ("ncaab", "wncaab")
    for label, glob, hours in (
        ("team ratings (daily as-of)", "data/processed/team_ratings_*_asof_*.csv", _DAILY),
        ("player priors (daily as-of)", "data/processed/player_priors_*_asof_*.csv", _DAILY),
        ("prior calibration", "data/processed/prior_calibration_*_asof_*.json", _DAILY),
        ("totals calibration (#816)", "data/processed/total_prob_calibration_*_asof_*.json", _DAILY),
        ("rotation stints (regular season)", "data/processed/rotation_stints_*_regular.csv", _DAILY),
        ("pregame sims", "data/pregame_sim/pregame_sim_*.json", _DAILY),
        ("book quotes", "tracking/book_quotes/*", 30),
        ("odds history", "tracking/odds_history/*.json", 30),
    )
]


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    return ("<p class='muted'>" + html.escape(
        "NCAAB and WNCAAB sim-input feeds are in this area's feed table (amber = older than its cadence, red = "
        "missing). WNCAAB ratings and priors come from the pregame-sim job's daily women's refresh, not from a "
        "scheduled job of their own. Self-tune: the college margin model weight is declared in "
        "scripts/self_tune/tunables/college_basketball.json.") + "</p>")
