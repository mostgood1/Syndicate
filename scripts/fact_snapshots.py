#!/usr/bin/env python3
"""Stage 1 of the known-before-the-game fact table: what every book was showing at fixed times before each game.

Reads the fleet's change-only quote log (``tracking/book_quotes/<date>.jsonl.gz``, copied read-only to a local folder) in date
order and, for every quote key (event, book, market, selection, player, line), keeps four readings:

  first   the earliest quote we saw
  t3h     the latest quote captured at or before 3 hours before the start
  t30m    the latest quote captured at or before 30 minutes before the start
  close   the latest quote captured at or before the start

"Captured" is the time OUR poll saw the price, never the book's own clock, so a snapshot only holds what we could have known then.
Each reading carries ``ts`` (when we captured it) and ``bu`` (the book's own update time) so the caller can report both ages.
Quotes captured after the start (live) are dropped. Writes ``<out>/snaps_<sport>/<slate>.csv.gz`` (slate = start time minus 12 h, as a
date, so a 7 pm Pacific game belongs to its own day).

The log is change-only: a price that has not moved keeps its old timestamp, so ``age`` means "since the price last changed", not
"since the book confirmed it". Player-prop alt ladders are thinned to lines within 2.5 stat units of each book's median; game lines are kept whole.

    ~/venv/bin/python scripts/fact_snapshots.py --sport nba --in-dir ~/bq/nba --out-dir ~/facts_work
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import statistics
import sys
from pathlib import Path

COLS = ["slate", "event_id", "commence", "home", "away", "kind", "book", "market", "selection", "player", "line",
        "first_ts", "first_bu", "first_price", "t3h_ts", "t3h_bu", "t3h_price", "t30m_ts", "t30m_bu", "t30m_price",
        "close_ts", "close_bu", "close_price"]
FMT = "%Y-%m-%dT%H:%M:%S"


def iso(t: dt.datetime) -> str:
    return t.strftime(FMT)


def slate_of(commence: str) -> str:
    t = dt.datetime.strptime(commence[:19], FMT) - dt.timedelta(hours=12)
    return t.strftime("%Y-%m-%d")


def thin(rows: list, kind: str, frac: float = 0.0) -> list:
    """keep lines near each (book, market, player)'s median so alt ladders do not dominate the file."""
    groups: dict = {}
    for r in rows:
        groups.setdefault((r[6], r[7], r[9]), []).append(r)
    out = []
    if kind == "game":  # home and away spreads have opposite signs, so a median over both is meaningless; game ladders are small anyway
        return rows
    for g in groups.values():
        lines = [r[10] for r in g if r[10] == r[10]]
        if not lines:
            out.extend(g)
            continue
        med = statistics.median(lines)
        tol = max(2.5, frac * abs(med))  # NFL yardage ladders step by 10, so they pass --prop-tol-frac 0.25
        out.extend(r for r in g if r[10] != r[10] or abs(r[10] - med) <= tol)
    return out


def flush(ev: dict, out_dir: Path, sport: str, frac: float = 0.0):
    meta = ev["meta"]
    rows = []
    for (kind, book, market, selection, player, line), s in ev["q"].items():
        f, a, b, c = s["first"], s["t3h"], s["t30m"], s["close"]
        rows.append([meta["slate"], meta["event_id"], meta["commence"], meta["home"], meta["away"], kind, book, market, selection, player, line,
                     f[0] if f else "", f[2] if f else "", f[1] if f else "", a[0] if a else "", a[2] if a else "", a[1] if a else "",
                     b[0] if b else "", b[2] if b else "", b[1] if b else "", c[0] if c else "", c[2] if c else "", c[1] if c else ""])
    kept = []
    for kind in ("game", "prop"):
        kept.extend(thin([r for r in rows if r[5] == kind], kind, frac))
    d = out_dir / f"snaps_{sport}"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{meta['slate']}.csv.gz"
    new = not p.exists()
    with gzip.open(p, "at", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(COLS)
        w.writerows(kept)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True)
    ap.add_argument("--in-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--from-date", default="2026-09-30")
    ap.add_argument("--prop-tol-frac", type=float, default=0.0)
    a = ap.parse_args()
    sd = a.out_dir / f"snaps_{a.sport}"
    if sd.exists():
        for p in sd.glob("*.csv.gz"):
            p.unlink()
    state: dict = {}
    done = 0
    files = sorted(a.in_dir.glob("20*.jsonl.gz"))
    for fp in files:
        fdate = fp.name[:10]
        if fdate < a.from_date:
            continue
        n = 0
        with gzip.open(fp, "rt", encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                kind = r.get("kind")
                if kind not in ("game", "prop") or r.get("segment") != "full":
                    continue
                price = r.get("price")
                if price is None or price != price:
                    continue
                eid, com = r["event_id"], r["commence_time"]
                ts = (r.get("captured_at") or "")[:19]
                if not ts or ts > com[:19]:
                    continue  # live or after the start: not knowable pregame
                ev = state.get(eid)
                if ev is None:
                    t0 = dt.datetime.strptime(com[:19], FMT)
                    ev = state[eid] = {"meta": {"slate": slate_of(com), "event_id": eid, "commence": com[:19], "home": r["home_team"], "away": r["away_team"]},
                                       "cut": {"t3h": iso(t0 - dt.timedelta(hours=3)), "t30m": iso(t0 - dt.timedelta(minutes=30)), "close": com[:19]}, "q": {}}
                line_v = r.get("line")
                line_v = float(line_v) if line_v is not None and line_v == line_v else float("nan")
                key = (kind, r["bookmaker"], r["market"], r["selection"], r.get("player_name") or "", line_v)
                s = ev["q"].get(key)
                if s is None:
                    s = ev["q"][key] = {"first": None, "t3h": None, "t30m": None, "close": None}
                rec = (ts, price, (r.get("book_updated_at") or "")[:19])
                if s["first"] is None or ts < s["first"][0]:
                    s["first"] = rec
                for name, cut in ev["cut"].items():
                    if ts <= cut and (s[name] is None or ts >= s[name][0]):
                        s[name] = rec
                n += 1
        for eid in [e for e, v in state.items() if v["meta"]["commence"][:10] < fdate]:
            flush(state.pop(eid), a.out_dir, a.sport, a.prop_tol_frac)
            done += 1
        print(f"[{fdate}] rows={n} active_events={len(state)} flushed={done}", flush=True)
    for eid in list(state):
        flush(state.pop(eid), a.out_dir, a.sport, a.prop_tol_frac)
        done += 1
    print(f"[ok] {a.sport} events={done} -> {sd}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
