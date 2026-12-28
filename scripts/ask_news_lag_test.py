"""Test 1 of .syndicate/prereg_2026-12-28_news_lag.md (rules fixed before any result). Usage: python scripts/ask_news_lag_test.py QUOTE_CACHE_DIR NEWS_DIR
QUOTE_CACHE_DIR: <day>.csv files with DraftKings prop rows (event, home, away, commence, player, market, line, sel, price, snap); NEWS_DIR: ESPN injury jsonl per day."""
import sys, os, re, glob, json, unicodedata
import numpy as np, pandas as pd
PACK = os.path.expanduser("~/nfl_history_pack")
QD, ND = sys.argv[1], sys.argv[2]
nk = lambda n: re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower().replace(".", ""))).strip()
ts = lambda s: pd.to_datetime(s, utc=True)
q = pd.concat([pd.read_csv(f).assign(day=os.path.basename(f)[:10]) for f in sorted(glob.glob(f"{QD}/*.csv"))], ignore_index=True)
q["snap"] = ts(q.snap); q["commence"] = ts(q.commence); q["nk"] = q.player.map(nk)
games = q.drop_duplicates("event")[["event", "home", "away", "commence", "day"]]
# news
news = []
for f in sorted(glob.glob(f"{ND}/*.jsonl")):
    for l in open(f):
        d = json.loads(l)
        if d.get("event") in ("new", "changed") and d.get("status") in ("Out", "Doubtful") and d.get("previous_status") not in ("Out", "Doubtful", "Injured Reserve"):
            news.append((ts(d["captured_at"]), d["athlete"], d["team"], d["status"]))
news = pd.DataFrame(news, columns=["T", "athlete", "team", "status"]).sort_values("T")
news["nk"] = news.athlete.map(nk)
# stats: regular filter and actuals
cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "team", "targets", "carries", "receptions", "receiving_yards", "rushing_yards"]
st = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols) for f in sorted(glob.glob(f"{PACK}/stats_player/stats_player_week_202[56].csv.gz"))], ignore_index=True)
st = st[st.season_type == "REG"].copy(); st["nk"] = st.player_display_name.map(nk)
st = st.sort_values(["player_id", "season", "week"]); g = st.groupby("player_id")
st["tg3"] = g.targets.transform(lambda s: s.shift().rolling(3, min_periods=2).mean()); st["ca3"] = g.carries.transform(lambda s: s.shift().rolling(3, min_periods=2).mean())
sch_all = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "gameday", "game_type"]); sch = sch_all[(sch_all.season == 2026) & (sch_all.game_type == "REG")]
week_of = {str(r.gameday)[:10]: int(r.week) for r in sch.itertuples()}
s26 = st[st.season == 2026].drop_duplicates(["nk", "week"]).set_index(["nk", "week"])
# team name -> abbr for stats
import importlib; ti = importlib.import_module("syndicate.features.football.features.team_identity")
abbr = lambda n: {"JAC": "JAX", "WAS": "WSH", "LA": "LAR"}.get(ti.canonical_team_abbr(n), ti.canonical_team_abbr(n))
games["h"] = games.home.map(abbr); games["a"] = games.away.map(abbr); games["wk"] = games.day.map(week_of)
events = []
seen = set()
for r in news.itertuples():
    ab = abbr(r.team)
    cand = games[((games.h == ab) | (games.a == ab)) & (games.commence > r.T + pd.Timedelta(minutes=90)) & (games.commence < r.T + pd.Timedelta(days=7))].sort_values("commence")
    if cand.empty: continue
    gm = cand.iloc[0]; wk = int(gm.wk)
    if (r.nk, wk) in seen: continue
    row = s26.loc[(r.nk, wk)] if (r.nk, wk) in s26.index else None
    if row is None:
        row = st[(st.nk == r.nk) & (st.season == 2026) & (st.week < wk)].tail(1)
        if row.empty: continue
        row = row.iloc[0]; tg3, ca3 = row.tg3, row.ca3   # approx: his last known rolling values
    else:
        tg3, ca3 = row.tg3, row.ca3
    pos = row.position
    grp = "rb" if (pos == "RB" and ca3 == ca3 and ca3 >= 10) else "rec" if (pos in ("WR", "TE", "RB") and tg3 == tg3 and tg3 >= 4) else None
    if grp is None: continue
    seen.add((r.nk, wk)); events.append(dict(T=r.T, news_nk=r.nk, abbr=ab, grp=grp, event=gm.event, commence=gm.commence, wk=wk, status=r.status))
