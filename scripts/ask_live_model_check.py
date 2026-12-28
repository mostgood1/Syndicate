"""Does Ask's in-game player model run high like the pregame numbers did? Usage: PYTHONPATH=. python scripts/ask_live_model_check.py <capture dir>

Replays the live engine's own chance (`live_nfl_talk` similar_spot + calibrate, the same functions) at the end of quarters 1, 2 and 3 of 2026 games, from the saved per-player captures
(`nfl_source/live_prop_capture/<day>.jsonl`: stats so far, period, clock, both scores), against the final stat from the nflverse weekly pack. The pregame expectation is the player's
average over his last 6 games AS OF that week (the engine reads the current form file, which would leak the game); lines are the three half-point numbers around that expectation.
The history index is the packaged one (built before the 2026 season), so these games are out of sample for it. Prints reliability by chance band and by quarter.
Record only. Betting change: no.
"""
import glob, json, os, re, sys, unicodedata
import numpy as np, pandas as pd

PACK = os.path.expanduser("~/nfl_history_pack")
CAP = sys.argv[1]
def nk(n):
    s = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()
STATC = {"rec": "receptions", "rec_yds": "receiving_yards", "car": "carries", "rush_yds": "rushing_yards", "att": "attempts", "pass_yds": "passing_yards", "pass_td": "passing_tds"}
CAPC = {"rec": "receptions", "rec_yds": "rec_yards", "car": "rush_attempts", "rush_yds": "rush_yards", "att": "pass_attempts", "pass_yds": "pass_yards", "pass_td": "pass_td"}
MINEXP = {"rec": 2, "rec_yds": 20, "car": 6, "rush_yds": 25, "att": 15, "pass_yds": 150, "pass_td": 1}
cols = ["player_id", "player_display_name", "season", "week", "season_type", "team"] + sorted(set(STATC.values()))
st = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols) for f in sorted(glob.glob(f"{PACK}/stats_player/stats_player_week_*.csv.gz"))], ignore_index=True)
st = st[st.season_type == "REG"].sort_values(["player_id", "season", "week"]).reset_index(drop=True)
st["nk"] = st.player_display_name.map(nk)
g = st.groupby("player_id")
for s_, c in STATC.items():
    st["avg_" + s_] = g[c].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
k26 = st[st.season == 2026].drop_duplicates(["nk", "week"]).set_index(["nk", "week"])
sch = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "gameday", "game_type", "home_team", "away_team"])
sch = sch[(sch.season == 2026) & (sch.game_type == "REG")]

from syndicate.features.scenario import answer as ANS, live_nfl_talk as L
from syndicate.features.scenario.props import similar_spot
idx = ANS._props_index()
rows = []
for f in sorted(glob.glob(f"{CAP}/*.jsonl")):
    day = os.path.basename(f)[:10]
    wk = sch[sch.gameday == day]
    for line in open(f):
        r = json.loads(line)
        if r.get("period") not in (1, 2, 3):
            continue
        team = r.get("team")
        m = wk[(wk.home_team == team) | (wk.away_team == team)]
        if m.empty:
            continue
        week, home = int(m.iloc[0].week), m.iloc[0].home_team == team
        key = (nk(r["player"]), week)
        if key not in k26.index:
            continue
        pr = k26.loc[key]
        t = L.elapsed({"period": r["period"], "clock_seconds": r.get("clock_seconds_at") or 0})
        margin = (r["home_score_at"] - r["away_score_at"]) * (1 if home else -1)
        for s_ in STATC:
            exp = pr["avg_" + s_]
            if not (exp == exp) or exp < MINEXP[s_]:
                continue
            so_far = float(r.get(CAPC[s_]) or 0)
            final = pr[STATC[s_]]
            base = int(np.floor(exp))
            for k in (-1, 0, 1):
                ln = base + 0.5 + k
                if ln < 0.5 or so_far > ln:
                    continue
                d = similar_spot(idx, stat=L.LIVE_STATS[s_], t=t, so_far=so_far, margin=margin, expect=float(exp))
                if d is None:
                    continue
                p = min(max(L.p_calibrated(d, ln - so_far), 0.01), 0.99)
                rows.append({"q": r["period"], "stat": s_, "p": p, "hit": float(final > ln), "game": r["event_id"], "week": week})
df = pd.DataFrame(rows)
print(f"legs {len(df)} from {df.game.nunique()} games, weeks {df.week.min()}-{df.week.max()}; mean chance said {df.p.mean():.3f}, hit {df.hit.mean():.3f}")
print(f"Brier {((df.p - df.hit) ** 2).mean():.4f} (always-the-base-rate {((df.hit.mean() - df.hit) ** 2).mean():.4f})")
bands = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1.0001]
def table(d, label):
    t = d.groupby(pd.cut(d.p, bands, right=False)).agg(n=("p", "size"), said=("p", "mean"), hit=("hit", "mean"))
    print(f"\n{label}\n" + "\n".join(f"  {str(i):<14} n {int(r.n):>5}  said {r.said:.2f}  hit {r.hit:.2f}  gap {r.said - r.hit:+.2f}" for i, r in t.dropna().iterrows()))
table(df, "all quarters")
for q in (1, 2, 3):
    d = df[df.q == q]; print(f"\nend of Q{q}: n {len(d)} said {d.p.mean():.3f} hit {d.hit.mean():.3f}")
hi = df[df.p >= 0.6]; print(f"\nchance 60%+: n {len(hi)} said {hi.p.mean():.3f} hit {hi.hit.mean():.3f}")
lo = df[df.p <= 0.4]; print(f"chance 40%-: n {len(lo)} said {lo.p.mean():.3f} hit {lo.hit.mean():.3f}")
# bootstrap by game for the 60%+ gap
rng = np.random.default_rng(1); gs = hi.game.unique(); gaps = []
for _ in range(300):
    s = hi[hi.game.isin(rng.choice(gs, len(gs)))]; gaps.append(s.p.mean() - s.hit.mean())
print(f"60%+ gap (said minus hit) 95% by game: [{np.percentile(gaps, 2.5):+.3f}, {np.percentile(gaps, 97.5):+.3f}]")
