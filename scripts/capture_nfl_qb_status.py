"""Capture the NFL announced-vs-usual starting QB before kickoff (`SYNDICATE_NFL_QB_CHANGE_ADJ`). DEFAULT OFF.

Spec: `.syndicate/findings_2026-12-08_nfl_qb_change_prereg.md`; logic in `syndicate/features/nfl/qb_status.py`.
A fleet scheduled job (`nfl-qb-status`, every 30 min). INERT when the switch is off: no request is sent and
nothing is written. In `shadow` (and `on`, until its served path exists) it appends one capture per kickoff
date to `nfl_source/qb_status_<YYYY-MM-DD>.json` (US/Eastern kickoff date) for every game that has NOT kicked
off: the announced starter (ESPN depth chart, past any QB listed Out/Doubtful), the usual starter (nflverse pbp),
the flag per side, x, the engine's E0 (`margin_mean`) and E0_adj = E0 + 2.86 x. Record-only: nothing served or
bet reads it. print(..., flush=True) because role logs never received logger.info.

Exit codes: 0 ok or inert; 2 no pbp/roster (nothing written); 3 the scoreboard did not read.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.nfl import qb_status as Q  # noqa: E402
from syndicate.features.nfl import sources as S  # noqa: E402

EASTERN = ZoneInfo("America/New_York")


def _projection_lookup(season: int) -> dict[tuple[str, str], dict]:
    """(home, away) -> projection row + its week, over the target week and its neighbours (nflverse numbering)."""
    target = S.nfl_target_week(season) or 1
    out: dict[tuple[str, str], dict] = {}
    for week in (target - 1, target, target + 1):
        if week < 1:
            continue
        for key, row in Q.projection_margins(S.smartsim2_projection_path(season, week)).items():
            out[key] = {**row, "week": week}
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", type=int, default=None)
    parser.add_argument("--horizon-hours", type=float, default=96.0, help="Capture games kicking off within this.")
    parser.add_argument("--dry-run", action="store_true", help="Print the capture; write nothing.")
    args = parser.parse_args(argv)

    mode = Q.qb_change_mode()
    if mode == "off" and not args.dry_run:
        print(f"[nfl_qb_status] INERT {Q.ENV}=off (absent = off); no request sent", flush=True)
        return 0
    now = datetime.now(timezone.utc)
    season = args.season or S.latest_season()

    horizon = now + timedelta(hours=args.horizon_hours)
    # One scoreboard read per US/Eastern calendar day in the horizon (the range form returns HTTP 400).
    days, day = [], now.astimezone(EASTERN).date()
    while day <= horizon.astimezone(EASTERN).date():
        days.append(day)
        day += timedelta(days=1)
    scoreboard = {"events": []}
    seen: set[str] = set()
    for day in days:
        try:
            board = Q.fetch_json(f"{Q.ESPN_SITE}/scoreboard?dates={day:%Y%m%d}")
        except Exception as exc:  # noqa: BLE001
            print(f"[nfl_qb_status] SCOREBOARD_FAILED date={day} {type(exc).__name__}: {exc}", flush=True)
            return 3
        for event in board.get("events") or ():
            if str(event.get("id")) not in seen:
                seen.add(str(event.get("id")))
                scoreboard["events"].append(event)
    events = []
    for ev in Q.pregame_events(scoreboard):
        try:
            kickoff = datetime.fromisoformat(ev["kickoff"].replace("Z", "+00:00"))
        except ValueError:
            continue
        if now < kickoff <= horizon:  # never a game that has kicked off: no backfill
            events.append({**ev, "_kickoff": kickoff})
    if not events:
        print(f"[nfl_qb_status] NO_PREGAME_GAMES within {args.horizon_hours:g}h mode={mode}", flush=True)
        return 0

    pbp = S.nfl_pbp_path(season)
    roster = S._resolve_nfl_tracking_path(Path("tracking") / "nflverse" / "roster" / f"roster_{season}.csv")
    if not pbp.exists() or not roster.exists():
        print(f"[nfl_qb_status] MISSING_INPUT pbp={pbp.exists()} roster={roster.exists()}; nothing written", flush=True)
        return 2
    starters = Q.game_starters(Q.read_pbp_rows(pbp))
    gsis_to_espn = Q.roster_espn_ids(roster)
    proj = _projection_lookup(season)
    try:
        league_status = Q.league_injury_status(Q.fetch_json(f"{Q.ESPN_SITE}/injuries"))
    except Exception as exc:  # noqa: BLE001 - the depth chart's own statuses still apply
        print(f"[nfl_qb_status] INJURIES_FEED_FAILED {type(exc).__name__}: {exc}", flush=True)
        league_status = {}

    def depth_for(team_id: str) -> list[dict]:
        return Q.depth_chart_qbs(Q.fetch_json(f"{Q.ESPN_SITE}/teams/{team_id}/depthcharts"))

    by_date: dict[str, list[dict]] = {}
    for ev in events:
        by_date.setdefault(ev["_kickoff"].astimezone(EASTERN).date().isoformat(), []).append(ev)
    rc = 0
    for date_text, evs in sorted(by_date.items()):
        # Usual starter as of each game's own week (weeks < N), from its projection row.
        weeks = {(ev["home"], ev["away"]): (proj.get((ev["home"], ev["away"])) or {}).get("week") for ev in evs}
        captures = []
        for week in sorted({w for w in weeks.values() if w}, key=int) or [S.nfl_target_week(season) or 1]:
            usual = Q.usual_starters(starters, before_week=int(week))
            subset = [{k: v for k, v in ev.items() if k != "_kickoff"} for ev in evs
                      if (weeks[(ev["home"], ev["away"])] or week) == week]
            captures.append(Q.build_capture(events=subset, usual=usual, gsis_to_espn=gsis_to_espn,
                                            depth_for=depth_for, league_status=league_status,
                                            e0_for=proj, mode=mode, now=now))
        capture = captures[0]
        for extra in captures[1:]:
            capture["teams"].update(extra["teams"])
            capture["games"].extend(extra["games"])
        flagged = [g for g in capture["games"] if g["x"]]
        unknown = [g for g in capture["games"] if g["x"] is None]
        print(f"[nfl_qb_status] CAPTURE date={date_text} mode={mode} games={len(capture['games'])} "
              f"flagged={len(flagged)} unknown={len(unknown)} "
              + " ".join(f"{g['away']}@{g['home']}:x={g['x']}:e0={g['e0']}:adj={g['e0_adj']}" for g in flagged),
              flush=True)
        for team, t in sorted(capture["teams"].items()):
            if t["flag"] or t["flag"] is None:
                print(f"[nfl_qb_status] TEAM {team} flag={t['flag']} announced={(t['announced'] or {}).get('name')} "
                      f"usual={(t['usual'] or {}).get('name')} error={t['error']}", flush=True)
        if args.dry_run:
            continue
        path = S.data_path(f"qb_status_{date_text}.json")
        count = Q.append_capture(path, capture)
        print(f"[nfl_qb_status] WROTE {path} captures={count}", flush=True)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
