"""NFL adapter: our as-published numbers (only games whose projection file was generated BEFORE kickoff) vs the nflverse closing line; 2025 rebuilds reported apart.
Usage: pregame_gap_nfl_adapter.py NFLDIR OUT_TXT   (NFLDIR has sched_all.csv and proj/wk*.csv (2026), proj/y25_wk*.csv (2025 rebuilds))"""
import sys, os, csv, glob, json, datetime as dt, zoneinfo, importlib.util, statistics
W, OUT = sys.argv[1:3]
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G)
G.US = ("nflverse",); G.NEED = 1
ny = zoneinfo.ZoneInfo("America/New_York")
def f(x):
    try: return float(x)
    except (TypeError, ValueError): return None
S = {r["game_id"]: r for r in csv.DictReader(open(f"{W}/sched_all.csv"))}
CSPATH = sys.argv[3] if len(sys.argv) > 3 else None
NICK = {"cardinals": "ARI", "falcons": "ATL", "ravens": "BAL", "bills": "BUF", "panthers": "CAR", "bears": "CHI", "bengals": "CIN", "browns": "CLE", "cowboys": "DAL", "broncos": "DEN", "lions": "DET", "packers": "GB", "texans": "HOU", "colts": "IND", "jaguars": "JAX", "chiefs": "KC", "raiders": "LV", "chargers": "LAC", "rams": "LA", "dolphins": "MIA", "vikings": "MIN", "patriots": "NE", "saints": "NO", "giants": "NYG", "jets": "NYJ", "eagles": "PHI", "steelers": "PIT", "49ers": "SF", "seahawks": "SEA", "buccaneers": "TB", "titans": "TEN", "commanders": "WAS"}
def cs_extra():
    """as-published numbers from the daily cheat-sheet builds, stamped before kickoff; returns {game_id: row like a projection csv row}"""
    if not CSPATH: return {}
    byk = {(r["gameday"], r["home_team"], r["away_team"]): r for r in S.values()}
    ex = {}
    for day, v in json.load(open(CSPATH)).items():
        if not v: continue
        ga = dt.datetime.fromisoformat(v["generated_at"].replace("Z", "+00:00")).timestamp()
        for r in v["rows"]:
            if not r["commence"]: continue
            ck = dt.datetime.fromisoformat(r["commence"].replace("Z", "+00:00"))
            if ck.timestamp() <= ga + 300: continue
            h = NICK.get((r["home"] or "").split()[-1].lower()); a = NICK.get((r["away"] or "").split()[-1].lower())
            gd = ck.astimezone(ny).strftime("%Y-%m-%d"); s = byk.get((gd, h, a))
            if not s: continue
            e = ex.setdefault(s["game_id"], dict(game_id=s["game_id"], generated_at=v["generated_at"].replace("Z", "+00:00"), margin_mean=None, total_mean=None, home_win_rate=None))
            if r["market"] == "totals": e["total_mean"] = str(r["proj"])
            elif r["market"] == "spreads":
                e["margin_mean"] = str(r["proj"] if r["proj_side"] == r["home"] else -r["proj"])
    return {k: v for k, v in ex.items() if v["margin_mean"] is not None and v["total_mean"] is not None}
def frames_for(pattern, published_only):
    fr = {}; skipped = 0
    srcs = [csv.DictReader(open(fn)) for fn in sorted(glob.glob(pattern))]
    if published_only and CSPATH: srcs.append(list(cs_extra().values()))
    for src in srcs:
        for r in src:
            s = S.get(r["game_id"])
            if not s or s["home_score"] in ("", "NA") or f(s["spread_line"]) is None: continue
            kick = dt.datetime.fromisoformat(s["gameday"] + "T" + (s["gametime"] or "13:00")).replace(tzinfo=ny).timestamp()
            gen = dt.datetime.fromisoformat(r["generated_at"]).timestamp()
            if published_only and gen >= kick: skipped += 1; continue
            if r["game_id"] in fr and ((fr[r["game_id"]]["gen_at"] >= gen) if published_only else (fr[r["game_id"]]["gen_at"] <= gen)): continue   # published games: keep the LAST version saved before kickoff; rebuilds: earliest
            hs, as_ = f(s["home_score"]), f(s["away_score"]); sl = f(s["spread_line"]); tl = f(s["total_line"])
            po = f(s["over_odds"]) or -110; pu = f(s["under_odds"]) or -110; ph = f(s["home_spread_odds"]) or -110; pa = f(s["away_spread_odds"]) or -110
            snap = {"nflverse": {"spread": (-sl, ph, pa), "total": (tl, po, pu), "ml": (f(s["home_moneyline"]), f(s["away_moneyline"]))}}
            fr[r["game_id"]] = dict(sport="nfl", season=int(s["season"]), game=r["game_id"], date=s["gameday"], week=int(s["week"]), group="regular" if s["game_type"] == "REG" else "postseason", gen_at=gen, kick=kick,
                                    model_margin=(-f(r["margin_mean"]) if (r.get("home_team") and r.get("home_team") == s["away_team"] and f(r["margin_mean"]) is not None) else f(r["margin_mean"])), model_total=f(r["total_mean"]), model_pwin_home=(1 - f(r["home_win_rate"]) if (r.get("home_team") and r.get("home_team") == s["away_team"] and f(r["home_win_rate"]) is not None) else f(r["home_win_rate"])), margin=hs - as_, total=hs + as_, snap={"close": snap, "pub": snap})
    return list(fr.values()), skipped
