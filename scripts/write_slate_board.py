"""The all-sports opening board writer: for each sport, today's and tomorrow's games (ESPN's free public scoreboard: teams, start, state, period, clock, score) joined with the
lines we already SAVE (the fleet recorder's `<sport>_source/tracking/book_quotes/*.state.json`: moneyline, spread and total per book, with when we last looked). Writes one small file per
sport, `<data root>/scenario/slate_board_<sport>.json`, that the web reads. Display only: it never places, sizes or recommends a bet. No sportsbook, exchange or paid odds call: only ESPN's
free scoreboard (one request per sport per pass, spaced) and files already on this disk.

Joining: the state file keys carry only the odds event id, so names and start times come from the quote log itself (one streaming pass, remembered by byte offset in a small cache file).
An odds event is matched to an ESPN game by both team names (accent/punctuation-insensitive, then a close fuzzy match) and a start within 4 hours. An odds event that is on the schedule
window but matches no ESPN game is listed under `unmatched`, and an ESPN game with no lines is kept with `markets` empty: nothing is dropped silently.

    python scripts/write_slate_board.py --root <data root> --once              # all sports, one pass
    python scripts/write_slate_board.py --root <data root> --loop 30           # forever (soccer every 4th pass)
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the page's ESPN parsers live in syndicate.features.shared.game_page

SPORTS = {
    "nba": {"title": "NBA", "espn": ["basketball/nba"], "src": "nba_source", "dated": "utc"},
    "nhl": {"title": "NHL", "espn": ["hockey/nhl"], "src": "nhl_source", "dated": "utc"},
    "ncaaf": {"title": "College football", "espn": ["football/college-football"], "src": "ncaaf_source", "dated": "slate"},
    "ncaab": {"title": "College basketball", "espn": ["basketball/mens-college-basketball"], "src": "ncaab_source", "dated": "utc"},
    "wncaab": {"title": "Women's college basketball", "espn": ["basketball/womens-college-basketball"], "src": "wncaab_source", "dated": "utc"},
    "nfl": {"title": "NFL", "espn": ["football/nfl"], "src": "nfl_source", "dated": "slate"},
    "soccer": {"title": "Soccer", "espn": ["soccer/eng.1", "soccer/esp.1", "soccer/ger.1", "soccer/ita.1", "soccer/fra.1", "soccer/uefa.champions", "soccer/usa.1"],
               "src": "soccer_source", "dated": "slate"},
}
EXCHANGES = ("kalshi", "polymarket", "novig", "prophetx", "prophet")
MAIN = ("h2h", "spreads", "totals")
UA = "Mozilla/5.0 (compatible; syndicate-board/1.0)"
MATCH_WINDOW_S = 4 * 3600
DATE_FILE = re.compile(r"^(\d{4}-\d\d-\d\d)\.state\.json$")
KEY_RX = re.compile(r'"([a-z0-9]+\|game\|([0-9a-f]+)\|([^|"]+)\|full\|(h2h|spreads|totals)\|(home|away|draw|over|under)\|\|([^"]*))":\[(NaN|null|-?[\d.]+),(-?[\d.]+),"([^"]+)"\]')


def _ts(s) -> float | None:
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).timestamp()
    except (TypeError, ValueError):
        return None


def norm(name) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().casefold()
    s = s.replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(fc|cf|afc|sc|ac|as|ss|cd|ud|sv|vfl|vfb|fsv|1)\b", " ", s)
    return " ".join(s.split())


def _canon(sport: str | None, name: str) -> str | None:
    """The platform's one alias map (`shared/team_aliases.canonical_team`); None when the sport is unknown, the package is not importable, or it does not know the name."""
    if not sport:
        return None
    try:
        from syndicate.features.shared.team_aliases import canonical_team
        return canonical_team(sport, str(name or "")) or None
    except Exception:  # noqa: BLE001
        return None


def same_team(a: str, b: str, sport: str | None = None) -> bool:
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ca, cb = _canon(sport, a), _canon(sport, b)
    if ca and cb:
        return ca == cb               # the alias map knows both: it decides ("LA Clippers" = "Los Angeles Clippers"; two different clubs never fuzzy-match)
    ta, tb = set(na.split()), set(nb.split())
    if len(ta) >= 2 and len(tb) >= 2 and (ta <= tb or tb <= ta):
        return True
    return difflib.SequenceMatcher(None, na, nb).ratio() >= 0.86


