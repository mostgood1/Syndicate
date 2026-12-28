"""Does a correction of our player numbers (fitted on earlier weeks) make them more accurate on later weeks? Usage: python scripts/ask_calibration_fit.py rows.csv [train_through_week]
rows.csv comes from scripts/ask_under_backtest.py. One logistic correction per side: P = sigmoid(a + b*logit(ours)). Read-only analysis."""
import sys
import numpy as np, pandas as pd
from scipy.optimize import minimize

df = pd.read_csv(sys.argv[1]); cut = int(sys.argv[2]) if len(sys.argv) > 2 else 9
df = df[df.actual != df.line].copy()
df["u_win"] = (df.actual < df.line).astype(float); df["o_win"] = (df.actual > df.line).astype(float)
dec = lambda a: np.where(a > 0, 1 + a / 100, 1 + 100 / np.abs(a))
eps = 1e-4
lg = lambda p: np.log(np.clip(p, eps, 1 - eps) / (1 - np.clip(p, eps, 1 - eps)))
sg = lambda z: 1 / (1 + np.exp(-z))
ll = lambda p, y: float(-np.mean(y * np.log(np.clip(p, eps, 1)) + (1 - y) * np.log(np.clip(1 - p, eps, 1))))
br = lambda p, y: float(np.mean((p - y) ** 2))
print(f"rows {len(df)}  train weeks {df.week.min()}-{cut}: {int((df.week <= cut).sum())}   test weeks {cut + 1}-{df.week.max()}: {int((df.week > cut).sum())}")
out = {}
for side in ("o", "u"):
    x = df.copy(); x["ours"] = x["ours_" + side]; x["book"] = x["book_" + side]; x["y"] = x[side + "_win"]; x["dec"] = dec(x["price_" + side])
    tr, te = x[x.week <= cut], x[x.week > cut]
    f = lambda w: ll(sg(w[0] + w[1] * lg(tr.ours.values)), tr.y.values)
    w = minimize(f, [0.0, 1.0], method="Nelder-Mead").x
    te = te.assign(cal=sg(w[0] + w[1] * lg(te.ours.values)))
    print(f"\n=== {'OVER' if side == 'o' else 'UNDER'}  correction fitted on train: P = sigmoid({w[0]:+.3f} + {w[1]:.3f}*logit(ours))")
    for nm, p in (("ours raw", te.ours), ("ours corrected", te.cal), ("book (no-vig)", te.book), ("coin flip", pd.Series(0.5, index=te.index))):
        print(f"  test {nm:16s} logloss {ll(p.values, te.y.values):.4f}  brier {br(p.values, te.y.values):.4f}")
    print("  test calibration by band (said -> hit):")
    for nm, col in (("raw", "ours"), ("corrected", "cal")):
        bits = []
        for lo, hi in ((0, .4), (.4, .5), (.5, .58), (.58, .65), (.65, .8), (.8, 1.01)):
            m = (te[col] >= lo) & (te[col] < hi)
            if m.sum() >= 40: bits.append(f"{lo:.2f}-{min(hi,1):.2f}: n{int(m.sum())} {te[col][m].mean():.2f}->{te.y[m].mean():.2f}")
        print(f"   {nm:9s}", " | ".join(bits))
    for nm, col in (("raw", "ours"), ("corrected", "cal")):
        m = (te[col] >= .58) & ((te[col] - te.book).abs() <= .10)
        roi = np.where(te.y[m] == 1, te.dec[m] - 1, -1.0)
        legs = int(m.sum()); games = te[m].event.nunique()
        print(f"  RULE (>=58% and within 10 pts of book) with {nm:9s}: legs {legs:5d}, games with >=1 leg {games:2d} of {te.event.nunique()}, said {te[col][m].mean():.3f} hit {te.y[m].mean():.3f}, return {roi.mean() * 100:+.1f}% (+-{2 * roi.std() / max(1, np.sqrt(legs)) * 100:.1f})")
    m = (te.cal >= .58) & ((te.cal - te.book).abs() <= .10) & (te.ours >= .58) & ((te.ours - te.book).abs() <= .10)
    out[side] = (w, int(m.sum()))
print("\nlegs that pass both raw and corrected rules (over, under):", out["o"][1], out["u"][1])

# does OUR number add anything to the book's? logistic on logit(book) and logit(ours), over side (the under side is the mirror image), fitted on train weeks
x = df.copy(); x["ours"] = x.ours_o; x["book"] = x.book_o; x["y"] = x.o_win
x["main"] = x.groupby(["event", "player", "stat"]).book.transform(lambda s: (s - 0.5).abs() == (s - 0.5).abs().min())
for nm, sub in (("all lines", x), ("main line per player/market only", x[x.main])):
    tr, te = sub[sub.week <= cut], sub[sub.week > cut]
    A = lambda d: np.c_[np.ones(len(d)), lg(d.book.values), lg(d.ours.values)]
    w = minimize(lambda w: ll(sg(A(tr) @ w), tr.y.values), [0, 1, 0], method="Nelder-Mead").x
    w1 = minimize(lambda w: ll(sg(w[0] + w[1] * lg(tr.book.values)), tr.y.values), [0, 1], method="Nelder-Mead").x
    pe = sg(A(te) @ w); pb = sg(w1[0] + w1[1] * lg(te.book.values))
    print(f"\nSTACK ({nm}), train n {len(tr)}, test n {len(te)}: weights const {w[0]:+.3f}, book {w[1]:.3f}, ours {w[2]:+.3f}")
    print(f"  test logloss: book alone {ll(te.book.values, te.y.values):.4f}, book recalibrated {ll(pb, te.y.values):.4f}, book+ours {ll(pe, te.y.values):.4f}; ours alone corrected {ll(sg(minimize(lambda w: ll(sg(w[0] + w[1] * lg(tr.ours.values)), tr.y.values), [0, 1], method='Nelder-Mead').x @ np.r_[1, 0] + 0 * te.ours.values), te.y.values):.4f} (see above)")
