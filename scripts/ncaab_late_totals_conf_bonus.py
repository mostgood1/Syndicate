"""Amendments 4 and 5 (price side): the 5:00 spots B2/B3/B4 and the first-half spots A1/A2 at real DraftKings prices, split by conference flag and (second half) bonus state.
Counts first. A cell under 30 games is not looked at; 30-59 is printed as THIN; 60+ is read. Needs the ESPN pull of 12-08..12-21 (pbp_corpus_2027) for conference flags and fouls."""
import argparse
import glob
import gzip
import json
import os
import statistics as S

import ncaab_h1_totals_price_test as h1t
import ncaab_late_totals_price_test as t


def espn_maps(dirp, corpus):
    ids = {}
    for fp in sorted(glob.glob(os.path.join(dirp, "sb_*.json"))):
        for g in json.load(open(fp)).get("games", []):
            ids[(g["home"]["name"], g["away"]["name"])] = str(g["event_id"])
    rec = {}
    for line in gzip.open(corpus, "rt"):
        d = json.loads(line)
        ix = {c: i for i, c in enumerate(d["plays_cols"])}
        key = "CONF" if (d["phase"] == "regular" and d["conference_game"]) else ("NONCONF" if d["phase"] == "regular" else ("CONFT" if d["phase"] == "conf_tournament" else "POST"))
        rec[d["game_id"]] = (key, d["plays"], ix)
    return ids, rec


def fouls_before(plays, ix, period, clock_left):
    n = {"h": 0, "a": 0}
    for p in plays:
        if p[ix["period"]] == period and p[ix["clock"]] > clock_left and p[ix["type"]] == 519 and p[ix["team"]] in n:
            n[p[ix["team"]]] += 1
    return n


def late_spots(dirp):
    finals, quotes, ledger = t.load(dirp)
    return t.spots(finals, quotes, ledger, 300), (finals, quotes, ledger)


def annotate(sp, ids, rec, home_away_by_ev, period):
    out = []
    for s in sp:
        ha = home_away_by_ev.get(s["ev"])
        eid = ids.get(ha) if ha else None
        r = rec.get(eid) if eid else None
        if not r:
            continue
        key, plays, ix = r
        f = fouls_before(plays, ix, period, s["clock"])
        out.append(dict(s, key=key, fh=f["h"], fa=f["a"]))
    return out


def show(name, rows, side, minn=30):
    n = len([1 for s in rows if t.units(s, side) is not None])
    if n < minn:
        return f"{name:<50} games {n:>3}  (under {minn}: not read)"
    tag = "" if n >= 60 else "  THIN (<60)"
    return t.cell(name, rows, side) + tag


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--corpus", required=True)
    a = ap.parse_args()
    ids, rec = espn_maps(a.dir, a.corpus)
    sp, (finals, quotes, ledger) = late_spots(a.dir)
    ha = {ev: (rows[0][1]["home_team"], rows[0][1]["away_team"]) for ev, rows in ledger.items()}
    sp = annotate(sp, ids, rec, ha, 2)
    print(f"5:00 priced spots joined to ESPN play-by-play: {len(sp)}  ({{k: n}} below)")
    for k in ("CONF", "NONCONF", "CONFT", "POST"):
        print(f"  {k}: {sum(1 for s in sp if s['key'] == k)}")
    bonus = lambda s: (s["fh"] >= 7) + (s["fa"] >= 7)
    print("\nCOUNTS BY SPOT x CONFERENCE (games with a priced 5:00 spot)")
    for name, f in (("close (<=5)", lambda s: s["margin"] <= 5), ("margin 6-14", lambda s: 6 <= s["margin"] <= 14), ("margin 20+", lambda s: s["margin"] >= 20),
                    ("close, neither in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 0), ("close, one in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 1),
                    ("close, both in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 2)):
        print(f"  {name:<26}", {k: sum(1 for s in sp if s["key"] == k and f(s)) for k in ("CONF", "NONCONF", "CONFT")})
    print("\nBONUS SPLIT (amendment 4), all dates pooled, DEV and CONFIRM")
    dev = [s for s in sp if s["day"] <= "2026-12-14"]; con = [s for s in sp if s["day"] > "2026-12-14"]
    cells = (("B2a close over, neither in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 0, "over"), ("B2b close over, one in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 1, "over"),
             ("B2c close over, both in bonus", lambda s: s["margin"] <= 5 and bonus(s) == 2, "over"), ("B3a 6-14 over, both in bonus", lambda s: 6 <= s["margin"] <= 14 and bonus(s) == 2, "over"),
             ("B3b 6-14 over, not both", lambda s: 6 <= s["margin"] <= 14 and bonus(s) < 2, "over"))
    for name, f, side in cells:
        print(show(name + " | DEV", [s for s in dev if f(s)], side)); print(show(name + " | CONFIRM", [s for s in con if f(s)], side))
    print("\nCONFERENCE SPLIT (amendment 5), DEV+CONFIRM pooled per cell (only >= 60 games is read)")
    for name, f, side in (("B2 close over", lambda s: s["margin"] <= 5, "over"), ("B3 6-14 over", lambda s: 6 <= s["margin"] <= 14, "over"), ("B4 20+ under", lambda s: s["margin"] >= 20, "under")):
        for k in ("CONF", "NONCONF"):
            print(show(f"{name} | {k}", [s for s in sp if s["key"] == k and f(s)], side, 60))
    # first half
    h1, q1, l1 = h1t.load(a.dir)
    sp1 = h1t.spots(h1, q1, l1)
    ha1 = {ev: (rows[0][1]["home_team"], rows[0][1]["away_team"]) for ev, rows in l1.items()}
    sp1 = annotate(sp1, ids, rec, ha1, 1)
    print(f"\nFIRST-HALF spots joined: {len(sp1)}", {k: sum(1 for s in sp1 if s['key'] == k) for k in ('CONF', 'NONCONF', 'CONFT')})
    for name, side in (("A1 over", "over"), ("A2 under", "under")):
        for k in ("CONF", "NONCONF"):
            print(show(f"{name} | {k}", [s for s in sp1 if s["key"] == k], side, 60))


if __name__ == "__main__":
    main()
