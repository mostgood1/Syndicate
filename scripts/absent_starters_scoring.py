#!/usr/bin/env python3
"""Adds scoring to the absent-starter table: team points, opponent points, and each compared with the team's OWN prior
average (last 10 games before this one; nothing from this game or later). Summarises by group.
Groups: inferred_out (knowable before tip, worked out by us from the last box score: 'unconfirmed', one source) and
absent (this game's outcome, study only). Usage: absent_starters_scoring.py --box cbb_box_mens.csv --absent absent_starters_mens.csv --out scoring_mens.csv
"""
import argparse, csv, collections, statistics as st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", required=True)
    ap.add_argument("--absent", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    pts = collections.defaultdict(float)
    for r in csv.DictReader(open(a.box, newline="")):
        try:
            pts[(r["team_id"], r["game_id"])] += float(r["points"] or 0)
        except ValueError:
            pass
    rows = list(csv.DictReader(open(a.absent, newline="")))
    for r in rows:
        r["pts_for"] = pts.get((r["team_id"], r["game_id"]))
        r["pts_against"] = pts.get((r["opp_team_id"], r["game_id"]))
    hist = collections.defaultdict(list)
    out = []
    for r in sorted(rows, key=lambda r: (r["game_start_utc"], r["team_id"])):
        h = hist[r["team_id"]][-10:]
        if len(h) >= 5 and r["pts_for"] is not None and r["pts_against"] is not None:
            bf, ba = st.mean(x[0] for x in h), st.mean(x[1] for x in h)
            r["prior_pts_for"], r["prior_pts_against"] = round(bf, 1), round(ba, 1)
            r["pts_for_vs_prior"] = round(r["pts_for"] - bf, 1)
            r["total_vs_prior"] = round(r["pts_for"] + r["pts_against"] - bf - ba, 1)
            r["status"] = "unconfirmed_inferred_from_box" if int(r["inferred_out_count"]) else ""
            out.append(r)
        if r["pts_for"] is not None:
            hist[r["team_id"]].append((r["pts_for"], r["pts_against"]))
    cols = ["game_id", "game_start_utc", "sport", "team_id", "team", "opp_team_id", "home_away", "n_regulars_before", "inferred_out_count",
            "inferred_out_names", "inferred_out_minutes", "status", "knowable_when_inferred", "absent_count", "absent_names",
            "absent_minutes", "absent_is_outcome", "pts_for", "pts_against", "prior_pts_for", "prior_pts_against",
            "pts_for_vs_prior", "total_vs_prior"]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)

    def summ(label, sel):
        g = [r for r in out if sel(r)]
        if len(g) < 10:
            return "%-42s n=%d" % (label, len(g))
        d = [r["pts_for_vs_prior"] for r in g]
        t = [r["total_vs_prior"] for r in g]
        se = lambda x: st.pstdev(x) / len(x) ** 0.5
        return "%-42s n=%5d  team pts vs own prior %+5.2f (se %.2f)  game total vs prior %+5.2f (se %.2f)" % (
            label, len(g), st.mean(d), se(d), st.mean(t), se(t))
    ms = lambda r, k: float(r[k])
    lines = [summ("all team-games with a 5-game history", lambda r: True),
             summ("no regular missed last game", lambda r: not int(r["inferred_out_count"])),
             summ("inferred out (known pre-tip): any", lambda r: int(r["inferred_out_count"]) > 0),
             summ("  ...by minutes >= 20 (big role)", lambda r: ms(r, "inferred_out_minutes") >= 20),
             summ("  ...by minutes 10-20", lambda r: 10 <= ms(r, "inferred_out_minutes") < 20),
             summ("OUTCOME absent (not knowable): any", lambda r: int(r["absent_count"]) > 0),
             summ("  ...by minutes >= 20", lambda r: ms(r, "absent_minutes") >= 20),
             summ("  ...by minutes 10-20", lambda r: 10 <= ms(r, "absent_minutes") < 20)]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
