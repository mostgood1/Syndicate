"""NFL: the market's own miss at the close, by situation, across seasons (nflverse closing lines + finals). Find on FIND seasons, check on CHECK seasons.
Usage: pregame_gap_nfl_market_miss.py SCHEDULES_CSV OUT_TXT [FIND_LAST_SEASON=2023] [FIRST_SEASON=2017]   Prereg: amendment 2."""
import sys, csv, random, collections, statistics
SC, OUT = sys.argv[1], sys.argv[2]; FL = int(sys.argv[3]) if len(sys.argv) > 3 else 2023; FS = int(sys.argv[4]) if len(sys.argv) > 4 else 2017
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
def f(x):
    try: return float(x)
    except (TypeError, ValueError): return None
def boot(v, n=2000):
    if len(v) < 5: return None
    r = random.Random(20270101); m = len(v); xs = sorted(sum(v[r.randrange(m)] for _ in range(m)) / m for _ in range(n)); return xs[int(.05 * n)], xs[int(.95 * n)]
rows = []
for r in csv.DictReader(open(SC)):
    s = int(r["season"])
    if s < FS or r["game_type"] != "REG" and r["game_type"] not in ("WC", "DIV", "CON", "SB"): continue
    if r["home_score"] in ("", "NA") or f(r["spread_line"]) is None or f(r["total_line"]) is None: continue
    hs, as_ = f(r["home_score"]), f(r["away_score"]); sl = f(r["spread_line"])   # positive = home favored
    hl = -sl                                                                    # book convention: home line
    m = hs - as_; t = hs + as_
    ph = f(r["home_spread_odds"]) or -110; pa = f(r["away_spread_odds"]) or -110; po = f(r["over_odds"]) or -110
    fav_home = sl > 0
    def bet(win_margin, px):
        return None if win_margin == 0 else ((dec(px) - 1) if win_margin > 0 else -1.0)
    rets = {}
    if sl != 0:
        rets["spread: bet favorite"] = bet((m + hl) if fav_home else (-m - hl), ph if fav_home else pa)
    if sl != 0:
        rets["spread: bet underdog"] = bet((-m - hl) if fav_home else (m + hl), pa if fav_home else ph)
    rets["spread: bet home team"] = bet(m + hl, ph)
    rets["spread: bet road team"] = bet(-m - hl, pa)
    rets["total: bet over"] = bet(t - f(r["total_line"]), po)
    rets["total: bet under"] = bet(f(r["total_line"]) - t, f(r["under_odds"]) or -110)
    hr, ar = f(r["home_rest"]), f(r["away_rest"]); wk = int(r["week"]); tl = f(r["total_line"]); wind = f(r["wind"]); temp = f(r["temp"])
    gt = r["gametime"] or "13:00"; hour = int(gt.split(":")[0])
    tags = {"division game": "division" if r["div_game"] == "1" else "non-division",
            "rest": ("either team 6 days or fewer" if min(x for x in (hr, ar) if x is not None) <= 6 else ("either team 10+ days (bye)" if max(x for x in (hr, ar) if x is not None) >= 10 else "normal rest")) if hr is not None and ar is not None else None,
            "rest edge": ("home has 2+ more days" if hr - ar >= 2 else ("away has 2+ more days" if ar - hr >= 2 else "about even")) if hr is not None and ar is not None else None,
            "roof": "dome/closed" if r["roof"] in ("dome", "closed") else "open air",
            "slot": r["weekday"] + (" night" if r["weekday"] in ("Thursday", "Monday") else (" primetime" if hour >= 19 else (" early" if hour < 15 else " late"))) if r["weekday"] == "Sunday" else r["weekday"] + " night",
            "stage": "postseason" if r["game_type"] != "REG" else ("weeks 1-4" if wk <= 4 else ("weeks 5-9" if wk <= 9 else ("weeks 10-14" if wk <= 14 else "weeks 15-18"))),
            "spread size": "under 3" if abs(sl) < 3 else ("3 to under 7" if abs(sl) < 7 else "7 or more"),
            "wind": "wind 15+ mph" if wind is not None and wind >= 15 and r["roof"] not in ("dome", "closed") else "no strong wind",
            "cold": "32F or colder" if temp is not None and temp <= 32 and r["roof"] not in ("dome", "closed") else "not cold",
            "total size": "total 48 or more" if tl >= 48 else ("total 40 or less" if tl <= 40 else "total 41-47"),
            "site": "neutral" if r["location"] == "Neutral" else "home team's field"}
    rows.append(dict(season=s, tags={k: v for k, v in tags.items() if v}, rets=rets))
out = []; P = out.append
P(f"NFL market-miss splits. Games with closing lines and results: {len(rows)} (seasons {FS}-{max(r['season'] for r in rows)}). Find = {FS}-{FL}, check = {FL+1}+. Prices: listed spread/total prices (else -110).")
reads = 0; cands = []
tagnames = sorted({k for r in rows for k in r["tags"]})
for tg in tagnames:
    for v in sorted({r["tags"][tg] for r in rows if tg in r["tags"]}):
        for test in ("spread: bet favorite", "spread: bet underdog", "spread: bet home team", "spread: bet road team", "total: bet over", "total: bet under"):
            fnd = [r["rets"][test] for r in rows if r["tags"].get(tg) == v and r["season"] <= FL and r["rets"].get(test) is not None]
            chk = [r["rets"][test] for r in rows if r["tags"].get(tg) == v and r["season"] > FL and r["rets"].get(test) is not None]
            if len(fnd) < 30: continue
            reads += 1; cf = boot(fnd); cc = boot(chk) if len(chk) >= 5 else None
            rf = sum(fnd) / len(fnd); rc = sum(chk) / len(chk) if chk else float("nan")
            dirn = 1
            ok = len(fnd) >= 60 and cf and (cf[0] > 0) and len(chk) >= 30 and dirn * rc >= .03 and cc and cc[0] > 0
            found = len(fnd) >= 60 and cf and (cf[0] > 0)
            tag = "  <== HOLDS in the check" if ok else ("  (clear in find, not confirmed)" if found else "")
            if ok: cands.append((tg, v, test))
            P(f"  {tg:12s} {v:28s} {test:22s} find {len(fnd):4d}g {100*rf:+6.1f}% [{100*cf[0]:+5.1f},{100*cf[1]:+5.1f}] | check {len(chk):3d}g {100*rc:+6.1f}%" + (f" [{100*cc[0]:+5.1f},{100*cc[1]:+5.1f}]" if cc else "") + tag)
P(f"\nSplits read: {reads}. Holds in the check: {len(cands)} {cands}. About {reads*0.05:.0f} would look clear in the find period by luck alone (5% of cells at a 90% range, counting only the winning direction). A bet that loses more than the vig is not an edge: only the OPPOSITE side, tested in its own row, can be.")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
