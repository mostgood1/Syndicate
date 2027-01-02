"""MEN'S FULL-GAME variant with per-book entries (Fanatics, DraftKings, ...) for the start-gap discount check: every live reading, the bet side by the sign of the gap, each named book's own line and price 45 s later.
Original docstring: Build the minute-by-minute sample table for the gap study (totals only, every live reading).

Usage: basketball_minute_samples.py WORKDIR   (needs WORKDIR/{q,le,espn_finals.json}, as the alert grader)
Writes WORKDIR/minute_samples.csv. Rules are frozen in .syndicate/prereg_2026-12-31_minute_by_minute_gap.md.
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
_spec = importlib.util.spec_from_file_location(
    "gapgrade", os.path.join(os.path.dirname(os.path.abspath(__file__)), "basketball_gap_alert_grade.py"))
sys.argv = ["x", W]
G = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(G)

SEGS = {"ncaab": ["full"]}
BOOKS = ["fanatics", "draftkings", "betmgm", "betrivers", "fanduel", "caesars", "bovada"]
HOLD_FROM = "2026-12-22"
NBA_FROM = "2026-12-08"
FIELDS = ["sport", "date", "game", "seg", "x", "reading_age", "ours", "mid", "nbooks", "gap", "final", "lead", "pace",
          "side", "won", "entry_line", "entry_price", "entry_age", "ret"] + [f"{b}_{k}" for b in BOOKS for k in ("line", "price", "age", "ret")]


def run():
    out = []
    for sport in ("ncaab",):
        qdata, qmeta = G.load_quotes(sport)
        ENTRY_TIMING = os.environ.get("ENTRY_TIMING", "captured")     # "bua" = entry prices as the book showed them
        qdata_e = G.load_quotes(sport, ENTRY_TIMING, only={("totals", g) for g in SEGS[sport]})[0] if ENTRY_TIMING != "captured" else qdata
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
            key, skey = G.norm(hn) + "|" + G.norm(an), G.norm(an) + "|" + G.norm(hn)
            d0 = dt.datetime.strptime(date, "%Y-%m-%d")
            cands = []
            for k in (-1, 0, 1):
                cands += by_day.get((d0 + dt.timedelta(days=k)).strftime("%Y-%m-%d"), [])
            sc = lambda c: max(difflib.SequenceMatcher(None, key, c[1]).ratio(), difflib.SequenceMatcher(None, skey, c[1]).ratio())
            best = max(cands, key=sc, default=None)
            if not best or sc(best) < 0.82:
                continue
            qev = qdata[best[0]]
            qev_e = qdata_e[best[0]]
            tk.sort(key=lambda r: r["observed_at"])
            for r in tk:
                s = r["state"]
                if s.get("scoreSource") == "pbp_lagging_header":
                    continue
                T = G.ep(r["observed_at"])
                rage = T - G.ep(r["as_of"])
                if rage > 90:
                    continue
                period, clock = s["period"], float(s["clockSeconds"])
                if period > nper:
                    continue
                elapsed = (period - 1) * plen + (plen - clock)
                pts = s["homeScore"] + s["awayScore"]
                lead = abs(s["homeScore"] - s["awayScore"])
                fullmid = None
                for seg in SEGS[sport]:
                    sg = r["segments"].get(seg) if seg != "full" else {"total_mean": r["proj"]["total"], "settled": False}
                    if not sg or sg.get("settled") or sg.get("total_mean") is None:
                        continue
                    per_book = qev.get(("totals", seg))
                    if not per_book:
                        continue
                    con = G.consensus(per_book, T, "totals")
                    if len(con) < 3:
                        continue
                    mid = st.median([v[0] for v in con.values()])
                    if seg == "full":
                        fullmid = mid
                    lo_, hi_ = {"full": (0, nper * plen), "h1": (0, nper * plen / 2), "h2": (nper * plen / 2, nper * plen)}.get(seg) or (
                        (int(seg[1]) - 1) * plen, int(seg[1]) * plen)
                    left = hi_ - elapsed
                    if left < 0 or left > hi_ - lo_:
                        continue
                    ours = sg["total_mean"]
                    res = G.seg_result(sport, eid, seg)
                    if res is None:
                        continue
                    final = res[0] + res[1]
                    gap = ours - mid
                    side = "over" if gap > 0 else "under"
                    if final == mid:
                        won = ""
                    else:
                        won = int((final > mid) == (side == "over"))
                    fm = fullmid if fullmid else None
                    pace = round(pts / (fm * elapsed / (nper * plen)), 3) if fm and elapsed > 120 else ""
                    row = dict(sport=sport, date=date, game=eid, seg=seg, x=round(left / 60.0, 2), reading_age=round(rage),
                               ours=round(ours, 2), mid=mid, nbooks=len(con), gap=round(gap, 2), final=final, lead=lead,
                               pace=pace, side=side, won=won, entry_line="", entry_price="", entry_age="", ret="")
                    if abs(gap) >= 3:
                        T1 = T + 45.0
                        con1 = G.consensus(qev_e.get(("totals", seg)) or per_book, T1, "totals")
                        if len(con1) >= 3:
                            others_med = st.median([v[0] for v in con1.values()])
                            bk = min(con1, key=lambda b: abs(con1[b][0] - others_med))
                            line, d, ts = con1[bk]
                            price = d[side]
                            x = final - line
                            if x != 0:
                                row.update(entry_line=line, entry_price=price, entry_age=round(T1 - ts),
                                           ret=round(G.am_ret(price, (x > 0) == (side == "over")), 4))
                        for b in BOOKS:
                            if b in con1:
                                bl, bd, bts = con1[b]
                                bx = final - bl
                                row.update({f"{b}_line": bl, f"{b}_price": bd[side], f"{b}_age": round(T1 - bts)})
                                if bx != 0:
                                    row[f"{b}_ret"] = round(G.am_ret(bd[side], (bx > 0) == (side == "over")), 4)
                    out.append(row)
    return out


if __name__ == "__main__":
    rows = run()
    with open(f"{W}/minute_samples_books.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, restval="")
        w.writeheader()
        w.writerows(rows)
    print(len(rows), "samples")
