"""The one-line hook the cheat-sheet build calls to stamp the funnel gate on a sheet. DEFAULT OFF (switch file <data_root>/scenario/funnel_gate.json {"on": true}, read at each build; missing or unreadable = off), display only.

    from syndicate.features.shared.funnel_gate_wiring import stamp_sheet
    stamp_sheet(sheet, "nba", data_root)            # after the rows are built; returns stage counts, {} when off or nothing to do

Inputs it reads itself (nothing from the request path, nothing computed on request):
  NBA  sheet rows' `adv` (exp_min, history, dvp, ...), saved opening quotes  <root>/nba_source/data/raw/odds_nba_player_props_opening_<date>.csv
  NHL  sheet rows' `adv` + the daily defence-vs-position file <root>/nhl_source/data/processed/nhl_defense_vs_position_*_asof_*.json
  NFL  <root>/nfl_source/tracking odds opening files, <root>/nfl_source/fantasy/nfl_fantasy_usage_2026.json
Optional `extras_dir` (the daily "tonight" tables: share_<sport>.csv, ww_<sport>.csv, rest.csv, bg.csv, bp.csv): when it is absent or a table is
missing, that reason is a GAP (no fact, no stage), never a zero. Without the time-on-ice or snap-share table the NHL role reason and the NFL
steady-snap test cannot fire, so those sports simply show no Watch until the table is there.

Writes on each stamped row (over/under rows only): funnel_stage, funnel_reason, funnel_blocked, funnel_price_check, funnel_context, and after
all rows: funnel_same_bet (one play per player/market/side: the row at the better line carries `funnel_same_bet_primary: true`, the others
`funnel_same_bet_of: <primary key>`), funnel_linked (same player, other markets that are also at Watch or higher: "linked, do not stack")."""
from __future__ import annotations

import csv
import glob
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Mapping

from . import funnel_gate as fg
from . import sport_reason as sr

LOOKBACK_DAYS = 24


def _date(sheet: Mapping[str, Any]) -> str:
    from .game_time import slate_today
    return str(sheet.get("date") or slate_today().isoformat())      # the Central slate day, never UTC


def _extras(extras_dir: str | os.PathLike[str] | None, sport: str, data_root: str | os.PathLike[str]) -> dict[str, Any] | None:
    if not extras_dir or not os.path.isdir(extras_dir):
        return None
    t = sr.load_tonight_nhl(str(extras_dir)) if sport == "nhl" else sr.load_tonight(str(extras_dir), sport)
    if sport == "nhl" and not t.get("dvp"):
        t["dvp"] = _nhl_dvp(data_root)
    return t


def _nhl_dvp(data_root: str | os.PathLike[str]) -> dict[str, Any]:
    files = sorted(glob.glob(f"{data_root}/nhl_source/data/processed/nhl_defense_vs_position_*_asof_*.json"))
    try:
        return json.loads(Path(files[-1]).read_text(encoding="utf-8")) if files else {}
    except (OSError, ValueError):
        return {}


def _nba_lines(data_root: str | os.PathLike[str], date: str) -> dict[tuple[str, str], list[tuple[str, float]]]:
    day = datetime.strptime(date, "%Y-%m-%d")
    files = [f"{data_root}/nba_source/data/raw/odds_nba_player_props_opening_{(day - timedelta(days=k)).strftime('%Y-%m-%d')}.csv" for k in range(LOOKBACK_DAYS, -1, -1)]
    files = [f for f in files if os.path.exists(f)]
    return sr.nba_prop_lines("", files=files) if files else {}


