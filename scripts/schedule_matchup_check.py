"""Schedule matchup check: does every served game exist on the league's own schedule?

Read-only. It joins each game the fleet serves to the ESPN scoreboard, by sport,
team names and date, and classifies the game:

- OK: the away team matches ESPN's away team and the home team matches ESPN's home team.
- FLIP: the same two teams are on ESPN, but home and away are reversed.
- NOMATCH: no ESPN game in the window has these two teams.

It exits 1 when any game is FLIP or NOMATCH, 0 when all are OK, and 2 when it could
not read its sources. A game with opportunities that the league schedule does not
have is the failure this exists for. On 2026-12-04 the user found NDSU @ New Mexico
before any check did (dashboard-audit lane, coordinator standing instruction 12-04).

Sources:
  --source rail   /api/board/live-rail rows (light, the default).
  --source board  the /intelligence page's embedded initial response (heavy, 20-33 MB;
                  run it only with memory to spare).
  --games FILE    a JSON list of {sport, matchup "Away @ Home", ct: [iso dates]} to check.

A miss is often a spelling difference, not a defect: ESPN writes "Bodo/Glimt" for
"Bodø/Glimt" and "Olympiacos" for "Olympiakos Piraeus". Hand-verify each NOMATCH
before routing it, and add the alias here when it is spelling.

Usage:
  python scripts/schedule_matchup_check.py                       # live rail, today and tomorrow
  python scripts/schedule_matchup_check.py --source board --days 4
  python scripts/schedule_matchup_check.py --json
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import re
import sys
import unicodedata
import urllib.request
from typing import Iterable

ESPN = "https://site.api.espn.com/apis/site/v2/sports/"

SOCCER_LEAGUES = (
    "eng.1", "eng.2", "eng.3", "esp.1", "esp.2", "ita.1", "ita.2", "ger.1", "ger.2",
    "fra.1", "fra.2", "ned.1", "por.1", "bel.1", "sco.1", "tur.1", "usa.1", "mex.1",
    "uefa.champions", "uefa.europa", "uefa.europa.conf",
)

ESPN_PATHS: dict[str, tuple[str, ...]] = {
    "nba": ("basketball/nba",),
    "wnba": ("basketball/wnba",),
    "nhl": ("hockey/nhl",),
    "nfl": ("football/nfl",),
    "mlb": ("baseball/mlb",),
    "ncaaf": ("football/college-football?groups=80", "football/college-football?groups=81"),
    "ncaab": ("basketball/mens-college-basketball?groups=50&limit=500",),
    "wncaab": ("basketball/womens-college-basketball?groups=50&limit=500",),
    "soccer": tuple("soccer/" + lg for lg in SOCCER_LEAGUES),
}

# Our name -> ESPN's name, applied as whole-word replacements after accents are stripped.
ALIAS = {
    "kobenhavn": "copenhagen",
    "athletic bilbao": "athletic club",
    "atalanta bc": "atalanta",
    "twente enschede": "twente",
    "elche cf": "elche",
    "ca osasuna": "osasuna",
    "koln": "cologne",
    "fsv mainz 05": "mainz",
    "hamburger sv": "hamburg sv",
    "le havre": "le havre ac",
    "rc lens": "lens",
    "sporting lisbon": "sporting cp",
    "slavia praha": "slavia prague",
    "vitoria sc": "vitoria de guimaraes",
    "union berlin": "1 fc union berlin",
    "florida int'l": "florida international",
    "la clippers": "los angeles clippers",
    "iupui": "iu indianapolis",
    "umkc": "kansas city",
    "fc zwolle": "pec zwolle",
    "appalachian st": "app state",
    "la coruna": "deportivo",
    "olympiakos piraeus": "olympiacos",
    "omonoia": "omonia",
    "sint truiden": "sint truidense",
    "agf aarhus": "agf",
}

# Letters NFKD does not decompose, so a plain ascii fold would DROP them ("Bodø" -> "bod").
TRANSLIT = str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "ı": "i", "ß": "ss", "æ": "ae", "/": " "})

STOPWORDS = frozenset({"st", "state", "fc", "the", "afc", "cf", "jk", "fk", "tc", "sc", "nk", "sk", "kf", "bk", "de", "club", "royal", "cs", "1"})

MATCH_SHARE = 0.6  # share of our team's tokens that must appear in ESPN's names


def norm(name: str) -> list[str]:
    s = unicodedata.normalize("NFKD", str(name).translate(TRANSLIT)).encode("ascii", "ignore").decode().lower()
    for ours, theirs in ALIAS.items():
        s = re.sub(r"\b" + re.escape(ours) + r"\b", theirs, s)
    s = s.replace("&", "and").replace("st.", "state").replace("-", " ")
    return [w for w in re.sub(r"[^a-z0-9 ]", "", s).split() if w not in STOPWORDS]


def same_team(ours: str, espn_blob: str) -> bool:
    tokens = norm(ours)
    if not tokens:
        return False
    theirs = set(norm(espn_blob))
    return sum(t in theirs for t in tokens) / len(tokens) >= MATCH_SHARE


def classify(away: str, home: str, espn_games: Iterable[tuple]) -> tuple[str, str | None]:
    """Return ("ok"|"flip"|"neutral"|"nomatch", espn event name).

    espn_games: (away_blob, home_blob, name[, neutral_site]). A reversed pairing at a
    neutral site is "neutral", not "flip": home/away there is a listing convention, and
    books and ESPN often disagree on it. It is counted but not flagged red.
    """
    flipped = None
    for e in espn_games:
        e_away, e_home, name = e[0], e[1], e[2]
        if same_team(away, e_away) and same_team(home, e_home):
            return "ok", name
        if flipped is None and same_team(away, e_home) and same_team(home, e_away):
            flipped = (name, bool(e[3]) if len(e) > 3 else False)
    if flipped:
        return ("neutral" if flipped[1] else "flip"), flipped[0]
    return "nomatch", None


def _get_json(url: str, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def espn_games(sport: str, dates: Iterable[str]) -> tuple[list[tuple[str, str, str, bool]], int]:
    out, errors = [], 0
    for path in ESPN_PATHS.get(sport, ()):
        base, _, query = path.partition("?")
        for d in dates:
            url = f"{ESPN}{base}/scoreboard?{query + '&' if query else ''}dates={d}"
            try:
                payload = _get_json(url, timeout=20)
            except Exception as exc:  # noqa: BLE001 - one league down must not hide the rest
                errors += 1
                print(f"ESPN read failed: {url}: {exc}", file=sys.stderr, flush=True)
                continue
            for ev in payload.get("events") or []:
                comps = (ev.get("competitions") or [{}])[0].get("competitors") or []
                if len(comps) < 2:
                    continue
                blob = {
                    c.get("homeAway"): " ".join(
                        str((c.get("team") or {}).get(f, ""))
                        for f in ("displayName", "shortDisplayName", "location", "name", "abbreviation")
                    )
                    for c in comps
                }
                neutral = bool((ev.get("competitions") or [{}])[0].get("neutralSite"))
                out.append((blob.get("away", ""), blob.get("home", ""), str(ev.get("name") or ""), neutral))
    return out, errors


def _fleet_headers() -> tuple[str, dict]:
    sys.path.insert(0, __file__.rsplit("scripts", 1)[0] + "scripts")
    try:
        from scripts import _base_url as b  # type: ignore
    except ImportError:
        import _base_url as b  # type: ignore
    token = b.fleet_admin_token()
    return b.default_base_url(), {"Authorization": "Bearer " + token, "X-Syndicate-Admin-Token": token}


def _add(games: dict, sport, matchup, when) -> None:
    if not sport or not matchup or " @ " not in str(matchup):
        return
    g = games.setdefault((sport, matchup), {"sport": sport, "matchup": matchup, "n": 0, "ct": set()})
    g["n"] += 1
    if when:
        g["ct"].add(str(when)[:16])


def rail_games() -> list[dict]:
    base, headers = _fleet_headers()
    payload = _get_json(base.rstrip("/") + "/api/board/live-rail", headers, timeout=90)
    games: dict = {}
    for row in payload.get("rows") or []:
        _add(games, row.get("sport"), f"{row.get('away_team')} @ {row.get('home_team')}",
             row.get("commence_time") or row.get("game_date"))
    return [dict(g, ct=sorted(g["ct"])) for g in games.values()]


def board_games() -> list[dict]:
    base, headers = _fleet_headers()
    req = urllib.request.Request(base.rstrip("/") + "/intelligence", headers=headers)
    with urllib.request.urlopen(req, timeout=180) as r:
        page = r.read().decode("utf-8", "replace")
    m = re.search(r'<script id="initial-intelligence-response" type="application/json">(.*?)</script>', page, re.S)
    if not m:
        raise RuntimeError("no initial-intelligence-response block on /intelligence")
    games: dict = {}

    def walk(o):
        if isinstance(o, dict):
            when = next((o[f] for f in ("commence_time", "game_date", "start_time") if o.get(f)), None)
            _add(games, o.get("sport"), o.get("matchup"), when)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(json.loads(m.group(1)))
    return [dict(g, ct=sorted(g["ct"])) for g in games.values()]


def chips(date: str) -> list[dict]:
    base, headers = _fleet_headers()
    payload = _get_json(f"{base.rstrip('/')}/api/board/game-chips?date={date}", headers, timeout=120)
    return list(payload.get("chips") or [])


FINAL_STATES = frozenset({"final", "post", "completed", "complete", "canceled", "cancelled"})  # nothing to sim
# A postponed chip is skipped from the red count but listed: 12-09 La Liga Athletic @ Rayo read "postponed"
# at 15:35Z and kicked off at 19:00Z with no pregame sim, so "postponed" is a claim to verify, not a final.
POSTPONED_STATES = frozenset({"postponed", "delayed", "suspended"})


def sim_check(chip_rows: list[dict], lo: str, hi: str) -> dict:
    """Every board game whose start falls in [lo, hi] (UTC dates) must carry a sim on its chip.

    A chip has a sim when `intervals.source` is set (pregame_sim, pregame_pace, ...). A game with plays and no
    sim is the failure: the board offers bets with no model behind them (12-08: every Champions League,
    Europa League and Conference League game, which the user found first).
    """
    games = collections.Counter()
    missing = []
    finals = 0
    postponed = []
    for c in chip_rows:
        day = str(c.get("start_time_utc") or "")[:10]
        if not (lo <= day <= hi):
            continue
        if str(c.get("state") or "").lower() in POSTPONED_STATES:
            postponed.append({"sport": c.get("sport"), "league": c.get("league_display") or c.get("league") or "",
                              "matchup": c.get("matchup"), "start": c.get("start_time_utc"), "state": c.get("state")})
            continue
        if str(c.get("state") or "").lower() in FINAL_STATES:
            # attach_interval_projections builds no intervals block for a FINAL chip by design, so a final
            # carries no evidence either way (12-08: 2 WNCAAB finals with 200-sim pregame files were flagged).
            finals += 1
            continue
        league = c.get("league_display") or c.get("league") or ""
        games[(c.get("sport"), league)] += 1
        if (c.get("intervals") or {}).get("source"):
            continue
        plays = int((c.get("plays") or {}).get("total") or 0)
        missing.append({"sport": c.get("sport"), "league": league, "matchup": c.get("matchup"), "day": day,
                        "state": c.get("state"), "plays": plays})
    by_league = collections.Counter((m["sport"], m["league"]) for m in missing)
    return {
        "window": [lo, hi],
        "games": sum(games.values()),
        "finals_skipped": finals,
        "postponed": postponed,
        "no_sim": len(missing),
        "no_sim_with_plays": sum(1 for m in missing if m["plays"]),
        "by_league": [{"sport": s, "league": lg, "games": games[(s, lg)], "no_sim": n}
                      for (s, lg), n in sorted(by_league.items(), key=lambda kv: -kv[1])],
        "missing": sorted(missing, key=lambda m: (m["day"], m["sport"], m["league"], -m["plays"])),
    }


def check(games: list[dict], lo: str, hi: str) -> dict:
    def in_window(g):
        return sorted({c[:10] for c in g.get("ct") or [] if lo <= c[:10] <= hi})

    games = [g for g in games if in_window(g)]
    days = sorted({d for g in games for d in in_window(g)})
    # ESPN dates games in US time; a late UTC start sits on the previous ESPN day.
    want = sorted({(dt.date.fromisoformat(d) + dt.timedelta(days=k)).strftime("%Y%m%d") for d in days for k in (-1, 0)})
    by_sport: dict[str, list] = {}
    errors = 0
    for sport in sorted({g["sport"] for g in games}):
        by_sport[sport], e = espn_games(sport, want)
        errors += e
    results = collections.Counter()
    flagged, neutral = [], []
    for g in games:
        away, home = g["matchup"].split(" @ ", 1)
        if g["sport"] not in ESPN_PATHS:
            verdict, name = "unchecked", None
        else:
            verdict, name = classify(away, home, by_sport.get(g["sport"], []))
        results[verdict] += 1
        if verdict in ("flip", "nomatch"):
            flagged.append({**g, "verdict": verdict, "espn": name})
        elif verdict == "neutral":
            neutral.append({**g, "verdict": verdict, "espn": name})
    return {
        "window": [lo, hi],
        "checked": len(games),
        "counts": dict(results),
        "espn_games": {k: len(v) for k, v in by_sport.items()},
        "espn_errors": errors,
        "flagged": sorted(flagged, key=lambda f: (f["verdict"], f["sport"], -f["n"])),
        "neutral": sorted(neutral, key=lambda f: (f["sport"], -f["n"])),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--source", choices=("rail", "board"), default="rail")
    ap.add_argument("--games", help="JSON file of games to check instead of reading the fleet")
    ap.add_argument("--from", dest="lo", help="first date, YYYY-MM-DD (default: today, UTC)")
    ap.add_argument("--days", type=int, default=2, help="window length in days (default 2)")
    ap.add_argument("--sims", action="store_true",
                    help="instead: every board game in the window must carry a sim (game chips); exit 1 on any without")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    lo = a.lo or dt.datetime.now(dt.timezone.utc).date().isoformat()
    hi = (dt.date.fromisoformat(lo) + dt.timedelta(days=max(a.days, 1) - 1)).isoformat()
    if a.sims:
        try:
            report = sim_check(chips(lo), lo, hi)
        except Exception as exc:  # noqa: BLE001
            print(f"UNKNOWN: could not read game chips: {exc}", flush=True)
            return 2
        if a.json:
            print(json.dumps(report, indent=2))
        else:
            print(f"window {lo}..{hi}: {report['games']} board games not yet final "
                  f"({report['finals_skipped']} finals skipped), {report['no_sim']} with no sim "
                  f"({report['no_sim_with_plays']} of them carry plays)", flush=True)
            for r in report["by_league"]:
                print(f"  {r['sport']} {r['league'] or '-'}: {r['no_sim']} of {r['games']} with no sim", flush=True)
            for pp in report.get("postponed") or []:
                print(f"  POSTPONED (verify against the schedule) {pp['sport']} {pp['league']} | {pp['matchup']} | {pp['start']}", flush=True)
            for m in report["missing"]:
                print(f"NOSIM {m['day']} {m['sport']} {m['league'] or '-'} | {m['matchup']} | plays {m['plays']}", flush=True)
        return 1 if report["no_sim"] else 0
    try:
        if a.games:
            with open(a.games, encoding="utf-8") as f:
                games = json.load(f)
        else:
            games = rail_games() if a.source == "rail" else board_games()
    except Exception as exc:  # noqa: BLE001
        print(f"UNKNOWN: could not read games: {exc}", flush=True)
        return 2
    report = check(games, lo, hi)
    if a.json:
        print(json.dumps(report, indent=2, default=list))
    else:
        c = report["counts"]
        print(f"window {lo}..{hi} source {a.games or a.source}: checked {report['checked']} "
              f"ok {c.get('ok', 0)} flip {c.get('flip', 0)} nomatch {c.get('nomatch', 0)} "
              f"neutral-site reversed {c.get('neutral', 0)} "
              f"unchecked {c.get('unchecked', 0)} | espn {report['espn_games']} errors {report['espn_errors']}", flush=True)
        for f in report["flagged"]:
            print(f"{f['verdict'].upper()} {f['sport']} | {f['matchup']} | rows {f['n']} | espn {f['espn'] or '-'} | {f['ct'][:2]}", flush=True)
        for f in report.get("neutral") or []:
            print(f"NEUTRAL-SITE (info) {f['sport']} | {f['matchup']} | espn {f['espn']}", flush=True)
    if report["flagged"]:
        return 1
    if report["checked"] and report["espn_errors"] and not any(report["espn_games"].values()):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
