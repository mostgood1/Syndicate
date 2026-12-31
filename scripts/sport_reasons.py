#!/usr/bin/env python3
"""Sport reasons: one plain-words reason per suggested bet, written to its own file. Display data only; DEFAULT OFF.

WHAT IT DOES. For every row the cheat sheets mark `suggested` (cheatsheets/<sport>/<date>.json) it builds a short reason out of facts that are
already STORED on disk, each with its date and its file, and writes them to `<data root>/reports/sport_reasons/sport_reasons_<date>.json`.
It never fetches anything, never calls a model, never touches the board, a ranking, a stake or a bet. Nothing reads its output yet.

THE RULES (from the owner's standing rules, 2026-12-30):
  * A reason comes from a stored fact with its date. If nothing real is stored for a bet the reason says so: "No sport reason stored".
  * The price is never a reason. A reason says nothing about whether the price is good; the sheet's own caution ("Not a bet. Our numbers for
    this market have been worse than the sportsbooks' this season.") is carried through word for word when the sheet has one.
  * Injuries need TWO sources. Both list the player: said as confirmed. One lists the player: "unconfirmed". Only one source is stored for
    the sport: "not checked: only one injury source is stored". NBA = ESPN state + NBA official list; NHL = ESPN state + the NHL's scratch
    list; NFL, college football and soccer have one (ESPN) or none, so they are never called confirmed.
  * Rest is worked out only from stored dates: the player's own last-game dates on the sheet (`form_labels`, when they are dates) and, for
    the NBA, the team's schedule and results (nba_source/data/raw/games_nba_api.csv). Minutes and travel are NOT stored for this season
    (boxscores_history.csv stops in June) and are never guessed.

ROLE AND MINUTES (NBA). Today's starter flag comes from `nba_source/data/processed/pregame_expected_minutes_<date>.csv` (the starter model's last-5 read);
the player's usual minutes and role come from `syndicate/features/scenario/data/nba_rotation_facts.json` (ESPN box scores, regular season, through its own
`through` date, with the game count). A player's LAST-FIVE minutes are not stored anywhere on the fleet disk (the ESPN summary cache stops in October and
boxscores_history.csv in June), so no minutes trend is claimed.

GAME LOGS (NBA). This season's logs are stored and current: `<data root>/player_logs/<sport>_player_games.csv` when the missing-data thread's tidy file exists,
else `nba_source/data/processed/player_game_log_2026.csv` (starter, minutes, points, rebounds, assists, threes; through the day before). They give the player's
last-five minutes and starts, the stat against THIS bet's line over the last ten games, and the days since his last game. NHL's file
(`nhl_source/source_artifacts/data/raw/player_game_stats.csv`) names players as "B. Gallagher" with UTC dates, so it is not joined yet.

SOURCES OF BETS. (1) every cheat-sheet row marked `suggested`; (2) every row marked `suggested` in the board's candidate file
(`layer2/order_candidates/order_candidates_<date>.json`). A candidate row is joined to a sheet row by event, player, market, side and line; when only the line
differs, the sheet's player-level dates (for rest) are used and its line-specific counts (form, past games against the opponent) are NOT.

SWITCH. Off unless `<data root>/sport_reasons/switch.json` is {"on": true} or --force is given. Off: prints one line, writes nothing, exit 0.

    python scripts/sport_reasons.py --data-root ~/syndicate-prod/data --date 2026-12-30 --sports nba,nhl,ncaaf,soccer,nfl --force
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import date as _date
from datetime import datetime, timedelta, timezone
from pathlib import Path

SPORTS = ("nba", "nhl", "nfl", "ncaaf", "soccer")
OUT_WORDS = ("out", "injured reserve", "suspension", "suspended", "inactive")
NO_REASON = "No sport reason stored for this bet."
ONE_SOURCE_NOTE = "Injuries: not checked, only one injury source is stored for this sport."


# --------------------------------------------------------------------------- small helpers
def norm(name) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def game_day(row: dict) -> str | None:
    """The game's calendar day in US Central (UTC-6 in winter is close enough for a day label; DST shifts it by an hour only)."""
    t = row.get("commence_time")
    try:
        dt = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt - timedelta(hours=6)).date().isoformat()


def is_iso_day(s) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(s or "")))


def _days(a: str, b: str) -> int:
    return (_date.fromisoformat(a) - _date.fromisoformat(b)).days


def key_of(row: dict) -> str:
    return "|".join([str(row.get("event_id")), norm(row.get("player")), str(row.get("market")).lower(), str(row.get("side")), str(row.get("line"))])