def stamp_sheet(sheet: dict[str, Any], sport: str, data_root: str | os.PathLike[str], extras_dir: str | os.PathLike[str] | None = None) -> dict[str, int]:
    if not fg.enabled(data_root):
        return {}
    rows = [r for r in (sheet.get("rows") or []) if str(r.get("side") or "").lower() in ("over", "under")]
    if not rows:
        return {}
    date = _date(sheet)
    tonight = _extras(extras_dir, sport, data_root)
    reg = fg._registry()
    counts = {s: 0 for s in fg.STAGES}
    if sport == "nba":
        lines = _nba_lines(data_root, date)
        facts_for = lambda r: sr.nba_prop_reason(r, lines=lines.get((r.get("player"), r.get("market"))), today=date, tonight=tonight)["facts"]
        steady_for = fg.steady_nba
    elif sport == "nhl":
        facts_for = lambda r: sr.nhl_prop_reason(r, tonight=tonight)["facts"] if tonight else []
        steady_for = None
    elif sport == "nfl":
        hist = sr.nfl_line_history(data_root)
        games = sr.nfl_games_from_sheet(sheet)
        try:
            uidx = sr.nfl_usage_index(json.loads((Path(data_root) / "nfl_source" / "fantasy" / "nfl_fantasy_usage_2026.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            uidx = {}
        ev_name = {g.get("event_id"): g.get("matchup") for g in sheet.get("games") or []}
        snap = {(x["player"], x["team"]): x for x in (tonight or {}).get("snap_rows", [])}
        if tonight is None and extras_dir and os.path.exists(f"{extras_dir}/share_nfl.csv"):
            snap = {(x["player"], x["team"]): x for x in csv.DictReader(open(f"{extras_dir}/share_nfl.csv", newline=""))}
        elif tonight is not None:
            snap = {k: v for k, v in (tonight.get("share") or {}).items()}

        def facts_for(r):
            ev = games.get(r.get("event_id")) or {}
            under = ev.get("underdog") or {}
            ub = under.get(r.get("team_name"))
            if ub is None and under:
                ub = -max(under.values())
            h = sr.previous_lines(hist.get((str(r.get("player") or "").lower(), str(r.get("market") or "").lower())), ev_name.get(r.get("event_id")))
            return sr.nfl_prop_reason(r, game={"underdog_by": ub, "total": ev.get("total")}, line_history=h, usage=sr.nfl_usage_for(r, uidx) if uidx else None)["facts"]

        def steady_for(r):
            s = snap.get((r.get("player"), r.get("team")))
            try:
                return abs(float(s["snap_pct_l5"]) - float(s["snap_pct_season"])) <= fg.STEADY_SNAP if s else None
            except (KeyError, TypeError, ValueError):
                return None
    else:
        return {}
    for r in rows:
        out = fg.stage_for(r, sport, facts_for(r), steady=(steady_for(r) if steady_for else None), reg=reg)
        r.update(out)
        counts[out["funnel_stage"]] += 1
    link_plays(rows)
    return counts


def _better_line(a: Mapping[str, Any], b: Mapping[str, Any]) -> Mapping[str, Any]:
    """Of two lines on the same side: the easier one to win is the better line (higher for an under, lower for an over)."""
    la, lb = float(a["line"]), float(b["line"])
    under = str(a.get("side")).lower() == "under"
    return a if (la >= lb if under else la <= lb) else b


def link_plays(rows: list[dict[str, Any]]) -> None:
    """Display only. Rows at Watch or above: (1) the same bet at several lines shows once, at the better line; (2) one player's plays in
    different markets are marked linked so they are not stacked."""
    live = [r for r in rows if r.get("funnel_stage") in ("watch", "opportunity", "place")]
    by_bet: dict[tuple, list[dict[str, Any]]] = {}
    for r in live:
        by_bet.setdefault((r.get("player"), r.get("market"), str(r.get("side")).lower(), r.get("event_id")), []).append(r)
    for key, grp in by_bet.items():
        if len(grp) < 2:
            continue
        best = grp[0]
        for g in grp[1:]:
            best = _better_line(best, g)
        best["funnel_same_bet_primary"] = True
        best["funnel_same_bet_lines"] = sorted({float(g["line"]) for g in grp})
        for g in grp:
            if g is not best:
                g["funnel_same_bet_of"] = f"{best.get('player')}|{best.get('market')}|{best.get('side')}|{best.get('line')}"
    prim = [r for r in live if "funnel_same_bet_of" not in r]
    by_player: dict[tuple, list[dict[str, Any]]] = {}
    for r in prim:
        by_player.setdefault((r.get("player"), r.get("event_id")), []).append(r)
    for grp in by_player.values():
        markets = {r.get("market") for r in grp}
        if len(markets) < 2:
            continue
        for r in grp:
            r["funnel_linked"] = sorted(f"{g.get('market')} {g.get('side')} {g.get('line')}" for g in grp if g.get("market") != r.get("market"))
