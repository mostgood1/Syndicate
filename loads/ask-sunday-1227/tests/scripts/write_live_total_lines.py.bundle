#!/usr/bin/env python3
"""Write the small file the Ask conversation reads for LIVE first-half and game total lines: one line per segment per game, from the books Amyn uses first.

Reads (never writes) the fleet's per-book quote log   <data root>/nfl_source/tracking/book_quotes/<date>.jsonl   (only its last few MB)
and the live box file   <data root>/scenario/live_box_nfl.json   (score and possession), and writes ONE small file atomically:
    <data root>/scenario/live_total_lines.json = {"updated", "games": {event_id: {"h1": {...}, "g": {...}}}, "seen": {event_id: {"sig", "since"}}}
No network, no book is called. Run it where the data root is writable, every 20-30 s while a game is on (nothing starts it by itself):
    python scripts/write_live_total_lines.py --once | --loop 20

LIVE RULE: a suspended book keeps its old line in the log, so a line counts as live only if the book updated it AFTER the score or the possession last changed
(`seen[event].since` = when this writer first saw the current score + possession). A segment with no such book is written with fresh=false and the reason, and
the chat will not centre on it. Preferred books: fanatics, draftkings; otherwise the median over any books that qualify. Each entry carries the book, its own
update time (`at`) and the over and under prices at that line.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PREFER = ("fanatics", "draftkings")
SEG = {"h1": "h1", "full": "g"}
TAIL_BYTES = 6_000_000      # about 45 minutes of a 3-game night; a book that has not updated inside the window cannot be live anyway
FIRST_SIGHT_S = 180.0


def _ts(s) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def tail_records(path: Path, nbytes: int = TAIL_BYTES) -> list[dict]:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            raw = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return []
    out = []
    for line in raw[1:] if size > nbytes else raw:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def lines_from_quotes(records: list[dict], box_games: dict, prev_seen: dict, now: float, abbr_of) -> tuple[dict, dict]:
    """Pure function. box_games: {event_id: {home, away, home_pts, away_pts, situation}}. Returns (games, seen)."""
    seen: dict = {}
    for eid, g in box_games.items():
        sig = f"{g.get('home_pts')}-{g.get('away_pts')}-{(g.get('situation') or {}).get('poss')}"
        old = (prev_seen or {}).get(eid) or {}
        # first sight of a game: the writer cannot know when the score or possession last changed, so a line updated within the last FIRST_SIGHT_S seconds counts as live
        seen[eid] = {"sig": sig, "since": old.get("since") if old.get("sig") == sig and old.get("since") else (now if old else now - FIRST_SIGHT_S)}
    by_home = {abbr_of(g.get("home")): eid for eid, g in box_games.items()}
    # latest quote per (event, segment, book, selection)
    last: dict = {}
    for r in records:
        if r.get("kind") != "game" or r.get("market") != "totals" or r.get("segment") not in SEG or r.get("line") is None or r.get("price") is None:
            continue
        if r.get("selection") not in ("over", "under"):
            continue
        eid = by_home.get(abbr_of(r.get("home_team")))
        if not eid:
            continue
        try:
            upd = _ts(r["book_updated_at"])
        except (KeyError, ValueError):
            continue
        k = (eid, SEG[r["segment"]], str(r["bookmaker"]).lower(), r["selection"])
        if k not in last or upd >= last[k][0]:
            last[k] = (upd, float(r["line"]), r["price"])
    games: dict = {}
    for (eid, seg, book, sel), (upd, line, price) in last.items():
        b = games.setdefault(eid, {}).setdefault(seg, {}).setdefault(book, {"book": book})
        b[sel] = price
        if "at" not in b or upd > b["at"]:
            b["at"], b["line"] = upd, line
    out: dict = {}
    for eid, segs in games.items():
        since = seen[eid]["since"]
        for seg, books in segs.items():
            rows = [b for b in books.values() if "line" in b]
            live = [b for b in rows if b["at"] >= since]
            pick = next((b for p in PREFER for b in live if b["book"] == p), None)
            entry = {"books": [{"book": b["book"], "line": b["line"], "over": b.get("over"), "under": b.get("under"), "at": datetime.fromtimestamp(b["at"], timezone.utc).isoformat(timespec="seconds"),
                                "live": b["at"] >= since} for b in rows], "since": datetime.fromtimestamp(since, timezone.utc).isoformat(timespec="seconds")}
            if pick:
                entry.update(fresh=True, book=pick["book"], line=pick["line"], over=pick.get("over"), under=pick.get("under"), at=datetime.fromtimestamp(pick["at"], timezone.utc).isoformat(timespec="seconds"))
            elif len(live) >= 3:
                import statistics
                med = statistics.median(b["line"] for b in live)
                near = [b for b in live if b["line"] == med and b.get("over") is not None and b.get("under") is not None]
                ref = near[0] if near else live[0]
                entry.update(fresh=True, book="median of %d books" % len(live), line=med, over=ref.get("over"), under=ref.get("under"), at=datetime.fromtimestamp(max(b["at"] for b in live), timezone.utc).isoformat(timespec="seconds"))
            else:
                entry.update(fresh=False, why="no preferred book (Fanatics, DraftKings) and fewer than 3 others have updated since the score or possession last changed")
            out.setdefault(eid, {})[seg] = entry
    return out, seen


PROP_STAT = {"Receptions": "rec", "Receiving Yards": "rec_yds", "Rushing Yards": "rush_yds", "Rushing Attempts": "car", "Passing Yards": "pass_yds", "Passing Attempts": "att", "Passing Completions": "comp"}
PROP_AGE_MAX_S = 1800.0      # a prop row older than this is left out: rows are written only on a change, and there is no suspended flag


def props_from_quotes(records: list[dict], box_games: dict, now: float, abbr_of) -> dict:
    """Pure function. Latest price per (event, player, stat, line, selection, book) from the quote log, for the games in `box_games`.
    {event_id: {"<player>|<stat>": [{"line", "over": [{"book","price","at"}], "under": [...]}]}}. The age is the BOOK's own update time (book_updated_at)."""
    by_home = {abbr_of(g.get("home")): eid for eid, g in box_games.items()}
    last: dict = {}
    for r in records:
        stat = PROP_STAT.get(r.get("market")) if r.get("kind") == "prop" and r.get("segment") == "full" else None
        if not stat or r.get("selection") not in ("over", "under") or r.get("line") is None or r.get("price") is None or not r.get("player_name"):
            continue
        eid = by_home.get(abbr_of(r.get("home_team")))
        if not eid:
            continue
        try:
            upd = _ts(r["book_updated_at"])
        except (KeyError, ValueError):
            continue
        if now - upd > PROP_AGE_MAX_S:
            continue
        k = (eid, str(r["player_name"]), stat, float(r["line"]), r["selection"], str(r["bookmaker"]).lower())
        if k not in last or upd >= last[k][0]:
            last[k] = (upd, r["price"])
    out: dict = {}
    for (eid, name, stat, line, sel, book), (upd, price) in last.items():
        lines = out.setdefault(eid, {}).setdefault(f"{name}|{stat}", {})
        row = lines.setdefault(line, {"line": line, "over": [], "under": []})
        row[sel].append({"book": book, "price": price, "at": datetime.fromtimestamp(upd, timezone.utc).isoformat(timespec="seconds")})
    return {eid: {k: sorted(v.values(), key=lambda r: r["line"]) for k, v in d.items()} for eid, d in out.items()}