# --------------------------------------------------------------------------- facts (pure)
def fact_projection(row: dict, as_of: str):
    p, line, side = row.get("projected"), row.get("line"), row.get("side")
    if p is None or line is None or side not in ("over", "under"):
        return None
    lean = p > line if side == "over" else p < line
    word = "above" if p > line else "below" if p < line else "level with"
    txt = f"Our projection is {p:g} against the line {line:g}, {word} it" + (" (agrees with the {} side)".format(side) if lean else " (does not agree with the {} side)".format(side)) + "."
    return {"kind": "projection", "text": txt, "agrees": bool(lean), "as_of": as_of, "source": "cheatsheets row `projected`"}


def fact_form(row: dict, as_of: str):
    f5 = ((row.get("check") or {}).get("form5") or {})
    f10 = ((row.get("check") or {}).get("form10") or {})
    side = row.get("side")
    if not f10.get("games"):
        return None
    labels = [x for x in (row.get("form_labels") or []) if is_iso_day(x)]
    span = f" ({labels[-1]} to {labels[0]})" if labels else ""
    parts = []
    if f5.get("games"):
        parts.append(f"{f5['hits']} of the last {f5['games']}")
    parts.append(f"{f10['hits']} of the last {f10['games']}")
    return {"kind": "form", "text": f"The {side} line was met in " + ", ".join(parts) + f" games{span}.", "as_of": labels[0] if labels else as_of,
            "source": "cheatsheets row `check.form5/form10`"}


def fact_vs_opponent(row: dict, as_of: str):
    v = row.get("vs_opponent")
    if not v or not v.get("games"):
        return None
    res = v.get("results") or []
    dates = [r.get("label") for r in res if is_iso_day(r.get("label"))]
    same = "at this line" if v.get("same_line") else "at other lines"
    shown = f", the latest {dates[0]}" if dates else ""
    n_shown = len(res)
    note = f" ({n_shown} listed)" if n_shown and n_shown < v["games"] else ""
    return {"kind": "vs_opponent", "text": f"Against {row.get('opponent') or 'this opponent'}: {v['hits']} of {v['games']} past games met the {row.get('side')} {same}{note}{shown}.",
            "as_of": dates[0] if dates else as_of, "source": "cheatsheets row `vs_opponent`"}


def fact_matchup(row: dict, as_of: str):
    m = row.get("matchup")
    if isinstance(m, dict) and m.get("nth_most") and m.get("of"):
        return {"kind": "matchup", "text": f"{m.get('opponent')} allow the {_ord(m['nth_most'])}-most of {m['of']} teams in this stat ({m.get('per_game', 0):.1f} a game).",
                "as_of": as_of, "source": "cheatsheets row `matchup`"}
    r = row.get("matchup_ratings")
    if isinstance(r, dict) and r.get("opp_xga") is not None:
        return {"kind": "matchup", "text": f"{row.get('opponent')} concede {r['opp_xga']:g} expected goals a game ({r.get('opp_ga', 0):g} real goals a game).", "as_of": as_of,
                "source": "cheatsheets row `matchup_ratings`"}
    return None


def fact_goalie(row: dict, as_of: str):
    p = row.get("pvp")
    if isinstance(p, dict) and p.get("summary"):
        return {"kind": "goalie", "text": f"{p['summary']}.", "as_of": as_of, "source": "cheatsheets row `pvp`"}
    return None


def _ord(n) -> str:
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def fact_player_rest(row: dict):
    """Days since the player's own last game on the sheet (only when the sheet's form labels are dates)."""
    gd = game_day(row)
    labels = [x for x in (row.get("form_labels") or []) if is_iso_day(x)]
    if not gd or not labels:
        return None
    last = max(labels)
    d = _days(gd, last)
    if d < 0:
        return None
    word = "a back-to-back (played yesterday)" if d == 1 else f"{d} days since the player's last game ({last})"
    return {"kind": "player_rest", "text": f"Player rest: {word}.", "days": d, "as_of": last, "note": "the player's own last game on the sheet: missed team games would look like extra rest",
            "source": "cheatsheets row `form_labels`"}


