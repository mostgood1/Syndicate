"""Collect past NBA official injury reports, one per regular-season game, newest dates first.

OFF BY DEFAULT and manual. It reuses the parser, name repair and report-picking of
``scripts/nba_injury_history_build.py`` and only replaces where the game list and tip times come from: the
public ESPN scoreboard (one request per date), so no ESPN summary cache is needed.

For each game it takes the latest official report stamped at or before tip minus 30 minutes (ET) and keeps every
row for the two teams, with the report's own stamp, so a backtest can see exactly what was published before tip.

    ~/venv/bin/python scripts/collect_nba_injury_report_history.py --start 2025-10-21 --end 2026-04-13 \
        --processed-dir DIR_WITH_rosters_and_player_logs --pdf-dir SCRATCH_DIR --out OUT.csv.gz

Status values include AVAILABLE (a player on the report who is cleared); the production parser drops those, this keeps them.

Output columns: date (game day), team, player, status, injury, source, report (filename), report_et (ET stamp of
that report, parsed from the filename), tip_utc, knowable_when (=pregame_report), collected_at.

Politeness: ak-static.cms.nba.com/robots.txt lists a Crawl-Delay of 1 and does not disallow /referee/injury; this
sleeps ``--pause`` (default 2 s) before EVERY request, walks back at most ``--max-back-min`` minutes (default 120)
when a stamp has no report, remembers misses, and stops the whole run after ``--stop-after-errors`` consecutive
HTTP errors other than 404 (a refusal). PDFs go to --pdf-dir (scratch, not the repo, not committed).
The NBA terms-of-use page could not be fetched by this tooling (Access Denied); the production app already reads
this same host daily.
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (str(ROOT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import nba_injury_history_build as b  # noqa: E402

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}&limit=100"
UA = "syndicate-research-collector/1.0"


class Refused(RuntimeError):
    pass


_AVAILABLE_LINE = 'df = df[df["status"] != "AVAILABLE"].copy()'


def keep_available_rows() -> None:
    """Make the production parser KEEP "Available" rows for this run (it drops them to keep its own file free of
    non-injuries). In history, a player listed Questionable and later cleared must differ from one never listed.

    Done by re-compiling the parser's own source with that one filter line removed, and failing loudly if the line
    is not found, so a refactor of the parser cannot silently turn this into a no-op."""
    import inspect
    import textwrap

    import syndicate.features.nba.source_cli.scrapers.injuries as m

    cls = m.NBAOfficialInjuryReportScraper
    src = textwrap.dedent(inspect.getsource(cls._parse_pdf_rows))
    if _AVAILABLE_LINE not in src:
        raise SystemExit("parser no longer has the AVAILABLE filter line; update keep_available_rows()")
    namespace: dict = {}
    exec(compile(src.replace(_AVAILABLE_LINE, "pass"), "<parse_pdf_rows_keep_available>", "exec"), vars(m), namespace)
    cls._parse_pdf_rows = namespace["_parse_pdf_rows"]


def games_on(day: date, pause: float) -> list[dict]:
    time.sleep(pause)
    req = urllib.request.Request(SCOREBOARD.format(d=day.strftime("%Y%m%d")), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.load(resp)
    out = []
    for ev in data.get("events") or []:
        if int((ev.get("season") or {}).get("type") or 0) != 2:
            continue
        comp = (ev.get("competitions") or [{}])[0]
        try:
            tip = datetime.strptime(str(comp.get("date") or "")[:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        sides = {c.get("homeAway"): b.TRI.get(c["team"].get("abbreviation"), c["team"].get("abbreviation"))
                 for c in comp.get("competitors") or []}
        if not {sides.get("home"), sides.get("away")} <= b.NBA:
            continue
        out.append({"date": (tip - timedelta(hours=6)).strftime("%Y-%m-%d"), "home": sides["home"],
                    "away": sides["away"], "tip": tip})
    return out


def make_fetch(pause: float, stop_after: int):
    errors = {"n": 0}

    def fetch(name: str):
        time.sleep(pause)
        req = urllib.request.Request(b.PDF_HOST + name, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                errors["n"] = 0
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 404):  # this host answers 403 for a stamp with no report
                errors["n"] = 0
                return None
            errors["n"] += 1
        except (urllib.error.URLError, TimeoutError):
            errors["n"] += 1
        if errors["n"] >= stop_after:
            raise Refused(f"{errors['n']} consecutive errors; stopping")
        return None

    return fetch


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--processed-dir", required=True, type=Path)
    ap.add_argument("--pdf-dir", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--max-back-min", type=int, default=120)
    ap.add_argument("--stop-after-errors", type=int, default=5)
    args = ap.parse_args()

    b.MAX_BACK = timedelta(minutes=args.max_back_min)
    keep_available_rows()
    from syndicate.features.shared.basketball_props_smart_sim import _norm_name_key as norm

    parse, names = b.production_parser(args.processed_dir, args.out.parent / "injury_asof_rosters")
    roster_keys = {norm(x) for x in names}
    store = b.PdfStore(args.pdf_dir, make_fetch(args.pause, args.stop_after_errors))
    start, end = date.fromisoformat(args.start), date.fromisoformat(args.end)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    day, done_rows, total_games, refused = end, [], 0, False
    summaries = []
    try:
        while day >= start:  # newest first, so the most useful dates land first
            games = games_on(day, args.pause)
            if games:
                df, summary = b.build(games, store, parse, roster_keys, norm)
                store.save()
                total_games += len(games)
                summaries.append(summary)
                if len(df):
                    df["report_et"] = df["report"].map(_report_et)
                    df["tip_utc"] = df["date"].map({g["date"]: g["tip"].strftime("%Y-%m-%dT%H:%MZ") for g in games})
                    df["knowable_when"] = "pregame_report"
                    df["collected_at"] = stamp
                    done_rows.append(df)
                    _save(done_rows, args.out)  # save as you go
            print(f"{day} games={len(games)} fetched_total={store.fetched}", flush=True)
            day -= timedelta(days=1)
    except Refused as exc:
        refused = True
        print(f"STOPPED: {exc}", flush=True)
    finally:
        store.save()
    print(json.dumps({"games": total_games, "pdfs_fetched": store.fetched, "refused": refused,
                      "games_no_report": sum(s["games_no_report"] for s in summaries)}), flush=True)
    return 2 if refused else 0


def _report_et(name: str) -> str:
    m = re.match(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})(?:_(\d{2}))?(AM|PM)\.pdf", str(name))
    if not m:
        return ""
    h = int(m.group(2)) % 12 + (12 if m.group(4) == "PM" else 0)
    return f"{m.group(1)}T{h:02d}:{int(m.group(3) or 0):02d}"


def _save(frames, out: Path) -> None:
    import pandas as pd

    pd.concat(frames, ignore_index=True).to_csv(out, index=False, compression="gzip" if out.suffix == ".gz" else None)


if __name__ == "__main__":
    raise SystemExit(main())
