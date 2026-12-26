#!/usr/bin/env python3
"""One table linking each game's odds-feed event id, its ESPN event id and its Kalshi game milestone id.

Spine = the ESPN scoreboard (teams, start time, status, id). Two more sources are attached by team names and start time:
the odds feed's event ids (read from the live data folder through the read-only login) and Kalshi's public ``milestones``
list (no key). Every attachment carries a ``match_*`` verdict: ``certain`` (both teams agree strongly, start within 40 min,
and no other game competes), ``probable`` (both teams agree but one only loosely, or start 40-120 min apart) or
``uncertain`` (anything else; the id is still shown but should not be trusted). Rows for odds events or Kalshi games with no ESPN
game keep an empty ``espn_id`` and ``match_*`` = ``none``. Nothing is guessed: a pair that scores below the floor stays unmatched.

Run: python scripts/build_game_id_map.py --out game_id_map.csv [--days-back 3 --days-ahead 3] [--offline-dir DIR]
Output only; it writes nothing to the app. Public endpoints are pulled slowly (2 s apart).
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

UA = {"User-Agent": "research-collector/1.0"}
PROD = "/home/mostgood/syndicate-prod/data"
ESPN_SPORTS = {  # sport -> (path, extra query)
    "nba": ("basketball/nba", ""), "wnba": ("basketball/wnba", ""), "nfl": ("football/nfl", ""),
    "nhl": ("hockey/nhl", ""), "mlb": ("baseball/mlb", ""),
    "ncaab": ("basketball/mens-college-basketball", "&groups=50&limit=400"),
    "wncaab": ("basketball/womens-college-basketball", "&groups=50&limit=400"),
    "ncaaf": ("football/college-football", "&groups=80&limit=300"),
}
SOCCER = {"epl": "eng.1", "championship": "eng.2", "bundesliga": "ger.1", "mls": "usa.1", "uecl": "uefa.europa.conf",
          "eredivisie": "ned.1", "uel": "uefa.europa", "belgian_pro_league": "bel.1", "laliga": "esp.1",
          "seriea": "ita.1", "ligue1": "fra.1", "ucl": "uefa.champions"}
KALSHI_LEAGUE_SPORT = {"NBA": "nba", "WNBA": "wnba", "NFL": "nfl", "NHL": "nhl", "MLB": "mlb", "NCAAMB": "ncaab",
                       "NCAAWB": "wncaab", "NCAAFB": "ncaaf"}
COLUMNS = ["sport", "league", "start_utc", "home", "away", "espn_id", "espn_status", "odds_event_id", "odds_id_kind",
           "match_odds", "kalshi_milestone_id", "kalshi_game_ticker", "kalshi_status", "match_kalshi", "notes"]

_STOP = {"the", "of", "fc", "cf", "sc", "afc", "club", "at", "vs"}


def toks(s: str) -> List[str]:
    s = (s or "").lower().replace("&", " and ").replace(".", " ").replace("'", "")
    s = re.sub(r"\bst\b", "state", s)  # "Arizona St." and "Arizona State"
    return [t for t in re.findall(r"[a-z0-9]+", s) if t not in _STOP]


def team_score(name: str, team: Dict) -> float:
    """How well a feed's team string names an ESPN team. 1.0 exact; .9 contained or abbreviation + nickname; .6 loose; 0."""
    a = toks(name)
    if not a:
        return 0.0
    cands = [team.get("displayName"), team.get("shortDisplayName"), team.get("location"), team.get("name"),
             f"{team.get('location','')} {team.get('name','')}"]
    best = 0.0
    sa = set(a)
    for c in cands:
        sc = set(toks(c or ""))
        if not sc:
            continue
        if sa == sc:
            return 1.0
        if sa <= sc or sc <= sa:
            best = max(best, 0.9 if min(len(sa), len(sc)) >= 1 and len(sa & sc) >= min(len(sa), len(sc)) else 0.0)
        j = len(sa & sc) / len(sa | sc)
        if j >= 0.5:
            best = max(best, 0.6)
    abbr = (team.get("abbreviation") or "").lower()
    if abbr and abbr in sa and len(sa) >= 2 and (sa - {abbr}) & set(toks(team.get("name") or "")):
        best = max(best, 0.9)  # "CHA Hornets"
    if abbr and sa == {abbr}:
        best = max(best, 0.9)
    return best


def pair_verdict(h: float, a: float, dt_min: float) -> str:
    lo = min(h, a)
    if lo >= 0.9 and dt_min <= 40:
        return "certain"
    if lo >= 0.6 and h >= 0.6 and a >= 0.6 and dt_min <= 120:
        return "probable"
    return "none"


