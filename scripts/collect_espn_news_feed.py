"""Archive ESPN's public news feed (headline and short description only) with the time we saw each item.

OFF BY DEFAULT and manual: nothing schedules it. One request per sport (limit 50 newest items), no key, no
account, no AI, no article text beyond the headline and the one-line description ESPN puts in the feed itself.

    ~/venv/bin/python scripts/collect_espn_news_feed.py --sports nba,nhl,ncaam,ncaaw,wnba,cfb,soccer --out-dir DIR

Writes ``<out-dir>/<sport>/espn_news_<YYYY-MM-DD>.csv`` (rows append, header once per file; the date is the day we
looked). Columns:

    sport, league, article_id, type, headline, description, published, last_modified, link, athlete_ids, athlete_names,
    team_ids, team_names, collected_at, knowable_when

An item is written once per (article_id, last_modified): an edited item is written again. ``knowable_when`` is
``max(published, collected_at)`` as ``published_or_collected_at_later``: a backtest may use a row only for games that
start after BOTH timestamps, and ``collected_at`` is when WE first saw it (the feed shows only the newest items, so
anything older than the gap between two runs is lost, not back-filled). ``soccer`` expands to several leagues
(``--soccer-leagues``). Pulls are paced (``--pause``, default 2 s) and the script stops on the first non-200 answer.
Default out-dir: ``<SYNDICATE_DATA_ROOT>/news_feed``. Seen-item ids are kept in ``<out-dir>/<sport>/_seen.txt``.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://site.api.espn.com/apis/site/v2/sports"
FEEDS = {
    "nba": ("basketball/nba", "NBA"),
    "wnba": ("basketball/wnba", "WNBA"),
    "nhl": ("hockey/nhl", "NHL"),
    "nfl": ("football/nfl", "NFL"),
    "cfb": ("football/college-football", "CFB"),
    "ncaam": ("basketball/mens-college-basketball", "NCAAM"),
    "ncaaw": ("basketball/womens-college-basketball", "NCAAW"),
}
DEFAULT_SOCCER = "eng.1,esp.1,ger.1,ita.1,fra.1,usa.1,uefa.champions"
COLUMNS = ["sport", "league", "article_id", "type", "headline", "description", "published", "last_modified", "link",
           "athlete_ids", "athlete_names", "team_ids", "team_names", "collected_at", "knowable_when"]
UA = "research-collector/1.0"


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def rows_for(sport: str, league: str, payload: dict, collected_at: str) -> list[dict]:
    out = []
    for art in payload.get("articles") or []:
        cats = art.get("categories") or []
        ath = [c for c in cats if c.get("type") == "athlete"]
        team = [c for c in cats if c.get("type") == "team"]
        published = art.get("published") or ""
        out.append({
            "sport": sport, "league": league, "article_id": art.get("id") or "", "type": art.get("type") or "",
            "headline": art.get("headline") or "", "description": art.get("description") or "",
            "published": published, "last_modified": art.get("lastModified") or "",
            "link": ((art.get("links") or {}).get("web") or {}).get("href") or "",
            "athlete_ids": ";".join(str(c.get("athleteId") or "") for c in ath),
            "athlete_names": ";".join(c.get("description") or "" for c in ath),
            "team_ids": ";".join(str(c.get("teamId") or "") for c in team),
            "team_names": ";".join(c.get("description") or "" for c in team),
            "collected_at": collected_at,
            "knowable_when": "published_or_collected_at_later" if published <= collected_at else "collected_at",
        })
    return out


def feeds_for(sports: list[str], soccer_leagues: list[str]) -> list[tuple[str, str, str]]:
    """(sport label, league label, url) for each requested sport."""
    out = []
    for s in sports:
        if s == "soccer":
            out += [("soccer", lg, f"{BASE}/soccer/{lg}/news?limit=50") for lg in soccer_leagues]
        elif s in FEEDS:
            path, label = FEEDS[s]
            out.append((s, label, f"{BASE}/{path}/news?limit=50"))
        else:
            raise SystemExit(f"unknown sport {s}; known {sorted(FEEDS) + ['soccer']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sports", default="nba")
    ap.add_argument("--soccer-leagues", default=DEFAULT_SOCCER)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--pause", type=float, default=2.0)
    args = ap.parse_args()
    out_root = Path(args.out_dir) if args.out_dir else Path(os.environ.get("SYNDICATE_DATA_ROOT") or "data") / "news_feed"
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    feeds = feeds_for([s.strip() for s in args.sports.split(",") if s.strip()],
                      [s.strip() for s in args.soccer_leagues.split(",") if s.strip()])
    for i, (sport, league, url) in enumerate(feeds):
        if i:
            time.sleep(args.pause)
        try:
            payload = fetch(url)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            print(f"[failed] {sport}/{league}: {exc}", flush=True)
            return 1  # stop on the first refusal; do not hammer
        sdir = out_root / sport
        sdir.mkdir(parents=True, exist_ok=True)
        seen_path = sdir / "_seen.txt"
        seen = set(seen_path.read_text(encoding="utf-8").split("\n")) if seen_path.exists() else set()
        rows = [r for r in rows_for(sport, league, payload, stamp) if f"{r['article_id']}|{r['last_modified']}" not in seen]
        if rows:
            target = sdir / f"espn_news_{now.strftime('%Y-%m-%d')}.csv"
            new = not target.exists()
            with target.open("a", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=COLUMNS)
                if new:
                    w.writeheader()
                w.writerows(rows)
            with seen_path.open("a", encoding="utf-8") as fh:
                fh.write("".join(f"{r['article_id']}|{r['last_modified']}\n" for r in rows))
        print(f"[ok] {sport}/{league} new_rows={len(rows)} of {len(payload.get('articles') or [])}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
