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


# PRE-REGISTERED COUNTS (count only, never an outcome), so the dated "is the floor in reach" reading needs no AI
# wake (Amyn 2026-12-19: as little AI intervention as possible). The rules mirror the registered scripts, which stay
# the source of truth for the grade: `scripts/live_edge_prereg_1208_college.py` S1-S4 (window 12-08..12-21, floor
# 60 games) and the W1 WNCAAB live-totals prereg in lanes.md (12-10..12-21, Q2+, floor 30 games). The input is the
# owner-watch live-edge context file; counts are cached by its mtime, so a build re-reads it only when it changes.
_CONTEXT = "inputs/live_edge_context_latest.jsonl"
_PREREGS = (
    # name, sport, family, window, min period, strict, floor
    ("S1 NCAAB spreads, Q2+/H2", "ncaab", "spread", ("2026-12-08", "2026-12-21"), 2, False, 60),
    ("S2 NCAAB spreads, any period", "ncaab", "spread", ("2026-12-08", "2026-12-21"), 0, False, 60),
    ("S3 = S1 strict read", "ncaab", "spread", ("2026-12-08", "2026-12-21"), 2, True, 60),
    ("S4 = S2 strict read", "ncaab", "spread", ("2026-12-08", "2026-12-21"), 0, True, 60),
    ("W1 WNCAAB totals, Q2+", "wncaab", "total", ("2026-12-10", "2026-12-21"), 2, False, 30),
)


def _strict(flag) -> bool:
    from datetime import datetime, timedelta

    try:
        state = datetime.fromisoformat(str(flag["live_state_as_of"]).replace("Z", "+00:00"))
        quote = datetime.fromisoformat(str(flag["recorded_at"]).replace("Z", "+00:00")) - timedelta(
            seconds=float(flag["quote_age_seconds"]))
    except (KeyError, TypeError, ValueError):
        return False
    return state.replace(microsecond=0) <= quote.replace(microsecond=0)


def prereg_counts(lines) -> list[dict]:
    """Flags and games per registered rule. Pure: takes an iterable of JSON lines."""
    import json

    games = [set() for _ in _PREREGS]
    flags = [0] * len(_PREREGS)
    for line in lines:
        try:
            f = json.loads(line)
        except ValueError:
            continue
        if f.get("segment") != "full":
            continue
        edge, age, period = f.get("edge_pp"), f.get("quote_age_seconds"), f.get("state_period")
        if edge is None or age is None or abs(float(edge)) < 10 or float(age) > 30:
            continue
        for i, (_n, sport, fam, (lo, hi), min_p, strict, _floor) in enumerate(_PREREGS):
            if f.get("sport") != sport or f.get("family") != fam or not lo <= str(f.get("date") or "") <= hi:
                continue
            if min_p and (period is None or float(period) < min_p):
                continue
            if strict and not _strict(f):
                continue
            flags[i] += 1
            games[i].add(f.get("espn_event_id") or f.get("event_id"))
    return [{"rule": p[0], "flags": flags[i], "games": len(games[i]), "floor": p[6], "window": p[3]}
            for i, p in enumerate(_PREREGS)]


def _cached_counts(base):
    import json
    from pathlib import Path

    src = Path(base) / _CONTEXT
    if not src.exists():
        return None, None
    mtime = src.stat().st_mtime
    cache = Path(base) / "cache" / "college_prereg_counts.json"
    try:
        doc = json.loads(cache.read_text(encoding="utf-8"))
        if doc.get("mtime") == mtime:
            return doc["counts"], mtime
    except (OSError, ValueError, KeyError):
        pass
    with src.open(encoding="utf-8") as fh:
        counts = prereg_counts(fh)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"mtime": mtime, "counts": counts}), encoding="utf-8")
    return counts, mtime


def _prereg_table(base) -> str:
    from datetime import datetime

    counts, mtime = _cached_counts(base)
    if counts is None:
        return "<p class='muted'>Pre-registered counts: no live-edge context file.</p>"
    when = datetime.fromtimestamp(mtime).strftime("%m-%d %I:%M %p")
    rows = "".join(
        f"<tr><td>{html.escape(c['rule'])}</td><td>{c['games']}</td><td>{c['floor']}</td><td>{c['flags']}</td>"
        f"<td>{'met' if c['games'] >= c['floor'] else 'short ' + str(c['floor'] - c['games'])}</td>"
        f"<td>{c['window'][0][5:]}..{c['window'][1][5:]}</td></tr>" for c in counts)
    return ("<p><b>Pre-registered tests, counts only</b> (graded once on or after 12-22; context file "
            f"{html.escape(when)} local)</p><table><tr><th>rule</th><th>games</th><th>floor</th><th>flags</th>"
            f"<th>status</th><th>window</th></tr>{rows}</table>")


def render(ctx, out_dir, ct_str):  # noqa: ARG001 - signature shared with the other owner panels
    from pathlib import Path

    try:
        table = _prereg_table(out_dir or Path(__file__).resolve().parent)
    except Exception as exc:  # noqa: BLE001 - a bad file must not blank the panel
        table = f"<p class='muted'>Pre-registered counts unavailable: {html.escape(type(exc).__name__)}</p>"
    return table + ("<p class='muted'>" + html.escape(
        "NCAAB and WNCAAB sim-input feeds are in this area's feed table (amber = older than its cadence, red = "
        "missing). WNCAAB ratings and priors come from the pregame-sim job's daily women's refresh, not from a "
        "scheduled job of their own. Self-tune: the college margin model weight is declared in "
        "scripts/self_tune/tunables/college_basketball.json.") + "</p>")