def team_rest(team: str, gd: str, games: list[dict]):
    """NBA: the team's schedule and results. games = [{date, home_team, visitor_team}]."""
    mine = sorted({g["date"] for g in games if team in (g.get("home_team"), g.get("visitor_team")) and g["date"] < gd})
    if not mine:
        return None
    last = mine[-1]
    d = _days(gd, last)
    recent = [x for x in mine if _days(gd, x) <= 7]
    word = "a back-to-back (played yesterday)" if d == 1 else f"{d} days since the team's last game ({last})"
    return {"kind": "team_rest", "text": f"Team rest: {word}; {len(recent)} games in the last 7 days.", "days": d, "games_7d": len(recent), "as_of": last,
            "source": "nba_source/data/raw/games_nba_api.csv"}



TRI = {"ATL": "Atlanta Hawks", "BOS": "Boston Celtics", "BKN": "Brooklyn Nets", "CHA": "Charlotte Hornets", "CHI": "Chicago Bulls", "CLE": "Cleveland Cavaliers",
       "DAL": "Dallas Mavericks", "DEN": "Denver Nuggets", "DET": "Detroit Pistons", "GSW": "Golden State Warriors", "HOU": "Houston Rockets", "IND": "Indiana Pacers",
       "LAC": "Los Angeles Clippers", "LAL": "Los Angeles Lakers", "MEM": "Memphis Grizzlies", "MIA": "Miami Heat", "MIL": "Milwaukee Bucks", "MIN": "Minnesota Timberwolves",
       "NOP": "New Orleans Pelicans", "NYK": "New York Knicks", "OKC": "Oklahoma City Thunder", "ORL": "Orlando Magic", "PHI": "Philadelphia 76ers", "PHX": "Phoenix Suns",
       "POR": "Portland Trail Blazers", "SAC": "Sacramento Kings", "SAS": "San Antonio Spurs", "TOR": "Toronto Raptors", "UTA": "Utah Jazz", "WAS": "Washington Wizards"}


def fact_role(player: str, rotation: dict, starters: dict):
    """NBA role: today's starter flag (starter model) and the player's usual minutes (rotation facts). Either may be missing; nothing is guessed."""
    n = norm(player)
    st, ro = starters.get(n), (rotation.get("players") or {}).get(n)
    if not st and not ro:
        return None
    parts, as_of = [], None
    if st:
        parts.append("Projected to start" if st["is_starter"] else "Projected to come off the bench")
        as_of = st["as_of"]
    if ro and ro.get("avg_min"):
        parts.append(f"usually plays about {ro['avg_min']:.0f} minutes ({ro.get('games')} games through {rotation.get('through')})")
        as_of = as_of or rotation.get("through")
    elif ro and not st:
        parts.append(f"a usual {ro.get('role')}")
    return {"kind": "role", "text": ", ".join(parts) + ".", "starter": st["is_starter"] if st else None, "avg_min": ro.get("avg_min") if ro else None, "as_of": as_of,
            "source": "pregame_expected_minutes csv + nba_rotation_facts.json"}


