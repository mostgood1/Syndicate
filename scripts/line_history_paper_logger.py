"""Forward paper log for the NBA line_history test (docs/ai_context/sport_reason_fitting_plan.md). Never places or changes anything.

Reads the live files READ-ONLY through `ssh syndicate-ro` (cat/grep only) and writes only to the dev paper folder.
Run it every 30 minutes on game days under the dev account:  python -I scripts/line_history_paper_logger.py
PRIMARY hypothesis (stated 2026-12-31, before any 2027-01-01 result): UNDERS where today's consensus line is well ABOVE his previous five
lines (moved at least max(0.5, 25% of their median)), his work steady. Everything else logged (overs, other direction) is secondary.
Proxy vs the fitted table: prior lines are the saved OPENING main lines per game (the table used 3 h consensus lines).
`steady` is NOT decided here: the live files carry no player minutes, so the grader joins |minutes_l5 - minutes_season| <= 1.0 from the
past-games fact table (both known before the game). Every line_history firing is logged; the grader marks the primary subset.
Only games starting at or after CLEAN_FROM are logged (the 2027-01-01 slate on). `--dry` prints and writes nothing.
Records (jsonl): kind first (first sighting) and t3h (first run with start - now <= 3 h), with best price and book, DraftKings and Fanatics
prices on the consensus line for the supported side. Percentages only in any report; no stakes."""
import csv, io, json, os, statistics, subprocess, sys
from datetime import datetime, timedelta, timezone

ROOT = "/home/mostgood/syndicate-prod/data"
RAW = f"{ROOT}/nba_source/data/raw"
OUT = os.path.expanduser("~/syndicate_private/paper")
LOG = f"{OUT}/line_history_nba_forward.jsonl"
CACHE = f"{OUT}/_cache"
LOOKBACK_DAYS = 24
LINE_MOVE = 0.25
CLEAN_FROM = "2027-01-01T12:00:00Z"


def ro(cmd):
    r = subprocess.run(["ssh", "syndicate-ro", cmd], capture_output=True, text=True, timeout=120)
    return r.stdout if r.returncode == 0 else ""


def rows_of(text):
    return list(csv.reader(io.StringIO(text)))


def main_line(recs):
    """recs: (book, point, over_price) for one player-market-event -> {book: line nearest even money}, then the consensus (median)."""
    best = {}
    for book, pt, px in recs:
        d = abs(abs(px) - 110) if px < 0 else abs(px - 100) + 10
        if book not in best or d < best[book][0]:
            best[book] = (d, pt)
    lines = [v[1] for v in best.values()]
    return float(statistics.median(lines)) if lines else None


def opening_history(today):
    """{(player, market): [(commence, line)...]} from the saved opening quotes of the last LOOKBACK_DAYS days (cached locally)."""
    os.makedirs(CACHE, exist_ok=True)
    per = {}
    for k in range(LOOKBACK_DAYS, -1, -1):
        day = (today - timedelta(days=k)).strftime("%Y-%m-%d")
        fn = f"{CACHE}/open_{day}.csv"
        if not os.path.exists(fn) or k <= 1:
            txt = ro(f"grep -h player_ {RAW}/odds_nba_player_props_opening_{day}.csv")
            if txt or not os.path.exists(fn):
                open(fn, "w").write(txt)
        for rec in rows_of(open(fn).read()):
            if len(rec) < 9 or rec[5] != "Over":
                continue
            ts, ev, start, book, mkt, _o, pl, pt, px = rec[:9]
            try:
                per.setdefault((pl, mkt, ev, start), {}).setdefault(ts[:13], []).append((book, float(pt), float(px)))
            except ValueError:
                continue
    out = {}
    for (pl, mkt, ev, start), snaps in per.items():
        first = snaps[min(snaps)]
        ln = main_line(first)
        if ln is not None:
            out.setdefault((pl, mkt), []).append((start, ln))
    for v in out.values():
        v.sort()
    return out


def current(today):
    """Latest quotes per (player, market, event) from today's and tomorrow's raw files for games starting in the next 36 h."""
    now = datetime.now(timezone.utc)
    cur = {}
    for k in (0, 1):
        day = (today + timedelta(days=k)).strftime("%Y-%m-%d")
        txt = ro(f"grep -h player_ {RAW}/odds_nba_player_props_{day}.csv")
        for rec in rows_of(txt):
            if len(rec) < 10:
                continue
            snap, ev, start, book, _bt, mkt, side, pl, pt, px = rec[:10]
            try:
                st = datetime.fromisoformat(start.replace("Z", "+00:00"))
                if not (now - timedelta(minutes=5) <= st <= now + timedelta(hours=36)):
                    continue
                cur.setdefault((pl, mkt, ev, start), {})[(book, side, float(pt))] = (snap, float(px))
            except ValueError:
                continue
    return cur


def snap_prices(books, line, side):
    """books: {(book, side, point): (snap, price)} for one group -> prices on the consensus line for the supported side."""
    px = {b: v[1] for (b, s, pt), v in books.items() if s == side and abs(pt - line) < 1e-9}
    if not px:
        return {}
    pay = lambda p: p / 100 if p > 0 else 100 / -p
    bb = max(px, key=lambda b: pay(px[b]))
    return {"best_price": px[bb], "best_book": bb, "draftkings": px.get("draftkings"), "fanatics": px.get("fanatics"), "books_on_line": len(px)}


def main():
    now = datetime.now(timezone.utc)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    done = {}
    if os.path.exists(LOG):
        for ln in open(LOG):
            r = json.loads(ln); done[(r["key"], r["reading"])] = True
    hist = opening_history(today)
    cur = current(today)
    new = []
    for (pl, mkt, ev, start), books in cur.items():
        over = [(b, pt, px) for (b, s, pt), (_sn, px) in books.items() if s == "Over"]
        line = main_line(over)
        prior = [ln for st, ln in hist.get((pl, mkt), []) if st[:10] < start[:10]][-5:]
        if line is None or len(prior) < 2:
            continue
        med = statistics.median(prior); big = max(0.5, LINE_MOVE * med)
        side = "over" if line <= med - big else "under" if line >= med + big else None
        if not side:
            continue
        if start < CLEAN_FROM:
            continue
        key = f"{ev}|{mkt}|{pl}"
        st = datetime.fromisoformat(start.replace("Z", "+00:00"))
        for reading in ("first", "t3h"):
            if (key, reading) in done:
                continue
            if reading == "t3h" and (st - now) > timedelta(hours=3):
                continue
            if reading == "t3h" and (st - now) < timedelta(minutes=0):
                continue
            rec = {"key": key, "reading": reading, "logged_at": now.isoformat(timespec="seconds"), "player": pl, "market": mkt, "start": start,
                   "side": side, "line": line, "prior_lines": prior, "prior_median": med, "steady": None,
                   "primary_if_steady": side == "under", "prices": snap_prices(books, line, "Over" if side == "over" else "Under")}
            new.append(rec)
    if "--dry" in sys.argv:
        print(f"dry: would log {len(new)}", json.dumps(new[:2]))
        return
    os.makedirs(OUT, exist_ok=True)
    with open(LOG, "a") as fh:
        for r in new:
            fh.write(json.dumps(r) + "\n")
    print(f"{now.isoformat(timespec='seconds')} groups {len(cur)} logged {len(new)} (unders {sum(r['primary_if_steady'] for r in new)})", flush=True)


if __name__ == "__main__":
    main()
