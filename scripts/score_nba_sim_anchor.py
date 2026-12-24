"""Score replay_nba_sim_anchor.py output per the pre-registered rule. Usage: score_nba_sim_anchor.py <replay_out.pkl> <gamesdir> <actuals.pkl> [from] [to]
Parts: (1) game lines vs the file's pregame consensus total/spread, (3) player points MAE vs actual. (2) live props vs books is NOT scored here."""
import pickle, sys, glob
import numpy as np, pandas as pd
NAMES = {"Atlanta Hawks":"ATL","Boston Celtics":"BOS","Brooklyn Nets":"BKN","Charlotte Hornets":"CHA","Chicago Bulls":"CHI","Cleveland Cavaliers":"CLE","Dallas Mavericks":"DAL","Denver Nuggets":"DEN","Detroit Pistons":"DET","Golden State Warriors":"GSW","Houston Rockets":"HOU","Indiana Pacers":"IND","LA Clippers":"LAC","Los Angeles Clippers":"LAC","Los Angeles Lakers":"LAL","Memphis Grizzlies":"MEM","Miami Heat":"MIA","Milwaukee Bucks":"MIL","Minnesota Timberwolves":"MIN","New Orleans Pelicans":"NOP","New York Knicks":"NYK","Oklahoma City Thunder":"OKC","Orlando Magic":"ORL","Philadelphia 76ers":"PHI","Phoenix Suns":"PHX","Portland Trail Blazers":"POR","Sacramento Kings":"SAC","San Antonio Spurs":"SAS","Toronto Raptors":"TOR","Utah Jazz":"UTA","Washington Wizards":"WAS"}
res = pickle.load(open(sys.argv[1], "rb")); gdir = sys.argv[2]; act = pickle.load(open(sys.argv[3], "rb"))
lo, hi = (sys.argv[4], sys.argv[5]) if len(sys.argv) > 5 else ("2026-12-04", "2026-12-20")
rng = np.random.default_rng(0)
def boot(vals_by_game):
    g = np.array(list(vals_by_game.values()), float); idx = np.arange(len(g))
    b = [g[rng.choice(idx, len(idx))].mean() for _ in range(2000)]
    return round(g.mean(), 3), np.percentile(b, [2.5, 97.5]).round(3).tolist(), len(g)
games = {}; odds = {}
for d in sorted({k[0] for k in res}):
    g = pd.read_csv(f"{gdir}/games_{d}.csv"); games.update({(d, f"{r.home}_{r.away}"): (r.official_home, r.official_away) for r in g.itertuples()})
    try:
        o = pd.read_csv(f"{gdir}/odds_{d}.csv")
        for r in o.itertuples(): odds[(d, f"{NAMES.get(r.home_team)}_{NAMES.get(r.visitor_team)}")] = (r.total, -r.home_spread)
    except Exception: pass
tot = {"A": {}, "C": {}}; mar = {"A": {}, "C": {}}; pts = {"A": {}, "C": {}}; same_total = []
for (d, gm), r in res.items():
    if not (lo <= d <= hi): continue
    same_total.append(abs(r["totA"].sum() - r["totC"].sum()))
    if (d, gm) in games and (d, gm) in odds:
        ah, aa = games[(d, gm)]; mt, mm = odds[(d, gm)]
        for arm, t in (("A", r["totA"]), ("C", r["totC"])):
            # error of model vs LINE (distance from market); and error vs ACTUAL
            tot[arm][(d, gm)] = abs(t.sum() - mt); mar[arm][(d, gm)] = abs((t[0] - t[1]) - mm)
    for (side, n), (p, m) in r["A"].items():
        a = act.get((d, n))
        if a is None or m < 8: continue
        for arm in ("A", "C"):
            pts[arm].setdefault((d, gm), []).append(abs(r[arm][(side, n)][0] - a))
print("held-out", lo, hi, "games", len({k for k in res if lo <= k[0] <= hi}), "max |team total A-C|", round(max(same_total), 2) if same_total else None)
for name, dd in (("|total - line|", tot), ("|margin - line|", mar)):
    if dd["A"]:
        diff = {k: dd["C"][k] - dd["A"][k] for k in dd["A"]}; print(name, "A", boot(dd["A"]), "C-A", boot(diff))
if pts["A"]:
    pa = {k: np.mean(v) for k, v in pts["A"].items()}; diff = {k: np.mean(pts["C"][k]) - np.mean(v) for k, v in pts["A"].items()}
    print("player pts MAE vs actual: A", boot(pa), "C-A", boot(diff))