import json
EXC = {"under 2": (0, 2), "2-4": (2, 4), "4-7": (4, 7), "7-10 (exclusive)": (7, 10), "10+ (side)": (10, None)}
CARDS, OTHER = [], []
out = []; P = out.append
for label, pat, pub in (("2026 as published (generated before kickoff)", f"{W}/proj/wk*.csv", True), ("2025 rebuilt on 2026-08-01 (NOT as published)", f"{W}/proj/y25_wk*.csv", False)):
    fr, sk = frames_for(pat, pub)
    json.dump(fr, open(OUT.replace(".txt", ".frames.json" if pub else ".rebuilt.frames.json"), "w"))
    P(f"\n##### {label}: {len(fr)} games graded" + (f" ({sk} projections skipped because the file was written after kickoff)" if pub else ""))
    if len(fr) < 10: continue
    res = G.grade(fr, 99, books=("nflverse",), views=("close",))
    src = "as_published" if pub else "rebuilt"
    for r in res["rows"]:
        if r["period"] != "all" or r["market"] == "moneyline" or r["side"] == "both" or r["band"] not in EXC or r["group"] != "regular": continue
        lo, hi = EXC[r["band"]]; n, w, pu = r["games"], r["wins"], r.get("pushes", 0)
        rng = f"{lo:g} or more points" if hi is None else (f"under {hi:g} points" if lo == 0 else f"{lo:g} to under {hi:g} points")
        what = f"our {r['side']} side of the {r['market']}"; push_txt = f" ({pu} push{'es' if pu != 1 else ''} not counted)" if pu else ""
        sent = (f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.0f}% per unit staked. Too few games to judge." if n < 30 else
                f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.1f}% per unit staked (90% range {100*r['lo']:+.0f}% to {100*r['hi']:+.0f}%). We can't tell it apart from luck.")
        c = dict(market=r["market"], phase="pregame", side=r["side"], gap_min=lo, gap_max=hi, games=n, wins=w, losses=n - w, pushes=pu, roi=round(r["ret"], 4), roi_lo=round(r["lo"], 4) if r["lo"] is not None else None, roi_hi=round(r["hi"], 4) if r["hi"] is not None else None,
                 book="closing line (nflverse)", group="regular", price_basis="closing line and its listed price (nflverse), flat 1 unit, pushes void (not counted in games)", seasons=["2026"] if pub else ["2025"], source=src, verdict="can't tell", too_few_games=(n < 30), line=sent)
        (CARDS if pub else OTHER).append(c)
    for k, v in res["accuracy"].items():
        for mk in ("margin", "total"):
            d = v[mk]
            if d and k[1] == "regular": P(f"  accuracy {mk:6s} games {d['games']:3d} ours {d['ours']:.2f} line {d['market']:.2f} diff {d['diff']:+.2f} [90% {d['lo']:+.2f}, {d['hi']:+.2f}]")
    for r in res["rows"]:
        if r["period"] == "all" and r["side"] == "both" and r["band"] in ("all", "7+", "under 2", "2-4", "4-7") and r["group"] == "regular" and r["games"] >= 5:
            P(f"  {r['market']:9s} {r['band']:8s} {r['games']:3d}g {r['wins']:3d}w {100*r['ret']:+6.1f}% [{100*r['lo']:+5.1f},{100*r['hi']:+5.1f}] (standard listed prices)")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))

cards_path = OUT.replace(".txt", "_cards.json")
json.dump(dict(cells=CARDS, other_views=OTHER), open(cards_path, "w"), indent=1)
