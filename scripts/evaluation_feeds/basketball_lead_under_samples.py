"""Full-game readings with a lead of 10+: the UNDER priced at 45 s, with or without a gap, per named book.

Usage: basketball_lead_under_samples.py WORKDIR -> WORKDIR/lead_samples.csv   (same inputs as the alert grader)
"""
from __future__ import annotations

import csv
import datetime as dt
import difflib
import glob
import importlib.util
import json
import os
import statistics as st
import sys
from collections import defaultdict

W = sys.argv[1] if len(sys.argv) > 1 else "."
_spec = importlib.util.spec_from_file_location("gapgrade", os.path.join(os.path.dirname(os.path.abspath(__file__)), "basketball_gap_alert_grade.py"))
sys.argv = ["x", W]
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)
HOLD_FROM = "2026-12-22"
BOOKS = ["betmgm", "betrivers", "draftkings", "fanduel", "bovada", "caesars", "fanatics", "espnbet", "hardrockbet"]
FIELDS = ["mid_over_ret", "mid_over_age", "sport", "date", "game", "x", "period", "pts", "lead", "ours", "mid", "gap", "final", "mid_ret", "mid_age", "mid_line", "line_med"] + \
         [f"{b}_{k}" for b in BOOKS for k in ("ret", "age")]


def run():
    out = []
    for sport in (os.environ.get("SPORTS", "ncaab,wncaab,nba").split(",")):
        qdata, qmeta = G.load_quotes(sport)
        ENTRY_TIMING = os.environ.get("ENTRY_TIMING", "captured")
        qdata_e = G.load_quotes(sport, ENTRY_TIMING, only={("totals", "full")})[0] if ENTRY_TIMING != "captured" else qdata
        by_day = defaultdict(list)
        for ev, (h, a, ct) in qmeta.items():
            by_day[dt.datetime.fromtimestamp(ct, dt.timezone.utc).strftime("%Y-%m-%d")].append((ev, G.norm(h) + "|" + G.norm(a)))
        ticks, names = defaultdict(list), {}
        for f in sorted(glob.glob(f"{W}/le/{sport}/*.jsonl")):
            for l in open(f):
                try:
                    r = json.loads(l)
                except ValueError:
                    continue
                if r.get("source") != "live_resim" or not r.get("state") or r.get("carried"):
                    continue
                ticks[r["event_id"]].append(r)
                names[r["event_id"]] = (r["home_name"], r["away_name"], r["date"])
        plen = 720.0 if sport == "nba" else 600.0 if sport == "wncaab" else 1200.0
        nper = 2 if sport == "ncaab" else 4
        for eid, tk in ticks.items():
            hn, an, date = names[eid]
            if sport == "wncaab" and date >= HOLD_FROM:
                continue
            if sport == "nba" and date < "2026-12-08":
                continue
            key, skey = G.norm(hn) + "|" + G.norm(an), G.norm(an) + "|" + G.norm(hn)
            d0 = dt.datetime.strptime(date, "%Y-%m-%d")
            cands = []
            for k in (-1, 0, 1):
                cands += by_day.get((d0 + dt.timedelta(days=k)).strftime("%Y-%m-%d"), [])
            sc = lambda c: max(difflib.SequenceMatcher(None, key, c[1]).ratio(), difflib.SequenceMatcher(None, skey, c[1]).ratio())
            best = max(cands, key=sc, default=None)
            if not best or sc(best) < 0.82:
                continue
            per_book = qdata[best[0]].get(("totals", "full"))
            res = G.seg_result(sport, eid, "full")
            if not per_book or res is None:
                continue
            final = res[0] + res[1]
            tk.sort(key=lambda r: r["observed_at"])
            for r in tk:
                s = r["state"]
                if s.get("scoreSource") == "pbp_lagging_header":
                    continue
                T = G.ep(r["observed_at"])
                if T - G.ep(r["as_of"]) > 90:
                    continue
                period, clock = s["period"], float(s["clockSeconds"])
                if period > nper:
                    continue
                lead = abs(s["homeScore"] - s["awayScore"])
                if lead < 10:
                    continue
                con = G.consensus(per_book, T, "totals")
                if len(con) < 3:
                    continue
                mid = st.median([v[0] for v in con.values()])
                T1 = T + 45.0
                con1 = G.consensus(qdata_e[best[0]].get(("totals", "full")) or per_book, T1, "totals")
                if len(con1) < 3:
                    continue
                elapsed = (period - 1) * plen + (plen - clock)
                med1 = st.median([v[0] for v in con1.values()])
                row = dict(sport=sport, date=date, game=eid, x=round((nper * plen - elapsed) / 60.0, 2), period=period,
                           pts=s["homeScore"] + s["awayScore"], lead=lead, ours=round(r["proj"]["total"], 2), mid=mid,
                           gap=round(r["proj"]["total"] - mid, 2), final=final, line_med=med1,
                           mid_ret="", mid_age="", mid_line="")

                def under_ret(line, price):
                    x = final - line
                    return None if x == 0 else round(G.am_ret(price, x < 0), 4)

                mb = min(con1, key=lambda b: abs(con1[b][0] - med1))
                ln, d, ts = con1[mb]
                rr = under_ret(ln, d["under"])
                if rr is not None:
                    row.update(mid_ret=rr, mid_age=round(T1 - ts), mid_line=ln)
                row["mid_over_ret"], row["mid_over_age"] = "", ""
                xo = final - con1[mb][0]
                if xo != 0:
                    row["mid_over_ret"], row["mid_over_age"] = round(G.am_ret(con1[mb][1]["over"], xo > 0), 4), round(T1 - con1[mb][2])
                for b in BOOKS:
                    row[f"{b}_ret"], row[f"{b}_age"] = "", ""
                    if b in con1:
                        ln, d, ts = con1[b]
                        rr = under_ret(ln, d["under"])
                        if rr is not None:
                            row[f"{b}_ret"], row[f"{b}_age"] = rr, round(T1 - ts)
                out.append(row)
    return out


if __name__ == "__main__":
    rows = run()
    with open(f"{W}/lead_samples.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "samples")
