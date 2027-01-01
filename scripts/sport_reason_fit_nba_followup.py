"""Follow-up tests a and b registered in docs/ai_context/sport_reason_fitting_plan.md (training file only)."""
import sys
import numpy as np, pandas as pd
sys.path.insert(0, "scripts")
import sport_reason_fit_nba as f

d = f.load(sys.argv[1]); x = f.stances(d)
lh = x["line_history"]
pay = lambda p: np.where(p > 0, p / 100.0, np.where(p < 0, 100.0 / -p, np.nan))
rows = []
for sign, nm in ((1, "over"), (-1, "under")):
    m = (lh == sign)
    s = d[m].copy()
    s["side"] = nm
    s["y"] = s.y_over if sign == 1 else 1 - s.y_over
    s["base"] = s.base_over if sign == 1 else 1 - s.base_over
    s["add"] = s.y - s.base
    # prior median for the move size
    pm = []
    for i, r in s.iterrows():
        g = d[(d.player_id == r.player_id) & (d.market == r.market) & (d.slate < r.slate)].sort_values("slate").line.tail(5)
        pm.append(np.median(g) if len(g) >= 2 else np.nan)
    s["prior_med"] = pm
    s["move_pct"] = (s.line - s.prior_med).abs() / s.prior_med
    s["steady"] = (s.minutes_l5 - s.minutes_season).abs() <= 1.0
    bp = s["best_over_price_t3h" if sign == 1 else "best_under_price_t3h"]
    dk = s["draftkings_over_at_dec_line" if sign == 1 else "draftkings_under_at_dec_line"]
    fo, fu = s.fanatics_over_at_dec_line, s.fanatics_under_at_dec_line
    pf = (lambda o, u: (1 / (1 + 100 / -o if False else 1)) )
    def imp(p):
        p = np.asarray(p, float); return np.where(p < 0, -p / (-p + 100), 100 / (p + 100))
    s["fan_p"] = np.where(fo.notna() & fu.notna(), (imp(fo.fillna(0)) / (imp(fo.fillna(0)) + imp(fu.fillna(0)))) if sign == 1 else (imp(fu.fillna(0)) / (imp(fo.fillna(0)) + imp(fu.fillna(0)))), np.nan)
    s["ret_best"] = np.where(s.y == 1, pay(bp), -1.0)
    s["ret_dk"] = np.where(dk.notna(), np.where(s.y == 1, pay(dk.fillna(0)), -1.0), np.nan)
    fp = s["fanatics_over_at_dec_line" if sign == 1 else "fanatics_under_at_dec_line"]
    s["ret_fan"] = np.where(fp.notna(), np.where(s.y == 1, pay(fp.fillna(0)), -1.0), np.nan)
    s["fan_add"] = s.y - s.fan_p
    s["exp_best"] = s.base * (pay(bp) + 1) - 1          # market-implied expected return at the best price
    rows.append(s)
S = pd.concat(rows)
bias = {"over": (d.y_over - d.base_over).mean(), "under": -(d.y_over - d.base_over).mean()}   # what a random play on that side earns over fair
S["add_adj"] = S["add"] - S.side.map(bias)
mid = d.slate.sort_values().iloc[len(d) // 2]
cells = {"all": S}
for nm, g in S.groupby("side"): cells[f"side={nm}"] = g
cells["move<50%"] = S[S.move_pct < 0.5]; cells["move>=50%"] = S[S.move_pct >= 0.5]
cells["minutes steady"] = S[S.steady]; cells["minutes not steady"] = S[~S.steady]
for st, g in S.groupby("market"): cells[f"stat={st}"] = g
out = []
for nm, g in cells.items():
    if len(g) < 300 or g.game_id.nunique() < 100:
        out.append(dict(cell=nm, plays=len(g), games=g.game_id.nunique(), note="below minimum")); continue
    pt, lo, hi, p = f.boot(g.assign(game=g.game_id.values), "add")
    ptA, loA, hiA, pA = f.boot(g.assign(game=g.game_id.values), "add_adj")
    h1, h2 = g[g.slate < mid]["add"].mean(), g[g.slate >= mid]["add"].mean()
    out.append(dict(cell=nm, plays=len(g), games=g.game_id.nunique(), win=g.y.mean(), added=pt, lo=lo, hi=hi, p=p, adj_added=ptA, adj_p=pA, half1=h1, half2=h2,
                    ret_dk=g.ret_dk.mean(), ret_best=g.ret_best.mean(), exp_best=g.exp_best.mean()))
T = pd.DataFrame(out)
ok = T.p.notna()
T.loc[ok, "holm_p"] = f.holm(T.loc[ok, "p"].to_numpy())
T.loc[ok, "holm_adj_p"] = f.holm(T.loc[ok, "adj_p"].to_numpy())
pd.set_option("display.width", 250); pd.set_option("display.float_format", lambda v: f"{v:.4f}")
print(T.to_string(index=False))
fan = S.dropna(subset=["fan_p"])
print(f"\nFanatics where it quotes the consensus line: plays {len(fan)} games {fan.game_id.nunique()} win {fan.y.mean():.3f} added vs its own no-vig {fan.fan_add.mean():+.4f} ret_fan {fan.ret_fan.mean():+.4f} ret_dk(same rows) {fan.ret_dk.mean():+.4f} ret_best(same rows) {fan.ret_best.mean():+.4f}")
print(f"best price across books: mean market-implied return {S.exp_best.mean():+.4f} vs actual {S.ret_best.mean():+.4f} over {len(S)} plays")