def _get(url: str, timeout: float = 25) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # nosec: ESPN public feed
        return json.loads(r.read().decode("utf-8"))


def espn_games(paths: list[str], dates: list[str], fetch=_get) -> list[dict]:
    out, seen = [], set()
    reqs = [(p, d) for p in paths for d in dates]
    for p, day in reqs:
        try:
            d = fetch(f"https://site.api.espn.com/apis/site/v2/sports/{p}/scoreboard?dates={day}&limit=400")
        except Exception as exc:  # noqa: BLE001 -- one league failing must not blank the board
            print(f"BOARD_ESPN_FAILED {p} {day} {type(exc).__name__}", file=sys.stderr, flush=True)
            continue
        time.sleep(0.6)
        for e in d.get("events") or []:
            comp = (e.get("competitions") or [{}])[0]
            cs = comp.get("competitors") or []
            home = next((c for c in cs if c.get("homeAway") == "home"), None)
            away = next((c for c in cs if c.get("homeAway") == "away"), None)
            if not home or not away or str(e.get("id")) in seen:
                continue
            seen.add(str(e.get("id")))
            st = (e.get("status") or {}).get("type") or {}
            state = st.get("state")
            pts = lambda c: int(c["score"]) if str(c.get("score") or "").isdigit() else None  # noqa: E731
            out.append({"id": str(e["id"]), "league": p.split("/")[-1], "start": e.get("date"), "state": state, "detail": st.get("shortDetail"), "period": (e.get("status") or {}).get("period"),
                        "clock": (e.get("status") or {}).get("displayClock"), "final": state == "post", "home": (home.get("team") or {}).get("displayName"), "away": (away.get("team") or {}).get("displayName"),
                        "home_pts": pts(home) if state != "pre" else None, "away_pts": pts(away) if state != "pre" else None,
                        "tv": _tv(comp), "situation": _situation(comp), "espn_path": p,
                        "home_id": str((home.get("team") or {}).get("id")), "away_id": str((away.get("team") or {}).get("id")),
                        "home_abbr": (home.get("team") or {}).get("abbreviation"), "away_abbr": (away.get("team") or {}).get("abbreviation")})
    return out


def _tv(comp: dict) -> list:
    """National and geo TV names from the scoreboard competition (the same call, no extra request). Empty when the feed has none."""
    try:
        from syndicate.features.shared.game_page import parse_broadcasts
    except Exception:  # noqa: BLE001 -- the page files are not on this path yet: the board goes on without TV names
        return []
    return parse_broadcasts(comp)


def _situation(comp: dict) -> dict:
    """Football's live situation from the scoreboard competition (possession, down and distance, red zone); {} for other sports or when absent."""
    sit = comp.get("situation") or {}
    if not sit:
        return {}
    poss = str(sit.get("possession") or "")
    team = next((((c.get("team") or {}).get("displayName")) for c in comp.get("competitors") or [] if str((c.get("team") or {}).get("id")) == poss), None)
    return {"possession_team": team, "down_distance": sit.get("downDistanceText") or sit.get("shortDownDistanceText"), "is_red_zone": bool(sit.get("isRedZone"))}


_EXTRAS: dict = {}
STANDINGS_TTL_S, NEWS_TTL_S = 3 * 3600, 3600
RETRY_S = 300


def league_extras(path: str, fetch=_get, now: float | None = None) -> dict:
    """{"standings": {team id: record}, "news": [...]} for one ESPN league: one standings call every 3 h and one news call every hour per league (free feeds, no key). A failed call keeps the last good copy."""
    from syndicate.features.shared.game_page import parse_news, parse_standings

    now = time.time() if now is None else now
    ex = _EXTRAS.setdefault(path, {"standings": {}, "news": [], "st_at": 0.0, "nw_at": 0.0})
    if now - ex["st_at"] > STANDINGS_TTL_S:
        try:
            ex["standings"] = parse_standings(fetch(f"https://site.api.espn.com/apis/v2/sports/{path}/standings")) or ex["standings"]
            ex["st_at"] = now
        except Exception as exc:  # noqa: BLE001
            ex["st_at"] = now - STANDINGS_TTL_S + RETRY_S          # keep the last good copy, try again in a few minutes
            print(f"BOARD_STANDINGS_FAILED {path} {type(exc).__name__}", file=sys.stderr, flush=True)
    if now - ex["nw_at"] > NEWS_TTL_S:
        try:
            ex["news"] = parse_news(fetch(f"https://site.api.espn.com/apis/site/v2/sports/{path}/news")) or ex["news"]
            ex["nw_at"] = now
        except Exception as exc:  # noqa: BLE001
            ex["nw_at"] = now - NEWS_TTL_S + RETRY_S
            print(f"BOARD_NEWS_FAILED {path} {type(exc).__name__}", file=sys.stderr, flush=True)
    return ex


