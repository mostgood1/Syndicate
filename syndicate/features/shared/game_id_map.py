"""Game id map: one row per game linking the ESPN event id, the odds feed's event id and Kalshi's game milestone id.

Default off (``SYNDICATE_GAME_ID_MAP=1``). The refresh worker's loop calls :func:`maybe_refresh` after each tick; when due
(file older than ``SYNDICATE_GAME_ID_MAP_MINUTES``, default 30) it starts ONE daemon thread that pulls ESPN scoreboards and
Kalshi's public milestones list (2 s apart, no key), reads the odds ids from files already on the data root, and writes
``<data_root>/live/game_id_map.csv`` atomically, with ``game_id_map.meta.json`` beside it. A failed pull keeps the last good
file. The web service never calls this; readers use :func:`read_map`. Match verdicts are certain / probable / uncertain / none.
"""
from __future__ import annotations

import csv
import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

UA = {"User-Agent": "research-collector/1.0"}
PAUSE_SECONDS = 2.0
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


def enabled() -> bool:
    return str(os.environ.get("SYNDICATE_GAME_ID_MAP") or "").strip().lower() in {"1", "true", "yes", "on"}


def toks(s: str) -> List[str]:
    s = (s or "").lower().replace("&", " and ").replace(".", " ").replace("'", "")
    s = re.sub(r"\bst\b", "state", s)  # "Arizona St." and "Arizona State"
    return [t for t in re.findall(r"[a-z0-9]+", s) if t not in _STOP]


def team_score(name: str, team: Dict) -> float:
    """How well a feed's team string names an ESPN team: 1.0 exact, .9 contained or abbreviation + nickname, .6 loose, 0."""
    a = toks(name)
    if not a:
        return 0.0
    cands = [team.get("displayName"), team.get("shortDisplayName"), team.get("location"), team.get("name"),
             f"{team.get('location', '')} {team.get('name', '')}"]
    best = 0.0
    sa = set(a)
    for c in cands:
        sc = set(toks(c or ""))
        if not sc:
            continue
        if sa == sc:
            return 1.0
        if (sa <= sc or sc <= sa) and len(sa & sc) >= min(len(sa), len(sc)):
            best = max(best, 0.9)
        if len(sa & sc) / len(sa | sc) >= 0.5:
            best = max(best, 0.6)
    abbr = (team.get("abbreviation") or "").lower()
    if abbr and abbr in sa and len(sa) >= 2 and (sa - {abbr}) & set(toks(team.get("name") or "")):
        best = max(best, 0.9)  # "CHA Hornets"
    if abbr and sa == {abbr}:
        best = max(best, 0.9)
    return best


def pair_verdict(h: float, a: float, dt_min: float) -> str:
    if min(h, a) >= 0.9 and dt_min <= 40:
        return "certain"
    if min(h, a) >= 0.6 and dt_min <= 120:
        return "probable"
    return "none"


def parse_ts(s) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def attach(spine: List[Dict], items: List[Dict]) -> Tuple[List[Dict], Dict[int, Dict]]:
    """Attach each item to the best spine game of its sport. Returns (unmatched items, {spine index: match}).

    A reversed home/away, a close second candidate, or two items claiming one game all downgrade the verdict to
    ``uncertain`` (the id is still shown)."""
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
                h = team_score(it["away" if flip else "home"], g["home_obj"])
                a = team_score(it["home" if flip else "away"], g["away_obj"])
                v = pair_verdict(h, a, dt)
                if v != "none":
                    cands.append((min(h, a) - dt / 1000 - (0.05 if flip else 0), i, v, flip))
        if not cands:
            left.append(it)
            continue
        cands.sort(reverse=True)
        top = cands[0]
        verdict = top[2]
        if (len(cands) > 1 and cands[1][0] > top[0] - 0.05) or top[3]:
            verdict = "uncertain"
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
    time.sleep(PAUSE_SECONDS)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60))


