#!/usr/bin/env python3
"""NHL club saves: save the model's own P(club saves >= N) for every listed Polymarket rung, BEFORE puck drop (record-only).

Lane `nhl-period-lines`, 2026-12-23 (coordinator: the 01-19 fillability read needs the model probability per rung, saved nightly
before the game, in the format of `reports/nhl_club_saves_rungs_2026-12-22.csv`). Changes no bet: it reads the opportunity-population
recorder and the venue's dated price file and writes one csv. Nothing here is read by the board or by execution.

Per slug `astatc-nhl-<away>-<home>-<date>-saves-<club>-gte<N>` listed in `reports/intelligence/venue_odds/polymarket__nhl__<date>.json`
for a game that has NOT started, one row: the club's book-anchored starter mean (recorder's first pregame full-game saves `over` row
per goalie: market-fair P(over) at the line inverted through NB(k 16.367)), the sim-only mean (the model's own P(over) inverted the
same way), and the model P(yes) = P(club saves >= N) with the shipped relief term (mean + 0.57, NB k 23.6). Also the no-relief
price, so the grade can split the term. Rows carry `captured_at`; an existing file is NEVER rewritten (a second run exits 0 and says
so), so the record is what was known before the game.

    python scripts/nhl_club_saves_model_snapshot.py --data-root ~/syndicate-prod/data --date 2026-12-23
Run it once in the afternoon before the first puck drop (a plain scheduled task; the supervisor can run it as a job). Output:
`<data-root>/reports/nhl_club_saves_model/<date>.csv`.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nhl_club_saves_relief_grade as G  # noqa: E402
import nhl_club_saves_mean_fit as F  # noqa: E402
import nhl_club_saves_venue_grade as V  # noqa: E402
from syndicate.features.nhl.prop_projections import nb_p_over  # noqa: E402

FIELDS = ["slug", "game_date", "club", "gte_n", "anchored_starter_mean", "sim_starter_mean", "model_p_yes", "model_p_yes_no_relief",
          "puck_drop", "captured_at"]


# Polymarket's club token in a saves slug -> the NHL abbreviation the means and start times are keyed by. `[2026-12-26]` the first
# live pass recorded only the clubs whose token equals the abbreviation (buf cgy fla min wpg) and silently dropped nj, nas, was
# (their means existed): 8 of the 32 tokens differ. Tokens read from every polymarket__nhl__2026_12_* venue file.
CLUB_ALIAS = {"nj": "njd", "mon": "mtl", "la": "lak", "tb": "tbl", "sj": "sjs", "nas": "nsh", "was": "wsh", "veg": "vgk"}


def schedule_starts(date: str, fetch=None) -> dict[tuple[str, str], str]:
    """{(date, club abbrev lower): startTimeUTC} for ONE date from the public api-web schedule.

    `[2026-12-26, lane nhl-owner]` the boxscore cache (`V.starts`) only holds games already fetched, so on a game day at 11:00Z
    it knew none of today's games: the 12-26 run logged `DONE last_drop=None` and recorded nothing. Boxscore wins where it has the game.
    An unreachable schedule returns {} (the old behaviour), never raises."""
    import urllib.request

    def _get(url: str):
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Syndicate saves recorder)"})
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 (public api-web)
            return json.loads(resp.read().decode("utf-8"))

    out: dict[tuple[str, str], str] = {}
    try:
        doc = (fetch or _get)(f"https://api-web.nhle.com/v1/schedule/{date}")
    except Exception:  # noqa: BLE001 - record-only; fall back to the boxscore cache alone
        return out
    for day in (doc or {}).get("gameWeek") or []:
        if str(day.get("date")) != date:
            continue
        for g in day.get("games") or []:
            start = g.get("startTimeUTC")
            for side in ("homeTeam", "awayTeam"):
                abbr = (g.get(side) or {}).get("abbrev")
                if abbr and start:
                    out[(date, str(abbr).lower())] = str(start)
    return out


def starts_for(cache: Path, date: str, fetch=None) -> dict[tuple[str, str], str]:
    """Boxscore-cache starts, plus the schedule's for `date` where the cache lacks the game."""
    return {**schedule_starts(date, fetch), **V.starts(cache)}


def snapshot(root: Path, date: str, now: datetime | None = None) -> tuple[list[dict], dict]:
    now = now or datetime.now(timezone.utc)
    cache = root / "nhl_source" / "data" / "ingestion_cache"
    names = G.team_names(cache)
    st = starts_for(cache, date)
    means = {}
    for club, (sim, anc) in F.means(root, date).items():
        abbr = names.get(club)
        if abbr:
            means[abbr.lower()] = (sim, anc)
    counts = {"listed": 0, "no_mean": 0, "started": 0, "no_start_time": 0}
    rows: list[dict] = []
    path = root / "reports" / "intelligence" / "venue_odds" / f"polymarket__nhl__{date.replace('-', '_')}.json"
    if not path.exists():
        return rows, {**counts, "venue_file": "missing"}
    data = json.load(open(path, encoding="utf-8"))
    for slug in sorted((data.get("markets") or {})):
        g = V.SLUG.match(slug)
        if not g or g["date"] != date:
            continue
        counts["listed"] += 1
        club, n = g["club"], int(g["n"])
        key = CLUB_ALIAS.get(club, club)          # the row keeps the slug's own token
        if key not in means:
            counts["no_mean"] += 1
            continue
        drop_s = st.get((date, key))
        if not drop_s:
            counts["no_start_time"] += 1
            continue
        drop = datetime.fromisoformat(drop_s.replace("Z", "+00:00"))
        if drop <= now:
            counts["started"] += 1
            continue
        sim, anc = means[key]
        base = anc if anc else sim
        rows.append({
            "slug": slug, "game_date": date, "club": club, "gte_n": n,
            "anchored_starter_mean": round(anc, 4) if anc else "", "sim_starter_mean": round(sim, 4),
            "model_p_yes": round(nb_p_over(n - 0.5, base + G.RELIEF, G.K_ON), 4),
            "model_p_yes_no_relief": round(nb_p_over(n - 0.5, base, G.K_OFF), 4),
            "puck_drop": drop.isoformat(), "captured_at": now.isoformat(timespec="seconds"),
        })
    return rows, counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--out", help="override the output path")
    ap.add_argument("--as-of", help="test only: treat this UTC time (ISO) as now")
    a = ap.parse_args(argv)
    root = Path(os.path.expanduser(a.data_root))
    out = Path(a.out) if a.out else root / "reports" / "nhl_club_saves_model" / f"{a.date}.csv"
    if out.exists():
        print(f"EXISTS {out}: not rewritten (the record is what was known before the game)", flush=True)
        return 0
    rows, counts = snapshot(root, a.date, datetime.fromisoformat(a.as_of.replace("Z", "+00:00")) if a.as_of else None)
    print(json.dumps({"date": a.date, "rows": len(rows), **counts}), flush=True)
    if not rows:
        return 0 if counts.get("listed", 0) == 0 else 3   # listed rungs but none priced: say so loudly
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, out)
    print(f"WROTE {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