def add_extras(games: list, fetch=_get) -> None:
    """Records (standings) for both teams and the league's newest headlines on each game; college leagues are skipped (their standings feeds are megabytes)."""
    for path in {g["espn_path"] for g in games if g.get("espn_path") and "college" not in g["espn_path"] and not g["espn_path"].startswith("soccer")}:
        ex = league_extras(path, fetch)
        for g in games:
            if g.get("espn_path") == path:
                if ex["standings"]:
                    g["records"] = {"home": ex["standings"].get(g.get("home_id")), "away": ex["standings"].get(g.get("away_id"))}
                if ex["news"]:
                    g["news"] = ex["news"]


_ROSTER: dict = {}
ROSTER_TTL_S = 1800


def add_rosters(games: list, fetch=_get, now: float | None = None, limit: int = 40) -> int:
    """The game's own player list for each team (ESPN summary boxscore players) for games not yet started, so the page can check the sim's top players against it (a traded player must not
    show on the wrong team). One summary call per game per 30 minutes, NBA only for now."""
    from syndicate.features.shared.game_page import parse_roster

    now = time.time() if now is None else now
    n = 0
    for g in games:
        if g.get("state") != "pre" or g.get("espn_path") != "basketball/nba" or n >= limit:
            continue
        hit = _ROSTER.get(g["id"])
        if not hit or now - hit[0] > ROSTER_TTL_S:
            try:
                r = parse_roster(fetch(f"https://site.api.espn.com/apis/site/v2/sports/{g['espn_path']}/summary?event={g['id']}"))
            except Exception as exc:  # noqa: BLE001
                print(f"BOARD_ROSTER_FAILED {g['id']} {type(exc).__name__}", file=sys.stderr, flush=True)
                continue
            hit = _ROSTER[g["id"]] = (now, r)
            n += 1
            time.sleep(0.6)
        g["roster"] = {"home": hit[1].get(g.get("home_id")), "away": hit[1].get(g.get("away_id"))}
    return n


_PLAYS: dict = {}


def add_plays(games: list, fetch=_get, limit: int = 20) -> int:
    """Play-by-play for LIVE games only (one ESPN summary request each, spaced): the page's momentum read. A failure leaves the game without plays."""
    from syndicate.features.shared.game_page import parse_plays, parse_situation
    n = 0
    for g in games:
        if g.get("state") != "in":
            continue
        last = _PLAYS.get(g["id"])
        if n >= limit:
            if last:
                g.update(last)
            continue
        try:
            d = fetch(f"https://site.api.espn.com/apis/site/v2/sports/{g['espn_path']}/summary?event={g['id']}")
        except Exception as exc:  # noqa: BLE001 -- plays are an extra: the last good copy stays on the page
            print(f"BOARD_PLAYS_FAILED {g['id']} {type(exc).__name__}", file=sys.stderr, flush=True)
            if last:
                g.update(last)
            continue
        from syndicate.features.shared.game_page import parse_box
        got = {"plays": parse_plays(d), "box": parse_box(d)}
        sit = parse_situation(d)
        if sit.get("down_distance"):
            got["situation"] = sit
        _PLAYS[g["id"]] = got
        g.update(got)
        n += 1
        time.sleep(0.6)
    return n


def name_index(qdir: Path, cache_path: Path, files: list[str]) -> dict:
    """{odds event id: [home, away, commence ts]} for game rows, read from the quote log files once (byte offsets remembered in `cache_path`)."""
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    names, offs = cache.get("names") or {}, cache.get("offsets") or {}
    for f in files:
        p = qdir / f
        try:
            size = p.stat().st_size
        except OSError:
            continue
        start = int(offs.get(f, 0))
        if start > size:
            start = 0
        with p.open("rb") as fh:
            fh.seek(start)
            for raw in fh:
                if b'"kind":"game"' not in raw or not raw.endswith(b"\n"):
                    continue
                try:
                    r = json.loads(raw)
                except ValueError:
                    continue
                eid = r.get("event_id")
                if eid and eid not in names:
                    ct = _ts(r.get("commence_time"))
                    if ct is not None:
                        names[eid] = [r.get("home_team"), r.get("away_team"), ct]
            offs[f] = fh.tell()
    try:
        tmp = cache_path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"names": names, "offsets": offs}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, cache_path)
    except OSError:
        pass
    return names


