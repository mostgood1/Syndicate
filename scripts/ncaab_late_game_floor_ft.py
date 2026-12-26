"""B2 add-on: close games (margin <= 5 at 5:00 left) split by both teams' walk-forward free-throw % and the trailing team's fouls in the 3:00 before the spot.
Same corpus and spot as ncaab_late_game_floor.py. FT% is each team's made/attempted in ITS EARLIER games this season (no leakage); teams with < 60 prior FTA are skipped.
Read only."""
import argparse
import statistics as S
from collections import defaultdict

import ncaab_late_game_floor as f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    a = ap.parse_args()
    games = sorted(f.games(a.corpus), key=lambda t: (t[0]["date"], t[0]["game_id"]))
    made, att = defaultdict(int), defaultdict(int)
    rows = []
    for d, ix in games:
        pl = d["plays"]
        hid, aid = d["home"]["id"], d["away"]["id"]
        i, p = f.spot_row(d, ix)
        ok = p is not None and i > 0 and pl[i - 1][ix["period"]] == 2 and d["check"].get("pbp_final_matches")
        if ok:
            prev = pl[i - 1]
            h, aw, r = prev[ix["home"]], prev[ix["away"]], max(float(prev[ix["clock"]]), f.SPOT)
            ends = [q for q in pl if q[ix["period"]] == 2]
            to_go = (ends[-1][ix["home"]] + ends[-1][ix["away"]]) - (h + aw)
            el = 2400.0 - r
            trail = "h" if h < aw else ("a" if aw < h else None)
            tf = sum(1 for q in pl[:i] if q[ix["period"]] == 2 and q[ix["type"]] == f.FOUL and q[ix["team"]] == trail and q[ix["clock"]] >= r - 0 and q[ix["clock"]] <= r + 180) if trail else 0
            pct = lambda t: made[t] / att[t] if att[t] >= 60 else None
            rows.append({"margin": abs(h - aw), "to_go": to_go, "clock_only": (h + aw) / el * r, "secs": r, "ph": pct(hid), "pa": pct(aid), "trail_fouls": tf})
        for q in pl:  # update walk-forward FT totals AFTER the spot read
            if q[ix["type"]] == f.FT and q[ix["team"]] in ("h", "a"):
                t = hid if q[ix["team"]] == "h" else aid
                att[t] += 1
                made[t] += 1 if q[ix["scoring"]] else 0
    close = [r for r in rows if r["margin"] <= 5 and r["ph"] is not None and r["pa"] is not None]
    print(f"close games with both teams' prior FT%: {len(close)} of {sum(1 for r in rows if r['margin'] <= 5)}")
    avg = [S.fmean((r["ph"], r["pa"])) for r in close]
    med = S.median(avg)
    print(f"median of the two teams' mean FT%: {med:.3f}")
    print(f.cell("close, FT% below median", [r for r, v in zip(close, avg) if v < med]))
    print(f.cell("close, FT% at/above median", [r for r, v in zip(close, avg) if v >= med]))
    print("-- trailing team's fouls in the 3:00 before the spot (spot at 5:00: clock 300..480)")
    for name, fn in (("0-1 fouls", lambda r: r["trail_fouls"] <= 1), ("2+ fouls", lambda r: r["trail_fouls"] >= 2)):
        print(f.cell("close, trailing " + name, [r for r in rows if r["margin"] <= 5 and r["margin"] > 0 and fn(r)]))
        print(f.cell("margin 6-14, trailing " + name, [r for r in rows if 6 <= r["margin"] <= 14 and fn(r)]))


if __name__ == "__main__":
    main()
