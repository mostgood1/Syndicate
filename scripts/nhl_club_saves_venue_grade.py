#!/usr/bin/env python3
"""NHL club saves: does the model (book-anchored mean + relief) beat the POLYMARKET price? (read-only)

Lane `nhl-period-lines`, 2026-12-22. Rule set before any data (findings 12-22 ~1:30 PM CST): paired Brier(model) - Brier(venue),
game-clustered CI95, leave-one-day-out; PASS only if >= 150 matched rows over >= 40 games AND CI95 upper < 0 AND LODO < 0.
Not a rule change: the venue's own price history is on disk (`reports/intelligence/venue_odds/polymarket__nhl__<date>.json`,
per-slug `points` with `ts` and `yes`), so this can be graded retroactively and again forward without the recorder.

Venue rung: slug `astatc-nhl-<away>-<home>-<date>-saves-<club>-gte<N>` = P(club saves >= N) = P(over N - 0.5); `yes` is the venue price.
Venue price arms: FIRST (the first point at or before puck drop, the registered one) and LAST (the last point before puck drop,
the price a bettor faces). Opening points are often junk (0.99 openers), so LAST is the fairer test; both are reported and the
rule's PASS is read on FIRST AND LAST.
Model: club starter mean from the recorder's first pregame full-game saves row (market fair `fp` inverted through NB(k 16.367),
the book-anchored mean) + 0.57, NB(k 23.6), P(X >= N). Outcome: the club's realised saves from the FINAL boxscore.

    nice -n 19 python scripts/nhl_club_saves_venue_grade.py --data-root ~/syndicate-prod/data --start 2026-12-07 --end 2026-12-21
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import random
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nhl_club_saves_relief_grade as G  # noqa: E402
import nhl_club_saves_mean_fit as F  # noqa: E402
from syndicate.features.nhl.prop_projections import nb_p_over  # noqa: E402

SLUG = re.compile(r"^astatc-nhl-(?P<away>[a-z0-9]+)-(?P<home>[a-z0-9]+)-(?P<date>\d{4}-\d{2}-\d{2})-saves-(?P<club>[a-z0-9]+)-gte(?P<n>\d+)$")


def starts(cache: Path) -> dict[tuple[str, str], str]:
    out = {}
    for p in glob.glob(str(cache / "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for team in (d.get("homeTeam") or {}, d.get("awayTeam") or {}):
            if team.get("abbrev") and d.get("startTimeUTC"):
                out[(str(d.get("gameDate")), str(team["abbrev"]).lower())] = str(d["startTimeUTC"])
    return out


def ci(by, rng, boot=2000):
    games = list(by.values())

    def one():
        pick = [rng.choice(games) for _ in games]
        return sum(sum(g) for g in pick) / sum(len(g) for g in pick)

    v = sorted(one() for _ in range(boot))
    allv = [x for g in games for x in g]
    return sum(allv) / len(allv), v[int(0.025 * boot)], v[int(0.975 * boot) - 1]


def grade(root: Path, start: str, end: str) -> dict:
    cache = root / "nhl_source" / "data" / "ingestion_cache"
    fin, names, st = G.finals(cache), G.team_names(cache), starts(cache)
    rng = random.Random(7)
    refused: dict[str, int] = defaultdict(int)
    anchored: dict[tuple[str, str], float] = {}
    days = sorted({os.path.basename(p).split("__")[0] for p in glob.glob(str(root / "reports/intelligence/opportunity_population/*__nhl__part*.jsonl"))})
    for d in days:
        if start <= d <= end:
            for club, (_sim, anc) in F.means(root, d).items():
                abbr = names.get(club)
                if abbr and anc:
                    anchored[(d, abbr.lower())] = anc
    rows = []  # arm -> list of (game, date, d)
    for path in sorted(glob.glob(str(root / "reports/intelligence/venue_odds/polymarket__nhl__*.json"))):
        try:
            data = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for slug, m in (data.get("markets") or {}).items():
            g = SLUG.match(slug)
            if not g:
                continue
            d, club, n = g["date"], g["club"], int(g["n"])
            if not (start <= d <= end):
                continue
            key = (d, club)
            fkey = (d, club.upper())
            if key not in anchored or fkey not in fin or key not in st:
                refused["no_anchor_or_final_or_start"] += 1
                continue
            drop = datetime.fromisoformat(st[key].replace("Z", "+00:00"))
            pts = [(datetime.fromisoformat(p["ts"].replace("Z", "+00:00")), p.get("yes")) for p in m.get("points") or []
                   if p.get("yes") is not None and p.get("ts")]
            pre = sorted(x for x in pts if x[0] <= drop)
            if not pre:
                refused["no_pregame_venue_point"] += 1
                continue
            y = 1.0 if fin[fkey][0] >= n else 0.0
            p_model = nb_p_over(n - 0.5, anchored[key] + G.RELIEF, G.K_ON)
            for arm, v in (("first", pre[0][1]), ("last", pre[-1][1])):
                rows.append((arm, fin[fkey][1], d, (p_model - y) ** 2 - (float(v) - y) ** 2, p_model, float(v), y))
    out = {"window": [start, end], "refused": dict(refused), "arms": {}}
    for arm in ("first", "last"):
        rs = [r for r in rows if r[0] == arm]
        if not rs:
            continue
        by = defaultdict(list)
        for r in rs:
            by[r[1]].append(r[3])
        mean, lo, hi = ci(by, rng)
        dates = sorted({r[2] for r in rs})
        lodo = []
        for d0 in dates:
            sub = [r[3] for r in rs if r[2] != d0]
            lodo.append(sum(sub) / len(sub))
        n, games = len(rs), len(by)
        verdict = ("INSUFFICIENT" if n < 150 or games < 40 else
                   "PASS" if hi < 0 and max(lodo) < 0 else "NO PASS")
        out["arms"][arm] = {"rows": n, "games": games, "model_minus_venue_brier": round(mean, 5), "ci95": [round(lo, 5), round(hi, 5)],
                            "lodo_max": round(max(lodo), 5), "mean_model_p": round(sum(r[4] for r in rs) / n, 4),
                            "mean_venue_p": round(sum(r[5] for r in rs) / n, 4), "realised": round(sum(r[6] for r in rs) / n, 4),
                            "verdict": verdict}
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--start", default="2026-12-07")
    ap.add_argument("--end", required=True)
    a = ap.parse_args(argv)
    print(json.dumps(grade(Path(os.path.expanduser(a.data_root)), a.start, a.end), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
