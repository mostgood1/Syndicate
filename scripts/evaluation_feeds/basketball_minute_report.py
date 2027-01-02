"""Minute-by-minute tables and charts from minute_samples.csv (rules: prereg_2026-12-31_minute_by_minute_gap.md).

Usage: basketball_minute_report.py WORKDIR  -> WORKDIR/minute_report.txt, WORKDIR/chart_<sport>_<seg>.png
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

W = sys.argv[1] if len(sys.argv) > 1 else "."
BOOT, SEED = 2000, 20261231
MIN_GAMES = 30
rng = np.random.default_rng(SEED)

rows = list(csv.DictReader(open(f"{W}/minute_samples.csv")))
for r in rows:
    for k in ("x", "ours", "mid", "gap", "final", "lead", "reading_age"):
        r[k] = float(r[k])
    r["pace"] = float(r["pace"]) if r["pace"] != "" else None
    r["won"] = None if r["won"] == "" else int(r["won"])
    r["ret"] = None if r["ret"] == "" else float(r["ret"])
    r["entry_age"] = None if r["entry_age"] == "" else float(r["entry_age"])
    r["m"] = int(r["x"])


def boot(items, stat="mean"):
    """items: list of (game, value). Returns (mean, lo, hi, p_good, p_lose, ngames)."""
    if not items:
        return None
    byg = defaultdict(lambda: [0.0, 0])
    for g, v in items:
        byg[g][0] += v
        byg[g][1] += 1
    s = np.array([v[0] for v in byg.values()])
    c = np.array([v[1] for v in byg.values()])
    n = len(s)
    est = s.sum() / c.sum()
    if n < 2:
        return est, float("nan"), float("nan"), 1.0, 1.0, n
    idx = rng.integers(0, n, size=(BOOT, n))
    e = s[idx].sum(1) / c[idx].sum(1)
    return (est, float(np.quantile(e, .025)), float(np.quantile(e, .975)),
            max(1 / BOOT, float((e <= 0).mean())), max(1 / BOOT, float((e >= 0).mean())), n)


def bh(ps, q=0.10):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    k = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / len(ps):
            k = rank
    return {order[r] for r in range(k)}


def fmt(b, pct=True):
    if b is None:
        return "     -"
    m, lo, hi, _pg, _pl, n = b
    return f"{m*100:+6.1f}% [{lo*100:+6.1f},{hi*100:+6.1f}] g{n}"


out = []
P = out.append


def window(sub, m, half=1):
    return [r for r in sub if m - half <= r["m"] <= m + half]


def series(sub, pick):
    """Return per-minute smoothed boot results for the item picker."""
    res = {}
    for m in sorted({r["m"] for r in sub}):
        w = window(sub, m)
        items = pick(w)
        res[m] = boot(items) if len({g for g, _ in items}) >= 8 else None
    return res


for sport, seg in (("nba", "q"), ("ncaab", "h1"), ("nba", "h1"), ("nba", "h2"), ("ncaab", "h2"), ("nba", "full"), ("ncaab", "full"), ("wncaab", "full")):
    if seg == "q":
        sub = [r for r in rows if r["sport"] == sport and r["seg"] in ("q1", "q2", "q3", "q4")]
        label = "NBA quarters (Q1-Q4 pooled)"
    else:
        sub = [r for r in rows if r["sport"] == sport and r["seg"] == seg]
        label = {"nba": "NBA", "ncaab": "Men's", "wncaab": "Women's"}[sport] + {"h1": " first half", "h2": " second half", "full": " full game"}[seg]
    if sport == "nba":
        sub = [r for r in sub if r["date"] >= "2026-12-08"]
    if len(sub) < 200:
        continue
    games = sorted({(r["date"], r["game"]) for r in sub})
    mid_date = games[len(games) // 2][0]
    first = [r for r in sub if r["date"] < mid_date]
    later = [r for r in sub if r["date"] >= mid_date]
    P(f"\n################ {label}: {len(sub)} readings, {len({r['game'] for r in sub})} games; first part < {mid_date} ({len({r['game'] for r in first})} games), later >= {mid_date} ({len({r['game'] for r in later})} games). Totals only.")
    minutes = sorted({r["m"] for r in sub})
    roi_fresh3 = lambda w: [(r["game"], r["ret"]) for r in w if r["ret"] is not None and abs(r["gap"]) >= 3 and r["entry_age"] <= 120]
    roi_fresh5 = lambda w: [(r["game"], r["ret"]) for r in w if r["ret"] is not None and abs(r["gap"]) >= 5 and r["entry_age"] <= 120]
    roi_seen3 = lambda w: [(r["game"], r["ret"]) for r in w if r["ret"] is not None and abs(r["gap"]) >= 3 and r["entry_age"] < 45]
    win3 = lambda w: [(r["game"], r["won"]) for r in w if r["won"] is not None and abs(r["gap"]) >= 3]
    win5 = lambda w: [(r["game"], r["won"]) for r in w if r["won"] is not None and abs(r["gap"]) >= 5]
    mae_o = lambda w: [(r["game"], abs(r["final"] - r["ours"])) for r in w]
    mae_m = lambda w: [(r["game"], abs(r["final"] - r["mid"])) for r in w]
    S = {k: series(sub, f) for k, f in dict(roi3=roi_fresh3, roi5=roi_fresh5, seen3=roi_seen3, win3=win3, win5=win5, mo=mae_o, mm=mae_m).items()}
    S1 = series(first, roi_fresh3)
    S2 = series(later, roi_fresh3)
    # per-minute facts (single-minute, no smoothing) for the table
    P("min left | readings games | miss ours vs line | our side won (gap>=3) | middle-book return gap>=3 fresh (3-min window) | gap>=5 | seen-after | first part | later part")
    pvals, keys = [], []
    for m in minutes:
        one = [r for r in sub if r["m"] == m]
        g1 = len({r["game"] for r in one})
        w3 = S["win3"].get(m)
        mo, mm = S["mo"].get(m), S["mm"].get(m)
        line = (f"{m:3d} | {len(one):5d} {g1:4d} | {mo[0] if mo else float('nan'):5.2f} vs {mm[0] if mm else float('nan'):5.2f} | "
                f"{(w3[0]*100 if w3 else float('nan')):4.0f}% [{(w3[1]*100 if w3 else float('nan')):3.0f},{(w3[2]*100 if w3 else float('nan')):3.0f}] | {fmt(S['roi3'].get(m))} | {fmt(S['roi5'].get(m))} | {fmt(S['seen3'].get(m))} | {fmt(S1.get(m))} | {fmt(S2.get(m))}")
        P(line)
        b = S["roi3"].get(m)
        if b and b[5] >= MIN_GAMES:
            pvals.append((b[3], b[4]))
            keys.append(m)
    tried = len(keys)
    good = bh([p[0] for p in pvals]) if pvals else set()
    lose = bh([p[1] for p in pvals]) if pvals else set()
    P(f"windows tried (>= {MIN_GAMES} games): {tried}; survive Benjamini-Hochberg 10% as GOOD: {sorted(keys[i] for i in good)}; as LOSES: {sorted(keys[i] for i in lose)}")
    # stretch from the first part
    cand = [m for m in minutes if S1.get(m) and S1[m][5] >= MIN_GAMES and S1[m][0] >= 0.05]
    stretches, cur = [], []
    for m in minutes:
        if m in cand and (not cur or m == cur[-1] + 1):
            cur.append(m)
        else:
            if len(cur) >= 3:
                stretches.append(cur)
            cur = [m] if m in cand else []
    if len(cur) >= 3:
        stretches.append(cur)
    verdict = {m: "NO SIGNAL" for m in minutes}
    P("stretches found on the FIRST part (>=3 minutes at >= +5%, >=30 games each): " + (str(stretches) if stretches else "none"))
    for st_ in stretches:
        sel = lambda part: [(r["game"], r["ret"]) for r in part if r["m"] in st_ and r["ret"] is not None and abs(r["gap"]) >= 3 and r["entry_age"] <= 120]
        b1, b2 = boot(sel(first)), boot(sel(later))
        items = sorted(sel(later), key=lambda t: -t[1])
        wins = [t for t in items if t[1] > 0]
        k = max(1, round(.05 * len(wins)))
        trimmed = boot(items[k:]) if len(items) > k else None
        ok = b2 and b2[0] >= 0.03 and b2[1] > 0 and trimmed and trimmed[0] > 0
        weak = b2 and b2[0] > 0 and not ok
        sel_seen = lambda part: [(r["game"], r["ret"]) for r in part if r["m"] in st_ and r["ret"] is not None and abs(r["gap"]) >= 3 and r["entry_age"] < 45]
        s_all, s_late = boot(sel_seen(sub)), boot(sel_seen(later))
        P(f"    stale-line check on the same minutes, quote seen AFTER the reading: all season {fmt(s_all)} | later part {fmt(s_late)}")
        tag = "HOLDS" if ok else "WEAK" if weak else "NO SIGNAL (did not carry to the later part)"
        if ok and not (s_late and s_late[0] > 0 and s_late[1] > 0):
            tag = "HOLDS on fresh quotes, but NOT on quotes seen after the reading (stale-line risk)"
        P(f"  stretch minutes {st_[0]}..{st_[-1]}: first part {fmt(b1)} | LATER part {fmt(b2)} | later, biggest 5% wins removed {fmt(trimmed)} -> {tag}")
        for m in st_:
            verdict[m] = ("HOLDS" if tag == "HOLDS" else "HOLDS-FRESH-ONLY" if tag.startswith("HOLDS") else "WEAK" if weak else "NO SIGNAL")
    for m in minutes:
        b, a1, a2 = S["roi3"].get(m), S1.get(m), S2.get(m)
        if b and b[5] >= MIN_GAMES and b[0] <= -0.03 and b[2] < 0 and a1 and a2 and a1[0] < 0 and a2[0] < 0:
            verdict[m] = "LOSES"
    P("verdict by minute: " + ", ".join(f"{m}:{v}" for m, v in verdict.items()))
    # context: lead and pace for the stretches / all
    for nm, f in (("lead <10", lambda r: r["lead"] < 10), ("lead 10-19", lambda r: 10 <= r["lead"] < 20), ("lead 20+", lambda r: r["lead"] >= 20),
                  ("pace <0.95", lambda r: r["pace"] is not None and r["pace"] < .95), ("pace 0.95-1.05", lambda r: r["pace"] is not None and .95 <= r["pace"] <= 1.05),
                  ("pace >1.05", lambda r: r["pace"] is not None and r["pace"] > 1.05)):
        it = [(r["game"], r["ret"]) for r in sub if f(r) and r["ret"] is not None and abs(r["gap"]) >= 3 and r["entry_age"] <= 120]
        P(f"  context {nm:16}: {fmt(boot(it)) if it else '-'}")
    # chart
    fig, ax = plt.subplots(3, 1, figsize=(9, 10), sharex=True)
    xs = [m for m in minutes]

    def band(a, key, color, lab):
        ms = [m for m in xs if S[key].get(m)]
        a.plot(ms, [S[key][m][0] for m in ms], color=color, label=lab)
        a.fill_between(ms, [S[key][m][1] for m in ms], [S[key][m][2] for m in ms], color=color, alpha=.18)

    ms = [m for m in xs if S["mo"].get(m)]
    ax[0].plot(ms, [S["mo"][m][0] for m in ms], label="our number's average miss", color="#1f77b4")
    ax[0].plot(ms, [S["mm"][m][0] for m in ms], label="the line's average miss", color="#d62728")
    ax[0].set_ylabel("points off the final"); ax[0].legend(); ax[0].set_title(f"{label} - by minutes left in the segment (3-minute smoothing)")
    band(ax[1], "win3", "#2ca02c", "our side won, gap >= 3")
    band(ax[1], "win5", "#9467bd", "our side won, gap >= 5")
    ax[1].axhline(.5, color="k", lw=.7); ax[1].set_ylabel("share our side won"); ax[1].legend()
    for key, col, lab in (("roi3", "#ff7f0e", "middle book, gap >= 3, fresh quotes"), ("roi5", "#8c564b", "gap >= 5, fresh"), ("seen3", "#17becf", "gap >= 3, quote seen after reading")):
        band(ax[2], key, col, lab)
    ax[2].axhline(0, color="k", lw=.7); ax[2].set_ylabel("return per unit"); ax[2].set_xlabel("minutes left in the segment"); ax[2].legend()
    ax[2].set_ylim(-1, 1)
    for st_ in stretches:
        for a in ax:
            a.axvspan(st_[0] - .5, st_[-1] + .5, color="gold", alpha=.2)
    ax[2].invert_xaxis()
    fig.tight_layout()
    fig.savefig(f"{W}/chart_{sport}_{seg}.png", dpi=110)
    plt.close(fig)

open(f"{W}/minute_report.txt", "w").write("\n".join(out))
print("\n".join(out))