def read_starters(root: Path, day: str) -> dict:
    p = root / "nba_source" / "data" / "processed" / f"pregame_expected_minutes_{day}.csv"
    out = {}
    try:
        with p.open(encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                out[norm(r.get("player_name"))] = {"is_starter": str(r.get("is_starter")).lower() == "true", "prob": r.get("starter_prob"), "team": r.get("team_tri"), "as_of": r.get("date") or day}
    except OSError:
        pass
    return out


ROTATION_FILE = Path(__file__).resolve().parents[1] / "syndicate" / "features" / "scenario" / "data" / "nba_rotation_facts.json"


def read_rotation(path: Path | None = None) -> dict:
    d = _read_json(path or ROTATION_FILE)
    if not isinstance(d, dict):
        return {}
    return {"through": d.get("through"), "players": {norm(v.get("name")): v for v in (d.get("players") or {}).values() if isinstance(v, dict)}}


def candidate_row(c: dict, starters: dict, sheet: dict | None) -> dict:
    """A board candidate shaped like a sheet row. The sheet row (when joined) supplies the player's dates; its line-specific counts only when the line is the same."""
    name = c.get("player_name") or c.get("player")
    st = starters.get(norm(name)) or {}
    team = TRI.get(st.get("team"))
    home, away = c.get("home_team"), c.get("away_team")
    opp = away if team == home else home if team == away else None
    row = {"event_id": c.get("event_id"), "player": name, "team_name": team, "team": team, "opponent": opp, "market": c.get("market"), "line": c.get("line"), "side": c.get("side"),
           "commence_time": c.get("commence_time"), "projected": (c.get("projection") or {}).get("projected"), "form_labels": [], "vs_opponent": None,
           "check": {"reasons": []}, "matchup": None, "matchup_ratings": None, "pvp": None}
    note = ((c.get("projection") or {}).get("model_skill") or {}).get("verdict")
    if note:
        row["check"]["reasons"].append("Not proven yet: " + str(note)[:1].upper() + str(note)[1:] + ".")
    if sheet:
        row["form_labels"] = sheet.get("form_labels") or []
        for k in ("matchup", "matchup_ratings", "pvp"):
            row[k] = sheet.get(k)
        if sheet.get("line") == c.get("line") and sheet.get("side") == c.get("side"):
            row["vs_opponent"] = sheet.get("vs_opponent")
            row["check"]["form5"] = (sheet.get("check") or {}).get("form5")
            row["check"]["form10"] = (sheet.get("check") or {}).get("form10")
            row["sheet_match"] = "exact"
        else:
            row["sheet_match"] = "player only (line or side differs)"
            row["team_name"] = row["team_name"] or sheet.get("team_name")
            row["opponent"] = row["opponent"] or sheet.get("opponent")
    return row



# --------------------------------------------------------------------------- game logs (NBA now; the tidy per-sport file when it exists)
STAT_COLS = {
    "nba": {"points": ("pts",), "rebounds": ("reb",), "assists": ("ast",), "threes": ("threes",), "points_rebounds": ("pts", "reb"), "points_assists": ("pts", "ast"),
            "rebounds_assists": ("reb", "ast"), "points_rebounds_assists": ("pts", "reb", "ast")},
    "nhl": {"sog": ("shots",), "shots on goal": ("shots",), "assists": ("assists",), "goals": ("goals",), "points": ("goals", "assists")},
}
# Column names by file. The tidy per-sport file (scripts/build_player_game_logs.py, PR 593) uses the lower-case names on the left; the older NBA season log uses the upper-case ones.
ALIAS = {"date": ("game_date", "date"), "name": ("player_key", "PLAYER_NAME", "player_name"), "min": ("minutes", "toi_minutes", "MIN"), "starter": ("starter",),
         "pts": ("pts", "PTS"), "reb": ("reb", "REB"), "ast": ("ast", "AST"), "threes": ("threes", "FG3M"),
         "shots": ("shots",), "goals": ("goals",), "assists": ("assists",)}
NUM_COLS = ("pts", "reb", "ast", "threes", "shots", "goals", "assists")


def _col(header: list[str], key: str):
    for a in ALIAS[key]:
        if a in header:
            return a
    return None


def alt_key(name: str) -> str:
    """NHL's tidy file abbreviates names ('b gallagher'): the bet's 'Brendan Gallagher' also reads as first initial + the rest."""
    t = norm(name).split()
    return (t[0][0] + " " + " ".join(t[1:])) if len(t) > 1 else norm(name)


def read_player_logs(root: Path, sport: str, path: Path | None = None) -> dict:
    """{norm player: [ {date, min, starter, <stat columns lower-case>} newest first ]}. The tidy per-sport file wins when it parses; else the NBA season log."""
    cands = [path] if path else [root / "player_logs" / f"{sport}_player_games.csv"] + ([root / "nba_source" / "data" / "processed" / "player_game_log_2026.csv"] if sport == "nba" else [])
    for p in cands:
        try:
            with Path(p).open(encoding="utf-8", newline="") as fh:
                rd = csv.DictReader(fh)
                h = rd.fieldnames or []
                cols = {k: _col(h, k) for k in ALIAS}
                if not (cols["date"] and cols["name"] and cols["min"]):
                    continue
                out: dict[str, list] = {}
                for r in rd:
                    try:
                        m = float(r[cols["min"]])
                    except (TypeError, ValueError):
                        continue
                    row = {"date": str(r[cols["date"]])[:10], "min": m, "starter": str(r.get(cols["starter"]) if cols["starter"] else "").lower() in ("1", "true", "1.0", "yes")}
                    for k in NUM_COLS:
                        try:
                            row[k] = float(r[cols[k]]) if cols[k] and r[cols[k]] not in (None, "") else None
                        except (TypeError, ValueError):
                            row[k] = None
                    out.setdefault(norm(r[cols["name"]]), []).append(row)
            for v in out.values():
                v.sort(key=lambda x: x["date"], reverse=True)
            if out:
                return {"players": out, "source": str(Path(p).name), "newest": max(v[0]["date"] for v in out.values()), "sport": sport, "has_starter": bool(cols["starter"])}
        except OSError:
            continue
    return {}


def _rows_for(logs: dict, player: str) -> list:
    pl = logs.get("players") or {}
    return pl.get(norm(player)) or pl.get(alt_key(player)) or []


def recent_games(logs: dict, player: str, gd: str | None, n: int = 10) -> list[dict]:
    return [r for r in _rows_for(logs, player) if gd and r["date"] < gd and r["min"] > 0][:n]


def fact_recent(row: dict, logs: dict, rec: list[dict]):
    """Last-five minutes and starts, and the stat against this bet's line over the last ten games, from the stored game log."""
    if not rec:
        return None, None
    last5 = rec[:5]
    mins = ", ".join(f"{g['min']:.0f}" for g in last5)
    allg = _rows_for(logs, row.get("player"))
    season_avg = sum(g["min"] for g in allg if g["min"] > 0) / max(1, sum(1 for g in allg if g["min"] > 0))
    starts = sum(1 for g in last5 if g["starter"])
    unit = "minutes of ice time" if logs.get("sport") == "nhl" else "minutes"
    started = f", started {starts} of {len(last5)}" if logs.get("has_starter", True) else ""
    role = {"kind": "recent_minutes", "text": f"played {mins} {unit} in his last {len(last5)} (season average {season_avg:.0f}){started}",
            "as_of": rec[0]["date"], "source": logs.get("source"), "last5_minutes": [g["min"] for g in last5], "season_avg_min": round(season_avg, 1), "starts_last5": starts}
    mk = str(row.get("market") or "").lower().replace("player_", "")
    cols = STAT_COLS.get(logs.get("sport") or "nba", {}).get(mk)
    form = None
    if cols and row.get("line") is not None and row.get("side") in ("over", "under"):
        vals = []
        for g in rec:
            if any(g.get(c) is None for c in cols):
                continue
            vals.append(sum(g[c] for c in cols))
        if vals:
            hit = [(v > row["line"]) if row["side"] == "over" else (v < row["line"]) for v in vals]
            h5 = hit[:5]
            form = {"kind": "form", "text": f"went {row['side']} {row['line']:g} in {sum(h5)} of his last {len(h5)} and {sum(hit)} of his last {len(hit)} (last five: {', '.join(f'{v:g}' for v in vals[:5])})",
                    "as_of": rec[0]["date"], "source": logs.get("source"), "last5_values": vals[:5], "hits5": sum(h5), "hits10": sum(hit), "n10": len(hit)}
    return role, form


# --------------------------------------------------------------------------- injuries (two sources or unconfirmed)
def _is_out(status: str) -> bool:
    s = str(status or "").lower()
    return any(w in s for w in OUT_WORDS) and "day-to-day" not in s


def injury_fact(player: str, sources: dict[str, dict]) -> dict:
    """sources = {source_name: {norm_player: {status, as_of}} } for the sources stored for this sport (a source with no file is simply absent)."""
    n = norm(player)
    listed = {name: m[n] for name, m in sources.items() if n in m}
    if len(sources) < 2:
        return {"kind": "injury", "text": ONE_SOURCE_NOTE, "confirmed": False, "checked": False, "as_of": None, "source": ", ".join(sources) or "none stored"}
    if not listed:
        return {"kind": "injury", "text": f"Not on either injury list ({' and '.join(sources)}).", "confirmed": True, "checked": True, "listed": False,
                "as_of": max((v["as_of"] for m in sources.values() for v in list(m.values())[:1]), default=None), "source": " + ".join(sources)}
    outs = [k for k, v in listed.items() if _is_out(v["status"])]
    if len(listed) == len(sources) and len(outs) == len(sources):
        return {"kind": "injury", "text": "Listed OUT by both sources: this bet may void or already be off. Check before anything else.", "confirmed": True, "checked": True, "listed": True,
                "out": True, "as_of": max(v["as_of"] for v in listed.values()), "source": " + ".join(sources)}
    if len(listed) == len(sources):
        st = "; ".join(f"{k}: {v['status']}" for k, v in listed.items())
        return {"kind": "injury", "text": f"Listed by both sources, not both OUT ({st}).", "confirmed": True, "checked": True, "listed": True, "out": False,
                "as_of": max(v["as_of"] for v in listed.values()), "source": " + ".join(sources)}
    k, v = next(iter(listed.items()))
    return {"kind": "injury", "text": f"UNCONFIRMED: only {k} lists the player ({v['status']}); the other source does not.", "confirmed": False, "checked": True, "listed": True,
            "out": _is_out(v["status"]), "as_of": v["as_of"], "source": k}


# --------------------------------------------------------------------------- reason (pure)
def _low(t: str) -> str:
    """Lower-case the first letter of a clause that follows a semicolon, unless it starts with an acronym, a number or a name in capitals."""
    return t if len(t) < 2 or t[1].isupper() or t[0].isdigit() else t[0].lower() + t[1:]


def _join(parts: list[str]) -> str:
    parts = [p for p in parts if p]
    return "; ".join([parts[0]] + [_low(p) for p in parts[1:]]) + "." if parts else ""


def build_reason(row: dict, sport: str, as_of: str, injury_sources: dict, nba_games: list[dict] | None, rotation: dict | None = None, starters: dict | None = None, logs: dict | None = None) -> dict:
    """One or two plain sentences, matchup and role first. The long form of every fact stays in `facts`, each with its date and source."""
    facts = []
    gd = game_day(row)
    logs = logs or {}
    rec = recent_games(logs, row.get("player"), gd) if logs else []
    rmin, rform = fact_recent(row, logs, rec) if rec else (None, None)
    role = fact_role(row.get("player"), rotation or {}, starters or {}) if sport == "nba" else None
    if role:
        if rmin:     # the stored last-five minutes replace the older usual-minutes clause
            lead = "Projected to start" if role.get("starter") else "Projected to come off the bench" if role.get("starter") is False else "Plays"
            st5 = rmin["starts_last5"]
            if not logs.get("has_starter", True):
                pass
            elif role.get("starter") is False and st5 >= 4:
                lead = "The starter model has him off the bench today although he started %d of his last 5" % st5
            elif role.get("starter") is True and st5 <= 1:
                lead = "The starter model has him starting today although he started %d of his last 5" % st5
            role = dict(role, text=lead + "; " + rmin["text"] + ".", avg_min=rmin["season_avg_min"], last5_minutes=rmin["last5_minutes"], as_of=rmin["as_of"], source=role["source"] + " + " + str(rmin["source"]))
        facts.append(role)
    elif rmin:
        facts.append(dict(rmin, kind="role", text=rmin["text"][:1].upper() + rmin["text"][1:] + "."))
    for fn in (fact_vs_opponent, fact_matchup, fact_goalie, fact_projection):
        f = fn(row, as_of)
        if f:
            facts.append(f)
    f = fact_form(row, as_of)
    if rform:
        facts.append(rform)
    elif f:
        facts.append(f)
    pr = fact_player_rest(row)
    if rec:
        d = _days(gd, rec[0]["date"])
        pr = {"kind": "player_rest", "text": "Player rest: " + ("a back-to-back (played yesterday)" if d == 1 else f"{d} days since his last game ({rec[0]['date']})") + ".", "days": d, "as_of": rec[0]["date"], "source": logs.get("source")}
    if pr:
        facts.append(pr)
    tr = None
    if sport == "nba" and nba_games and gd and (row.get("team_name") or row.get("team")):
        tr = team_rest(row.get("team_name") or row.get("team"), gd, nba_games)
        if tr:
            facts.append(tr)
    inj = injury_fact(row.get("player"), injury_sources)
    facts.append(inj)
    kinds = {f["kind"] for f in facts}
    cautions = [c for c in ((row.get("check") or {}).get("reasons") or []) if str(c).startswith(("Not a bet", "Not proven"))]
    real = bool(kinds & {"role", "vs_opponent", "matchup", "goalie", "projection", "form"})
    missing = [k for k in ("role", "vs_opponent", "matchup", "projection", "form") if k not in kinds]
    by = {f["kind"]: f for f in facts}
    if not real:
        text = NO_REASON
    else:
        s1 = [by[k]["text"].rstrip(".") for k in ("role", "vs_opponent", "matchup", "goalie") if k in by]
        s2 = [by[k]["text"].rstrip(".") for k in ("projection", "form") if k in by]
        if "form" in by and by["form"].get("hits5") is not None:
            s2[-1] = "he " + by["form"]["text"].rstrip(".")
        rest = tr or pr
        if rest:
            s2.append(rest["text"].rstrip("."))
        if inj.get("out") or not inj.get("confirmed") or inj.get("listed"):
            s2.append(inj["text"].rstrip("."))
        else:
            s2.append("Not on either injury list" if inj.get("checked") else "")
        text = (_join(s1) + " " + _join(s2)).strip()
    pj = by.get("projection")
    agrees = None if pj is None else bool(pj["agrees"])
    return {"key": key_of(row), "projection_agrees": agrees,
            "not_suggested_reason": ("Our projection is on the other side of the line (%s against %s), so this is not suggested." % (row.get("projected"), row.get("line"))) if agrees is False else None,
            "sport": sport, "event_id": row.get("event_id"), "player": row.get("player"), "team": row.get("team_name") or row.get("team"),
            "opponent": row.get("opponent"), "game_day": gd, "market": row.get("market"), "side": row.get("side"), "line": row.get("line"),
            "reason": text.strip(), "has_reason": real, "facts": facts, "not_stored": missing, "caution": cautions[0] if cautions else None, "cautions": cautions,
            "sheet_match": row.get("sheet_match"), "says_nothing_about_price": True}


# --------------------------------------------------------------------------- readers (disk)
def read_injury_sources(root: Path, sport: str, day: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    espn = _read_json(root / "news" / "_state" / f"{sport}_injuries.json")
    if isinstance(espn, dict):
        out["ESPN"] = {norm(v.get("athlete")): {"status": v.get("status"), "as_of": str(v.get("source_updated_at") or "")[:10]} for v in espn.values() if isinstance(v, dict)}
    if sport == "nba":
        p = root / "nba_source" / "data" / "raw" / "injuries.csv"
        try:
            with p.open(encoding="utf-8", newline="") as fh:
                latest: dict[str, dict] = {}
                for r in csv.DictReader(fh):
                    if r.get("source") == "nba_official" and r.get("date") and r["date"] >= (_date.fromisoformat(day) - timedelta(days=1)).isoformat():
                        n = norm(r.get("player"))
                        if n not in latest or r["date"] >= latest[n]["as_of"]:
                            latest[n] = {"status": r.get("status"), "as_of": r["date"]}
            out["NBA official"] = latest
        except OSError:
            pass
    if sport == "nhl":
        p = root / "news" / "nhl" / "gameinfo" / f"{day}.jsonl"
        try:
            games: dict[str, dict] = {}
            for line in p.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                games[str(r.get("game_id"))] = r      # later lines are later changes: keep the last
            scr: dict[str, dict] = {}
            for r in games.values():
                for k in ("away_scratches", "home_scratches"):
                    for s in r.get(k) or []:
                        scr[norm(s.get("name"))] = {"status": "Scratched (INACTIVE)", "as_of": str(r.get("captured_at") or "")[:10]}
            out["NHL scratch list"] = scr
        except OSError:
            pass
    return out


def read_nba_games(root: Path, day: str):
    p = root / "nba_source" / "data" / "raw" / "games_nba_api.csv"
    try:
        with p.open(encoding="utf-8", newline="") as fh:
            lo = (_date.fromisoformat(day) - timedelta(days=15)).isoformat()
            return [{"date": r["date"], "home_team": r["home_team"], "visitor_team": r["visitor_team"]} for r in csv.DictReader(fh) if r.get("date", "") >= lo]
    except OSError:
        return None


def switch_on(root: Path) -> bool:
    d = _read_json(root / "sport_reasons" / "switch.json")
    return isinstance(d, dict) and d.get("on") is True


def run(root: Path, day: str, sports, force: bool = False, out_path: Path | None = None, rotation_path: Path | None = None, logs_path: Path | None = None) -> dict:
    if not (force or switch_on(root)):
        return {"written": False, "why": "off: sport_reasons/switch.json is not {\"on\": true} and --force was not given"}
    rows_out, per_sport, seen = [], {}, set()
    nba_games = read_nba_games(root, day) if "nba" in sports else None
    rotation = read_rotation(rotation_path) if "nba" in sports else {}
    starters = read_starters(root, day) if "nba" in sports else {}
    cand_doc = _read_json(root / "layer2" / "order_candidates" / f"order_candidates_{day}.json")
    cands = [c for c in ((cand_doc or {}).get("rows") or []) if c.get("suggested")]
    sheets, by_exact, by_player = {}, {}, {}
    for sp in sports:
        sheet = _read_json(root / "cheatsheets" / sp / f"{day}.json")
        sheets[sp] = sheet if isinstance(sheet, dict) else None
        for r in ((sheets[sp] or {}).get("rows") or []):
            by_exact[(sp, norm(r.get("player")), str(r.get("market")).lower(), r.get("side"), r.get("line"))] = r
            by_player.setdefault((sp, norm(r.get("player")), str(r.get("market")).lower()), r)
    inj_cache = {sp: read_injury_sources(root, sp, day) for sp in sports}
    logs_by = {sp: read_player_logs(root, sp, logs_path) for sp in sports}

    def add(row, sp, as_of, origin):
        built = build_reason(row, sp, as_of, inj_cache[sp], nba_games, rotation, starters, logs_by[sp])
        if built["key"] in seen:
            for b in rows_out:
                if b["key"] == built["key"]:
                    b.setdefault("origins", []).append(origin)
            return
        built["origins"] = [origin]
        seen.add(built["key"])
        rows_out.append(built)

    for sp in sports:
        sheet = sheets[sp]
        if sheet:
            as_of = str(sheet.get("generated_at") or day)[:10]
            for r in (sheet.get("rows") or []):
                if r.get("suggested"):
                    add(r, sp, as_of, "cheat sheet")
    for c in cands:
        sp = c.get("sport")
        if sp not in sports or c.get("kind") != "prop":
            continue      # game lines are counted below: they have no player facts to write
        k = (sp, norm(c.get("player_name")), str(c.get("market")).lower())
        sh = by_exact.get(k + (c.get("side"), c.get("line"))) or by_player.get(k)
        add(candidate_row(c, starters, sh), sp, str((cand_doc or {}).get("generated_at") or day)[:10], "board candidate file")
    for sp in sports:
        mine = [b for b in rows_out if b["sport"] == sp]
        cs = [b for b in mine if "board candidate file" in b["origins"]]
        per_sport[sp] = {"sheet": bool(sheets[sp]), "sheet_generated_at": (sheets[sp] or {}).get("generated_at"), "suggested": len(mine), "with_reason": sum(1 for b in mine if b["has_reason"]),
                         "from_board_candidates": len(cs), "board_candidates_with_reason": sum(1 for b in cs if b["has_reason"]), "injury_sources": sorted(inj_cache[sp]),
                         "game_log": ({"file": logs_by[sp].get("source"), "newest_game": logs_by[sp].get("newest")} if logs_by[sp] else None)}
    dis = {}
    for b in rows_out:
        k = "%s|%s" % (b["sport"], str(b["market"]).lower())
        d = dis.setdefault(k, {"agrees": 0, "against": 0, "no_projection": 0})
        d["no_projection" if b["projection_agrees"] is None else "agrees" if b["projection_agrees"] else "against"] += 1
    per_sport["projection_check"] = {"by_sport_market": dis,
                                     "against_total": sum(v["against"] for v in dis.values()), "agrees_total": sum(v["agrees"] for v in dis.values()),
                                     "no_projection_total": sum(v["no_projection"] for v in dis.values()),
                                     "note": "A bet is 'against' when our projection is on the other side of the line from the bet's side. Such a bet carries not_suggested_reason."}
    per_sport["game_lines"] = {"suggested": sum(1 for c in cands if c.get("kind") != "prop"), "with_reason": 0,
                               "note": "The board's candidate file marks no suggested game line today and the bet slips list no picks, so no game line has a reason to write."}
    per_sport["ncaab"] = {"suggested": 0, "with_reason": 0,
                          "note": "No stored suggested college bet. Team profiles and the similar-games tables (scenario/ncaab_team_profiles.json and two tables) are not on the fleet disk yet; when they are, this is where totals and spreads get their reason."}
    doc = {"version": 2, "date": day, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sports": per_sport, "rows": rows_out,
           "rules": "Stored facts with their date only; price is never a reason; injuries need two sources or say unconfirmed; last-five minutes and travel are not stored.",
           "read_contract": {"file": "reports/sport_reasons/sport_reasons_<date>.json", "key": "event_id|normalised player|market|side|line (same fields as the candidate file; lower-case market, `norm` strips accents and suffixes)",
                             "fields": ["reason", "has_reason", "projection_agrees", "not_suggested_reason", "caution", "facts[].text/as_of/source", "not_stored", "origins"], "fallback": "no row for the key, or has_reason false: show 'No sport reason stored'; never invent one"}}
    path = out_path or (root / "reports" / "sport_reasons" / f"sport_reasons_{day}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return {"written": True, "path": str(path), "rows": len(rows_out), "per_sport": per_sport}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--sports", default=",".join(SPORTS))
    ap.add_argument("--out", default=None)
    ap.add_argument("--force", action="store_true", help="run even when the switch file is off")
    a = ap.parse_args(argv)
    res = run(Path(a.data_root).expanduser(), a.date, [s for s in a.sports.split(",") if s in SPORTS], a.force, Path(a.out) if a.out else None)
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
