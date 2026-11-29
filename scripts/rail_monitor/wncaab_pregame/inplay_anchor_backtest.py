"""Read-only backtest, nice 19 (lane wncaab-inplay-anchor-test; user 11-28 ~7:20 PM CST "Test the in-play anchor").

On WNCAAB games that DID have a pregame close, how far does a pregame-equivalent margin backed out of the FIRST
IN-PLAY full-game spread land from that close? It tests a rule that would anchor the ~25% of priced games no book
prices before tip (`findings_2026-11-28_wncaab_pregame_anchor.md`).

Inputs, all on the fleet disk (run from the fleet checkout `~/Syndicate` with its venv):
  quote log   wncaab_source/tracking/book_quotes/<Central date>.jsonl    (what the anchor reads)
  scoreboard  wncaab_source/data/scoreboard/scoreboard_<date>.json       (ESPN ids, names, final score)
  pregame sim wncaab_source/data/pregame_sim/pregame_sim_<date>.json     (the raw sim margin: option 3)
  plays       wncaab_source/data/processed/pbp_events/2027/<espn id>.jsonl.gz  (wall clock, period, clock, score)

The close is the PRODUCTION rule (`live_resim.home_spread_quotes` + `closing_home_margin`, cutoff = the first play's
wall clock); the team join is production's `_join_key`.

In-play quote: a full-game home spread whose book_updated_at is at or after the tip (a pregame line captured after
the tip is NOT in-play and would agree with the close trivially). Its game state is the last play at or before the
book's update time (capture time when the book gives none): home lead L, share of regulation left f.
  backout = (-line - L) / f        (home margin = -home spread; live spreads settle on the full-game score)
Estimators per game: E_all = median over books of each book's FIRST in-play backout; E_first = median of the in-play
quotes at the game's first in-play capture instant (what the rule could compute first); E_br = BetRivers' first.

Usage: python inplay_anchor_backtest.py <first Central date> <last Central date>"""
import gzip
import json
import math
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from statistics import mean, median, pstdev

sys.path.insert(0, os.path.expanduser("~/Syndicate"))
from syndicate.features.ncaab.live_resim import _join_key, closing_home_margin, home_spread_quotes  # noqa: E402

LEAGUE = "wncaab"
DATA = os.path.expanduser("~/syndicate-prod/data/wncaab_source")
PERIODS, PERIOD_S = 4, 600
EXCHANGES = {"kalshi", "polymarket"}
D0, D1 = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])


def utc(v):
    t = str(v or "").strip()
    if not t:
        return None
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def frac_left(period, clock_left):
    if period > PERIODS:
        return 0.0
    return max(0.0, min(1.0, ((PERIODS - period) * PERIOD_S + max(0.0, min(float(clock_left), PERIOD_S)))
                        / float(PERIODS * PERIOD_S)))


