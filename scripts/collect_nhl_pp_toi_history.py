"""Collect actual per-game NHL power-play and short-handed ice time per player, for past seasons.

OFF BY DEFAULT and manual. The stats-REST report the app used for this stopped answering in mid-December 2026, so
this reads the league's public per-game Time On Ice HTML reports (home ``TH<gg>.HTM`` and visitor ``TV<gg>.HTM``,
whose PP TOT and SH TOT per player proved exact against the old report on 271 stored rows) and maps jersey numbers
to player ids with the api-web boxscore. It reuses the report parser ``nhl_html_toi`` from the NHL owner's
``claude/nhl-html-toi`` work (PR 432); pass ``--parser-root`` to point at a checkout that has it.

    ~/venv/bin/python scripts/collect_nhl_pp_toi_history.py --seasons 2024,2025 --out-dir DIR --cache-dir SCRATCH \
        --parser-root /path/to/checkout_with_nhl_html_toi

``--seasons`` are the START years (2024 = 2024-25). Regular season only (game ids 02xxxx, up to 1,312 a season).
Three requests per game (boxscore, two reports), ``--pause`` seconds (default 2) before EACH; per-game results are
cached in ``--cache-dir`` so a stopped run resumes; stops after 5 consecutive failures other than 404 (a refusal).
Writes ``<out-dir>/nhl_pp_toi_<season>.csv.gz`` (rewritten as it goes): game_id, game_date, team, player_id,
sweater, name, position, toi_s, ev_toi_s, pp_toi_s, sh_toi_s, collected_at, knowable_when (=after_game).
Skaters only (the reports list goalies without PP/SH time that matters here).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "research-collector/1.0"
COLUMNS = ["game_id", "game_date", "team", "player_id", "sweater", "name", "position", "toi_s", "ev_toi_s",
           "pp_toi_s", "sh_toi_s", "collected_at", "knowable_when"]
GAMES_PER_SEASON = 1312


class Refused(RuntimeError):
    pass


def _fetch(url: str, pause: float, state: dict, stop_after: int) -> str | None:
    time.sleep(pause)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            state["fails"] = 0
            return resp.read().decode("latin-1")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            state["fails"] = 0
            return None
        state["fails"] += 1
    except (urllib.error.URLError, TimeoutError):
        state["fails"] += 1
    if state["fails"] >= stop_after:
        raise Refused(f"{state['fails']} consecutive failures at {url}")
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seasons", default="2025")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--cache-dir", required=True, type=Path)
    ap.add_argument("--parser-root", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--stop-after-errors", type=int, default=5)
    ap.add_argument("--max-games", type=int, default=GAMES_PER_SEASON)
    ap.add_argument("--stop-after-unplayed", type=int, default=0,
                    help="daily mode: stop the season after this many boxscores in a row that have not been played "
                         "(0 = off, walk every id). Game ids run roughly in date order, so 25 reaches the end of the "
                         "played games and skips ~600 requests of a half-finished season.")
    args = ap.parse_args()

    sys.path.insert(0, str(args.parser_root))
    try:
        from syndicate.features.nhl.sim_engine.hockeysim.ingestion import nhl_html_toi as h
    except ImportError as exc:
        raise SystemExit(f"nhl_html_toi not found under --parser-root ({exc}); it ships with PR 432") from exc

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    state = {"fails": 0}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    for season in (int(s) for s in args.seasons.split(",") if s.strip()):
        rows: list[dict] = []
        skipped = 0
        unplayed_run = 0
        try:
            for n in range(1, args.max_games + 1):
                gid = f"{season}02{n:04d}"
                cache = args.cache_dir / f"toi_{gid}.json"
                if cache.is_file():
                    rows.extend(json.loads(cache.read_text()))
                    continue
                box_text = _fetch(f"https://api-web.nhle.com/v1/gamecenter/{gid}/boxscore", args.pause, state, args.stop_after_errors)
                if not box_text:
                    skipped += 1
                    unplayed_run += 1
                    if args.stop_after_unplayed and unplayed_run >= args.stop_after_unplayed:
                        break
                    continue
                box = json.loads(box_text)
                if box.get("gameState") not in ("OFF", "FINAL"):
                    skipped += 1
                    unplayed_run += 1 if box.get("gameState") in ("FUT", "PRE") else 0
                    if args.stop_after_unplayed and unplayed_run >= args.stop_after_unplayed:
                        break
                    continue
                unplayed_run = 0
                texts = [_fetch(h.report_url(gid, side), args.pause, state, args.stop_after_errors) for side in ("home", "away")]
                if not all(texts):
                    skipped += 1
                    continue
                game_rows = []
                pbg = box.get("playerByGameStats") or {}
                for side, text in (("homeTeam", texts[0]), ("awayTeam", texts[1])):
                    parsed = h.parse_toi_report(text)
                    team = (box.get(side) or {}).get("abbrev")
                    for group in ("forwards", "defense"):
                        for p in (pbg.get(side) or {}).get(group) or []:
                            num = p.get("sweaterNumber")
                            if num is None or int(num) not in parsed:
                                continue
                            name, pp, sh, toi = parsed[int(num)]
                            game_rows.append({
                                "game_id": gid, "game_date": box.get("gameDate"), "team": team,
                                "player_id": p.get("playerId"), "sweater": int(num), "name": name,
                                "position": p.get("position"), "toi_s": toi, "ev_toi_s": toi - pp - sh,
                                "pp_toi_s": pp, "sh_toi_s": sh, "collected_at": stamp, "knowable_when": "after_game"})
                cache.write_text(json.dumps(game_rows))
                rows.extend(game_rows)
                if n % 50 == 0:
                    _write(args.out_dir / f"nhl_pp_toi_{season}.csv.gz", rows)
                    print(f"{season} game {n} rows={len(rows)}", flush=True)
        except Refused as exc:
            _write(args.out_dir / f"nhl_pp_toi_{season}.csv.gz", rows)
            print(f"STOPPED: {exc}", flush=True)
            return 2
        _write(args.out_dir / f"nhl_pp_toi_{season}.csv.gz", rows)
        print(f"[ok] {season} rows={len(rows)} games_missing_or_unfinished={skipped}", flush=True)
    return 0


def _write(path: Path, rows: list[dict]) -> None:
    with gzip.open(path, "wt", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    raise SystemExit(main())