def espn_games(days: List[str], fetch: Callable[[str], dict] = fetch_json, log: Callable[[str], None] = print) -> List[Dict]:
    out = []
    plan = [(s, p, q, s) for s, (p, q) in ESPN_SPORTS.items()] + [("soccer", f"soccer/{c}", "", k) for k, c in SOCCER.items()]
    for sport, path, q, league in plan:
        for d in days:
            try:
                data = fetch(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d.replace('-', '')}{q}")
            except Exception as exc:  # no feed for a league on a date is not an error for the table
                log(f"[game_id_map] espn {path} {d}: {exc}")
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
        tick, title = det.get("main_game_event_ticker"), m.get("title") or ""
        if m.get("category") != "Sports" or not tick or (" at " not in title and " vs " not in title):
            continue
        sep = " at " if " at " in title else " vs "
        a, h = title.split(sep, 1)
        if sep == " vs ":
            h, a = a, h  # "X vs Y" lists home first
        lg = det.get("league") or ""
        sport = KALSHI_LEAGUE_SPORT.get(lg)
        if not sport and "soccer" not in str(m.get("type", "")):
            continue  # esports, tennis, cricket, minor baseball leagues: not on our spine
        out.append({"sport": sport or "soccer", "league": lg, "home": h.strip(), "away": a.strip(),
                    "start": parse_ts(m.get("start_date")), "id": m["id"], "ticker": tick, "status": det.get("status", "")})
    return out


def odds_items(sources: Iterable[Tuple[str, Iterable[str]]]) -> List[Dict]:
    """sources: (label, lines of a csv). Label starts with the sport. Needs event_id, commence_time and home/away columns."""
    out, seen = [], set()
    for label, lines in sources:
        sport = label.split(":")[0]
        for r in csv.DictReader(lines):
            eid = r.get("event_id")
            h = r.get("home_team_name") or r.get("home_team") or r.get("home")
            a = r.get("away_team_name") or r.get("away_team") or r.get("away")
            if not (eid and h and a) or (sport, eid) in seen:
                continue
            seen.add((sport, eid))
            out.append({"sport": sport, "league": label.split(":")[-1], "id": eid, "home": h, "away": a,
                        "start": parse_ts(r.get("commence_time"))})
    return out


def _lines(path: Path) -> Iterable[str]:
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            yield from fh
    except OSError:
        return


def odds_sources_from_root(root: Path, days: List[str]) -> List[Tuple[str, Iterable[str]]]:
    """The odds files the fleet already writes. Missing files are skipped."""
    src: List[Tuple[str, Iterable[str]]] = []
    for d in days:
        src.append((f"ncaab:{d}", _lines(root / "ncaab_source/raw_outputs/by_date" / d / f"odds_{d}.csv")))
        src.append((f"wncaab:{d}", _lines(root / "wncaab_source/raw_outputs/by_date" / d / f"odds_{d}.csv")))
        src.append((f"nhl:{d}", _lines(root / f"nhl_source/data/odds/team/date={d}/oddsapi.csv")))
        src.append((f"nba:{d}", _lines(root / f"nba_source/data/processed/oddsapi_player_props_{d}.csv")))
    for lg in SOCCER:
        src.append((f"soccer:{lg}", _lines(root / f"soccer_source/{lg}/api/odds/game_odds_current.csv")))
    raws = sorted((root / "nfl_source").glob("oddsapi_player_props_*_raw.json"), key=lambda p: p.stat().st_mtime) \
        if (root / "nfl_source").is_dir() else []
    if raws:
        try:
            ev = json.loads(raws[-1].read_text()).get("events", [])
        except (OSError, ValueError):
            ev = []
        rows = ["event_id,commence_time,home_team,away_team"] + [
            f"{e['id']},{e['commence_time']},{e['home_team']},{e['away_team']}" for e in ev if e.get("id")]
        src.append(("nfl:json", rows))
    return src