def read_state(path: Path) -> dict:
    """{(event, book, market, selection, line): (price, last_seen ts)} for main full-game keys, read by pattern (no full JSON parse: a soccer state file is tens of MB)."""
    out: dict = {}
    try:
        txt = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for m in KEY_RX.finditer(txt):
        _k, eid, book, market, sel, line, _l2, price, seen = m.groups()
        if any(x in book.lower() for x in EXCHANGES):
            continue
        ts = _ts(seen)
        if ts is None:
            continue
        key = (eid, book.lower(), market, sel, line)
        cur = out.get(key)
        if cur is None or ts > cur[1]:
            out[key] = (float(price), ts)
    return out


def merge_states(states: list[dict]) -> dict:
    out: dict = {}
    for st in states:
        for k, v in st.items():
            if k not in out or v[1] > out[k][1]:
                out[k] = v
    return out


def books_for(state: dict, eid: str) -> dict:
    """{market: [book rows]} for one odds event: main moneyline, spread and total per book, newest consistent pair."""
    per: dict = {}
    for (e, book, market, sel, line), (price, ts) in state.items():
        if e != eid:
            continue
        per.setdefault((book, market), {}).setdefault(sel, []).append((line, price, ts))
    out = {"ml": [], "spread": [], "total": []}
    for (book, market), sels in per.items():
        if market == "h2h":
            if "home" in sels and "away" in sels:
                h, a = max(sels["home"], key=lambda x: x[2]), max(sels["away"], key=lambda x: x[2])
                d = max(sels["draw"], key=lambda x: x[2]) if "draw" in sels else None
                out["ml"].append({"book": book, "home": h[1], "away": a[1], "draw": d[1] if d else None, "seen": max(h[2], a[2])})
        elif market == "spreads" and "home" in sels and "away" in sels:
            best = None
            for hl, hp, hts in sels["home"]:
                for al, ap, ats in sels["away"]:
                    try:
                        ok = abs(float(hl) + float(al)) < 1e-9
                    except ValueError:
                        ok = False
                    if ok and (best is None or min(hts, ats) > best[0]):
                        best = (min(hts, ats), float(hl), hp, ap)
            if best:
                out["spread"].append({"book": book, "home_line": best[1], "home_price": best[2], "away_price": best[3], "seen": best[0]})
        elif market == "totals" and "over" in sels and "under" in sels:
            best = None
            for ol, op, ots in sels["over"]:
                for ul, up, uts in sels["under"]:
                    if ol == ul and (best is None or min(ots, uts) > best[0]):
                        best = (min(ots, uts), float(ol), op, up)
            if best:
                out["total"].append({"book": book, "line": best[1], "over": best[2], "under": best[3], "seen": best[0]})
    return out


def build_board(games: list[dict], names: dict, state: dict, now: float, sport: str | None = None) -> tuple[list[dict], list[dict]]:
    """(games with markets, unmatched odds events in the window). Pure."""
    by_eid = {}
    for eid, (home, away, ct) in names.items():
        by_eid[eid] = (home, away, ct)
    used: set = set()
    newest: dict = {}
    for k, v in state.items():                      # latest look at each odds event: of two events for one game the fresher wins, and a stale leftover is not "unplaced"
        if v[1] > newest.get(k[0], 0):
            newest[k[0]] = v[1]
    rows = []
    for g in games:
        gs = _ts(g.get("start"))
        found = None
        for eid, (home, away, ct) in by_eid.items():
            if gs is not None and abs(ct - gs) > MATCH_WINDOW_S:
                continue
            if same_team(home, g["home"], sport) and same_team(away, g["away"], sport):
                used.add(eid)                         # every event for this game is placed; the fresher one supplies the lines
                if found is None or newest.get(eid, 0) > newest.get(found, 0):
                    found = eid
        mk = books_for(state, found) if found else {"ml": [], "spread": [], "total": []}
        if found:
            used.add(found)
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
        for rs in mk.values():
            for r in rs:
                r["seen"] = iso(r["seen"])
        rows.append({**g, "odds_event": found, "markets": mk, "books": sorted({r["book"] for rs in mk.values() for r in rs})})
    lo = min([_ts(g.get("start")) for g in games if _ts(g.get("start"))] or [now]) - MATCH_WINDOW_S
    hi = max([_ts(g.get("start")) for g in games if _ts(g.get("start"))] or [now]) + MATCH_WINDOW_S
    unmatched = [{"odds_event": eid, "home": h, "away": a, "start": datetime.fromtimestamp(ct, timezone.utc).isoformat(timespec="seconds")}
                 for eid, (h, a, ct) in by_eid.items() if eid not in used and lo <= ct <= hi and newest.get(eid, 0) >= now - 2 * 86400]
    rows.sort(key=lambda r: (r.get("state") != "in", r.get("start") or ""))
    return rows, unmatched


