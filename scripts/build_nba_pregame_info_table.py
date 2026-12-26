"""Join NBA tip times, referee assignments, injury-status changes and closing lines into one dated table per game.

Offline analysis tool, not a collector for the live app. Inputs (all produced by existing collectors, none are fetched here
except ESPN's public scoreboard, one request per date at a 2 s pause):
  --news-dir      local copy of the live app's news logs (nba/injuries/*.jsonl, nba/referees/*.jsonl)
  --lines-csv     nba_espn_closing_lines_2025_27.csv (event_id, close_total, home_spread_close)
Output: one row per final game, 2026-27 season to date, with the time of every pregame fact:
  tip_utc; ref_* from official.nba.com with ref_first_captured_at (+ whether the crew changed before tip);
  inj_* = replay of ESPN's injury change log up to tip: for each team the number of players listed Out / Day-To-Day at tip,
  and the time of the last status change before tip; lines are the ESPN closing numbers (final at tip).
A fact is only used if its captured_at is before tip_utc. Rows with no referee or no log coverage are kept and say so.

    ~/venv/bin/python scripts/build_nba_pregame_info_table.py --news-dir ~/news_prod --lines-csv LINES --out OUT.csv.gz
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}"
UA = "research-collector/1.0"


def norm_place(s: str) -> str:
    s = re.sub(r"[^a-z ]", "", str(s).lower().replace(".", ""))
    s = re.sub(r"\b(los angeles|la)\b", "la", s)
    return " ".join(s.split())


def fetch_scoreboard(days: list[date], pause: float) -> pd.DataFrame:
    rows = []
    for d in days:
        req = urllib.request.Request(SB.format(d=d.strftime("%Y%m%d")), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = json.load(r)
        for ev in payload.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            t = {c["homeAway"]: c for c in comp.get("competitors") or []}
            if "home" not in t or "away" not in t:
                continue
            rows.append({
                "event_id": str(ev["id"]), "tip_utc": ev.get("date"), "status": ((ev.get("status") or {}).get("type") or {}).get("name"),
                "home_abbr": t["home"]["team"].get("abbreviation"), "away_abbr": t["away"]["team"].get("abbreviation"),
                "home_name": t["home"]["team"].get("displayName"), "away_name": t["away"]["team"].get("displayName"),
                "home_loc": t["home"]["team"].get("location"), "away_loc": t["away"]["team"].get("location"),
                "home_score": t["home"].get("score"), "away_score": t["away"].get("score"),
            })
        time.sleep(pause)
    return pd.DataFrame(rows)


def read_jsonl(pattern: str) -> pd.DataFrame:
    rows = [json.loads(line) for f in sorted(glob.glob(pattern)) for line in open(f, encoding="utf-8") if line.strip()]
    return pd.DataFrame(rows)


def replay_injuries(inj: pd.DataFrame, team: str, tip: pd.Timestamp) -> tuple[int, int, str | None]:
    """Players listed Out / Day-To-Day for `team` at `tip`, replaying events captured before tip.

    ESPN's `athlete_id` in this log is the id of the injury RECORD, not of the player: a status update arrives as a `new` event
    for a fresh record id and a `cleared` event for the old one at the SAME instant. State is therefore kept per record id (a
    cleared event removes only its own record), and players are counted by distinct name. (Keying by name and applying the
    same-instant events in file order erased a player whose `cleared` followed his `new`; measured 2026-12-26: name-keyed lists
    caught 29% of rotation players who then did not play, record-keyed 87%.)
    """
    d = inj[(inj.team == team) & (inj.captured_at < tip)].sort_values("captured_at", kind="stable")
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
    vals = list(by_name.values())
    return vals.count("Out"), vals.count("Day-To-Day"), (last.strftime("%Y-%m-%dT%H:%M:%SZ") if last is not None else None)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--news-dir", required=True)
    ap.add_argument("--lines-csv", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--start", default="2026-10-20")
    ap.add_argument("--end", default=None)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    end = date.fromisoformat(a.end) if a.end else datetime.now(timezone.utc).date()
    days = [date.fromisoformat(a.start) + timedelta(days=i) for i in range((end - date.fromisoformat(a.start)).days + 1)]
    sb = fetch_scoreboard(days, a.pause)
    sb = sb[sb.status == "STATUS_FINAL"].copy()
    sb["tip"] = pd.to_datetime(sb.tip_utc, utc=True)
    inj = read_jsonl(f"{a.news_dir}/nba/injuries/*.jsonl")
    inj["captured_at"] = pd.to_datetime(inj.captured_at, utc=True)
    refs = read_jsonl(f"{a.news_dir}/nba/referees/*.jsonl")
    refs["captured_at"] = pd.to_datetime(refs.captured_at, utc=True)
    refs["away_p"] = refs.game.str.split(" @ ").str[0].map(norm_place)
    refs["home_p"] = refs.game.str.split(" @ ").str[1].map(norm_place)
    lines = pd.read_csv(a.lines_csv, dtype={"event_id": str})[["event_id", "close_total", "home_spread_close"]].drop_duplicates("event_id")
    out = []
    for r in sb.itertuples():
        hn, an = norm_place(r.home_name), norm_place(r.away_name)
        match = lambda df: df[df.home_p.map(hn.startswith) & df.away_p.map(an.startswith)]
        rr = match(refs[(refs.page_date_utc == r.tip.strftime("%Y-%m-%d")) & (refs.captured_at < r.tip)])
        if rr.empty:  # a late-night UTC tip belongs to the previous page date
            prev = (r.tip - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
            rr = match(refs[(refs.page_date_utc == prev) & (refs.captured_at < r.tip)])
        row = {"event_id": r.event_id, "date_utc": r.tip.strftime("%Y-%m-%d"), "tip_utc": r.tip_utc, "home": r.home_abbr, "away": r.away_abbr,
               "home_score": r.home_score, "away_score": r.away_score}
        if rr.empty:
            row.update(ref_crew_chief=None, ref_referee=None, ref_umpire=None, ref_first_captured_at=None, ref_changed_before_tip=None)
        else:
            first, last = rr.sort_values("captured_at").iloc[0], rr.sort_values("captured_at").iloc[-1]
            row.update(ref_crew_chief=last.crew_chief, ref_referee=last.referee, ref_umpire=last.umpire,
                       ref_first_captured_at=first.captured_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                       ref_changed_before_tip=int((first.crew_chief, first.referee, first.umpire) != (last.crew_chief, last.referee, last.umpire)))
        for side, team in (("home", r.home_name), ("away", r.away_name)):
            o, dd, last_t = replay_injuries(inj, team, r.tip)
            row[f"inj_{side}_out_at_tip"], row[f"inj_{side}_dtd_at_tip"], row[f"inj_{side}_last_change_before_tip"] = o, dd, last_t
        out.append(row)
    df = pd.DataFrame(out).merge(lines, on="event_id", how="left")
    df["knowable_when"] = "ref_* and inj_*: captured before tip_utc; close_total/home_spread_close: ESPN closing, final at tip; scores: post_game"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    n = len(df)
    print(f"games={n} with_referees={df.ref_referee.notna().sum()} with_closing_line={df.close_total.notna().sum()} "
          f"first_inj_event={inj.captured_at.min()} first_ref={refs.captured_at.min()} -> {a.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
