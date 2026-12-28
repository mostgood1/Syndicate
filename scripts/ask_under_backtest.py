"""Usage: python scripts/ask_under_backtest.py [rows.csv]; then python scripts/ask_under_analyse.py rows.csv. Under legs vs the book, NFL 2026 weeks 4-15. Tables refit through 2025 (so 2026 is out of sample). Quotes: DraftKings last pre-kickoff over+under pair per player/market/line,
read from the live fleet's book_quotes log through the read-only login. ESPN/nflverse pack for actuals. Read-only."""
import sys, json, subprocess, math, gzip, datetime as dt
import numpy as np, pandas as pd
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import build_ticket_tables as B
PACK = __import__("os").path.expanduser("~/nfl_history_pack")
st = B.load(PACK)
for stat, col in B.STATS.items():
    st = B.add_pre(st, col)
tabs = {stat: B.fit_tables(st, stat, col, through=2025) for stat, col in B.STATS.items()}
MARKET = {"Receptions": "rec", "Receiving Yards": "rec_yds", "Rushing Yards": "rush_yds", "Rushing Attempts": "car", "Passing Yards": "pass_yds", "Passing Attempts": "att", "Passing TDs": "pass_td"}
sch = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "gameday", "game_type"])
sch = sch[(sch.season == 2026) & (sch.game_type == "REG")]
week_of = {str(r.gameday)[:10]: int(r.week) for r in sch.itertuples()}
s26 = st[(st.season == 2026)]
idx = {(B.nk(r.player_display_name), int(r.week)): r for r in s26.itertuples()}
def imp(a): return 100 / (a + 100) if a > 0 else -a / (-a + 100)
def dec(a): return 1 + a / 100 if a > 0 else 1 + 100 / -a
rows = []
dates = sorted(week_of)
for d in dates:
    if d < "2026-10-04": continue
    p = subprocess.run(["ssh", "-n", "syndicate-ro", f"zcat /home/mostgood/syndicate-prod/data/nfl_source/tracking/book_quotes/{d}.jsonl.gz"], capture_output=True, text=True)
    last = {}
    for l in p.stdout.splitlines():
        try: q = json.loads(l)
        except ValueError: continue
        if q.get("kind") != "prop" or q.get("bookmaker") != "draftkings" or q.get("market") not in MARKET or q.get("line") is None or q.get("selection") not in ("over", "under"): continue
        if q.get("snapshot_ts", "") > q.get("commence_time", "9"): continue
        k = (q["event_id"], q["player_name"], q["market"], float(q["line"]), q["selection"])
        if k not in last or q["snapshot_ts"] >= last[k]["snapshot_ts"]: last[k] = q
    wk = week_of[d]
    n_pairs = 0
    for (ev, pl, mk, line, sel), q in last.items():
        if sel != "over": continue
        u = last.get((ev, pl, mk, line, "under"))
        if not u: continue
        n_pairs += 1
        r = idx.get((B.nk(pl), wk))
        if r is None: continue
        stat = MARKET[mk]; col = B.STATS[stat]
        pre = getattr(r, f"pre_{col}", None)
        if pre is None or pre != pre or pre < B.MIN_PRE[stat]: continue
        pa = B.p_at_least(tabs[stat], r.position, pre, math.ceil(line))
        if not pa: continue
        act = getattr(r, col)
        if act != act: continue
        po, pu = imp(q["price"]), imp(u["price"])
        book_u = pu / (po + pu)
        rows.append(dict(date=d, week=wk, event=ev, player=pl, stat=stat, line=line, ours_o=pa[0], ours_u=1 - pa[0], book_u=book_u, book_o=1 - book_u, price_o=q["price"], price_u=u["price"], actual=float(act), n_bin=pa[1], hold=po + pu - 1))
    print(d, "pairs", n_pairs, "rows so far", len(rows), file=sys.stderr, flush=True)
df = pd.DataFrame(rows); df.to_csv((sys.argv[1] if len(sys.argv) > 1 else "ask_under_rows.csv"), index=False)
print(len(df), "pairs with a tested number")