def _state_files(qdir: Path, cfg: dict, now: float) -> list[str]:
    day = datetime.fromtimestamp(now, timezone.utc).date()
    try:
        names = sorted(f for f in os.listdir(qdir) if DATE_FILE.match(f))
    except OSError:
        return []
    lo = day - timedelta(days=1)
    hi = day + timedelta(days=3 if cfg["dated"] == "slate" else 1)
    return [f for f in names if lo <= datetime.fromisoformat(DATE_FILE.match(f).group(1)).date() <= hi]


def nfl_board_rows(root: Path, now: float) -> dict:
    """The Board's own saved NFL prices (tracking/odds_nfl_team_odds_movement_signals_<date>.csv: current line and price per event, the book NOT named). {(home, away): markets}.
    Used only for a game with no recorder rows; labelled 'board' (never Fanatics) and not exact to a book."""
    import csv
    tdir = root / "nfl_source" / "tracking"
    try:
        files = sorted(f for f in os.listdir(tdir) if f.startswith("odds_nfl_team_odds_movement_signals_") and f.endswith(".csv"))
    except OSError:
        return {}
    out: dict = {}
    for f in files[-2:]:
        try:
            rows = list(csv.DictReader((tdir / f).open(encoding="utf-8")))
        except OSError:
            continue
        for r in rows:
            ek = r.get("event_key") or ""
            if " @ " not in ek:
                continue
            away, home = ek.split(" @ ", 1)
            d = out.setdefault((home, away), {"ml": {}, "spread": {}, "total": {}, "seen": r.get("latest_snapshot_ts")})
            d["seen"] = r.get("latest_snapshot_ts") or d["seen"]
            try:
                price = float(r["current_price"]) if r.get("current_price") not in (None, "") else None
                line = float(r["current_line"]) if r.get("current_line") not in (None, "") else None
            except ValueError:
                continue
            m, sel = r.get("market"), r.get("selection")
            if m == "moneyline" and sel in ("home", "away"):
                d["ml"][sel] = price
            elif m == "spread" and sel == "home":
                d["spread"]["home_line"] = line
            elif m == "total" and sel in ("over", "under"):
                d["total"]["line"] = line; d["total"][sel] = price
    return out


def add_nfl_fallback(rows: list[dict], fb: dict) -> None:
    for g in rows:
        if g["books"]:
            continue
        hit = next((v for (h, a), v in fb.items() if same_team(h, g["home"]) and same_team(a, g["away"])), None)
        if not hit:
            continue
        seen = hit.get("seen")
        if len(hit["ml"]) == 2:
            g["markets"]["ml"].append({"book": "board", "home": hit["ml"]["home"], "away": hit["ml"]["away"], "draw": None, "seen": seen})
        if hit["spread"].get("home_line") is not None:
            g["markets"]["spread"].append({"book": "board", "home_line": hit["spread"]["home_line"], "home_price": None, "away_price": None, "seen": seen})
        if hit["total"].get("line") is not None:
            g["markets"]["total"].append({"book": "board", "line": hit["total"]["line"], "over": hit["total"].get("over"), "under": hit["total"].get("under"), "seen": seen})
        g["books"] = ["board"]


def one_sport(root: Path, sport: str, now: float, fetch=_get) -> dict:
    from zoneinfo import ZoneInfo
    cfg = SPORTS[sport]
    et = datetime.fromtimestamp(now, ZoneInfo("America/New_York")).date()
    dates = [f"{et:%Y%m%d}", f"{(et + timedelta(days=1)):%Y%m%d}"]
    games = espn_games(cfg["espn"], dates, fetch)
    qdir = root / cfg["src"] / "tracking" / "book_quotes"
    sfiles = _state_files(qdir, cfg, now)
    names = name_index(qdir, root / "scenario" / f".board_names_{sport}.json", [f.replace(".state.json", ".jsonl") for f in sfiles])
    state = merge_states([read_state(qdir / f) for f in sfiles])
    rows, unmatched = build_board(games, names, state, now, sport)
    if sport == "nfl":
        add_nfl_fallback(rows, nfl_board_rows(root, now))
    return {"updated": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"), "sport": sport, "title": cfg["title"], "dates": dates, "games": rows,
            "unmatched": unmatched, "espn_games": len(games), "with_lines": sum(1 for r in rows if r["books"]), "with_fanatics": sum(1 for r in rows if "fanatics" in r["books"])}


