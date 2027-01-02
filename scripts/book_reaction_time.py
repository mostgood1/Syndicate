"""How much of a score does each book's full-game total absorb, and how fast? (2-minute resolution; saved quotes and the live ledger only.)
usage: python -I scripts/book_reaction_time.py <sport> <date> <quotes.jsonl[.gz]> <ledger.jsonl[.gz]> <out.json>
Event = the score rose by 2 or more points between two consecutive ledger ticks of one game; t_seen = the later tick's recorded_at (when WE first saw
the new score; ticks are about 40 s apart, so the event lies up to 40 s earlier). The book's line is the last full-game 'over' total line whose own
book_updated_at is at or before a time (the quote log is change-only). L0 = the line at t_prev - 5 s. At horizon h after t_seen: dL = L(t_seen + h) - L0.
A fully updated book has dL about = points scored; a stale one has dL about 0. The clock also pulls a live total down over time, so the same dL is measured on
PLACEBO tick pairs with no score change (same horizon) and subtracted. pass-through(h) = (median dL over events - median dL over placebo) / median points."""
import gzip, json, sys, collections, bisect
from datetime import datetime, timezone
import numpy as np

BOOKS = ["fanatics", "betmgm", "draftkings", "fanduel"]
H = (0, 45, 120, 300)


def ts(s):
    d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def opn(p):
    return gzip.open(p, "rt") if str(p).endswith(".gz") else open(p)


def main(sport, date, qp, lp, out):
    lines = collections.defaultdict(list)
    for l in opn(qp):
        d = json.loads(l)
        if d.get("kind") != "game" or d.get("market") != "totals" or d.get("segment") != "full" or d.get("selection") != "over" or d.get("line") is None:
            continue
        b = d.get("bookmaker")
        if b in BOOKS and d.get("book_updated_at"):
            lines[(d["event_id"], b)].append((ts(d["book_updated_at"]), float(d["line"])))
    idx = {}
    for k, v in lines.items():
        v.sort(); idx[k] = ([t for t, _ in v], [ln for _, ln in v])

    def at(k, t):
        ts_, ls = idx[k]; i = bisect.bisect_right(ts_, t) - 1
        return ls[i] if i >= 0 else None

    games = collections.defaultdict(dict)
    for l in opn(lp):
        d = json.loads(l)
        if d.get("segment") == "full" and d.get("market") == "totals" and d.get("home_score") is not None and d.get("away_score") is not None:
            games[d["event_id"]][d["recorded_at"]] = (int(d["home_score"]), int(d["away_score"]))
    ev = {b: {h: [] for h in H} for b in BOOKS}; pl = {b: {h: [] for h in H} for b in BOOKS}; pts_all = []
    for e, ticks in games.items():
        seq = sorted((ts(t), s) for t, s in ticks.items())
        for (t0, s0), (t1, s1) in zip(seq, seq[1:]):
            pts = (s1[0] - s0[0]) + (s1[1] - s0[1])
            if t1 - t0 > 200 or (0 < pts < 2):
                continue
            for b in BOOKS:
                if (e, b) not in idx:
                    continue
                L0 = at((e, b), t0 - 5)
                if L0 is None:
                    continue
                tgt = ev if pts >= 2 else pl
                for h in H:
                    L = at((e, b), t1 + h)
                    if L is not None:
                        tgt[b][h].append(L - L0)
            if pts >= 2:
                pts_all.append(pts)
    mp = float(np.median(pts_all)) if pts_all else float("nan")
    res = {}
    for b in BOOKS:
        row = {}
        for h in H:
            e_, p_ = np.array(ev[b][h]), np.array(pl[b][h])
            row[h] = dict(n=len(e_), med_dL=float(np.median(e_)) if len(e_) else None, placebo_med_dL=float(np.median(p_)) if len(p_) else None)
            if len(e_) and len(p_):
                row[h]["pass_through"] = (np.median(e_) - np.median(p_)) / mp
        res[b] = row
    json.dump(dict(sport=sport, date=date, median_points=mp, result={b: {str(h): v for h, v in r.items()} for b, r in res.items()}, raw_event={b: {str(h): v for h, v in d.items()} for b, d in ev.items()}, raw_placebo={b: {str(h): v for h, v in d.items()} for b, d in pl.items()}), open(out, "w"))
    print(f"{sport} {date}: events {len(pts_all)}, median points {mp:g}")
    for b in BOOKS:
        print("  " + b.ljust(11) + "  ".join(f"+{h}s: n {res[b][h]['n']}, pass-through {res[b][h].get('pass_through', float('nan')):.2f}" for h in H))


if __name__ == "__main__":
    main(*sys.argv[1:6])
