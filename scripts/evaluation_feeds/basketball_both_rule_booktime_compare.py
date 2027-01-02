"""Men's game-driven gap rule, graded twice: entry prices keyed on log capture time (as first graded) and on the time the book showed them.
Usage: basketball_both_rule_booktime_compare.py DIR_CAPTURED DIR_BOOKTIME   (each holds minute_samples_books.csv from basketball_minute_samples_books.py;
the booktime one was built with ENTRY_TIMING=bua). Bars unchanged: .syndicate/prereg_2027-01-01_mens_start_gap_discount_forward_test.md"""
import sys
import numpy as np, pandas as pd

def load(dirn):
    d = pd.read_csv(f"{dirn}/minute_samples_books.csv")
    d = d[(d.seg == "full") & (d.reading_age <= 90)].sort_values(["game", "x"], ascending=[True, False]).drop_duplicates(["game", "x"])
    first = d.groupby("game").head(1)
    first = first[first.x >= 37.0][["game", "ours", "mid"]].rename(columns={"ours": "o0", "mid": "m0"}); first["g0"] = first.o0 - first.m0
    d = d.merge(first[["game", "g0"]], on="game")
    d["share"] = d.x / 40; d["gap_b"] = d.gap - d.g0 * d.share
    d["set"] = np.where(d.date <= "2026-12-05", "fit", "check")
    return d

def firsts(z):
    return z.sort_values("x", ascending=False).groupby(["game", "side"]).head(1)

def stat(z, col, age, rng):
    a = z["entry_age"] if col == "ret" else z[col.replace("ret", "age")]
    z = z[(a <= age) & z[col].notna()]
    n0 = z.game.nunique()
    if n0 < 15:
        return f"too few ({n0})"
    g = z.groupby("game")[col].agg(["sum", "count"]); s = g["sum"].values; c = g["count"].values; n = len(g)
    idx = rng.integers(0, n, (2000, n)); m = s[idx].sum(1) / c[idx].sum(1)
    return f"{n:4d} g {100*s.sum()/c.sum():+6.1f}% [{100*np.percentile(m,2.5):+6.1f},{100*np.percentile(m,97.5):+6.1f}]"

BOOKS = [("middle book", "ret"), ("DraftKings", "draftkings_ret"), ("FanDuel", "fanduel_ret"), ("Fanatics", "fanatics_ret"), ("BetMGM", "betmgm_ret")]
out = []
for tag, dirn in (("CAPTURE TIME (as first graded, on the same games)", sys.argv[1]), ("BOOK TIME (corrected)", sys.argv[2])):
    d = load(dirn); rng = np.random.default_rng(20270101)
    both = d[(d.gap.abs() >= 5) & (d.gap_b.abs() >= 5) & (np.sign(d.gap) == np.sign(d.gap_b))]
    variants = [("TODAY'S RULE (gap 5+, first per game/direction, lead any)", firsts(d[d.gap.abs() >= 5])),
                ("BOTH-GAPS, no hold", firsts(both)),
                ("BOTH-GAPS + 8-min hold (the registered rule)", firsts(both[both.x <= 32.0]))]
    out.append(f"\n########## {tag}: {dirn}")
    for vn, T in variants:
        for setn in ("check", "all"):
            z = T if setn == "all" else T[T.set == setn]
            out.append(f"\n== {vn} | {setn}: {z.game.nunique()} games")
            for bn, col in BOOKS:
                out.append(f"   {bn:12s} fresh(<=120 s) {stat(z, col, 120, rng):34s} | seen after (<45 s) {stat(z, col, 44, rng)}")
print("\n".join(out)); open(sys.argv[3] if len(sys.argv) > 3 else "/dev/null", "w").write("\n".join(out))