def quote_files(qdir: Path, now: datetime) -> list[Path]:
    """The log is named by GAME date (US Eastern), not by when it was written. Today's file, and the day before for games that started late or run past midnight."""
    from zoneinfo import ZoneInfo
    et = now.astimezone(ZoneInfo("America/New_York"))
    names = [(et.date() - timedelta(days=k)).isoformat() for k in (1, 0)]
    return [qdir / f"{n}.jsonl" for n in names if (qdir / f"{n}.jsonl").exists()]


def one_pass(root: Path) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from syndicate.features.scenario.teams import nfl_abbr_for
    box = {}
    try:
        box = json.loads((root / "scenario" / "live_box_nfl.json").read_text(encoding="utf-8")).get("games") or {}
    except (OSError, ValueError):
        pass
    box = {k: v for k, v in box.items() if v.get("state") == "in"}
    out_path = root / "scenario" / "live_total_lines.json"
    prev = {}
    try:
        prev = json.loads(out_path.read_text(encoding="utf-8")).get("seen") or {}
    except (OSError, ValueError):
        pass
    qdir = root / "nfl_source" / "tracking" / "book_quotes"
    files = quote_files(qdir, datetime.now(timezone.utc))
    recs: list[dict] = []
    for f in files:
        recs += tail_records(f)
    games, seen = lines_from_quotes(recs, box, prev, time.time(), lambda n: nfl_abbr_for(n) if n else None)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")
    # entries carry `at` so the web can compute the age itself; add the top-level `at` the web reads as the entry's own time
    props = props_from_quotes(recs, box, time.time(), lambda n: nfl_abbr_for(n) if n else None)
    doc = {"updated": now_iso, "source": "fleet book_quotes log + live box", "games": games, "seen": seen, "props": props}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out_path)
    return len(games)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0)
    a = ap.parse_args()
    if a.root:
        root = Path(a.root)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    while True:
        n = one_pass(root)
        print(f"live total lines for {n} game(s)", flush=True)
        if a.once or not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    sys.exit(main())
