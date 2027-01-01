"""Shared grader: our record when our published pregame number disagreed with the line. One set of questions, splits and honesty rules for every sport.
The SPORT ADAPTER builds a list of game dicts (see FRAME below); this module grades them.  Preregistration: .syndicate/prereg_2027-01-01_pregame_gap_record_all_sports.md
FRAME (one dict per game): sport, season, game, date (YYYY-MM-DD), week (int), group ('regular'|'postseason'), gen_at (epoch), kick (epoch),
  model_margin (home minus away), model_total, model_pwin_home, margin (actual home minus away), total (actual),
  snap: {'pub': {book: {'spread': (line_home, px_home, px_away) , 'total': (line, px_over, px_under), 'ml': (px_home, px_away)}}, 'close': {...}}
Usage as a library: grade(frames, train_weeks_max, books=('fanatics','draftkings',...)) -> dict with 'cells', 'accuracy', 'counts'."""
import statistics, random, collections, math
US = ("fanatics", "draftkings", "fanduel", "betmgm", "caesars")
BANDS_PTS = ((0, 2, "under 2"), (2, 4, "2-4"), (4, 7, "4-7"), (7, 1e9, "7+"))
BANDS_P = ((0, .05, "under 5 pts"), (.05, .10, "5-10 pts"), (.10, .20, "10-20 pts"), (.20, 1, "20+ pts"))
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
def band(v, bands):
    v = abs(v)
    for lo, hi, nm in bands:
        if lo <= v < hi: return nm
def novig(a, b):
    ia, ib = 1 / dec(a), 1 / dec(b); s = ia + ib; return ia / s
NEED = 3
SCALE_TOTAL = 1.0   # hockey totals are in goals: set 4.0 so the gap bands (2/4/7) read as half a goal, 1 goal, 1.75 goals
def consensus(snap, mkt, idx=0, need=None):
    need = NEED if need is None else need
    vals = [v[mkt][idx] for b, v in snap.items() if b in US and v.get(mkt)]
    return statistics.median(vals) if len(vals) >= need else None
def boot(rets, n=2000, seed=20270101):
    if len(rets) < 5: return None
    r = random.Random(seed); m = len(rets); xs = sorted(sum(rets[r.randrange(m)] for _ in range(m)) / m for _ in range(n)); return xs[int(.05 * n)], xs[int(.95 * n)]
def bets(fr, view, book):
    """All bets for one game at one price view and one book: list of (market, side, band, ret, consensus_gap)."""
    snap = fr["snap"].get(view) or {}; out = []
    b = snap.get(book)
    if not b: return out
    m = fr["margin"]; t = fr["total"]
    cl = consensus(snap, "spread")
    if b.get("spread") and cl is not None and fr.get("model_margin") is not None:
        gap = fr["model_margin"] + cl          # our margin minus the market's (market margin = -line)
        home = gap > 0; line, ph, pa = b["spread"]; px = ph if home else pa; ln = line if home else -line
        res = (m + ln) if home else (-m + ln)   # >0 cover
        fav = (cl < 0) if home else (cl > 0)
        ret = None if res == 0 else ((dec(px) - 1) if res > 0 else -1.0)
        out.append(("spread", "favorite" if fav else "underdog", band(gap, BANDS_PTS), ret, gap))
    ct = consensus(snap, "total")
    if b.get("total") and ct is not None and fr.get("model_total") is not None:
        gap = (fr["model_total"] - ct) * SCALE_TOTAL; over = gap > 0; line, po, pu = b["total"]; px = po if over else pu
        res = (t - line) if over else (line - t)
        ret = None if res == 0 else ((dec(px) - 1) if res > 0 else -1.0)
        out.append(("total", "over" if over else "under", band(gap, BANDS_PTS), ret, gap))
    if b.get("ml") and fr.get("model_pwin_home") is not None:
        ph_, pa_ = b["ml"]; imp = novig(ph_, pa_); gap = fr["model_pwin_home"] - imp; home = gap > 0; px = ph_ if home else pa_
        won = (m > 0) if home else (m < 0)
        if m == 0: ret = None
        else: ret = (dec(px) - 1) if won else -1.0
        side = ("favorite" if (imp > .5) == home else "underdog")
        out.append(("moneyline", side, band(gap, BANDS_P), ret, gap))
    return out
