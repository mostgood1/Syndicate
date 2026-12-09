"""One-sided prop fair (`fm=book_margin_model`) against real outcomes, nightly. Read-only feed.

The one-sided de-vig leaves the favourite-longshot margin in: on 11-09..12-06 the pooled real/fair ran about 0.5 at
fair < 0.02 and 0.8-0.9 at 0.2-0.45 (findings_2026-12-08_onesided_fair_vs_outcomes.md). This feed publishes, per
(sport, market, fair band), the fair, the real hit rate and their ratio with a game-clustered CI, plus a held-out
check of the band correction, so a reader (decision engine, scorecard) can correct or distrust the fair. It changes
nothing by itself.

Grading uses the model scorecard's OWN grader (`bucket_search.grade_population` with the settlers
`publish_model_scorecard.py` binds), over the opportunity population's pregame prop rows (first sighting per key).
Each kickoff date is graded once, two days after it, and kept under
`<data root>/evaluation/onesided_fair/graded/<date>.jsonl`; the nightly run grades only missing dates.

Output: `<data root>/evaluation/onesided_fair/onesided_fair_latest.json` (+ a dated copy).
"""
from __future__ import annotations

import argparse
import collections
import functools
import json
import os
import random
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[2]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

VERSION = 1
WINDOW_DAYS = 28
SETTLE_LAG_DAYS = 2
FAIR_METHOD = "book_margin_model"
BAND_EDGES = (0.0, 0.02, 0.05, 0.10, 0.20, 0.30, 0.45, 0.60, 1.01)
MIN_ROWS = 50
MIN_GAMES = 20
RESAMPLES = 1000
SEED = 7
EXCLUDED_SPORTS = ("soccer",)  # graded by the soccer owner from the match log (findings 2026-12-07)


def log(msg: str) -> None:
    print(f"[onesided_fair] {msg}", flush=True)


def band(p: float) -> int:
    for j in range(len(BAND_EDGES) - 1):
        if p < BAND_EDGES[j + 1]:
            return j
    return len(BAND_EDGES) - 2


def band_label(j: int) -> str:
    return f"{BAND_EDGES[j]:.2f}-{min(BAND_EDGES[j + 1], 1.0):.2f}"


def market_of(row: Mapping[str, Any]) -> str:
    """`sport|market` from a graded row's first bucket."""
    return "|".join(str(row.get("b") or "").split("|")[:2])


def wanted(record: Mapping[str, Any]) -> bool:
    return (record.get("kind") == "prop" and record.get("gs") == "pregame" and record.get("fm") == FAIR_METHOD
            and record.get("sport") not in EXCLUDED_SPORTS)


def _ratio_ci(groups: list[list[float]], rng: random.Random) -> list[float] | None:
    """Game-clustered CI95 of sum(y)/sum(fair); groups are [n, fair, y] per game."""
    if len(groups) < 2:
        return None
    out = []
    for _ in range(RESAMPLES):
        s = [groups[rng.randrange(len(groups))] for _ in groups]
        f = sum(g[1] for g in s)
        if f > 0:
            out.append(sum(g[2] for g in s) / f)
    out.sort()
    if not out:
        return None
    return [round(out[int(0.025 * len(out))], 4), round(out[int(0.975 * len(out)) - 1], 4)]


def table(rows: Iterable[Mapping[str, Any]], *, rng: random.Random | None = None) -> dict[str, Any]:
    """Per market and per market x band: n, games, mean fair, real, real/fair and its CI. Rows: {game, b, pm, y}."""
    rng = rng or random.Random(SEED)
    acc: dict[tuple[str, int | None], dict[str, list[float]]] = collections.defaultdict(dict)
    for r in rows:
        if r.get("pm") is None or r.get("y") is None:
            continue
        m = market_of(r)
        for key in ((m, None), (m, band(float(r["pm"])))):
            g = acc[key].setdefault(str(r.get("game")), [0, 0.0, 0.0])
            g[0] += 1
            g[1] += float(r["pm"])
            g[2] += float(r["y"])
    markets: dict[str, Any] = {}
    for (m, b), games in sorted(acc.items(), key=lambda x: (x[0][0], -1 if x[0][1] is None else x[0][1])):
        groups = list(games.values())
        n = int(sum(g[0] for g in groups))
        f = sum(g[1] for g in groups)
        y = sum(g[2] for g in groups)
        cell = {"rows": n, "games": len(groups), "fair": round(f / n, 4), "real": round(y / n, 4),
                "ratio": round(y / f, 4) if f > 0 else None}
        if n >= MIN_ROWS and len(groups) >= MIN_GAMES:
            cell["ratio_ci95"] = _ratio_ci(groups, rng)
            ci = cell["ratio_ci95"]
            cell["verdict"] = ("fair_high" if ci and ci[1] < 1 else "fair_low" if ci and ci[0] > 1 else "even")
        else:
            cell["verdict"] = None
            cell["why"] = "below the size floor"
        slot = markets.setdefault(m, {"all": None, "bands": {}})
        if b is None:
            slot["all"] = cell
        else:
            slot["bands"][band_label(b)] = cell
    return markets