def parse_ts(s: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def attach(spine: List[Dict], items: List[Dict], key: str) -> Tuple[List[Dict], Dict[int, Dict]]:
    """Attach each item (with home, away, start) to the best spine game of the same sport; verdict from uniqueness too.

    Returns (unmatched items, {spine index: {item, verdict}}). An item whose best two spine candidates are both viable,
    or a spine game claimed by two items, is downgraded to 'uncertain' (still shown)."""
    claims: Dict[int, List[Tuple[Dict, str, float]]] = {}
    left: List[Dict] = []
    for it in items:
        cands = []
        for i, g in enumerate(spine):
            if g["sport"] != it["sport"] or not it["start"] or not g["start"]:
                continue
            dt = abs((g["start"] - it["start"]).total_seconds()) / 60
            if dt > 12 * 60:
                continue
            for flip in (False, True):
                h = team_score(it["home" if not flip else "away"], g["home_obj"])
                a = team_score(it["away" if not flip else "home"], g["away_obj"])
                v = pair_verdict(h, a, dt)
                if v != "none":
                    cands.append((min(h, a) - dt / 1000 - (0.05 if flip else 0), i, v, flip))
        if not cands:
            left.append(it)
            continue
        cands.sort(reverse=True)
        top = cands[0]
        verdict = top[2]
        if len(cands) > 1 and cands[1][0] > top[0] - 0.05:
            verdict = "uncertain"
        if top[3]:
            verdict = "uncertain"  # home/away reversed: show it, don't trust it
        claims.setdefault(top[1], []).append((it, verdict, top[0]))
    out: Dict[int, Dict] = {}
    for i, lst in claims.items():
        lst.sort(key=lambda x: -x[2])
        it, verdict, _ = lst[0]
        if len(lst) > 1:
            verdict = "uncertain"
        out[i] = {"item": it, "verdict": verdict, "extra": [x[0] for x in lst[1:]]}
        left.extend(x[0] for x in lst[1:])
    return left, out


def fetch_json(url: str) -> dict:
    time.sleep(2)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))


def espn_games(days: List[str], fetch: Callable[[str], dict] = fetch_json) -> List[Dict]:
    out = []
    plan = [(s, p, q, s) for s, (p, q) in ESPN_SPORTS.items()] + [("soccer", f"soccer/{c}", "", k) for k, c in SOCCER.items()]
    for sport, path, q, league in plan:
        for d in days:
            try:
                data = fetch(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d.replace('-', '')}{q}")
            except Exception as exc:  # a league with no feed on a date is not an error for the table
                print(f"espn {path} {d}: {exc}", file=sys.stderr, flush=True)
                continue
            for ev in data.get("events", []):
                comp = (ev.get("competitions") or [{}])[0]
                cs = {c.get("homeAway"): c.get("team", {}) for c in comp.get("competitors", [])}
                if "home" not in cs or "away" not in cs:
                    continue
                out.append({"sport": sport, "league": league, "espn_id": str(ev.get("id")), "start": parse_ts(ev.get("date")),
                            "home": cs["home"].get("displayName", ""), "away": cs["away"].get("displayName", ""),
                            "home_obj": cs["home"], "away_obj": cs["away"],
                            "status": ((ev.get("status") or {}).get("type") or {}).get("name", "")})
    seen, uniq = set(), []
    for g in out:
        k = (g["sport"], g["league"], g["espn_id"])
        if k not in seen:
            seen.add(k)
            uniq.append(g)
    return uniq


def kalshi_items(min_start: str, fetch: Callable[[str], dict] = fetch_json) -> List[Dict]:
    base = "https://api.elections.kalshi.com/trade-api/v2/milestones"
    cur, rows = "", []
    for _ in range(80):
        d = fetch(f"{base}?limit=500&minimum_start_date={min_start}" + (f"&cursor={cur}" if cur else ""))
        rows += d.get("milestones", [])
        cur = d.get("cursor")
        if not cur or not d.get("milestones"):
            break
    out = []
    for m in rows:
        det = m.get("details") or {}
        tick = det.get("main_game_event_ticker")
        if m.get("category") != "Sports" or not tick or " at " not in (m.get("title") or "") and " vs " not in (m.get("title") or ""):
            continue
        sep = " at " if " at " in m["title"] else " vs "
        a, h = m["title"].split(sep, 1)
        if sep == " vs ":
            h, a = a, h  # "X vs Y" lists home first
        lg = det.get("league") or ""
        sport = KALSHI_LEAGUE_SPORT.get(lg)
        if not sport and "soccer" not in str(m.get("type", "")):
            continue  # esports, tennis, cricket, minor baseball leagues: not on our spine
        out.append({"sport": sport or "soccer", "league": lg, "home": h.strip(), "away": a.strip(), "start": parse_ts(m.get("start_date")),
                    "id": m["id"], "ticker": tick, "status": det.get("status", ""), "known_league": bool(sport)})
    return out


def odds_items_from_files(files: Dict[str, str]) -> List[Dict]:
    """files: {label: csv text}. Label starts with the sport. Needs event_id, commence_time, home/away name columns."""
    out, seen = [], set()
    for label, text in files.items():
        sport = label.split(":")[0]
        for r in csv.DictReader(text.splitlines()):
            eid = r.get("event_id")
            h = r.get("home_team_name") or r.get("home_team") or r.get("home")
            a = r.get("away_team_name") or r.get("away_team") or r.get("away")
            if not (eid and h and a) or (sport, eid) in seen:
                continue
            seen.add((sport, eid))
            out.append({"sport": sport, "league": label.split(":")[-1], "id": eid, "home": h, "away": a,
                        "start": parse_ts(r.get("commence_time"))})
    return out