def guard(frames, view="pub", min_n=100):
    """Two checks every grade runs (2027-01-01, after the NHL day-file leak). Returns (kept_frames, dropped_count, flags).
    1. Refuse any prediction written at or after the start (gen_at >= kick): it may have seen the game.
    2. Flag a sport whose number beats the line by an implausible margin: mean absolute miss lower than the line's by 0.5 points
       (margin or total), or a win-probability Brier lower than the no-vig price's by 0.01, on at least min_n games.
    NOTE (2027-01-01, NHL owner): a pregame stamp is NOT enough when a number was rebuilt later. The inputs need a date cutoff too:
    NHL day-file raw numbers include that day's own game in the team ratings (459 games, rebuilt through the day before: raw Brier
    0.2313 -> 0.2343). Treat any rebuilt/as-of number (NFL Monday files, rebuilt football weeks) as flattering unless its ratings
    are cut off before that game's week; grade only stamped numbers as our record, and label the rest 'rebuilt after the game'."""
    kept = [f for f in frames if f.get("gen_at") is None or f.get("kick") is None or f["gen_at"] < f["kick"]]
    flags = []
    for mk, a, b, sg in (("margin", "model_margin", "margin", "spread"), ("total", "model_total", "total", "total")):
        d = []
        for f in kept:
            c = consensus(f["snap"].get(view) or {}, sg)
            if c is None or f.get(a) is None: continue
            line = -c if mk == "margin" else c
            d.append(abs(f[b] - line) - abs(f[b] - f[a]))
        if len(d) >= min_n and sum(d) / len(d) > 0.5: flags.append(f"IMPLAUSIBLE {mk}: our miss is {sum(d)/len(d):.2f} points smaller than the line's on {len(d)} games; check for a leak")
    br = []
    for f in kept:
        p = f.get("model_pwin_home"); b_ = None
        for bk in US:
            m = (f["snap"].get("close") or {}).get(bk, {}).get("ml")
            if m: b_ = novig(*m); break
        if p is None or b_ is None or f.get("margin") in (None, 0): continue
        y = 1.0 if f["margin"] > 0 else 0.0; br.append((b_ - y) ** 2 - (p - y) ** 2)
    if len(br) >= min_n and sum(br) / len(br) > 0.01: flags.append(f"IMPLAUSIBLE win probability: Brier is {sum(br)/len(br):.4f} lower than the closing no-vig price on {len(br)} games; check for a leak")
    return kept, len(frames) - len(kept), flags
def grade(frames, train_weeks_max, books=("fanatics", "draftkings", "fanduel", "betmgm"), views=("pub", "close")):
    cells = collections.defaultdict(list)   # (view, book, group, market, side, band, period) -> [(game, ret)]
    for fr in frames:
        per = "train" if fr["week"] <= train_weeks_max else "check"
        for view in views:
            for book in books:
                for (mk, sd, bd, ret, gap) in bets(fr, view, book):
                    for pr in ("all", per):
                        cells[(view, book, fr["group"], mk, sd, bd, pr)].append((fr["game"], ret))
                        cells[(view, book, fr["group"], mk, "both", bd, pr)].append((fr["game"], ret))
                        cells[(view, book, fr["group"], mk, "both", "all", pr)].append((fr["game"], ret))
                        if mk in ("spread", "total") and 7 <= abs(gap) < 10: cells[(view, book, fr["group"], mk, sd, "7-10 (exclusive)", pr)].append((fr["game"], ret))
                        if mk in ("spread", "total") and abs(gap) >= 10: cells[(view, book, fr["group"], mk, sd, "10+ (side)", pr)].append((fr["game"], ret))
                        if mk in ("spread", "total") and abs(gap) >= 10: cells[(view, book, fr["group"], mk, "both", "10+ (cumulative)", pr)].append((fr["game"], ret))
    rows = []
    for k, v in sorted(cells.items()):
        rets = [r for _, r in v if r is not None]; pushes = sum(1 for _, r in v if r is None)
        if not rets: continue
        ci = boot(rets)
        rows.append(dict(view=k[0], book=k[1], group=k[2], market=k[3], side=k[4], band=k[5], period=k[6], games=len(rets), wins=sum(1 for r in rets if r > 0), pushes=pushes, ret=sum(rets) / len(rets), lo=ci[0] if ci else None, hi=ci[1] if ci else None))
    # accuracy: our miss vs the consensus line's miss, same games
    acc = {}
    for view in views:
        for grp in ("regular", "postseason"):
            am, mm, at, mt = [], [], [], []
            for fr in frames:
                if fr["group"] != grp: continue
                snap = fr["snap"].get(view) or {}
                cl = consensus(snap, "spread"); ct = consensus(snap, "total")
                if cl is not None and fr.get("model_margin") is not None: am.append(abs(fr["model_margin"] - fr["margin"])); mm.append(abs(-cl - fr["margin"]))
                if ct is not None and fr.get("model_total") is not None: at.append(abs(fr["model_total"] - fr["total"])); mt.append(abs(ct - fr["total"]))
            def d(a, b):
                if len(a) < 5: return None
                diffs = [x - y for x, y in zip(a, b)]; ci = boot(diffs); return dict(games=len(a), ours=statistics.mean(a), market=statistics.mean(b), diff=statistics.mean(diffs), lo=ci[0], hi=ci[1])
            acc[(view, grp)] = dict(margin=d(am, mm), total=d(at, mt))
    return dict(rows=rows, accuracy=acc)
