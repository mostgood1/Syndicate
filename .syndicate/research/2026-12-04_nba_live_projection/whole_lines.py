"""READ-ONLY (basketball owner, coordinator lead from soccer PR 232): how often are NBA / NCAAB live totals & spreads
priced at a WHOLE line, and how far does their edge_pp sit below the half lines' (push counted as a loss)?"""
import json, glob, os, collections, statistics as st
R = "/home/amyn/syndicate-prod/data"
for sport in ("nba", "ncaab"):
    files = sorted(glob.glob(f"{R}/{sport}_source/data/live_gameline_ledger/live_gameline_ledger_2026-1[12]-*.jsonl"))
    files = [f for f in files if f[-16:-6] >= "2026-11-21"]
    agg = collections.defaultdict(list); lines_seen = collections.defaultdict(set); games = collections.defaultdict(set)
    for f in files:
        for raw in open(f):
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if r.get("market") not in ("totals", "spreads"):
                continue
            try:
                line = float(r.get("line"))
            except (TypeError, ValueError):
                continue
            kind = "whole" if line.is_integer() else "half"
            seg = "full" if r.get("segment") in (None, "", "full", "game") else "seg"
            k = (r["market"], seg, kind)
            lines_seen[k].add((r.get("event_id"), r.get("segment"), line))
            games[k].add(r.get("event_id"))
            e = r.get("edge_pp")
            if e is not None and r.get("model_home_win_prob") is not None:
                # edge on the side the model favours is directional; both sides lose push mass, so look at |model side|:
                # the over/home edge and its mirror under/away edge = -edge. Push mass q shrinks BOTH sides, so
                # (p_over_model + p_under_model) = 1 - q. Only over/home is stored; report mean over/home edge.
                agg[k].append((float(e), r.get("priceable")))
    print(f"== {sport} ({len(files)} days from 11-21)")
    for k in sorted(lines_seen):
        v = agg.get(k, [])
        pv = [e for e, p in v if p]
        print(f"  {k[0]:7s} {k[1]:4s} {k[2]:5s} distinct lines {len(lines_seen[k]):6d} games {len(games[k]):4d} | priced rows {len(v):7d} "
              f"mean edge {st.mean(e for e, _ in v) if v else float('nan'):+.2f} | priceable {len(pv):6d} mean {st.mean(pv) if pv else float('nan'):+.2f}")
