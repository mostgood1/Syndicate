"""How many past games would Ask option A open a ticket on, and which test blocks the most legs? Usage: python scripts/ask_option_a_backtest.py rows.csv

rows.csv from scripts/ask_under_backtest.py (DraftKings over/under pairs, 2026 weeks 4-15). Everything is as of before kickoff: his average of the stat over his last 6 games (shifted),
the opposing defense's rank by what it allowed per game of the matching kind over ITS last 6 games (1 = allowed least), the schedule line's total and the team's margin, the DraftKings over
price de-vigged with its under. Approximation: the live rule ranks by yards per pass/carry; this ranks per-game yards allowed (the pack has no per-play split by week here).
The cutoffs are judgment calls (rank 23+, 15% above the line, total 41, 6.5-point underdog, book 45%); the variants below move one at a time and are NOT tuned to results.
Record only. Betting change: no.
"""
import os, re, sys, glob, unicodedata
import numpy as np, pandas as pd

PACK = os.path.expanduser("~/nfl_history_pack")
rows = pd.read_csv(sys.argv[1])
def nk(n):
    s = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()
STATC = {"rec": "receptions", "rec_yds": "receiving_yards", "car": "carries", "rush_yds": "rushing_yards", "att": "attempts", "pass_yds": "passing_yards", "pass_td": "passing_tds"}
cols = ["player_id", "player_display_name", "season", "week", "season_type", "team", "opponent_team"] + sorted(set(STATC.values()))
st = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols) for f in sorted(glob.glob(f"{PACK}/stats_player/stats_player_week_*.csv.gz"))], ignore_index=True)
st = st[(st.season_type == "REG") & (st.season >= 2018)].sort_values(["player_id", "season", "week"]).reset_index(drop=True)
st["nk"] = st.player_display_name.map(nk)
g = st.groupby("player_id")
for stat, c in STATC.items():
    st["avg_" + stat] = g[c].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
key = st[st.season == 2026].drop_duplicates(["nk", "week"]).set_index(["nk", "week"])
tg = st.groupby(["opponent_team", "season", "week"])[["passing_yards", "rushing_yards"]].sum().reset_index().sort_values(["opponent_team", "season", "week"])
for c in ("passing_yards", "rushing_yards"):
    tg[c + "_a6"] = tg.groupby("opponent_team")[c].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
t26 = tg[tg.season == 2026].copy()
for c in ("passing_yards", "rushing_yards"):
    t26["rk_" + c] = t26.groupby("week")[c + "_a6"].rank(method="min")           # 1 = allowed the least
rk = t26.set_index(["opponent_team", "week"])
sch = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "game_type", "home_team", "away_team", "spread_line", "total_line"])
sch = sch[(sch.season == 2026) & (sch.game_type == "REG")]
tm = pd.concat([sch.assign(team=sch.home_team, margin=sch.spread_line), sch.assign(team=sch.away_team, margin=-sch.spread_line)])[["week", "team", "margin", "total_line"]]
rows = rows[rows.actual != rows.line].copy(); rows["y"] = (rows.actual > rows.line).astype(float)
rows["nk"] = rows.player.map(nk)
rows = rows.join(key[["team", "opponent_team"] + ["avg_" + s for s in STATC]], on=["nk", "week"]).dropna(subset=["team", "opponent_team"])
rows = rows.merge(tm, on=["week", "team"], how="left")
rows["avg"] = [getattr(r, "avg_" + r.stat) for r in rows.itertuples()]
rows["is_pass"] = rows.stat.isin(["rec", "rec_yds", "att", "pass_yds", "pass_td"])
rows["rank"] = [rk.loc[(r.opponent_team, r.week), "rk_passing_yards" if r.is_pass else "rk_rushing_yards"] if (r.opponent_team, r.week) in rk.index else np.nan for r in rows.itertuples()]
rows["pb"] = rows.book_o      # book_o is already the de-vigged over chance in rows.csv
rows = rows.dropna(subset=["avg", "rank", "pb"])
rows["plus"] = np.ceil(rows.line)

def tests(r, role_pct=0.15, hard_rank=23, soft_rank=17, total_min=41, dog=6.5, book_min=0.45, tough_blocks=True, matchup_needed=True):
    """The test that blocks this leg first (None = opens). Order as in the live rule."""
    if r["avg"] < r["line"]: return "role (average under the line)"
    if r["rank"] <= 10 and tough_blocks: return "tough matchup"
    if matchup_needed and not (r["rank"] >= hard_rank or (r["rank"] >= soft_rank and r["avg"] >= r["line"] * (1 + role_pct))): return "matchup does not help"
    if r["is_pass"] and r["total_line"] < total_min: return "script (low total)"
    if (not r["is_pass"]) and r["margin"] < -dog: return "script (big underdog)"
    if r["pb"] < book_min: return "book under 45%"
    return None

rows = rows.reset_index(drop=True)
rows["_i"] = rows.index
def run(name, **kw):
    blk = [tests(pd.Series(r._asdict()), **kw) for r in rows.itertuples()]
    s = rows.assign(block=blk)
    opened = s[s.block.isna()].sort_values("pb", ascending=False).drop_duplicates(["event", "player"])
    per = opened.groupby("event").head(3)
    games = rows.event.nunique()
    gcount = per.groupby("event").size()
    print(f"\n{name}\n  games {games}; open a ticket {len(gcount)} ({len(gcount) / games:.0%}); legs per game that opens: 1={int((gcount == 1).sum())} 2={int((gcount == 2).sum())} 3={int((gcount == 3).sum())}")
    print(f"  opening legs {len(opened)} of {len(s)} over lines; first blocking test: " + "; ".join(f"{k} {v}" for k, v in s.block.value_counts().items()))
    if len(opened):
        print(f"  those legs: book said {opened.pb.mean():.1%}, hit {opened.y.mean():.1%} (n {len(opened)}; informational, rules are not tuned on it)")
    return per
run("A as built: role, matchup helps (rank 23+, or 17-22 with a 15% role cushion), script, book 45%")
run("V1 matchup only needs to be not tough (rank 11+)", matchup_needed=False)
run("V2 role + script only, a tough matchup is a stated risk instead of a block (also what 'any matchup' gives)", matchup_needed=False, tough_blocks=False, book_min=0.45)