def verdicts(rows, min_train=30, train_ret=.05, check_ret=.03):
    """The registered rule. rows from grade(); returns {(view, book, group, market, side, band): verdict} for cells that have a train period."""
    idx = {(r["view"], r["book"], r["group"], r["market"], r["side"], r["band"], r["period"]): r for r in rows}; out = {}
    for k, r in idx.items():
        if k[-1] != "train": continue
        key = k[:-1]; tr = r; ck = idx.get(key + ("check",))
        if tr["games"] < min_train or tr["ret"] < train_ret: out[key] = "not proven (train n=%d, %+.1f%%)" % (tr["games"], 100 * tr["ret"]); continue
        if not ck or ck["games"] < min_train: out[key] = "not proven (check n=%d too few)" % (ck["games"] if ck else 0); continue
        if ck["ret"] < 0: out[key] = "loses in the check"; continue
        out[key] = "HOLDS" if ck["ret"] >= check_ret and ck["lo"] is not None and ck["lo"] > 0 else "not proven (check %+.1f%%, lower %+.1f)" % (100 * ck["ret"], 100 * (ck["lo"] or 0))
    return out

EXC_BANDS = {"under 2": (0, 2), "2-4": (2, 4), "4-7": (4, 7), "7-10 (exclusive)": (7, 10), "10+ (side)": (10, None)}
def card_cells(res, ver, view, book, group, seasons, source, book_label=None):
    """Non-overlapping record cells for season_record_cards.json (spread: favorite/underdog, total: over/under). Verdicts are only 'holds up' or 'can't tell'."""
    out = []
    for r in res["rows"]:
        if r["period"] != "all" or r["market"] == "moneyline" or r["side"] == "both" or r["band"] not in EXC_BANDS: continue
        if (r["view"], r["book"], r["group"]) != (view, book, group): continue
        lo, hi = EXC_BANDS[r["band"]]; n, w, pu = r["games"], r["wins"], r.get("pushes", 0)
        verdict = "holds up" if ver.get((r["view"], r["book"], r["group"], r["market"], r["side"], r["band"])) == "HOLDS" else "can't tell"
        rng = f"{lo:g} or more points" if hi is None else (f"under {hi:g} points" if lo == 0 else f"{lo:g} to under {hi:g} points")
        what = f"our {r['side']} side of the {r['market']}"; push_txt = f" ({pu} push{'es' if pu != 1 else ''} not counted)" if pu else ""
        sent = (f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.0f}% per unit staked. Too few games to judge." if n < 30 else
                f"When we were {rng} from the line, {what} went {w}-{n-w} over {n} games{push_txt}, a return of {100*r['ret']:+.1f}% per unit staked (90% range {100*r['lo']:+.0f}% to {100*r['hi']:+.0f}%). " + ("It holds up under our test." if verdict == "holds up" else "We can't tell it apart from luck."))
        out.append(dict(market=r["market"], phase="pregame", side=r["side"], gap_min=lo, gap_max=hi, games=n, wins=w, losses=n - w, pushes=pu, roi=round(r["ret"], 4), roi_lo=round(r["lo"], 4) if r["lo"] is not None else None, roi_hi=round(r["hi"], 4) if r["hi"] is not None else None,
                        book=book_label or book, group=group, price_basis=("price when we published" if view == "pub" else "closing price (last quote before kickoff)") + f", {book_label or book}'s own line, flat 1 unit, pushes void (not counted in games)", seasons=seasons, source=source, verdict=verdict, too_few_games=(n < 30), line=sent))
    return out
