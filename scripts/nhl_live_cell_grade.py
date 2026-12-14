r"""NHL live-cell grader: the registered reads of the NHL owner's live cells, durable (lane nhl-period-lines, 2026-12-07).

Consolidates three scratch scripts that lived in C:\tmp (wiped) so the scheduled reads can run from the repo:
  `lines`         the live served-probability sweep per market (was lsg_1203.py / lsg_strict.py). Live h2h /
                  spreads / totals rows of the fleet live_gameline_ledger, p = model_home_win_prob (SERVED),
                  fair = market_fair_prob, quote <= 120 s, one row per (game, market, line, score).
  `totals-cells`  NHL live full-game totals priced as score + Poisson(model_total_mean - score), the estimator behind
                  SYNDICATE_NHL_LIVE_TOTALS_PRICING (was live_totals.py / live_totals_cells.py). Cells by period and
                  by lean; the PREREGISTERED cell is "over-lean gap 0.25-1".

Registered reads (findings_2026-12-04_nhl_props_accuracy.md):
  12-14  live ML >= 10 pp:  py -3 scripts/nhl_live_cell_grade.py lines --start 2026-11-05 --end 2026-12-13 --post 2026-11-19 --strict
         (and once without --strict). PASS needs the STRICT read: CI upper < 0, LODO < 0, >= 60 games, >= 5 dates.
  12-21  live totals over-lean >= 25 pp:  py -3 scripts/nhl_live_cell_grade.py totals-cells --start 2026-12-07 --end 2026-12-20 --strict
         PASS = CI upper < 0 on >= 30 games AND LODO < 0. Also report the >= 10 pp over-lean cell.

Brier gap = model minus market per row (negative = the model beat the market), game bootstrap 1000 (seed 7), LODO =
the worst leave-one-date-out mean. --strict drops rows whose game state is newer than the quote
(`live_state_as_of` > `quote_updated_at`): the model saw a goal the quote had not, which a bettor cannot take.

Read-only. Run from the repo root on Windows, at Idle priority; it reads the fleet disk through \\wsl.localhost and
finals from the fleet's /api/board/game-chips (cached under %TEMP%\nhl_live_cell_grade, re-fetched per window).
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import os
import random
import sys

BASE = "http://127.0.0.1:10000"
LEDGER = "//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data/{sport}_source/data/live_gameline_ledger/"


def norm(s):
    return "".join(c for c in str(s or "").lower() if c.isalnum())


def _finals(sport: str, start: str, end: str) -> dict:
    sys.path.insert(0, ".claude/skills/daily-accuracy")
    import driver  # noqa: E402  (repo-local reader helpers: fleet token + JSON GET)

    cache_dir = os.path.join(os.environ.get("TEMP", "."), "nhl_live_cell_grade")
    os.makedirs(cache_dir, exist_ok=True)
    cf = os.path.join(cache_dir, f"chips_{sport}_{start}_{end}.json")
    if not os.path.exists(cf):
        tok = driver._admin_token(BASE)
        out, d = {}, dt.date.fromisoformat(start) - dt.timedelta(days=1)
        while d <= dt.date.fromisoformat(end) + dt.timedelta(days=1):
            try:
                j = driver._get_json(BASE, f"/api/board/game-chips?date={d}&sport={sport}", tok)
                out[str(d)] = j.get("chips") if isinstance(j, dict) else j
            except Exception:
                out[str(d)] = None
            d += dt.timedelta(days=1)
        with open(cf, "w") as fh:
            json.dump(out, fh)
    with open(cf) as fh:
        chips = json.load(fh)
    fin: dict = {}
    for d, cs in chips.items():
        for c in cs or []:
            try:
                fin.setdefault(d, []).append((norm(c["home"].get("name")), norm(c["away"].get("name")),
                                              float(c["home"]["score"]), float(c["away"]["score"])))
            except (KeyError, TypeError, ValueError):
                continue
    return fin


def _final_for(fin, d, home, away):
    hn, an = norm(home), norm(away)
    day = dt.date.fromisoformat(d)
    for dd in (d, str(day + dt.timedelta(days=1)), str(day - dt.timedelta(days=1))):
        for h, a, hs, as_ in fin.get(dd, []):
            if h[:7] == hn[:7] and a[:7] == an[:7]:
                return hs, as_
    return None


def spread_home_covers(home: float, away: float, line) -> float | None:
    """1.0 / 0.0 if the HOME side covers, None on a push or no line.

    The live_gameline_ledger's spreads `line` is the AWAY-frame line (`live_gameline_ledger.py` v6 note: "P(home
    covers) at the row's away-frame line"), so home covers when H - A > L. Fixed 2026-12-08 (college basketball's
    report via the coordinator): this grader scored H - A + L > 0, the home-frame rule, which flips every
    non-zero-line outcome; the served model agrees with H - A > L on 80 of 81 decisive late NCAAB rows. Spread reads
    through this grader before 2026-12-08 are void (findings_2026-11-18_product_optimization_program.md §22a).
    """
    if line is None:
        return None
    margin = float(home) - float(away)
    if margin == float(line):
        return None
    return 1.0 if margin > float(line) else 0.0


def _utc(value):
    """An ISO time as an aware UTC datetime, or None. The ledgers mix "2026-12-08T00:02:56+00:00" (state) with
    "2026-12-08 00:03:16+00:00" (college quotes): compared as STRINGS, 'T' > ' ' made every same-day college row look
    stale (found 2026-12-08, lane product-optimization-program)."""
    import datetime as _dt
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=_dt.timezone.utc)


def _strict_ok(r) -> bool:
    sa, qu = _utc(r.get("live_state_as_of")), _utc(r.get("quote_updated_at"))
    return bool(sa is not None and qu is not None and sa <= qu)


def _ledger_rows(sport, start, end):
    path = LEDGER.format(sport=sport)
    for f in sorted(os.listdir(path)):
        d = f[-16:-6]
        if d < start or d > end:
            continue
        with open(path + f, encoding="utf-8") as fh:
            for line in fh:
                if '"full"' not in line or '"live"' not in line:
                    continue
                yield d, json.loads(line)


def _boot(v, pkey, n=1000):
    by = collections.defaultdict(list)
    for x in v:
        by[x["ev"]].append(x)
    gs = list(by)
    rng = random.Random(7)
    fn = lambda s: sum((x[pkey] - x["y"]) ** 2 - (x["f"] - x["y"]) ** 2 for x in s) / len(s)
    vals = sorted(fn([x for g in rng.choices(gs, k=len(gs)) for x in by[g]]) for _ in range(n))
    return fn(v), vals[int(.025 * n)], vals[int(.975 * n) - 1], len(gs)


def _lodo(v, pkey):
    dates = {x["d"] for x in v}
    return max(sum((x[pkey] - x["y"]) ** 2 - (x["f"] - x["y"]) ** 2 for x in v if x["d"] != d)
               / max(1, sum(1 for x in v if x["d"] != d)) for d in dates)


def _boot_lines(v, pkey, rng):
    """The `lines` bootstrap EXACTLY as the 12-04 grader registered it (lsg_1203.py): one shared random.Random(7) stream
    across the whole sweep, per-game lists resampled with choice, cut at [25] and [974]. Kept separate so a re-read
    reproduces the registered numbers to the digit (verified 12-07 on 11-05..12-03)."""
    by = collections.defaultdict(list)
    for x in v:
        by[x["ev"]].append((x[pkey] - x["y"]) ** 2 - (x["f"] - x["y"]) ** 2)
    g = list(by.values())
    m = lambda gs: sum(sum(x) for x in gs) / sum(len(x) for x in gs)
    bs = sorted(m([rng.choice(g) for _ in g]) for _ in range(1000))
    return m(g), bs[25], bs[974], len(g)


_LINES_RNG = random.Random(7)


def _report(name, v, pkey, min_games, min_dates, lines=False):
    games = {x["ev"] for x in v}
    if len(games) < 20:
        print(f"{name:44s} n<20 games ({len(games)})")
        return
    m, lo, hi, g = _boot_lines(v, pkey, _LINES_RNG) if lines else _boot(v, pkey)
    lodo = _lodo(v, pkey)
    nd = len({x["d"] for x in v})
    verdict = "PASS" if hi < 0 and lodo < 0 and g >= min_games and nd >= min_dates else ("LOSE" if lo > 0 else "-")
    mkt = sum((x["f"] - x["y"]) ** 2 for x in v) / len(v)
    print(f"{name:44s} g={g:4d} d={nd:2d} rows={len(v):6d} mktB={mkt:.3f} dB={m:+.4f} [{lo:+.4f},{hi:+.4f}] "
          f"lodo={lodo:+.4f} {verdict}")


def run_lines(a):
    fin = _finals(a.sport, a.start, a.end)
    rows = []
    for d, r in _ledger_rows(a.sport, a.start, a.end):
        if r.get("segment") != "full" or r.get("game_state") != "live" or r.get("market") not in ("totals", "spreads", "h2h"):
            continue
        if r.get("model_home_win_prob") is None or r.get("market_fair_prob") is None:
            continue
        if a.strict and not _strict_ok(r):
            continue
        rows.append((r["recorded_at"], d, r))
    # The registered grader sorted on its whole row tuple; ties on recorded_at break the same way here, so the per-game
    # order (and with it the bootstrap stream) is the registered one.
    rows.sort(key=lambda t: (t[0], t[1], t[2]["event_id"], t[2]["market"], t[2].get("line"), t[2]["model_home_win_prob"],
                             t[2]["market_fair_prob"]))
    cache, out, seen, first = {}, [], set(), set()
    for _t, d, r in rows:
        ev, mk, L = r["event_id"], r["market"], r.get("line")
        if ev not in cache:
            cache[ev] = _final_for(fin, d, r["home_team"], r["away_team"])
        if cache[ev] is None:
            continue
        H, A = cache[ev]
        if mk == "totals":
            if L is None or H + A == float(L):
                continue
            y = 1.0 if H + A > float(L) else 0.0
        elif mk == "spreads":
            y = spread_home_covers(H, A, L)
            if y is None:
                continue
        else:
            if H == A:
                continue
            y = 1.0 if H > A else 0.0
        p, f = r["model_home_win_prob"], r["market_fair_prob"]
        key = (ev, mk, L, r.get("home_score"), r.get("away_score"))
        if key in seen:
            continue
        seen.add(key)
        gap = (p - f) * 100
        side = "a" if gap > 0 else "b"
        isf = abs(gap) >= 10 and (ev, mk, side) not in first
        if isf:
            first.add((ev, mk, side))
        out.append(dict(ev=ev, d=d, mk=mk, gap=abs(gap), qa=r.get("quote_age_seconds"), per=r.get("state_period") or 0,
                        first=isf, p=p, f=f, y=y))
    print(f"lines sport={a.sport} {a.start}..{a.end} strict={a.strict} rows={len(out)}")
    fq = lambda o: o["qa"] is not None and o["qa"] <= 120
    for mk in ("totals", "spreads", "h2h"):
        for era, pop in (("all", out), (f"since{a.post}", [o for o in out if o["d"] >= a.post])):
            s = [o for o in pop if o["mk"] == mk and fq(o)]
            # The registered sweep's cell order (the shared RNG stream makes order part of the method).
            _report(f"{mk} {era} >=10pp first q<=30", [o for o in s if o["gap"] >= 10 and o["first"] and o["qa"] <= 30],
                    "p", 60, 5, lines=True)
            _report(f"{mk} {era} ALL", s, "p", 60, 5, lines=True)
            _report(f"{mk} {era} 5-10pp", [o for o in s if 5 <= o["gap"] < 10], "p", 60, 5, lines=True)
            _report(f"{mk} {era} >=10pp", [o for o in s if o["gap"] >= 10], "p", 60, 5, lines=True)
            _report(f"{mk} {era} >=10pp first q<=120", [o for o in s if o["gap"] >= 10 and o["first"]], "p", 60, 5,
                    lines=True)
            _report(f"{mk} {era} >=10pp repeat per>=2",
                    [o for o in s if o["gap"] >= 10 and not o["first"] and o["per"] >= 2], "p", 60, 5, lines=True)


def p_over(cur, mean, line):
    lam = max(mean - cur, 0.01)
    need = math.floor(line - cur) + 1
    if need <= 0:
        return 1.0
    term, cdf = math.exp(-lam), 0.0
    for i in range(need):
        if i:
            term *= lam / i
        cdf += term
    return 1 - cdf


def run_totals_cells(a):
    if a.sport != "nhl":
        sys.exit("totals-cells is NHL only")
    fin = _finals("nhl", a.start, a.end)
    seen, obs, cache = set(), [], {}
    for d, r in _ledger_rows("nhl", a.start, a.end):
        if r.get("segment") != "full" or r.get("market") != "totals" or r.get("game_state") != "live":
            continue
        m, fo, L, qa = r.get("model_total_mean"), r.get("market_fair_prob_over"), r.get("line"), r.get("quote_age_seconds")
        if m is None or fo is None or L is None or qa is None or qa > 120:
            continue
        if a.strict and not _strict_ok(r):
            continue
        try:
            cur = int(r["home_score"]) + int(r["away_score"])
        except (TypeError, ValueError, KeyError):
            continue
        key = (r["event_id"], L, r["home_score"], r["away_score"])
        if key in seen:
            continue
        seen.add(key)
        ev = r["event_id"]
        if ev not in cache:
            fs = _final_for(fin, d, r["home_team"], r["away_team"])
            cache[ev] = None if fs is None else fs[0] + fs[1]
        tot = cache[ev]
        if tot is None or tot == L:
            continue
        p = min(max(p_over(cur, float(m), float(L)), 1e-4), 1 - 1e-4)
        obs.append(dict(d=d, ev=ev, y=1.0 if tot > L else 0.0, f=fo, p=p, per=r.get("state_period") or 0))
    print(f"totals-cells {a.start}..{a.end} strict={a.strict} rows={len(obs)} games={len({o['ev'] for o in obs})}")

    def cell(name, v):
        if len({x["ev"] for x in v}) < 30:
            print(f"{name:34} n<30 games ({len({x['ev'] for x in v})})")
            return
        m, lo, hi, g = _boot(v, "p")
        lodo = _lodo(v, "p")
        verdict = "PASS" if hi < 0 and lodo < 0 else "-"
        print(f"{name:34} g={g:4d} dB={m:+.4f} [{lo:+.4f},{hi:+.4f}] LODO {lodo:+.5f} {verdict}")

    _report("ALL", obs, "p", 30, 1)
    for per in (1, 2, 3):
        pp = [o for o in obs if o["per"] == per]
        cell(f"P{per} all", pp)
        cell(f"P{per} model over by 10pp", [o for o in pp if o["p"] - o["f"] >= .10])
        cell(f"P{per} model under by 10pp", [o for o in pp if o["f"] - o["p"] >= .10])
    ov = [o for o in obs if o["p"] - o["f"] >= .10]
    cell("model over by 10pp", ov)
    cell("model under by 10pp", [o for o in obs if o["f"] - o["p"] >= .10])
    firsts: dict = {}
    for o in ov:
        firsts.setdefault(o["ev"], o)
    cell("over-lean FIRST sighting per game", list(firsts.values()))
    for lo_, hi_ in ((.10, .15), (.15, .25), (.25, 1)):
        cell(f"over-lean gap {lo_}-{hi_}", [o for o in ov if lo_ <= o["p"] - o["f"] < hi_])
    if ov:
        n = len(ov)
        print(f"over-lean means: model {sum(o['p'] for o in ov)/n:.3f} market {sum(o['f'] for o in ov)/n:.3f} "
              f"hit {sum(o['y'] for o in ov)/n:.3f} rows {n}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=("lines", "totals-cells"))
    ap.add_argument("--sport", default="nhl")
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--post", default="2026-11-19", help="second era start for `lines`")
    ap.add_argument("--strict", action="store_true")
    a = ap.parse_args(argv)
    (run_lines if a.mode == "lines" else run_totals_cells)(a)


if __name__ == "__main__":
    main()