ev = pd.DataFrame(events); print(f"news events qualifying: {len(ev)}  (Out {int((ev.status == 'Out').sum())}, Doubtful {int((ev.status == 'Doubtful').sum())}); distinct games {ev.event.nunique()}")
MARK = {"rec": ("Receptions", "Receiving Yards"), "rb": ("Rushing Attempts", "Rushing Yards")}
POS = {"rec": ("WR", "TE", "RB"), "rb": ("RB",)}
pos_of = st[st.season == 2026].drop_duplicates("nk").set_index("nk").position
team_of = st[st.season == 2026].drop_duplicates(["nk", "week"]).set_index(["nk", "week"]).team
imp = lambda a: 100 / (a + 100) if a > 0 else -a / (-a + 100)
def series(sub):
    """over/under no-vig over-prob in force at each time for one (event, player, market, line)."""
    o = sub[sub.sel == "over"].sort_values("snap"); u = sub[sub.sel == "under"].sort_values("snap")
    if o.empty or u.empty: return None
    t = pd.concat([o.snap, u.snap]).drop_duplicates().sort_values()
    a = pd.merge_asof(pd.DataFrame({"snap": t}), o[["snap", "price"]].rename(columns={"price": "po"}), on="snap")
    a = pd.merge_asof(a, u[["snap", "price"]].rename(columns={"price": "pu"}), on="snap").dropna()
    a["q"] = [imp(x) / (imp(x) + imp(y)) for x, y in zip(a.po, a.pu)]
    return a
res = []
for e in ev.itertuples():
    qe = q[q.event == e.event]
    if qe.empty: continue
    for (pl, mk, ln), sub in qe[qe.market.isin(MARK[e.grp])].groupby(["nk", "market", "line"]):
        if pl == e.news_nk: continue
        tm = team_of.get((pl, e.wk)); same = (tm == e.abbr) if tm is not None else None
        pos = pos_of.get(pl)
        if same is None or pos is None: continue
        if same and pos not in POS[e.grp]: continue
        s = series(sub)
        if s is None or s.empty: continue
        before = s[s.snap <= e.T + pd.Timedelta(seconds=60)]
        if before.empty: continue
        pT, qT = before.iloc[-1], before.iloc[-1].q
        close = s[s.snap <= e.commence].iloc[-1]
        act = s26.loc[(pl, e.wk)] if (pl, e.wk) in s26.index else None
        if act is None: continue
        val = act.receptions if mk == "Receptions" else act.receiving_yards if mk == "Receiving Yards" else act.carries if mk == "Rushing Attempts" else act.rushing_yards
        if val != val or val == ln: continue
        res.append(dict(event=e.event, news=e.news_nk, wk=e.wk, status=e.status, hrs_before=(e.commence - e.T).total_seconds() / 3600, affected=bool(same), player=pl, market=mk, line=ln,
                        qT=qT, qclose=close.q, clv=close.q - qT, hit=float(val > ln), ret=(float(val > ln) * (1 / imp(pT.po) - 1) - (1 - float(val > ln))), po=pT.po))
r = pd.DataFrame(res); r.to_csv(os.path.join(QD, "..", "news_lag_rows.csv"), index=False)
A, C = r[r.affected], r[~r.affected]
print(f"affected prop-lines {len(A)} from {A.news.nunique() if len(A) else 0}-player news events in {A.event.nunique() if len(A) else 0} games; control prop-lines {len(C)}")
def boot(f, df, n=400):
    rng = np.random.default_rng(7); ev_ = df.event.unique(); grp = {k: v for k, v in df.groupby("event")}
    out = []
    for _ in range(n):
        d = pd.concat([grp[k] for k in rng.choice(ev_, len(ev_))]); out.append(f(d))
    return np.percentile(out, [2.5, 97.5])
if len(A) and len(C):
    mc = lambda d: d[d.affected].clv.mean() - d[~d.affected].clv.mean()
    clv = mc(r); lo, hi = boot(mc, r)
    print(f"(A) CLV close minus price-at-news, affected {A.clv.mean() * 100:+.2f} pts, control {C.clv.mean() * 100:+.2f}, difference {clv * 100:+.2f} pts  95% [{lo * 100:+.2f}, {hi * 100:+.2f}]")
    hb = A.hit.mean() - A.qT.mean(); lo, hi = boot(lambda d: d[d.affected].hit.mean() - d[d.affected].qT.mean(), r[r.affected])
    print(f"(B) over hit rate {A.hit.mean():.3f} vs price {A.qT.mean():.3f}: {hb * 100:+.1f} pts  95% [{lo * 100:+.1f}, {hi * 100:+.1f}]   control {C.hit.mean() - C.qT.mean():+.3f}")
    lo, hi = boot(lambda d: d[d.affected].ret.mean(), r[r.affected])
    print(f"(C) return per unit at the over price at news: affected {A.ret.mean() * 100:+.1f}%  95% [{lo * 100:+.1f}, {hi * 100:+.1f}]   control {C.ret.mean() * 100:+.1f}%")
    ok = len(A) >= 150 and A.news.nunique() >= 40 and (clv * 100 >= 1.0)
    print("PRE-REGISTERED PASS MARK:", "sample size met" if len(A) >= 150 and len(ev) >= 40 else "SAMPLE TOO SMALL: not enough data")
    print("descriptive splits (affected only; exploratory):")
    for nm, key in (("status", "status"), ("market", "market")):
        print("  ", nm, {k: (len(v), round(v.clv.mean() * 100, 2), round(v.hit.mean() - v.qT.mean(), 3)) for k, v in A.groupby(key)})
    A2 = A.assign(when=pd.cut(A.hrs_before, [0, 24, 72, 200], labels=["<24h", "24-72h", ">72h"]))
    print("   time to kickoff", {str(k): (len(v), round(v.clv.mean() * 100, 2), round(v.hit.mean() - v.qT.mean(), 3)) for k, v in A2.groupby("when", observed=True)})
