"""Join NHL referees, linesmen, scratches (league feed log) and ESPN injury-status changes into one dated table per game.

Offline analysis tool. Inputs: the live app's news logs copied locally (nhl/gameinfo/*.jsonl from the league feed, nhl/injuries/*.jsonl from ESPN)
and ESPN's public NHL scoreboard (one request per date at a 2 s pause) for final scores and the ESPN event id.
Per game: first_seen_at of the officials/scratch record and how many minutes before the start that was; referees and linesmen as first seen and as
last seen before the start (and whether they changed); scratches per team at the last record before the start; injury status counts per team replayed
from the ESPN change log up to the start; final score. Only records captured before start_utc are used.
"""

from __future__ import annotations

import argparse
import glob
import json
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

SB = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates={d}"
UA = "research-collector/1.0"
ALIAS = {"UTAH": "UTA", "NJ": "NJD", "TB": "TBL", "LA": "LAK", "SJ": "SJS"}  # ESPN abbreviation -> league abbreviation


def read_jsonl(pattern: str) -> pd.DataFrame:
    return pd.DataFrame([json.loads(l) for f in sorted(glob.glob(pattern)) for l in open(f, encoding="utf-8") if l.strip()])


def fetch_scoreboard(days: list[date], pause: float) -> pd.DataFrame:
    rows = []
    for d in days:
        req = urllib.request.Request(SB.format(d=d.strftime("%Y%m%d")), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
        for ev in data.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            t = {c["homeAway"]: c for c in comp.get("competitors") or []}
            if len(t) < 2:
                continue
            ab = lambda s: ALIAS.get(t[s]["team"].get("abbreviation"), t[s]["team"].get("abbreviation"))
            rows.append({"espn_event_id": str(ev["id"]), "start_utc": ev.get("date"), "status": ((ev.get("status") or {}).get("type") or {}).get("name"),
                         "home": ab("home"), "away": ab("away"), "home_name": t["home"]["team"].get("displayName"), "away_name": t["away"]["team"].get("displayName"),
                         "home_score": t["home"].get("score"), "away_score": t["away"].get("score")})
        time.sleep(pause)
    return pd.DataFrame(rows)


def replay(inj: pd.DataFrame, team_name: str, start: pd.Timestamp) -> tuple[int, int, int, str | None]:
    """Status counts at `start`. State is kept per injury RECORD id (ESPN's `athlete_id` here is a record id: an update is a `new` event for a
    new record and a `cleared` event for the old one at the same instant); players are counted by distinct name."""
    d = inj[(inj.team == team_name) & (inj.captured_at < start)].sort_values("captured_at", kind="stable")
    records, last = {}, None
    for r in d.itertuples():
        if r.event == "cleared":
            records.pop(r.athlete_id, None)
        else:
            records[r.athlete_id] = (r.athlete, r.status)
        last = r.captured_at
    by_name = {}
    for name, status in records.values():
        by_name[name] = status
    v = list(by_name.values())
    return v.count("Out"), v.count("Day-To-Day"), v.count("Injured Reserve"), (last.strftime("%Y-%m-%dT%H:%M:%SZ") if last is not None else None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--news-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    gi = read_jsonl(f"{a.news_dir}/nhl/gameinfo/*.jsonl")
    gi["captured_at"] = pd.to_datetime(gi.captured_at, utc=True)
    gi["start"] = pd.to_datetime(gi.start_utc, utc=True)
    inj = read_jsonl(f"{a.news_dir}/nhl/injuries/*.jsonl")
    inj["captured_at"] = pd.to_datetime(inj.captured_at, utc=True)
    days = sorted({(s - timedelta(hours=6)).date() for s in gi.start})
    sb = fetch_scoreboard(days, a.pause)
    sb["key"] = pd.to_datetime(sb.start_utc, utc=True).dt.strftime("%Y-%m-%d") + sb.home + sb.away
    rows = []
    for gid, g in gi.groupby("game_id"):
        start = g.start.iloc[0]
        before = g[g.captured_at < start].sort_values("captured_at")
        if before.empty:
            continue
        first, last = before.iloc[0], before.iloc[-1]
        key = start.strftime("%Y-%m-%d") + first.home + first.away
        m = sb[sb.key == key]
        if m.empty:  # a late-night UTC start belongs to the previous ESPN date
            m = sb[sb.key == (start - pd.Timedelta(days=1)).strftime("%Y-%m-%d") + first.home + first.away]
        row = {"nhl_game_id": gid, "start_utc": first.start_utc, "home": first.home, "away": first.away,
               "first_seen_at": first.captured_at.strftime("%Y-%m-%dT%H:%M:%SZ"), "minutes_first_seen_before_start": round((start - first.captured_at).total_seconds() / 60, 1),
               "last_seen_before_start_at": last.captured_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
               "referees_first": ";".join(first.referees or []), "referees_last": ";".join(last.referees or []),
               "linesmen_last": ";".join(last.linesmen or []),
               "officials_changed": int((first.referees, first.linesmen) != (last.referees, last.linesmen)),
               "home_scratches_n": len(last.home_scratches or []), "away_scratches_n": len(last.away_scratches or []),
               "home_scratches": ";".join(x["name"] for x in (last.home_scratches or [])), "away_scratches": ";".join(x["name"] for x in (last.away_scratches or [])),
               "records_before_start": len(before)}
        if m.empty:
            row.update(espn_event_id=None, home_score=None, away_score=None)
        else:
            e = m.iloc[0]
            row.update(espn_event_id=e.espn_event_id, home_score=e.home_score, away_score=e.away_score)
            for side, nm in (("home", e.home_name), ("away", e.away_name)):
                o, dd, ir, lt = replay(inj, nm, start)
                row[f"inj_{side}_out_at_start"], row[f"inj_{side}_dtd_at_start"], row[f"inj_{side}_ir_at_start"], row[f"inj_{side}_last_change_before_start"] = o, dd, ir, lt
        rows.append(row)
    df = pd.DataFrame(rows)
    df["knowable_when"] = "officials/scratches/inj_*: captured before start_utc (first_seen_at says when); scores post_game"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    print(f"games={len(df)} with_score={df.home_score.notna().sum()} with_referees={(df.referees_last != '').sum()} "
          f"median_min_first_seen={df.minutes_first_seen_before_start.median()} officials_changed={df.officials_changed.sum()} -> {a.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
