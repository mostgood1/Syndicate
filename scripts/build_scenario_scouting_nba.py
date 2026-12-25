#!/usr/bin/env python3
"""Per-day NBA scouting notes for the scenario page ("What's different tonight"). A separate step: it changes no betting worker.

Writes <data root>/scenario/scouting_nba.json (well under 1 MB; today's games only). The page's scouting block reads that file only.
Sources, each stamped with its own as-of in the note:
  - injury news: the live app's own log, <data root>/news/nba/injuries/<date>.jsonl (source_updated_at and captured_at kept)
  - minutes: ESPN box scores in --box (last-10 minutes vs the games a key teammate missed)
  - teammate with/without and coaching/rotation habits: the history files in --history (one-off build; as-of is shown on the note)
Every note says "not graded yet" unless a grade exists; no note recommends a bet. Usage:
  python scripts/build_scenario_scouting_nba.py --data-root <root> [--date YYYY-MM-DD]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.nba_live import _TRI  # noqa: E402

HOME = os.path.expanduser("~")
NOT_GRADED = "not graded yet"
MAX_NOTES = 5
STALE_DAYS = 14
OUT_STATUS = ("out", "doubtful")
SEVERITY = {"out": 0, "doubtful": 1, "questionable": 2, "day-to-day": 3, "probable": 4}
FIELDS = {  # coaching/rotation habit -> (label, unit format, higher means)
    "prior_starter_share_close": ("starters' share of minutes in close games", "{:.0%}"),
    "prior_starter_share_in_blowout": ("starters' share of minutes in blowouts", "{:.0%}"),
    "prior_rotation_len_10min": ("players who get 10+ minutes", "{:.1f}"),
    "prior_top_player_min": ("minutes for the busiest player", "{:.1f}"),
}


def nk(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name or "").lower().replace(".", ""))


def note(nid, kind, headline, claim, why, source, asof, sample=None, record=NOT_GRADED):
    return {"id": nid, "type": kind, "when": "pregame", "headline": headline, "claim": claim, "why": why, "record": record,
            "grade_a": None, "grade_b": None, "source": source, "asof": asof, "sample": sample}


def injuries_for(root: Path, date: str) -> tuple[dict[str, list[dict]], dict]:
    """Current status per player, rebuilt from the log of CHANGES: every day up to `date` read in order, the latest event per player kept
    (new, changed or cleared). Returns (team name -> players whose latest event is not 'cleared', meta with files read and last capture time)."""
    d = root / "news" / "nba" / "injuries"
    files = sorted(p for p in d.glob("*.jsonl") if p.stem <= date) if d.is_dir() else []
    latest: dict[str, dict] = {}
    last_capture = ""
    for p in files:
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            key = nk(r.get("athlete"))
            cap = str(r.get("captured_at") or "")
            last_capture = max(last_capture, cap)
            if key and (key not in latest or cap >= str(latest[key].get("captured_at"))):
                latest[key] = r
    out: dict[str, list[dict]] = {}
    cutoff = (datetime.fromisoformat(date) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%d")
    for r in latest.values():
        if r.get("event") == "cleared" or not r.get("status"):
            continue
        # a player listed as less than "out" whose last report is older than STALE_DAYS was most likely never cleared in the log: not shown
        if str(r.get("status")).lower() != "out" and str(r.get("source_updated_at") or r.get("captured_at") or "")[:10] < cutoff:
            continue
        out.setdefault(r.get("team") or "", []).append(r)
    return out, {"files": len(files), "last_capture": last_capture}


def log_is_fresh(meta: dict, now: datetime | None = None, max_hours: float = 36.0) -> bool:
    if not meta.get("files") or not meta.get("last_capture"):
        return False
    try:
        t = datetime.fromisoformat(str(meta["last_capture"]).replace("Z", "+00:00"))
    except ValueError:
        return False
    return ((now or datetime.now(timezone.utc)) - t).total_seconds() <= max_hours * 3600


def box_minutes(box_dir: str, asof: str) -> pd.DataFrame:
    """Per player-game minutes. Preferred source: the app's own stored lines (recon_props_<date>.csv in nba_source/data/processed; players the
    books list, no starter flag, so the five highest-minute players of each team-game count as starters). Fallback: ESPN box files."""
    recon = sorted(glob.glob(box_dir + "/recon_props_*.csv"))[-75:]
    if recon:
        b = pd.concat([pd.read_csv(f, usecols=["date", "game_id", "team_abbr", "player_id", "player_name", "min"]) for f in recon], ignore_index=True)
        b = b.rename(columns={"team_abbr": "team"})
        b = b[b.date < asof].copy()
        b["dnp"] = (b["min"].fillna(0) <= 0).astype(int)
        rk = b.groupby(["game_id", "team"])["min"].rank(method="first", ascending=False)
        b["starter"] = (rk <= 5).astype(int)
    else:
        parts = [pd.read_csv(f, usecols=["date", "game_id", "team", "player_id", "player_name", "starter", "min", "dnp"]) for f in sorted(glob.glob(box_dir + "/box_*.csv"))[-90:]]
        b = pd.concat(parts, ignore_index=True)
        b = b[b.date < asof].copy()
    b["key"] = b.player_name.map(nk)
    return b


def minutes_note(box: pd.DataFrame, tri: str, absent: list[dict], team_name: str):
    """Bench player with the most last-10 minutes, and what he got in the games a key absent teammate (15+ min) missed vs played."""
    if box.empty or not absent:
        return None
    tb = box[box.team == tri]
    played = tb[(tb.dnp == 0) & (tb["min"] > 0)]
    games = sorted(tb.game_id.unique(), key=lambda g: tb[tb.game_id == g].date.iloc[0])
    key_abs = None
    for a in absent:
        pl = played[played.key == nk(a.get("athlete"))].sort_values("date")
        l10 = pl["min"].tail(10).mean() if len(pl) >= 5 else 0
        if l10 >= 15 and (key_abs is None or l10 > key_abs[1]):
            key_abs = (a, l10, set(pl.game_id))
    if key_abs is None:
        return None
    a, l10_abs, had = key_abs
    missed = [g for g in games if g not in had]
    if len(missed) < 3:
        return None
    last10_games = set(games[-10:])
    best = None
    for key, pl in played.groupby("key"):
        if key == nk(a.get("athlete")) or pl.starter.tail(10).mean() >= 0.5 or len(pl) < 8:
            continue
        l10 = pl.sort_values("date")["min"].tail(10).mean()
        if best is None or l10 > best[1]:
            best = (pl, l10)
    if best is None:
        return None
    pl, l10 = best
    without = pl[pl.game_id.isin(missed)]["min"]; withx = pl[pl.game_id.isin(had)]["min"]
    if len(without) < 3 or len(withx) < 3:
        return None
    name = pl.player_name.iloc[-1]
    shift = round(float(without.mean() - withx.mean()), 1)
    return note(f"nba_minutes_{nk(name)}", "nba_minutes_shift", f"{name}: minutes up when {a['athlete']} is out" if shift > 0 else f"{name}: minutes down when {a['athlete']} is out",
                {"stat": f"{name} minutes", "value": round(float(without.mean()), 1), "shift": shift, "unit": "minutes vs when he plays"},
                f"{round(float(without.mean()),1)} min in {len(without)} games without {a['athlete']}, {round(float(withx.mean()),1)} min in {len(withx)} games with him (last 10: {round(float(l10),1)}).",
                "ESPN box scores", str(box.date.max()), sample={"without": int(len(without)), "with": int(len(withx))},
                record="not graded yet (the fitted minutes model beat last-10 by 20-28% but most of it is already in the line; this simple rule is not that model)")


def onoff_note(onoff: pd.DataFrame, tri: str, absent: list[dict], box: pd.DataFrame):
    if onoff.empty or box.empty:
        return None
    ids = {nk(r.player_name): str(r.player_id) for r in box[box.team == tri].drop_duplicates("player_id").itertuples()}
    cur = onoff[(onoff.team == tri) & (~onoff.is_final.astype(bool))]
    if cur.empty:
        return None
    snap = cur[cur.asof_team_games == cur.asof_team_games.max()]
    for a in sorted(absent, key=lambda r: SEVERITY.get(str(r.get("status")).lower(), 9)):
        mid = ids.get(nk(a.get("athlete")))
        if not mid:
            continue
        rows = snap[(snap.mate_id == mid) & (snap.min_without >= 100) & (snap.min_with >= 100)].copy()
        if rows.empty:
            continue
        r = rows.reindex(rows.pts36_diff_shrunk.abs().sort_values(ascending=False).index).iloc[0]
        pid = {v: k for k, v in ids.items()}.get(str(r.player_id))
        if pid is None:
            continue
        names = box[box.player_id.astype(str) == str(r.player_id)].player_name
        name = names.iloc[-1] if len(names) else "A teammate"
        d = round(float(-r.pts36_diff_shrunk), 1)     # shrunk diff is with minus without; we want without minus with
        return note(f"nba_onoff_{nk(name)}", "nba_teammate_onoff", f"{name}: {'+' if d >= 0 else ''}{d} points per 36 min without {a['athlete']}",
                    {"stat": f"{name} points per 36", "shift": d, "unit": "points per 36 min, shrunk"},
                    f"{round(float(r.min_without))} min without {a['athlete']}, {round(float(r.min_with))} min with him, after {int(r.asof_team_games)} team games.",
                    "history file, as of team game %d" % int(r.asof_team_games), None, sample={"min_with": round(float(r.min_with)), "min_without": round(float(r.min_without))})
    return None


def coaching_note(coach: pd.DataFrame, tri: str, team_name: str):
    cur = coach[coach.season == coach.season.max()]
    last = cur.sort_values("date").groupby("team").tail(1)
    row = last[last.team == tri]
    if row.empty or float(row.n_prior_games.iloc[0]) < 10:
        return None
    best = None
    for col, (label, fmt) in FIELDS.items():
        s = last[col].astype(float)
        if s.std() == 0 or pd.isna(row[col].iloc[0]):
            continue
        z = (float(row[col].iloc[0]) - s.mean()) / s.std()
        if best is None or abs(z) > abs(best[0]):
            best = (z, col, label, fmt, float(row[col].iloc[0]), float(s.mean()))
    if best is None or abs(best[0]) < 1.0:
        return None
    z, col, label, fmt, val, mean = best
    return note(f"nba_habit_{tri}_{col}", "nba_coaching_habit", f"{team_name}: {label} is {fmt.format(val)} (league {fmt.format(mean)})",
                {"stat": label, "value": round(val, 3), "unit": "team average over its games so far"},
                f"Over the team's last {int(row.n_prior_games.iloc[0])} games; {'higher' if z > 0 else 'lower'} than most teams ({abs(z):.1f} standard deviations).",
                "history file, as of " + str(row.date.iloc[0]), None, sample={"games": int(row.n_prior_games.iloc[0])})


def build(root: Path, date: str, games: list[dict], box_dir: str, hist: str) -> dict:
    inj, meta = injuries_for(root, date)
    fresh = log_is_fresh(meta)
    box = box_minutes(box_dir, date) if os.path.isdir(box_dir) else pd.DataFrame()
    print(f"games on {date}: " + "; ".join(f"{g['away']} @ {g['home']}" for g in games) + f"; injury log files {meta['files']}, last capture {meta['last_capture'] or 'none'}, fresh {fresh}", flush=True)
    coach = pd.read_csv(f"{hist}/coaching/nba_coaching_team_game.csv.gz", usecols=["team", "season", "date", "n_prior_games", *FIELDS])
    onoff = pd.read_csv(f"{hist}/coaching/nba_teammate_onoff.csv.gz", dtype={"player_id": str, "mate_id": str},
                        usecols=["season", "team", "asof_team_games", "is_final", "player_id", "mate_id", "min_with", "min_without", "pts36_diff_shrunk"])
    onoff = onoff[onoff.season == onoff.season.max()]
    out = {}
    for g in games:
        notes = []
        if not fresh:
            notes.append(note("nba_inj_unavailable", "nba_injury_news", "Injury news not available",
                              {"stat": "status", "value": "unknown"}, f"The app's injury log is missing or older than 36 hours (last capture {meta['last_capture'] or 'none'}); nobody should be assumed healthy.",
                              "the app's injury log", meta["last_capture"] or None))
        elif not any(str(r.get("status")).lower() in SEVERITY for n in (g["away"], g["home"]) for r in inj.get(n, [])):
            notes.append(note("nba_inj_none", "nba_injury_news", "No injuries listed for either team",
                              {"stat": "status", "value": "none listed"}, f"The app's injury log (last capture {meta['last_capture']}) lists nobody out or day-to-day for these two teams.",
                              "the app's injury log", meta["last_capture"]))
        for name in (g["away"], g["home"]):
            tri = _TRI.get(name)
            rows = sorted(inj.get(name, []), key=lambda r: SEVERITY.get(str(r.get("status")).lower(), 9))
            for r in [r for r in rows if str(r.get("status")).lower() in SEVERITY][:2]:
                notes.append(note(f"nba_inj_{nk(r['athlete'])}", "nba_injury_news", f"{r['athlete']} ({tri}) is {str(r['status']).lower()}" + (f" ({r['detail_type'].lower()})" if r.get("detail_type") else ""),
                                  {"stat": "status", "value": r["status"]}, (r.get("comment") or "") + f" Reported {r.get('source_updated_at') or 'n/a'}; our app saw it {r.get('captured_at')}.",
                                  "the app's injury log", r.get("captured_at")))
            absent = [r for r in rows if str(r.get("status")).lower() in OUT_STATUS]
            for fn in (lambda: minutes_note(box, tri, absent, name), lambda: onoff_note(onoff, tri, absent, box), lambda: coaching_note(coach, tri, name)):
                try:
                    n = fn()
                except Exception as exc:  # noqa: BLE001
                    print(f"SCOUT_NOTE_FAILED {type(exc).__name__}: {exc}", flush=True); n = None
                if n:
                    notes.append(n)
        order = {"nba_injury_news": 0, "nba_minutes_shift": 1, "nba_teammate_onoff": 2, "nba_coaching_habit": 3}
        out[g["event_id"]] = {"home": g["home"], "away": g["away"], "notes": sorted(notes, key=lambda n: order.get(n["type"], 9))[:MAX_NOTES]}
    return {"date": date, "built_at": datetime.now(timezone.utc).isoformat(), "games": out}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--date", default=datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d"))
    ap.add_argument("--box", default=None, help="folder with recon_props_<date>.csv (default <data root>/nba_source/data/processed) or ESPN box_<date>.csv")
    ap.add_argument("--history", default=HOME + "/nba_history")
    ap.add_argument("--snapshot", help="scenario board snapshot with today's games (default <root>/scenario/snapshot_nba.json)")
    a = ap.parse_args()
    root = Path(a.data_root)
    snap = json.loads(Path(a.snapshot or root / "scenario" / "snapshot_nba.json").read_text())
    games = [{"event_id": g["event_id"], "home": g["home"], "away": g["away"]} for g in snap.get("games", [])]
    box = a.box or str(root / "nba_source" / "data" / "processed")
    res = build(root, a.date, games, box, a.history)
    dest = root / "scenario"; dest.mkdir(parents=True, exist_ok=True)
    tmp = dest / "scouting_nba.json.tmp"; tmp.write_text(json.dumps(res, separators=(",", ":"))); tmp.replace(dest / "scouting_nba.json")
    print(f"wrote {dest/'scouting_nba.json'}: {len(games)} games, {sum(len(v['notes']) for v in res['games'].values())} notes, {tmp.parent.joinpath('scouting_nba.json').stat().st_size} bytes", flush=True)


if __name__ == "__main__":
    main()