def build(spine: List[Dict], odds: List[Dict], kalshi: List[Dict]) -> List[Dict]:
    odds_left, o_att = attach(spine, odds)
    k_left, k_att = attach(spine, kalshi)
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
        rows.append({"sport": o["sport"], "league": o["league"],
                     "start_utc": o["start"].strftime("%Y-%m-%dT%H:%MZ") if o["start"] else "",
                     "home": o["home"], "away": o["away"], "odds_event_id": o["id"], "odds_id_kind": "oddsapi",
                     "match_odds": "none", "match_kalshi": "none", "notes": "odds event with no ESPN game"})
    for k in k_left:
        rows.append({"sport": k["sport"], "league": k["league"],
                     "start_utc": k["start"].strftime("%Y-%m-%dT%H:%MZ") if k["start"] else "",
                     "home": k["home"], "away": k["away"], "kalshi_milestone_id": k["id"], "kalshi_game_ticker": k["ticker"],
                     "kalshi_status": k["status"], "match_odds": "none", "match_kalshi": "none",
                     "notes": "Kalshi game with no ESPN game"})
    rows.sort(key=lambda r: (r["start_utc"], r["sport"], r["home"]))
    return rows


def write_atomic(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".csv.tmp")
    with tmp.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, path)


def map_path(root: Path) -> Path:
    return root / "live" / "game_id_map.csv"


def refresh(root: Path, now: Optional[datetime] = None, espn_fetch=fetch_json, kalshi_fetch=fetch_json,
            log: Callable[[str], None] = print) -> Dict:
    """Rebuild the file. Yesterday, today and tomorrow (UTC) on ESPN; Kalshi from yesterday. Keeps the last good file on failure."""
    now = now or datetime.now(timezone.utc)
    days = [(now + timedelta(days=d)).date().isoformat() for d in (-1, 0, 1)]
    meta_p = map_path(root).with_name("game_id_map.meta.json")
    try:
        spine = espn_games(days, espn_fetch, log)
        if not spine:
            raise RuntimeError("ESPN returned no games")
        kal = kalshi_items(f"{days[0]}T00:00:00Z", kalshi_fetch)
        odds = odds_items(odds_sources_from_root(root, days))
        rows = build(spine, odds, kal)
        write_atomic(map_path(root), rows)
        meta = {"built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": len(rows), "espn": len(spine), "odds": len(odds),
                "kalshi": len(kal), "ok": True}
    except Exception as exc:  # keep the last good file
        meta = {"built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        log(f"[game_id_map] FAILED {meta['error']}")
    try:
        meta_p.parent.mkdir(parents=True, exist_ok=True)
        meta_p.write_text(json.dumps(meta))
    except OSError:
        pass
    return meta


_LOCK = threading.Lock()
_THREAD: Optional[threading.Thread] = None


def maybe_refresh(root: Optional[Path] = None, now: Optional[datetime] = None, *, run: Optional[Callable] = None) -> bool:
    """Called by the worker loop after each tick. No-op unless the flag is on, the file is old, and no refresh is running."""
    global _THREAD
    if not enabled():
        return False
    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    try:
        minutes = float(os.environ.get("SYNDICATE_GAME_ID_MAP_MINUTES") or 30)
    except ValueError:
        minutes = 30.0
    p = map_path(root)
    meta = p.with_name("game_id_map.meta.json")
    stamp = max((q.stat().st_mtime for q in (p, meta) if q.exists()), default=0.0)  # a failed run also waits its turn
    if time.time() - stamp < minutes * 60:
        return False
    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return False
        _THREAD = threading.Thread(target=run or (lambda: refresh(root, now)), name="game-id-map", daemon=True)
        _THREAD.start()
    return True


def read_map(root: Path, max_age_minutes: float = 120) -> Dict:
    """For readers: {'rows': [...], 'age_minutes': float|None, 'fresh': bool}. Web never builds it."""
    p = map_path(root)
    if not p.is_file():
        return {"rows": [], "age_minutes": None, "fresh": False}
    age = (time.time() - p.stat().st_mtime) / 60
    with p.open(newline="") as fh:
        rows = list(csv.DictReader(fh))
    return {"rows": rows, "age_minutes": round(age, 1), "fresh": age <= max_age_minutes}
