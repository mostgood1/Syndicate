"""Forward reads due 2027-01-05 (and weekly after): G5 interim and the NCAAB 30-120 s interim, at their REGISTERED statistics.
Research-only, read-only, betting change: no. Built 2026-12-27 from the written rules, before any counted game was read.

Rules (`.syndicate/findings_2026-12-24_ncaaf_g5_regrade.md` "G5 on NEW games"; `findings_2026-12-24_g5_pricing_version.md` 5b):
  Common: STRICT rows (state not newer than quote), one row per game x line x score, ledger dates >= 2026-12-24, ESPN finals with the loose
  name-match fix (`finals_unmatched` > 10% of games VOIDS the read), game-clustered bootstrap 2,000 draws seed 7, leave-one-date-out (LODO).
  G5   NCAAF full-game live totals, gap >= 10 pp, quote <= 30 s. Interim 01-05: numbers only, no status change. Final 01-20.
       KEEP    Brier-gap CI upper < 0 AND hit-minus-fair CI lower > 0, with >= 30 games, >= 8 dates, and the worst LODO on both on the right side of 0
               (Brier gap worst LODO < 0; hit-minus-fair worst LODO > 0 -- the written rule says "< 0 on both", which cannot hold for a positive
               hit-minus-fair, so it is read as "the same sign as the point estimate on every leave-one-date-out").
       REVOKE  Brier-gap CI lower > 0 OR hit-minus-fair CI upper < 0, on >= 20 games.
       else    stays labelled "short record", no stake credit.
  Q120 NCAAB full-game live totals, gap >= 10 pp, 30 s < quote <= 120 s. Interim 01-05, final 01-12.
       PASS    Brier-gap CI upper < 0, worst LODO < 0, >= 60 games, >= 5 dates.   DROP  CI lower > 0 at >= 60 games.   else "not certified".
  NHL  (optional, `--rule nhl`) NHL full-game live moneyline, gap >= 10 pp, quote <= 120 s, same PASS/DROP as Q120; read 01-12.
hit-minus-fair: the flagged side is the model's (p > fair); hit = 1 if it won; fair = the market's fair chance for that side.

  python forward_reads_0105.py --rule g5|q120|nhl --ledger-dir <dir of live_gameline_ledger_<date>.jsonl> [--start 2026-12-24] [--end 2027-01-04]
  --count-only   counts games and dates only; reads NO outcome (allowed any time).  A graded run before 2027-01-05 is refused unless --allow-early.
  --pull-from-fleet <workdir>  copies the needed ledger days over `ssh syndicate-ro` (read-only) into <workdir>/<sport>/ first.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import importlib.util
import json
import random
import subprocess
import sys
import urllib.request
from pathlib import Path

import os
os.environ.setdefault("SYNDICATE_STRICT_FINALS_LOOSE_MATCH", "on")  # registered reads use the loose name match

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("strict_live_cells", HERE / "strict_live_cells.py")
slc = importlib.util.module_from_spec(spec)
sys.modules["strict_live_cells"] = slc
spec.loader.exec_module(slc)

RULES = {
    "g5": dict(sport="ncaaf", market="totals", pred=lambda o: o["gap"] >= 10 and o["qa"] <= 30, kind="g5", espn="football/college-football&groups=80"),
    "q120": dict(sport="ncaab", market="totals", pred=lambda o: o["gap"] >= 10 and 30 < o["qa"] <= 120, kind="pass", espn="basketball/mens-college-basketball&groups=50"),
    "nhl": dict(sport="nhl", market="h2h", pred=lambda o: o["gap"] >= 10 and o["qa"] <= 120, kind="pass", espn="hockey/nhl"),
}
DRAWS, SEED = 2000, 7


def espn_finals(path: str, start: dt.date, end: dt.date) -> dict:
    base, _, extra = path.partition("&")
    fin: dict = {}
    d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        url = f"https://site.api.espn.com/apis/site/v2/sports/{base}/scoreboard?dates={d:%Y%m%d}&limit=500" + ("&" + extra if extra else "")
        try:
            j = json.load(urllib.request.urlopen(url, timeout=30))
        except Exception:  # noqa: BLE001 - a missing day only loses its games, counted as unmatched
            d += dt.timedelta(days=1)
            continue
        for e in j.get("events", []):
            c = e["competitions"][0]
            if not c["status"]["type"].get("completed"):
                continue
            t = {x["homeAway"]: x for x in c["competitors"]}
            try:
                fin.setdefault(str(d), []).append((slc.norm(t["home"]["team"]["displayName"]), slc.norm(t["away"]["team"]["displayName"]),
                                                   float(t["home"]["score"]), float(t["away"]["score"])))
            except (KeyError, TypeError, ValueError):
                continue
        d += dt.timedelta(days=1)
    return fin


def pull(workdir: Path, sport: str, start: dt.date, end: dt.date) -> Path:
    out = workdir / sport
    out.mkdir(parents=True, exist_ok=True)
    base = f"/home/mostgood/syndicate-prod/data/{sport}_source/data/live_gameline_ledger"
    d = start
    while d <= end:
        name = f"live_gameline_ledger_{d}.jsonl"
        data = subprocess.run(["ssh", "syndicate-ro", f"zcat -f {base}/{name}"], capture_output=True, text=True).stdout
        if data:
            (out / name).write_text(data)
        d += dt.timedelta(days=1)
    return out


def clustered(items, stat, draws=DRAWS, seed=SEED):
    """items: list of (game, date, value). Game-clustered bootstrap of the mean; worst leave-one-date-out as (min, max)."""
    by = collections.defaultdict(list)
    for g, _d, v in items:
        by[g].append(v)
    games = list(by.values())
    n_all = sum(len(g) for g in games)
    mean = sum(sum(g) for g in games) / n_all
    rng = random.Random(seed)
    sums = []
    for _ in range(draws):
        pick = [rng.choice(games) for _ in games]
        sums.append(sum(sum(g) for g in pick) / sum(len(g) for g in pick))
    sums.sort()
    lo, hi = sums[int(0.025 * draws)], sums[int(0.975 * draws) - 1]
    dates = {d for _g, d, _v in items}
    loo = []
    for d in dates:
        rest = [v for _g, dd, v in items if dd != d]
        if rest:
            loo.append(sum(rest) / len(rest))
    return mean, lo, hi, (min(loo) if loo else None), (max(loo) if loo else None), len(games), len(dates)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rule", choices=sorted(RULES), required=True)
    ap.add_argument("--ledger-dir")
    ap.add_argument("--pull-from-fleet")
    ap.add_argument("--start", default="2026-12-24")
    ap.add_argument("--end", default="2027-01-04")
    ap.add_argument("--count-only", action="store_true")
    ap.add_argument("--allow-early", action="store_true")
    a = ap.parse_args(argv)
    r = RULES[a.rule]
    start, end = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    if not a.count_only and not a.allow_early and dt.datetime.now(dt.timezone.utc).date() < dt.date(2027, 1, 5):
        print("refused: the graded read is for 2027-01-05 or later; use --count-only (reads no outcome) or --allow-early")
        return 2
    ldir = Path(a.ledger_dir) if a.ledger_dir else None
    if a.pull_from_fleet:
        ldir = pull(Path(a.pull_from_fleet), r["sport"], start, end)
    if ldir is None:
        print("need --ledger-dir or --pull-from-fleet")
        return 2
    rows = list(slc.strict_rows(ldir, str(start), str(end)))
    rows = [t for t in rows if t[3] == r["market"]]
    if a.count_only:
        seen, games, dates = set(), set(), set()
        for t in sorted(rows, key=lambda t: (t[0], t[1], str(t[2]), t[3], str(t[4]))):
            _ts, d, ev, mk, L, hs, as_, p, f, qa, per, home, away = t
            gap = abs(p - f) * 100
            o = {"gap": gap, "qa": qa}
            if not r["pred"](o) or (ev, mk, L, hs, as_) in seen:
                continue
            seen.add((ev, mk, L, hs, as_)); games.add(ev); dates.add(d)
        print(f"{a.rule} COUNT ONLY {start}..{end}: {len(seen)} rows, {len(games)} games, {len(dates)} dates (no outcome read)")
        return 0
    stats: dict = {}
    fin = espn_finals(r["espn"], start, end)
    obs = [o for o in slc.observations(rows, fin, stats) if o["mk"] == r["market"] and r["pred"](o)]
    unmatched = stats.get("unmatched", 0)
    events = max(1, stats.get("events", 0))
    void = unmatched / events > 0.10
    print(f"{a.rule}: finals_unmatched {unmatched} of {events} games (loose name match on); {'VOID: > 10% unmatched' if void else 'ok'}")
    if not obs:
        print("no graded rows")
        return 0
    brier = [(o["ev"], o["d"], (o["p"] - o["y"]) ** 2 - (o["f"] - o["y"]) ** 2) for o in obs]
    hit = []
    for o in obs:
        side_model = o["p"] > o["f"]
        won = o["y"] if side_model else 1 - o["y"]
        fair = o["f"] if side_model else 1 - o["f"]
        hit.append((o["ev"], o["d"], won - fair))
    bm, blo, bhi, bl_min, bl_max, ng, nd = clustered(brier, None)
    hm, hlo, hhi, hl_min, hl_max, _, _ = clustered(hit, None)
    print(f"{a.rule} {start}..{end}: {ng} games, {nd} dates, {len(obs)} rows")
    print(f"  Brier gap (model - market; negative = model better): {bm:+.4f} [{blo:+.4f}, {bhi:+.4f}], worst LODO {bl_max:+.4f}")
    print(f"  hit - fair: {100*hm:+.2f} pp [{100*hlo:+.2f}, {100*hhi:+.2f}], worst LODO {100*hl_min:+.2f} pp")
    if r["kind"] == "g5":
        keep = bhi < 0 and hlo > 0 and ng >= 30 and nd >= 8 and bl_max < 0 and hl_min > 0
        revoke = ng >= 20 and (blo > 0 or hhi < 0)
        label = "KEEP" if keep else "REVOKE" if revoke else "short record (no stake credit)"
        print(f"  G5 registered verdict if this were final: {label}" + ("  [VOID: finals]" if void else "") + "  (interim 01-05: numbers only, no status change)")
    else:
        ok = bhi < 0 and bl_max < 0 and ng >= 60 and nd >= 5
        drop = ng >= 60 and blo > 0
        label = "PASS" if ok else "DROP" if drop else "not certified"
        print(f"  registered verdict: {label}" + ("  [VOID: finals]" if void else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