def holdout(rows: list[Mapping[str, Any]], *, rng: random.Random | None = None) -> dict[str, Any]:
    """Fit real/fair per market x band on the first half of the dates, test Brier on the second (game-clustered)."""
    rng = rng or random.Random(SEED)
    rows = [r for r in rows if r.get("pm") is not None and r.get("y") is not None]
    dates = sorted({str(r.get("date")) for r in rows})
    if len(dates) < 4:
        return {"cut": None, "markets": {}}
    cut = dates[len(dates) // 2]
    fit: dict[tuple[str, int], list[float]] = collections.defaultdict(lambda: [0.0, 0.0])
    for r in rows:
        if str(r.get("date")) < cut:
            a = fit[(market_of(r), band(float(r["pm"])))]
            a[0] += float(r["pm"])
            a[1] += float(r["y"])

    def adjusted(r: Mapping[str, Any]) -> float:
        p = float(r["pm"])
        a = fit.get((market_of(r), band(p)))
        if not a or a[0] < 5:
            return p
        return min(0.99, max(0.001, p * a[1] / a[0]))

    per: dict[str, dict[str, list[float]]] = collections.defaultdict(dict)
    for r in rows:
        if str(r.get("date")) >= cut:
            y = float(r["y"])
            g = per[market_of(r)].setdefault(str(r.get("game")), [0, 0.0])
            g[0] += 1
            g[1] += (adjusted(r) - y) ** 2 - (float(r["pm"]) - y) ** 2
    out: dict[str, Any] = {}
    for m, games in sorted(per.items()):
        groups = list(games.values())
        n = int(sum(g[0] for g in groups))
        if n < MIN_ROWS or len(groups) < MIN_GAMES:
            continue
        d = sum(g[1] for g in groups) / n
        bs = []
        for _ in range(RESAMPLES):
            s = [groups[rng.randrange(len(groups))] for _ in groups]
            bs.append(sum(g[1] for g in s) / sum(g[0] for g in s))
        bs.sort()
        ci = [round(bs[int(0.025 * RESAMPLES)], 6), round(bs[int(0.975 * RESAMPLES) - 1], 6)]
        out[m] = {"rows": n, "games": len(groups), "d_brier": round(d, 6), "ci95": ci, "passes": ci[1] < 0}
    return {"cut": cut, "markets": out}


# ---- grading (fleet only) ----------------------------------------------------------------------------------------

def _population_records(pop_root: Path, start: str, end: str) -> list[dict[str, Any]]:
    """Wanted records from population parts whose BOARD date is in [start - 3 d, end] (props are first seen up to a
    few days before kickoff)."""
    lo = (date.fromisoformat(start) - timedelta(days=3)).isoformat()
    recs = []
    for f in sorted(pop_root.glob("*__part*.jsonl")):
        d = f.name[:10]
        if not (lo <= d <= end):
            continue
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if wanted(r):
                    recs.append(r)
    return recs


def grade_dates(dates: list[str], data_root: Path) -> dict[str, list[dict[str, Any]]]:
    import publish_model_scorecard as pms
    from syndicate.features.mlb.prop_outcomes import MlbPropGrader
    from syndicate.features.shared import model_scorecard as msc
    from syndicate.features.shared.population_outcomes import build_extra_settler
    from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

    token = pms.admin_token()
    if not token:
        raise RuntimeError("no ADMIN_TOKEN: the settlers' export reads would 401")
    bs = msc.load_bucket_search()
    reader = pms.WebReader(pms.base_url(), token)
    cache = Path(tempfile.mkdtemp(prefix="onesided_fair_"))
    mlb = MlbPropGrader(cache_dir=cache / "statsapi")
    settler = build_extra_settler(cache_dir=cache / "settlers", fetch_export=reader.text)
    espn = EspnPopulationSettler(cache_dir=cache / "chip_score_repair")
    grade = functools.partial(bs.grade_population, prop_settler=mlb.settle, score_source=mlb.final_score,
                              extra_settler=settler)
    want = set(dates)
    recs = _population_records(data_root / "reports/intelligence/opportunity_population", min(dates), max(dates))
    by_game: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    kick_of: dict[str, str] = {}
    for r in recs:
        k = msc.game_key(r)
        kick = bs.SCORECARD.central_date(r.get("ct"))
        if k and kick in want:
            by_game[k].append(r)
            kick_of[k] = kick
    out: dict[str, list[dict[str, Any]]] = {d: [] for d in dates}
    chips: dict[str, Any] = {}
    ungraded = collections.Counter()
    for k, rs in sorted(by_game.items()):
        kick = kick_of[k]
        if kick not in chips:
            try:
                chips[kick] = list(pms.fetch_chips_repaired(bs, espn, kick) or [])
            except Exception as exc:  # noqa: BLE001
                log(f"CHIPS_UNAVAILABLE {kick} {type(exc).__name__}: {exc} -- date left ungraded")
                chips[kick] = None
        if chips[kick] is None:
            out.pop(kick, None)
            continue
        graded, why = grade(rs, {kick: chips[kick]}, today=max(dates), ungraded_by_sport={})
        ungraded.update(why)
        for g in graded:
            out.setdefault(kick, []).append({"game": k, "date": kick, "b": (g.get("buckets") or [None])[0],
                                             "pm": g.get("p_market"), "y": g.get("y")})
    log(f"GRADED dates={sorted(out)} rows={sum(len(v) for v in out.values())} ungraded={dict(ungraded.most_common(8))} "
        f"settlers={settler.report().get('handled')}")
    return {d: v for d, v in out.items() if d not in chips or chips[d] is not None}


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--today", default=None, help="central date (default: today UTC)")
    ap.add_argument("--max-new-dates", type=int, default=7, help="grade at most this many missing dates per run")
    args = ap.parse_args(argv)
    from syndicate.features.shared.refresh_state_store import data_root

    root = Path(data_root())
    out_dir = root / "evaluation" / "onesided_fair"
    graded_dir = out_dir / "graded"
    today = date.fromisoformat(args.today) if args.today else datetime.now(timezone.utc).date()
    last = today - timedelta(days=SETTLE_LAG_DAYS)
    window = [(last - timedelta(days=i)).isoformat() for i in range(WINDOW_DAYS)][::-1]
    missing = [d for d in window if not (graded_dir / f"{d}.jsonl").exists()][-args.max_new_dates:]
    if missing:
        for d, rows in grade_dates(missing, root).items():
            _write_atomic(graded_dir / f"{d}.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
    rows: list[dict[str, Any]] = []
    for d in window:
        p = graded_dir / f"{d}.jsonl"
        if p.exists():
            rows.extend(json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip())
    covered = [d for d in window if (graded_dir / f"{d}.jsonl").exists()]
    doc = {"version": VERSION, "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "fair_method": FAIR_METHOD, "window": [window[0], window[-1]], "dates_graded": len(covered),
           "dates_missing": [d for d in window if d not in covered], "rows": len(rows),
           "band_edges": list(BAND_EDGES), "floors": {"rows": MIN_ROWS, "games": MIN_GAMES},
           "markets": table(rows), "holdout": holdout(rows),
           "note": "real/fair < 1 = the one-sided fair overstates the hit rate; read-only, nothing consumes this yet"}
    text = json.dumps(doc, indent=1, sort_keys=True)
    _write_atomic(out_dir / "onesided_fair_latest.json", text)
    _write_atomic(out_dir / f"onesided_fair_{today.isoformat()}.json", text)
    flagged = [m for m, v in doc["markets"].items() if (v.get("all") or {}).get("verdict") == "fair_high"]
    log(f"WROTE rows={len(rows)} dates={len(covered)}/{len(window)} fair_high={flagged}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