def read_rows(day):
    p = os.path.join(DATA, "tracking", "book_quotes", day + ".jsonl")
    out = []
    if os.path.exists(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def plays_for(eid):
    p = os.path.join(DATA, "data", "processed", "pbp_events", "2027", f"{eid}.jsonl.gz")
    if not os.path.exists(p):
        return None
    plays = []
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        for line in fh:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            w = utc(e.get("wallclock"))
            if w is None or e.get("home_score") is None:
                continue
            plays.append((w, int(e.get("seq") or 0), int(e.get("period") or 1), float(e.get("clock_left") or 0.0),
                          int(e["home_score"]), int(e["away_score"])))
    plays.sort(key=lambda x: (x[0], x[1]))
    return plays


def state_at(plays, t):
    """The last play at or before t (plays sorted by wall clock, then seq)."""
    from bisect import bisect_right

    i = bisect_right([p[0] for p in plays], t)
    return plays[i - 1] if i else None


def stats(xs):
    if not xs:
        return "n 0"
    n = len(xs)
    m = mean(xs)
    ci = 1.96 * pstdev(xs) / math.sqrt(n - 1) if n > 1 else float("nan")
    a = [abs(x) for x in xs]
    w = lambda k: sum(1 for x in a if x <= k) / n  # noqa: E731
    return (f"n {n}  median|e| {median(a):.2f}  mean e {m:+.2f} (95% CI {m - ci:+.2f}..{m + ci:+.2f})  "
            f"<=1 {w(1):.0%}  <=2 {w(2):.0%}  <=3 {w(3):.0%}  max|e| {max(a):.1f}")


games = []
d = D0
while d <= D1:
    day = d.isoformat()
    d += timedelta(days=1)
    rows = read_rows(day)
    quotes = home_spread_quotes(LEAGUE, day, rows=rows)  # production: close input
    inplay = defaultdict(list)  # (home_key, away_key) -> [(state_time, capture, book, line)]
    for r in rows:
        if (r.get("market") != "spreads" or r.get("selection") != "home"
                or str(r.get("segment") or "full") not in ("full", "full_game") or r.get("line") is None):
            continue
        cap = utc(r.get("snapshot_ts") or r.get("captured_at"))
        if cap is None:
            continue
        try:
            line = float(r["line"])
        except (TypeError, ValueError):
            continue
        key = (_join_key(LEAGUE, r.get("home_team")), _join_key(LEAGUE, r.get("away_team")))
        inplay[key].append((utc(r.get("book_updated_at")), cap, str(r.get("bookmaker") or ""), line))
    sb_path = os.path.join(DATA, "data", "scoreboard", f"scoreboard_{day}.json")
    sim_path = os.path.join(DATA, "data", "pregame_sim", f"pregame_sim_{day}.json")
    sb = json.load(open(sb_path)) if os.path.exists(sb_path) else {"games": []}
    sims = (json.load(open(sim_path)) if os.path.exists(sim_path) else {}).get("games") or {}
    for g in sb.get("games") or []:
        eid = str(g.get("event_id") or "")
        h, a = g.get("home") or {}, g.get("away") or {}
        hk, ak = _join_key(LEAGUE, h.get("name")), _join_key(LEAGUE, a.get("name"))
        flip = None
        for key, f_ in (((hk, ak), False), ((ak, hk), True)):
            if quotes.get(key) or inplay.get(key):
                flip, qkey = f_, key
                break
        if flip is None:
            continue  # no book ever priced it: not in the population
        plays = plays_for(eid)
        rec = {"day": day, "eid": eid, "name": f"{a.get('short_name') or a.get('name')} @ {h.get('short_name') or h.get('name')}",
               "plays": plays is not None}
        if not plays:
            games.append(rec)
            continue
        # pbp orientation vs the scoreboard's (a neutral site can be re-oriented on the scoreboard)
        fh_, fa_ = plays[-1][4], plays[-1][5]
        pflip = (fh_, fa_) == (a.get("score"), h.get("score")) and (fh_, fa_) != (h.get("score"), a.get("score"))
        sgn = -1.0 if flip else 1.0  # quote orientation -> scoreboard home orientation
        tip = plays[0][0]
        close = closing_home_margin(quotes.get(qkey) or (), tip=tip)
        rec["close"] = None if close is None else sgn * close[0]
        rec["close_books"] = 0 if close is None else close[1]
        # cross-book dispersion at the close (yardstick): each book's last pre-tip line
        last = {}
        for seen, book, line, _c in quotes.get(qkey) or ():
            if seen < tip and (book not in last or seen > last[book][0]):
                last[book] = (seen, -line * sgn)
        if close is not None and len(last) >= 2:
            rec["close_disp"] = median(abs(v - rec["close"]) for _s, v in last.values())
        rec["pre_last"] = {b: (s, v) for b, (s, v) in last.items()}
        sim = sims.get(eid)
        if isinstance(sim, dict) and sim.get("home_margin_mean") is not None:
            sm = float(sim["home_margin_mean"])
            if str((sim.get("home") or {}).get("espn_id") or "") == str(a.get("espn_id")):
                sm = -sm
            rec["sim"] = sm
        if h.get("score") is not None and a.get("score") is not None:
            rec["final"] = float(h["score"]) - float(a["score"])
        # in-play quotes: book updated at/after the tip
        firsts, allq = {}, []
        for upd, cap, book, line in sorted(inplay.get(qkey) or (), key=lambda x: x[1]):
            if book in EXCHANGES:
                continue  # strike ladders, several lines per capture (measured 11-21..11-27: kalshi only)
            if upd is not None and upd < tip:
                continue  # a pregame line captured late, not in-play
            if upd is None and cap < tip + timedelta(seconds=60):
                continue
            t = upd if upd is not None else cap
            st = state_at(plays, t)
            if st is None:
                continue
            lead = st[4] - st[5]
            if pflip:
                lead = -lead
            f = frac_left(st[2], st[3])
            if f < 0.5:
                continue
            bo = (-line * sgn - lead) / f
            q = {"cap": cap, "t": t, "book": book, "line": line * sgn, "lead": lead, "f": f, "bo": bo,
                 "min_after_tip": (cap - tip).total_seconds() / 60.0, "no_upd": upd is None}
            allq.append(q)
            if book not in firsts:
                firsts[book] = q
        rec["allq"] = allq
        if firsts:
            first_cap = min(q["cap"] for q in firsts.values())
            at_first = [q for q in firsts.values() if (q["cap"] - first_cap).total_seconds() <= 5]
            rec["E_first"] = median(q["bo"] for q in at_first)
            rec["first_f"] = median(q["f"] for q in at_first)
            rec["first_min"] = min(q["min_after_tip"] for q in at_first)
            rec["first_books"] = ",".join(sorted(q["book"] for q in at_first))
            rec["first_lead"] = at_first[0]["lead"]
            rec["E_all"] = median(q["bo"] for q in firsts.values())
            rec["n_books"] = len(firsts)
            # robust variant: the median of the game's first 3 in-play quotes (any book, capture order); needs >= 2
            first3 = allq[:3]
            if len(first3) >= 2:
                rec["E_first3"] = median(q["bo"] for q in first3)
                rec["first3_f"] = min(q["f"] for q in first3)
                rec["first3_min"] = max(q["min_after_tip"] for q in first3)
            if "betrivers" in firsts:
                rec["E_br"] = firsts["betrivers"]["bo"]
                rec["br_f"] = firsts["betrivers"]["f"]
        games.append(rec)

print(f"WNCAAB in-play anchor backtest, tip days {D0}..{D1} (Central), read {datetime.now(timezone.utc):%Y-%m-%dT%H:%M:%SZ}")
priced = [g for g in games]
withp = [g for g in priced if g["plays"]]
anch = [g for g in withp if g.get("close") is not None]
unan = [g for g in withp if g.get("close") is None]
print(f"priced games {len(priced)}; with cached plays {len(withp)}; anchored (a close) {len(anch)}; unanchored {len(unan)}")
nq = sum(len(g.get("allq") or []) for g in withp)
nq_noupd = sum(1 for g in withp for q in g.get("allq") or [] if q["no_upd"])
print(f"in-play quotes used (f>=0.5) {nq}, of them with no book_updated_at (capture time used) {nq_noupd}")

print("\n== population: where the FIRST in-play line falls (min after the first play; f = regulation share left)")
for label, pop in (("anchored", anch), ("UNANCHORED (the rule's real use)", unan)):
    fs = [g["first_f"] for g in pop if "first_f" in g]
    ms = [g["first_min"] for g in pop if "first_min" in g]
    if fs:
        print(f"  {label}: n {len(fs)}  f median {median(fs):.3f} min {min(fs):.3f}  minutes after tip median "
              f"{median(ms):.1f} max {max(ms):.1f}  f>=0.95 {sum(1 for x in fs if x >= .95)}  "
              f"0.75-0.95 {sum(1 for x in fs if .75 <= x < .95)}  <0.75 {sum(1 for x in fs if x < .75)}")
    nob = [g["name"] for g in pop if "first_f" not in g]
    if nob:
        print(f"    no usable in-play quote: {len(nob)}: {', '.join(nob[:12])}")

print("\n== H1: error = in-play backout - close, games with first f >= 0.75")
for est in ("E_first", "E_all", "E_br"):
    xs = [g[est] - g["close"] for g in anch if est in g and g.get("first_f", 0) >= 0.75]
    print(f"  {est:8s} {stats(xs)}")
xs_all = [g["E_first"] - g["close"] for g in anch if "E_first" in g]
print(f"  E_first, any f  {stats(xs_all)}")
xs3 = [g["E_first3"] - g["close"] for g in anch if "E_first3" in g and g.get("first3_f", 0) >= 0.75]
print(f"  E_first3 (median of first 3 in-play quotes) {stats(xs3)}")
m3 = [g["first3_min"] for g in anch if "E_first3" in g]
if m3:
    print(f"    E_first3 is ready at median {median(m3):.1f} min after the first play (max {max(m3):.1f})")
u3 = [(g["name"], g["first3_f"], g["first3_min"]) for g in unan if "E_first3" in g]
print(f"  unanchored with an E_first3: {len(u3)} of {len(unan)}; with its 3rd quote at f >= 0.75: "
      f"{sum(1 for _n, f, _m in u3 if f >= 0.75)}")

print("\n== yardsticks")
disp = [g["close_disp"] for g in anch if "close_disp" in g]
if disp:
    print(f"  cross-book spread of the close (median |book - consensus| per game): n {len(disp)} median {median(disp):.2f} "
          f"mean {mean(disp):.2f}")
sims = [g["sim"] - g["close"] for g in anch if "sim" in g]
print(f"  H2 raw pregame sim - close: {stats(sims)}")
both = [g for g in anch if "sim" in g and "E_first" in g and g.get("first_f", 0) >= 0.75]
if both:
    a1 = median(abs(g["E_first"] - g["close"]) for g in both)
    a2 = median(abs(g["sim"] - g["close"]) for g in both)
    print(f"  H2 same games (n {len(both)}): median |E_first - close| {a1:.2f} vs median |sim - close| {a2:.2f}  "
          f"ratio {a1 / a2 if a2 else float('nan'):.2f} (H2 needs <= 0.50)")
fin = [g for g in anch if "final" in g and "E_first" in g and "sim" in g]
if fin:
    print(f"  vs the FINAL margin (n {len(fin)}, noisy): MAE close {mean(abs(g['final'] - g['close']) for g in fin):.2f}  "
          f"E_first {mean(abs(g['final'] - g['E_first']) for g in fin):.2f}  sim {mean(abs(g['final'] - g['sim']) for g in fin):.2f}")

print("\n== H3: every in-play quote by f bucket (error vs close; per-game median first, then median over games)")
for lo, hi in ((0.95, 1.01), (0.90, 0.95), (0.75, 0.90), (0.5, 0.75)):
    per_game = []
    nq_b = 0
    for g in anch:
        es = [q["bo"] - g["close"] for q in g.get("allq") or [] if lo <= q["f"] < hi]
        nq_b += len(es)
        if es:
            per_game.append(median(es))
    if per_game:
        print(f"  f {lo:.2f}-{min(hi, 1):.2f}: quotes {nq_b} games {len(per_game)}  {stats(per_game)}")

print("\n== convention check: error vs the lead at the first quote (a rest-of-game line would track -L/f)")
pairs = [(g["first_lead"], g["E_first"] - g["close"]) for g in anch if "E_first" in g]
if len(pairs) > 2:
    lx, ey = [p[0] for p in pairs], [p[1] for p in pairs]
    mx, my = mean(lx), mean(ey)
    cov = sum((x - mx) * (y - my) for x, y in pairs)
    vx = sum((x - mx) ** 2 for x in lx)
    vy = sum((y - my) ** 2 for y in ey)
    print(f"  n {len(pairs)} corr(lead, error) {cov / math.sqrt(vx * vy) if vx and vy else float('nan'):+.2f}  "
          f"lead range {min(lx)}..{max(lx)}")

print("\n== backout - sim: anchored vs unanchored (does the unpriced set look like the priced set?)")
for label, pop in (("anchored", anch), ("unanchored", unan)):
    xs = [g["E_first"] - g["sim"] for g in pop if "E_first" in g and "sim" in g]
    if xs:
        print(f"  {label}: n {len(xs)} median {median(xs):+.2f} median|x| {median(abs(x) for x in xs):.2f}")
xs = [g["close"] - g["sim"] for g in anch if "sim" in g]
if xs:
    print(f"  anchored close - sim (the anchor's real offset): n {len(xs)} median {median(xs):+.2f} "
          f"median|x| {median(abs(x) for x in xs):.2f}")

print("\n== per game (anchored), home-margin orientation")
print("  day   game | close(books) | E_first [f, min, books] | E_all(n) | E_br | sim | final")
for g in sorted(anch, key=lambda g: (g["day"], g["name"])):
    ef = (f"{g['E_first']:+6.1f} [{g['first_f']:.2f}, {g['first_min']:4.1f}m, {g['first_books']}]"
          if "E_first" in g else "   -")
    print(f"  {g['day'][5:]} {g['name'][:38]:38s} | {g['close']:+6.1f}({g['close_books']}) | {ef} | "
          f"{g.get('E_all', float('nan')):+6.1f}({g.get('n_books', 0)}) | {g.get('E_br', float('nan')):+6.1f} | "
          f"{g.get('sim', float('nan')):+6.1f} | {g.get('final', float('nan')):+4.0f}")
print("\n== per game (UNANCHORED): what the rule would have set")
for g in sorted(unan, key=lambda g: (g["day"], g["name"])):
    ef = (f"{g['E_first']:+6.1f} [{g['first_f']:.2f}, {g['first_min']:4.1f}m, {g['first_books']}]"
          if "E_first" in g else "   - no in-play quote with f>=0.5")
    print(f"  {g['day'][5:]} {g['name'][:38]:38s} | {ef} | sim {g.get('sim', float('nan')):+6.1f} | "
          f"final {g.get('final', float('nan')):+4.0f}")
missing = [g["name"] for g in priced if not g["plays"]]
print(f"\npriced games with no cached plays: {len(missing)}: {', '.join(missing[:20])}")

# optional 3rd arg: 'name substring|name substring' -> each matching game's first in-play quotes per book
for needle in (sys.argv[3].split("|") if len(sys.argv) > 3 else []):
    for g in games:
        if needle.lower() in g["name"].lower():
            print(f"\n== trail: {g['day']} {g['name']} close {g.get('close')} sim {g.get('sim')} final {g.get('final')}")
            for b, (s, v) in sorted((g.get("pre_last") or {}).items()):
                print(f"   close input: {b:11s} last pre-tip home margin {v:+6.1f} seen {s:%m-%d %H:%M:%S}")
            seen_books = defaultdict(int)
            for q in g.get("allq") or []:
                if seen_books[q["book"]] >= 6:
                    continue
                seen_books[q["book"]] += 1
                print(f"   {q['book']:11s} upd {q['t']:%H:%M:%S} cap {q['cap']:%H:%M:%S} +{q['min_after_tip']:5.1f}m  "
                      f"home line {q['line']:+6.1f}  lead {q['lead']:+3d}  f {q['f']:.3f}  backout {q['bo']:+6.1f}")
