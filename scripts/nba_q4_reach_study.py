"""How often does a starter who needs a few points after three quarters get them in the fourth, by team lead.

Reads recorded play-by-play (one JSON event per line, games back to back, `seq` restarting at 0) from stdin
and writes one row per starter-game to --out (csv). Play-by-play only; no network. Rebuild the on-court set from the
substitutions: a player whose first substitution is OUT was on the floor at the tip.
Usage: zcat <game>.jsonl.gz ... | python scripts/nba_q4_reach_study.py --out rows.csv
"""
import argparse, csv, json, sys


def games(stream):
    cur = []
    for line in stream:
        line = line.strip()
        if not line:
            continue
        e = json.loads(line)
        if e.get("seq") == 0 and cur:
            yield cur
            cur = []
        cur.append(e)
    if cur:
        yield cur


def rows_for(evts):
    first = {}      # player -> 'in' | 'out' | 'seen'
    for e in evts:
        for p in e.get("sub_out") or []:
            first.setdefault(p, "out")
        for p in e.get("sub_in") or []:
            first.setdefault(p, "in")
    start = {p for p, v in first.items() if v == "out"}
    # a starter who never subbed shows only as an actor: count first actor appearances in period 1 before any sub of his
    for e in evts:
        if e.get("period") != 1:
            continue
        for p in e.get("players") or []:
            if p not in first and e.get("kind") != "substitution":
                first[p] = "seen"
    start |= {p for p, v in first.items() if v == "seen"}
    side_of, pts3, pts4, ptsq = {}, {}, {}, {}
    on = set(start)
    t13 = {p: 0.0 for p in start}
    sec13 = {}
    t_on = {}
    sec4 = {}
    last_t = {}
    q3_end = None
    q4_open = False
    for e in evts:
        per = e.get("period") or 0
        el = e.get("elapsed") or 0.0
        if per >= 4 and not q4_open:
            q4_open = True
            for p, t in list(t13.items()):
                sec13[p] = sec13.get(p, 0.0) + max(0.0, 36 * 60.0 - t)
            t13.clear()
            q4_start = 36 * 60.0
            t_on = {p: q4_start for p in on}
            q3_end = on.copy()
            q3_lead = None
        if e.get("kind") == "substitution":
            for p in e.get("sub_out") or []:
                if per <= 3 and p in t13:
                    sec13[p] = sec13.get(p, 0.0) + max(0.0, el - t13.pop(p))
                if q4_open and per == 4 and p in t_on:
                    sec4[p] = sec4.get(p, 0.0) + max(0.0, el - t_on.pop(p))
                on.discard(p)
            for p in e.get("sub_in") or []:
                on.add(p)
                if per <= 3:
                    t13[p] = el
                if q4_open and per == 4:
                    t_on[p] = el
        pts = e.get("points") or 0
        if pts and e.get("players"):
            who = e["players"][0]
            if e.get("side") in ("home", "away"):
                side_of[who] = e["side"]
            if per <= 3:
                pts3[who] = pts3.get(who, 0) + pts
            elif per == 4:
                pts4[who] = pts4.get(who, 0) + pts
        if per <= 3:
            last3 = (e.get("home_score"), e.get("away_score"))
    if not q4_open:
        return []
    end4 = [e for e in evts if e.get("period") == 4]
    if not end4:
        return []
    end_el = max((e.get("elapsed") or 0.0) for e in end4)
    for p, t in t_on.items():
        sec4[p] = sec4.get(p, 0.0) + max(0.0, end_el - t)
    lead_h = (last3[0] or 0) - (last3[1] or 0)
    out = []
    for p in sorted(start | (q3_end or set())):
        s = side_of.get(p)
        if s is None:
            continue
        lead = lead_h if s == "home" else -lead_h
        out.append({"player": p, "side": s, "lead_q3": lead, "pts_q3": pts3.get(p, 0), "pts_q4": pts4.get(p, 0), "q4_min": round(sec4.get(p, 0.0) / 60, 2),
                    "q13_min": round(sec13.get(p, 0.0) / 60, 2), "starter": int(p in start), "on_q4_start": int(p in (q3_end or ()))})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n = 0
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["game", "player", "side", "lead_q3", "pts_q3", "pts_q4", "q4_min", "q13_min", "starter", "on_q4_start"], extrasaction="ignore")
        w.writeheader()
        for g, evts in enumerate(games(sys.stdin)):
            for r in rows_for(evts):
                r["game"] = g
                w.writerow(r)
                n += 1
    print("rows", n, file=sys.stderr)


if __name__ == "__main__":
    main()