def pull_odds(days: List[str], nfl_week: Optional[int] = None) -> Dict[str, str]:
    def sh(cmd: str) -> str:
        try:
            return subprocess.run(["ssh", "syndicate-ro", cmd], capture_output=True, text=True, timeout=120, check=True).stdout
        except subprocess.CalledProcessError:
            return ""
    files: Dict[str, str] = {}
    for d in days:
        for sp, dirn in (("ncaab", "ncaab_source"), ("wncaab", "wncaab_source")):
            t = sh(f"cat {PROD}/{dirn}/raw_outputs/by_date/{d}/odds_{d}.csv")
            if t:
                files[f"{sp}:{d}"] = t
        t = sh(f"cat {PROD}/nhl_source/data/odds/team/date={d}/oddsapi.csv")
        if t:
            files[f"nhl:{d}"] = t
        t = sh(f"cat {PROD}/nba_source/data/processed/oddsapi_player_props_{d}.csv")
        if t:
            files[f"nba:{d}"] = t
    raw = sh(f"cat {PROD}/nfl_source/oddsapi_player_props_2026_wk{nfl_week}_raw.json") if nfl_week else ""
    if raw:
        try:
            ev = json.loads(raw).get("events", [])
        except ValueError:
            ev = []
        files["nfl:json"] = "event_id,commence_time,home_team,away_team\n" + "\n".join(
            f"{e['id']},{e['commence_time']},{e['home_team']},{e['away_team']}" for e in ev if e.get("id"))
    for lg in SOCCER:
        t = sh(f"cat {PROD}/soccer_source/{lg}/api/odds/game_odds_current.csv")
        if t:
            files[f"soccer:{lg}"] = t
    return files


def build(spine, odds, kalshi) -> List[Dict]:
    odds_left, o_att = attach(spine, odds, "odds")
    k_left, k_att = attach(spine, kalshi, "kalshi")
    rows = []
    for i, g in enumerate(spine):
        o, k = o_att.get(i), k_att.get(i)
        notes = []
        if o and o["extra"]:
            notes.append(f"{len(o['extra'])} more odds events claim this game")
        if k and k["extra"]:
            notes.append(f"{len(k['extra'])} more Kalshi games claim this game")
        rows.append({"sport": g["sport"], "league": g["league"], "start_utc": g["start"].strftime("%Y-%m-%dT%H:%MZ"),
                     "home": g["home"], "away": g["away"], "espn_id": g["espn_id"], "espn_status": g["status"],
                     "odds_event_id": o["item"]["id"] if o else "", "odds_id_kind": "oddsapi" if o else "",
                     "match_odds": o["verdict"] if o else "none",
                     "kalshi_milestone_id": k["item"]["id"] if k else "", "kalshi_game_ticker": k["item"]["ticker"] if k else "",
                     "kalshi_status": k["item"]["status"] if k else "", "match_kalshi": k["verdict"] if k else "none",
                     "notes": "; ".join(notes)})
    for o in odds_left:
        rows.append({"sport": o["sport"], "league": o["league"], "start_utc": o["start"].strftime("%Y-%m-%dT%H:%MZ") if o["start"] else "",
                     "home": o["home"], "away": o["away"], "odds_event_id": o["id"], "odds_id_kind": "oddsapi",
                     "match_odds": "none", "match_kalshi": "none", "notes": "odds event with no ESPN game"})
    for k in k_left:
        rows.append({"sport": k["sport"], "league": k["league"], "start_utc": k["start"].strftime("%Y-%m-%dT%H:%MZ") if k["start"] else "",
                     "home": k["home"], "away": k["away"], "kalshi_milestone_id": k["id"], "kalshi_game_ticker": k["ticker"],
                     "kalshi_status": k["status"], "match_odds": "none", "match_kalshi": "none", "notes": "Kalshi game with no ESPN game"})
    rows.sort(key=lambda r: (r["start_utc"], r["sport"], r["home"]))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--days-back", type=int, default=3)
    ap.add_argument("--days-ahead", type=int, default=3)
    ap.add_argument("--nfl-week", type=int, default=16, help="week of nfl_source/oddsapi_player_props_2026_wkNN_raw.json (0 = skip)")
    a = ap.parse_args(argv)
    today = datetime.now(timezone.utc).date()
    days = [(today + timedelta(days=d)).isoformat() for d in range(-a.days_back, a.days_ahead + 1)]
    spine = espn_games(days)
    kal = kalshi_items(f"{days[0]}T00:00:00Z")
    odds = odds_items_from_files(pull_odds(days, a.nfl_week))
    rows = build(spine, odds, kal)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"rows": len(rows), "espn": len(spine), "odds": len(odds), "kalshi": len(kal)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