EXTRA_TIMEOUT_S = 6          # one extra ESPN call never holds the loop longer than this
EXTRA_BUDGET_S = 10          # ALL sports' extras together, per pass
COOL_AFTER, COOL_S = 5, 180  # five failed ESPN calls in a row: leave ESPN alone for three minutes
_STATE = {"fails": 0, "cool_until": 0.0, "cursor": 0}


def enrich(rows: list, fetch=_get, budget_s: float = EXTRA_BUDGET_S, deadline: float | None = None) -> bool:
    """The page's extras (standings, news, rosters, live plays) added to already-built board rows AFTER every board is written, so they can only add to it. Cache-first: a call that is
    skipped (budget spent, cool-down, failure) leaves the last good copy on the rows. Short timeout per call and one deadline for the step; a failure is skipped, never raised.
    True when anything changed."""
    deadline = time.monotonic() + budget_s if deadline is None else deadline

    def short(url: str) -> dict:
        left = deadline - time.monotonic()
        if left <= 0 or time.monotonic() < _STATE["cool_until"]:
            raise TimeoutError("extras budget spent or ESPN cooling down")
        try:
            out = fetch(url, timeout=min(EXTRA_TIMEOUT_S, left)) if fetch is _get else fetch(url)
        except Exception:
            _STATE["fails"] += 1
            if _STATE["fails"] >= COOL_AFTER:
                _STATE["cool_until"], _STATE["fails"] = time.monotonic() + COOL_S, 0
                print(f"BOARD_EXTRAS_COOLING_DOWN {COOL_S}s", file=sys.stderr, flush=True)
            raise
        _STATE["fails"] = 0
        return out

    before = json.dumps(rows, sort_keys=True, default=str)
    for step in (add_extras, add_rosters, add_plays):
        try:
            step(rows, short)
        except Exception as exc:  # noqa: BLE001 -- an extra must never break the board
            print(f"BOARD_EXTRA_FAILED {step.__name__} {type(exc).__name__}: {exc}"[:200], file=sys.stderr, flush=True)
    return json.dumps(rows, sort_keys=True, default=str) != before


def _write(root: Path, sport: str, doc: dict) -> None:
    out = root / "scenario" / f"slate_board_{sport}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)


def one_pass(root: Path, sports: list[str], now: float | None = None, fetch=_get) -> dict:
    now = time.time() if now is None else now
    done, docs = {}, {}
    for s in sports:
        try:
            doc = one_sport(root, s, now, fetch)
        except Exception as exc:  # noqa: BLE001 -- one sport failing keeps the others and its own last file
            print(f"BOARD_SPORT_FAILED {s} {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            continue
        _write(root, s, doc)                       # every sport's board first
        docs[s] = doc
        done[s] = (doc["espn_games"], doc["with_lines"], doc["with_fanatics"], len(doc["unmatched"]))
    # then the extras: ONE budget for all sports together, starting where the last pass stopped, so no sport's board waits on another's extras
    names = list(docs)
    if names:
        deadline = time.monotonic() + EXTRA_BUDGET_S
        start = _STATE["cursor"] % len(names)
        for i in range(len(names)):
            sport = names[(start + i) % len(names)]
            if enrich(docs[sport]["games"], fetch, deadline=deadline):
                _write(root, sport, docs[sport])
            if time.monotonic() >= deadline:
                _STATE["cursor"] = (start + i + 1) % len(names)       # the next pass begins with the sport after the last one reached
                break
        else:
            _STATE["cursor"] = 0
    return done


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--sports", default=",".join(SPORTS))
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0)
    a = ap.parse_args()
    if a.root:
        root = Path(a.root)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    sports = [s for s in a.sports.split(",") if s in SPORTS]
    n = 0
    while True:
        pass_sports = [s for s in sports if s != "soccer" or n % 4 == 0]
        res = one_pass(root, pass_sports)
        print("SLATE_BOARD", json.dumps(res), flush=True)
        n += 1
        if a.once or not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    raise SystemExit(main())
