#!/usr/bin/env python3
"""Record what Ask already reads, with wall-clock times, for later tests (2026-12-28, coordinator). OFF by default; reads only files already on disk (no network, no odds API).

  1. IN-GAME TIMELINE: every ~30 s while an NFL game is in progress, one line per player from `<root>/scenario/live_box_nfl.json` (the box file Ask reads, written by
     write_live_box_nfl.py from ESPN's public summary): wall-clock time, ESPN game id, period, clock, both scores and his stat line. Append-only, gzip:
     `<root>/scenario/box_timeline/live_box_timeline_nfl_<UTC date>.jsonl.gz` (each sample is its own gzip member; `gzip -dc` / `gzip.open` read the whole file).
     A sample is written only when the box file's own `updated` changed since the last one, so it never records the same read twice.
  2. GAME-DAY INACTIVES: from `<root>/scenario/nfl_status.json` (rebuilt every ~20 min by its writer), one line each time a team's inactive list or a player's report status
     changes for a game kicking off within -1 h to +6 h, stamped with the time WE read it, the file's `built` time and ESPN's own feed timestamp:
     `<root>/scenario/box_timeline/inactives_nfl_<UTC date>.jsonl`. Its resolution is the status file's (about 20 minutes), said in every line (`resolution_min`).

Switch: `<root>/scenario/box_timeline.json {"on": true}`; absent or false = this script reads nothing and writes nothing. Nothing starts it by itself.
    python scripts/record_box_timeline.py --once            one pass
    python scripts/record_box_timeline.py --loop 30         until stopped (checks the switch every pass)
Record only. Betting change: no.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

STATS = ("att", "comp", "pass_yds", "pass_td", "ints", "car", "rush_yds", "rush_td", "rec", "rec_yds", "tgt", "rec_td")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def enabled(root: Path) -> bool:
    d = _read(root / "scenario" / "box_timeline.json")
    return bool(d and d.get("on"))


def sample_box(root: Path, state: dict, now: datetime | None = None) -> int:
    """Append one line per player for every game in progress. Returns lines written."""
    now = now or _now()
    box = _read(root / "scenario" / "live_box_nfl.json")
    if not box or box.get("updated") == state.get("box_updated"):
        return 0
    state["box_updated"] = box.get("updated")
    lines = []
    for eid, g in (box.get("games") or {}).items():
        if g.get("state") != "in" or g.get("final"):
            continue
        base = {"t": now.isoformat(timespec="seconds"), "box_updated": box.get("updated"), "event_id": eid, "period": g.get("period"), "clock_s": g.get("clock_seconds"),
                "home": g.get("home"), "away": g.get("away"), "home_pts": g.get("home_pts"), "away_pts": g.get("away_pts")}
        for p in g.get("players") or []:
            lines.append({**base, "name": p.get("name"), "team": p.get("team"), "side": p.get("side"), **{k: p[k] for k in STATS if p.get(k) is not None}})
    if not lines:
        return 0
    out = root / "scenario" / "box_timeline"
    out.mkdir(parents=True, exist_ok=True)
    blob = ("\n".join(json.dumps(x, separators=(",", ":")) for x in lines) + "\n").encode()
    with gzip.open(out / f"live_box_timeline_nfl_{now.strftime('%Y-%m-%d')}.jsonl.gz", "ab") as fh:
        fh.write(blob)
    return len(lines)


def _team_key(t: dict) -> dict:
    return {"inactives": t.get("inactives"), "players": {x.get("name"): [x.get("status"), x.get("espn"), x.get("nflverse"), bool(x.get("inactive"))] for x in t.get("injuries") or []}}


def sample_inactives(root: Path, state: dict, now: datetime | None = None) -> int:
    """Append a line per team whose inactive list or player statuses changed since the last read (games within -1 h..+6 h of kickoff)."""
    now = now or _now()
    p = root / "scenario" / "nfl_status.json"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return 0
    if mt == state.get("status_mtime"):
        return 0
    state["status_mtime"] = mt
    doc = _read(p)
    if not doc:
        return 0
    seen = state.setdefault("inactives_seen", {})
    lines = []
    for gname, g in (doc.get("games") or {}).items():
        try:
            ko = datetime.fromisoformat(str(g.get("kickoff_utc")).replace("Z", "+00:00"))
            ko = ko if ko.tzinfo else ko.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if not (ko - timedelta(hours=6) <= now <= ko + timedelta(hours=6)):
            continue
        for abbr, t in (g.get("teams") or {}).items():
            k = _team_key(t)
            sk = f"{g.get('event_id')}:{abbr}"
            if seen.get(sk) == k:
                continue
            first = sk not in seen
            seen[sk] = k
            lines.append({"t": now.isoformat(timespec="seconds"), "status_built": doc.get("built"), "espn_feed_ts": (doc.get("sources", {}).get("espn") or {}).get("feed_timestamp"),
                          "resolution_min": doc.get("refresh_minutes"), "event_id": g.get("event_id"), "game": gname, "kickoff_utc": g.get("kickoff_utc"), "team": abbr,
                          "announced": t.get("inactives") is not None, "inactives": t.get("inactives"), "inactives_source": t.get("inactives_source"), "first_read": first,
                          "players": [{"name": x.get("name"), "pos": x.get("pos"), "status": x.get("status"), "espn": x.get("espn"), "nflverse": x.get("nflverse"), "inactive": x.get("inactive"),
                                       "as_of": x.get("as_of")} for x in t.get("injuries") or []]})
    if not lines:
        return 0
    out = root / "scenario" / "box_timeline"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"inactives_nfl_{now.strftime('%Y-%m-%d')}.jsonl", "a", encoding="utf-8") as fh:
        fh.write("".join(json.dumps(x, separators=(",", ":")) + "\n" for x in lines))
    return len(lines)


def one_pass(root: Path, state: dict, now: datetime | None = None) -> tuple[int, int]:
    if not enabled(root):
        return 0, 0
    return sample_box(root, state, now), sample_inactives(root, state, now)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, default=0)
    a = ap.parse_args(argv)
    if a.root:
        os.environ["SYNDICATE_DATA_ROOT"] = a.root
    from syndicate.features.shared.refresh_state_store import data_root
    root = Path(a.root) if a.root else Path(data_root())
    state: dict = {}
    while True:
        try:
            n, m = one_pass(root, state)
            if n or m:
                print(f"BOX_TIMELINE {_now().isoformat(timespec='seconds')} player_lines={n} inactive_lines={m}", flush=True)
        except Exception as exc:  # noqa: BLE001 -- a bad read must not stop the recording
            print(f"BOX_TIMELINE_ERROR {type(exc).__name__}: {exc}", flush=True)
        if a.once or not a.loop:
            return 0
        time.sleep(max(5.0, a.loop))


if __name__ == "__main__":
    sys.exit(main())
