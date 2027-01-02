"""Buy the MLB historical hitter-prop quotes the pre-registered combined test needs (NOT run yet).

Lane `mlb-owner`; pre-registration `.syndicate/prereg_2026-12-22_mlb_hitter_props_combined.md`.

NOTHING HERE SPENDS CREDITS UNLESS ALL OF THESE HOLD: `--execute` AND `--approved "<who, when>"` AND
`--max-credits N` (hard ceiling, required). The default is a dry run that makes NO network call and prints the
exact cost. The buy is on hold until Amyn approves it (not before 2026-12-31).

WHAT IT BUYS. The 25 fixed sample dates (every 3rd of the 74 as-of dates, 07-16..09-26), the four markets
batter_hits / batter_total_bases / batter_rbis / batter_runs_scored, region us, ONE snapshot per game at first
pitch - 10 min. Billing (measured, backfill_mlb_historical_odds.py): 10 credits per market per region per event,
1 per date for the event list -> ~40 per game + 1 per date, ~13,100 for the 327-game sample.

WHERE IT WRITES. A permanent, backed-up folder inside the data root, never C:\\tmp:
`<data-root>/mlb_source/source_artifacts/data/daily/snapshots/<date>/oddsapi_hitter_props_<date>_ev<id>.json`
(one file per game so each carries its own `retrieved_at`; the as-of backtest's `load_snapshots` reads them), plus
the raw API payload under `.../data/market/oddsapi_hist_raw/<date>/<id>.json` and a resume state file there.

RESUME. A game whose assembled file exists is skipped (no credits). A date's event list is cached.
CAP. The next call's cost is checked against `--max-credits` BEFORE it is made; the run stops cleanly, resumable.
Reuses the live fetcher's own assembly (`_extract_player_props` etc.), the same as the 10-09 buy.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

SAMPLE_DATES = (
    "2026-07-16 2026-07-19 2026-07-22 2026-07-25 2026-07-28 2026-07-31 2026-08-03 2026-08-06 2026-08-09 "
    "2026-08-12 2026-08-15 2026-08-18 2026-08-21 2026-08-24 2026-08-27 2026-08-30 2026-09-02 2026-09-05 "
    "2026-09-08 2026-09-11 2026-09-14 2026-09-17 2026-09-20 2026-09-23 2026-09-26").split()
MARKETS = ("batter_hits", "batter_total_bases", "batter_rbis", "batter_runs_scored")
CREDITS_PER_MARKET_EVENT = 10
CREDITS_PER_EVENT_LIST = 1
OFFSET_MINUTES = 10
API_BASE = "https://api.the-odds-api.com/v4"
SPORT = "baseball_mlb"

HttpGet = Callable[[str, dict], "tuple[Any, dict]"]


def cost_of_game() -> int:
    return CREDITS_PER_MARKET_EVENT * len(MARKETS)


def plan(games_per_date: dict[str, int]) -> dict:
    dates = [d for d in SAMPLE_DATES]
    games = sum(games_per_date.get(d, 0) for d in dates)
    return {"dates": len(dates), "games": games,
            "credits": games * cost_of_game() + len(dates) * CREDITS_PER_EVENT_LIST}


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def _snap_time(commence: str) -> str:
    return (_parse(commence) - timedelta(minutes=OFFSET_MINUTES)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _real_http_get(url: str, params: dict):  # only reached with --execute
    import requests
    r = requests.get(url, params=params, timeout=30)
    r.raise_for_status()
    return r.json(), {k.lower(): v for k, v in r.headers.items()}


class CapReached(RuntimeError):
    pass


def run(data_root: Path, *, http_get: HttpGet, api_key: str, max_credits: int,
        dates: tuple[str, ...] = tuple(SAMPLE_DATES)) -> dict:
    from syndicate.features.mlb.native.tools.oddsapi import backfill_oddsapi_historical_2025 as hist
    base = data_root / "mlb_source" / "source_artifacts" / "data"
    raw_dir, snap_dir = base / "market" / "oddsapi_hist_raw", base / "daily" / "snapshots"
    spent, bought, skipped = 0, 0, 0

    def charge(n: int):
        nonlocal spent
        if spent + n > max_credits:
            raise CapReached(f"next call costs {n}, spent {spent}, cap {max_credits}")
        spent += n

    try:
        for date in dates:
            ev_cache = raw_dir / date / "_events.json"
            if ev_cache.exists():
                events = json.loads(ev_cache.read_text(encoding="utf-8"))
            else:
                charge(CREDITS_PER_EVENT_LIST)
                raw, _ = http_get(f"{API_BASE}/historical/sports/{SPORT}/events",
                                  {"apiKey": api_key, "date": f"{date}T23:59:59Z"})
                events = [e for e in hist._as_events_list(raw) if hist._event_matches_slate_date(e, date)]
                ev_cache.parent.mkdir(parents=True, exist_ok=True)
                ev_cache.write_text(json.dumps(events), encoding="utf-8")
            for ev in events:
                ev_id = str(ev.get("id") or "")
                out = snap_dir / date / f"oddsapi_hitter_props_{date.replace('-', '_')}_ev{ev_id}.json"
                if not ev_id or not ev.get("commence_time"):
                    continue
                if out.exists():
                    skipped += 1
                    continue
                charge(cost_of_game())
                snap = _snap_time(ev["commence_time"])
                raw, _ = http_get(f"{API_BASE}/historical/sports/{SPORT}/events/{ev_id}/odds",
                                  {"apiKey": api_key, "regions": "us", "oddsFormat": "american",
                                   "markets": ",".join(MARKETS), "date": snap})
                (raw_dir / date).mkdir(parents=True, exist_ok=True)
                (raw_dir / date / f"{ev_id}.json").write_text(json.dumps(raw), encoding="utf-8")
                odds = hist._unwrap_odds_payload(raw)
                props: dict = {}
                for bk in (odds.get("bookmakers") or []) if isinstance(odds, dict) else []:
                    pp = hist._extract_player_props(bk.get("markets"), key_map={m: m for m in MARKETS})
                    for name, mk in pp.items():
                        dst = props.setdefault(name, {})
                        for k, v in mk.items():
                            dst[k] = hist._merge_prop_market_rows(dst.get(k, {}), v)
                doc = {"date": date, "retrieved_at": (raw.get("timestamp") if isinstance(raw, dict) else None) or snap,
                       "hitter_props": hist._finalize_prop_market_map(props),
                       "meta": {"event_id": ev_id, "commence_time": ev["commence_time"], "markets": list(MARKETS),
                                "source": "oddsapi_historical", "lane": "mlb-owner"}}
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(doc), encoding="utf-8")
                bought += 1
    except CapReached as e:
        return {"stopped": "cap", "detail": str(e), "spent": spent, "bought": bought, "skipped": skipped}
    return {"stopped": None, "spent": spent, "bought": bought, "skipped": skipped}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT", "data"))
    ap.add_argument("--sims-dir", default=None, help="as-of sims dir (daily/sims) to count games per date for the dry run")
    ap.add_argument("--execute", action="store_true")
    ap.add_argument("--approved", default="", help='who approved the spend and when, e.g. "Amyn 2026-12-31"')
    ap.add_argument("--max-credits", type=int, default=0)
    args = ap.parse_args(argv)
    if not args.execute:
        gpd: dict[str, int] = {}
        if args.sims_dir:
            import glob
            for d in SAMPLE_DATES:
                gpd[d] = len(glob.glob(os.path.join(os.path.expanduser(args.sims_dir), d, "sim_*.json")))
        print(json.dumps({"dry_run": True, "network_calls": 0, **plan(gpd)}))
        return 0
    if not args.approved.strip() or args.max_credits <= 0:
        print("refusing: --execute needs --approved \"<who, when>\" and a positive --max-credits", file=sys.stderr)
        return 2
    key = (os.environ.get("ODDS_API_KEY") or os.environ.get("ODDSAPI_KEY") or "").strip()
    if not key:
        print("refusing: no ODDS_API_KEY in the environment", file=sys.stderr)
        return 2
    res = run(Path(os.path.expanduser(args.data_root)), http_get=_real_http_get, api_key=key,
              max_credits=args.max_credits)
    print(json.dumps(res))
    return 0 if res["stopped"] is None else 3


if __name__ == "__main__":
    sys.exit(main())
