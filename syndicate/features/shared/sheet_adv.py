"""`row["adv"]`: the facts behind a cheat-sheet prop, read from files already on the data root. DISPLAY ONLY, DEFAULT OFF.

WHY (Amyn 2026-12-31: "this is EXACTLY the logic all these plays need"; "we need history for player as well - vs team,
L5/L10/L20"). On 12-31 0 of 173 NBA rows carried a defence-vs-position, injury or matchup fact. The data was on the box:
injuries, expected minutes, team pace and ratings, and the box scores the recon job writes. This module puts it on the
row, with its sample size and its as-of date beside every fact, so the decision engine's `sport_reason` can read
`row["adv"]` (agreed shape, 2026-12-31). A missing fact is listed in `adv["missing"]` as {what, why}: unknown, never zero.

Free data only: no network, no paid pulls. Nothing here is read by a request handler or by a worker's money path. The sheet
builder (a scheduled script) calls `attach_nba` / `attach_nhl` when `enabled()`: env `SYNDICATE_SHEETS_ADV`, or the data file
`cheatsheets/adv_facts.json {"on": true}` read at every build (no restart). Absent = off.

Rules that came with the ask:
  * History is computed against TONIGHT's line, from games BEFORE the slate date in which the player PLAYED.
  * Defence-vs-position RANK is withheld under `MIN_DVP_GAMES` (15) games; the sample is always shown.
  * A teammate out is listed only if he averaged 15+ minutes over his last 10 games.
  * An injury is used only from its player's LATEST row and only if dated today; yesterday's row counts only for a team
    whose report for today is not out yet. One feed alone is marked
    `confirmed: false`; it is confirmed only where a second source (the row's own evidence status) agrees.
  * NBA defence-vs-position is this season's (2026-27) or nothing; it never falls back to last season's file.
"""
from __future__ import annotations

import csv
import json
import os
import re
import statistics
import unicodedata
from datetime import date as _date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

ENV = "SYNDICATE_SHEETS_ADV"
MIN_DVP_GAMES = 15
MIN_TEAMMATE_MIN = 15.0           # a teammate out counts only if he averaged this many minutes over his last 10
SMALL_SAMPLE = 5
WINDOWS = {"nba": (5, 10, 20), "nhl": (5, 10, 20), "nfl": (5, 10)}
NBA_SEASON = "2026-27"
NBA_SEASON_START = "2026-10-20"      # opening night; earlier saved days are preseason and never mixed in
NHL_SEASON_START = "2026-09-25"
NBA_STAT = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast", "player_threes": "threes",
            "player_points_assists": "pa", "player_points_rebounds": "pr", "player_rebounds_assists": "ra",
            "player_points_rebounds_assists": "pra", "player_steals": "stl", "player_blocks": "blk"}
NHL_STAT = {"POINTS": "points", "SOG": "sog", "ASSISTS": "assists", "GOALS": "goals", "SAVES": "saves",
            "BLOCKS": "blockedShots", "HITS": "hits"}
INJURY_USE = {"OUT": "out", "DOUBTFUL": "doubtful", "QUESTIONABLE": "questionable", "DAY-TO-DAY": "day-to-day"}


def enabled(env: Mapping[str, str] | None = None, root: Path | None = None) -> bool:
    """Env `SYNDICATE_SHEETS_ADV` on, OR `<data root>/cheatsheets/adv_facts.json` holding {"on": true}. The file is read at
    every build, so it turns on without a restart (the builder starts fresh each run)."""
    if str((env if env is not None else os.environ).get(ENV) or "").strip().lower() in {"1", "on", "true", "yes"}:
        return True
    try:
        return bool(json.loads(((root or data_root()) / "cheatsheets" / "adv_facts.json").read_text(encoding="utf-8")).get("on", False))
    except (OSError, ValueError, AttributeError):
        return False


def data_root() -> Path:
    here = Path(__file__).resolve().parents[3]
    return Path(os.environ.get("SYNDICATE_DATA_ROOT", str(here / "data")))


# ----------------------------------------------------------------------------------------------- small helpers
_SUFFIX = re.compile(r"\b(jr|sr|ii|iii|iv|v)\b")


def norm(name: Any) -> str:
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z\s]", " ", text)
    return " ".join(_SUFFIX.sub(" ", text).split())


def initial_surname(name: Any) -> str:
    """'Alex Ovechkin' and 'A. Ovechkin' -> 'a ovechkin' (the NHL box cache names players by initial)."""
    parts = norm(name).split()
    if len(parts) < 2:
        return parts[0] if parts else ""
    return f"{parts[0][0]} {' '.join(parts[1:])}"


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _minutes(text: Any) -> float:
    raw = str(text or "")
    if ":" in raw:
        mm, _, ss = raw.partition(":")
        return (_num(mm) or 0.0) + (_num(ss) or 0.0) / 60.0
    return _num(raw) or 0.0


def _read_csv(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def _prev(day: str, n: int = 1) -> str:
    return (_date.fromisoformat(day) - timedelta(days=n)).isoformat()


def miss(adv: dict[str, Any], what: str, why: str) -> None:
    adv.setdefault("missing", []).append({"what": what, "why": why})


# ------------------------------------------------------------------------------------------ history (both sports)
def _side_hit(value: float, line: float, side: str) -> bool | None:
    """True/False for a win/loss of the side at `line`; None for a push."""
    if value == line:
        return None
    return value > line if side == "over" else value < line


def history_block(games: Sequence[Mapping[str, Any]], *, stat: str, line: Any, side: Any, opponent: str | None,
                  windows: Iterable[int], usage_key: str, through: str | None, usage_label: str,
                  all_dates: Sequence[str] = ()) -> dict[str, Any]:
    """L5/L10/L20 and the meetings with `opponent`, from `games` (newest first, only games the player PLAYED).

    Hits are counted against `line` (tonight's), for `side` ("over"/"under"); a push is counted apart.
    """
    line_v, side_s = _num(line), str(side or "").lower()
    out: dict[str, Any] = {"through": through, "usage": usage_label, "line": line_v, "side": side_s or None, "windows": {}}

    def window(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        values = [float(r[stat]) for r in rows if r.get(stat) is not None]
        hit = push = 0
        if line_v is not None and side_s in ("over", "under"):
            for v in values:
                res = _side_hit(v, line_v, side_s)
                if res is None:
                    push += 1
                elif res:
                    hit += 1
        usage = [float(r[usage_key]) for r in rows if r.get(usage_key) is not None]
        return {"games": len(values),
                "hits": hit if line_v is not None and side_s in ("over", "under") else None, "pushes": push,
                "average": round(statistics.fmean(values), 2) if values else None,
                "median": round(statistics.median(values), 2) if values else None,
                "average_usage": round(statistics.fmean(usage), 1) if usage else None}

    for n in windows:
        block = window(list(games)[:n])
        block["short"] = block["games"] < n
        out["windows"][f"L{n}"] = block
    meetings = [g for g in games if opponent and g.get("opp") == opponent]
    base = [float(g[usage_key]) for g in games if g.get(usage_key) is not None]
    typical = statistics.fmean(base) if base else None
    listed = []
    for g in meetings:
        use = g.get(usage_key)
        same = (None if typical in (None, 0) or use is None else abs(float(use) - typical) / typical <= 0.25)
        listed.append({"date": g["date"], "stat": g.get(stat), "usage": use,
                       "hit": (None if line_v is None or g.get(stat) is None or side_s not in ("over", "under")
                               else _side_hit(float(g[stat]), line_v, side_s)),
                       "same_role": same})
    out["vs_opp"] = {"opponent": opponent, "games": len(meetings), "small_sample": len(meetings) < SMALL_SAMPLE,
                     "meetings": listed,
                     "same_role_basis": f"{usage_label} within 25% of his season average (no starter flag saved)"}
    first, last = (all_dates[0], all_dates[-1]) if all_dates else (None, None)
    out["saved_dates"] = {"first": first, "last": last, "days": len(all_dates)}
    return out


def _gap_days(dates: Sequence[str], through: str | None, slate: str) -> list[str]:
    """Calendar days between the first saved day and the day before the slate that have NO saved file."""
    if not dates:
        return []
    have, first = set(dates), _date.fromisoformat(min(dates))
    stop = _date.fromisoformat(_prev(slate))
    out, day = [], first
    while day <= stop:
        if day.isoformat() not in have:
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------------------------------------- NBA
class NbaContext:
    """Everything the NBA facts need, read once per build."""

    def __init__(self, root: Path, slate: str):
        self.root, self.slate = root, slate
        proc = root / "nba_source" / "data" / "processed"
        self.proc = proc
        self.logs: dict[str, list[dict[str, Any]]] = {}
        self.team_games: dict[str, set[str]] = {}
        self.dates: list[str] = []
        self._load_recon(proc)
        self.team_of_name: dict[str, str] = {}
        self.pos_of: dict[str, str] = {}
        self.abbr_of_team_name: dict[str, str] = {}
        for r in _read_csv(proc / f"rosters_{NBA_SEASON}.csv"):
            key = norm(r.get("PLAYER"))
            abbr = (r.get("TEAM_ABBREVIATION") or "").strip()
            if key and abbr:
                self.team_of_name[key] = abbr
                token = str(r.get("POSITION") or "").strip().upper().split("-")[0][:1]
                if token in ("G", "F", "C"):
                    self.pos_of[key] = token
            if r.get("TEAM_NAME") and abbr:
                self.abbr_of_team_name[norm(r["TEAM_NAME"])] = abbr
        self.team_adv, self.team_adv_asof = self._team_adv(proc, slate)
        self.injuries = self._injuries(root, slate)
        self.starters = self._starters(proc, slate)
        self.dvp = build_nba_dvp(self)

    def _load_recon(self, proc: Path) -> None:
        by_game: dict[tuple[str, str], set[str]] = {}
        raw: list[dict[str, Any]] = []
        days = set()
        for path in sorted(proc.glob("recon_props_*.csv")):
            day = path.stem.removeprefix("recon_props_")
            if not (NBA_SEASON_START <= day < self.slate):
                continue
            days.add(day)
            for r in _read_csv(path):
                team = (r.get("team_abbr") or "").strip()
                gid = str(r.get("game_id") or r.get("gameId") or "").strip()
                mins = _minutes(r.get("min"))
                if not team or not gid:
                    continue
                by_game.setdefault((day, gid), set()).add(team)
                self.team_games.setdefault(team, set()).add(f"{day}|{gid}")
                pts, reb, ast = _num(r.get("pts")), _num(r.get("reb")), _num(r.get("ast"))
                rec = {"date": day, "gid": gid, "team": team, "name": r.get("player_name") or "", "min": mins,
                       "pts": pts, "reb": reb, "ast": ast, "threes": _num(r.get("threes")), "stl": _num(r.get("stl")),
                       "blk": _num(r.get("blk"))}
                if None not in (pts, reb, ast):
                    rec["pra"], rec["pr"], rec["pa"], rec["ra"] = pts + reb + ast, pts + reb, pts + ast, reb + ast
                raw.append(rec)
        self.dates = sorted(days)
        for rec in raw:
            teams = by_game.get((rec["date"], rec["gid"]), set())
            others = sorted(teams - {rec["team"]})
            rec["opp"] = others[0] if len(others) == 1 else None
            if rec["min"] > 0:
                self.logs.setdefault(norm(rec["name"]), []).append(rec)
        self.records = raw
        for rows in self.logs.values():
            rows.sort(key=lambda g: g["date"], reverse=True)

    @staticmethod
    def _team_adv(proc: Path, slate: str) -> tuple[dict[str, dict[str, Any]], str | None]:
        files = sorted(p for p in proc.glob("team_advanced_stats_*_asof_*.csv")
                       if p.stem.rsplit("_", 1)[-1] <= slate.replace("-", ""))
        if not files:
            return {}, None
        rows = _read_csv(files[-1])
        asof = files[-1].stem.rsplit("_", 1)[-1]
        table = {}
        for r in rows:
            team = (r.get("team") or "").strip()
            pace, drtg = _num(r.get("pace")), _num(r.get("def_rtg"))
            if team and pace is not None and drtg is not None:
                table[team] = {"pace": pace, "def_rtg": drtg, "off_rtg": _num(r.get("off_rtg")),
                               "games": int(_num(r.get("games")) or 0)}
        return table, f"{asof[:4]}-{asof[4:6]}-{asof[6:]}"

    @staticmethod
    def _injuries(root: Path, slate: str) -> dict[tuple[str, str], dict[str, str]]:
        """Latest row per (team, player), kept only if dated the slate day or the day before."""
        latest: dict[tuple[str, str], dict[str, str]] = {}
        for r in _read_csv(root / "nba_source" / "data" / "raw" / "injuries.csv"):
            key = ((r.get("team") or "").strip(), norm(r.get("player")))
            if not key[1]:
                continue
            if key not in latest or str(r.get("date") or "") >= str(latest[key].get("date") or ""):
                latest[key] = r
        floor = _prev(slate)
        published = {t for (t, _n), v in latest.items() if str(v.get("date") or "") >= slate}
        # A team whose report for the slate day is already out is read from THAT report only: a player not on it is not
        # listed out tonight, whatever yesterday's report said. A team with no report yet falls back to yesterday's rows.
        return {k: v for k, v in latest.items()
                if (str(v.get("date") or "") >= slate) or (k[0] not in published and str(v.get("date") or "") >= floor)}

    @staticmethod
    def _starters(proc: Path, slate: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for r in _read_csv(proc / f"pregame_expected_minutes_{slate}.csv"):
            out[norm(r.get("player_name"))] = {"starter_prob": _num(r.get("starter_prob")),
                                               "is_starter": str(r.get("is_starter")).lower() == "true",
                                               "source": r.get("exp_min_source")}
        return out


def build_nba_dvp(ctx: NbaContext) -> dict[str, Any]:
    """What each team's opponents scored per game at G / F / C, from this season's box scores. Rank 1 = fewest allowed."""
    per: dict[tuple[str, str, str], dict[str, float]] = {}      # (defence team, game, pos) -> stat totals
    placed = unplaced = 0
    for rec in ctx.records:
        if rec["min"] <= 0 or not rec["opp"]:
            continue
        pos = ctx.pos_of.get(norm(rec["name"]))
        if pos is None:
            unplaced += 1
            continue
        placed += 1
        cell = per.setdefault((rec["opp"], f"{rec['date']}|{rec['gid']}", pos), {})
        for stat in ("pts", "reb", "ast", "threes", "pra", "pr", "pa", "ra"):
            if rec.get(stat) is not None:
                cell[stat] = cell.get(stat, 0.0) + rec[stat]
    games_of: dict[str, set[str]] = {}
    for (team, gid, _pos) in per:
        games_of.setdefault(team, set()).add(gid)
    for team, gids in ctx.team_games.items():
        games_of.setdefault(team, set()).update(g for g in gids)
    teams: dict[str, Any] = {}
    for team, gids in games_of.items():
        n = len(gids)
        teams[team] = {"games": n}
        for pos in ("G", "F", "C"):
            cells = {}
            for stat in ("pts", "reb", "ast", "threes", "pra", "pr", "pa", "ra"):
                total = sum(per.get((team, gid, pos), {}).get(stat, 0.0) for gid in gids)
                cells[stat] = round(total / n, 3) if n else None
            teams[team][pos] = cells
    ranked: dict[tuple[str, str], list[tuple[float, str]]] = {}
    for team, body in teams.items():
        if body["games"] < MIN_DVP_GAMES:
            continue
        for pos in ("G", "F", "C"):
            for stat, v in body[pos].items():
                if v is not None:
                    ranked.setdefault((pos, stat), []).append((v, team))
    league: dict[str, Any] = {}
    for (pos, stat), pairs in ranked.items():
        pairs.sort()
        league.setdefault(pos, {})[stat] = round(statistics.fmean(v for v, _ in pairs), 3)
        for i, (_v, team) in enumerate(pairs, 1):
            teams[team][pos][f"{stat}_rank"] = i
        for _v, team in pairs:
            teams[team][pos][f"{stat}_of"] = len(pairs)
    return {"schema": "nba_dvp_recon_v1", "season": NBA_SEASON, "through": max(ctx.dates) if ctx.dates else None,
            "rank_meaning": "1 = fewest allowed", "rank_min_games": MIN_DVP_GAMES, "teams": teams, "league": league,
            "players_placed": placed, "players_unplaced": unplaced,
            "source": f"recon_props_*.csv box scores for {NBA_SEASON}; position from rosters_{NBA_SEASON}.csv"}


def write_nba_dvp(ctx: NbaContext) -> Path | None:
    """The daily file (own name: the old `nba_defense_vs_position_*` family is read by the board's matchup sentence)."""
    table = ctx.dvp
    if not table.get("through"):
        return None
    out = ctx.proc / f"nba_dvp_recon_{NBA_SEASON}_asof_{table['through'].replace('-', '')}.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(table, sort_keys=True), encoding="utf-8")
    os.replace(tmp, out)
    return out


def _rank_of(table: Mapping[str, Mapping[str, Any]], team: str, key: str, *, low_first: bool) -> dict[str, Any] | None:
    cell = table.get(team)
    if not cell:
        return None
    vals = sorted(((v[key], t) for t, v in table.items() if v.get(key) is not None), reverse=not low_first)
    avg = statistics.fmean(v for v, _ in vals)
    rank = next((i for i, (_v, t) in enumerate(vals, 1) if t == team), None)
    return {"value": round(cell[key], 2), "league_avg": round(avg, 2), "rank": rank, "of": len(vals),
            "games": cell.get("games")}


def attach_nba(rows: Sequence[dict[str, Any]], slate: str, root: Path | None = None) -> dict[str, int]:
    """Put `adv` on every NBA row. Returns counts of rows by fact, for the build's log line."""
    ctx = NbaContext(root or data_root(), slate)
    try:
        write_nba_dvp(ctx)
    except OSError:
        pass
    counts = {"rows": 0, "dvp": 0, "history": 0, "teammates_out": 0, "exp_min": 0, "pace": 0}
    through = max(ctx.dates) if ctx.dates else None
    gaps = _gap_days(ctx.dates, through, slate)
    for row in rows:
        adv: dict[str, Any] = {"sport": "nba", "slate": slate,
                               "asof": {"box_scores": through, "team_ratings": ctx.team_adv_asof,
                                        "injuries": "latest row dated " + _prev(slate) + " or later",
                                        "dvp": ctx.dvp.get("through")}}
        key = norm(row.get("player"))
        team = ctx.team_of_name.get(key) or ctx.abbr_of_team_name.get(norm(row.get("team_name") or row.get("team")))
        opp = str(row.get("opponent") or "").strip() or None
        opp = opp if opp and len(opp) <= 4 else ctx.abbr_of_team_name.get(norm(opp), opp)
        stat = NBA_STAT.get(str(row.get("market") or ""))
        pos = ctx.pos_of.get(key)
        adv["identity"] = {"team": team, "opponent": opp, "pos": pos}
        if not row.get("pos") and pos:
            adv["pos_filled_from"] = f"rosters_{NBA_SEASON}.csv"
        _nba_dvp_fact(adv, ctx, opp, pos, stat)
        _nba_pace_fact(adv, ctx, team, opp)
        _nba_minutes_fact(adv, ctx, key)
        _nba_injury_facts(adv, ctx, key, team, row)
        _nba_history_fact(adv, ctx, key, row, stat, opp, gaps, through, slate)
        row["adv"] = adv
        counts["rows"] += 1
        counts["dvp"] += bool(adv.get("dvp"))
        counts["history"] += bool(adv.get("history"))
        counts["teammates_out"] += bool(adv.get("teammates_out"))
        counts["exp_min"] += bool(adv.get("exp_min"))
        counts["pace"] += bool(adv.get("opp_pace"))
    return counts


def _nba_dvp_fact(adv: dict[str, Any], ctx: NbaContext, opp: str | None, pos: str | None, stat: str | None) -> None:
    if not ctx.dvp.get("through"):
        return miss(adv, "dvp", f"no {NBA_SEASON} box scores saved yet (last season's file is never used)")
    if stat is None or stat not in ("pts", "reb", "ast", "threes", "pra", "pr", "pa", "ra"):
        return miss(adv, "dvp", "no defence-vs-position table for this market")
    if not opp or opp not in ctx.dvp["teams"]:
        return miss(adv, "dvp", "opponent not identified in this season's box scores")
    if pos is None:
        return miss(adv, "dvp", f"player's position not on the {NBA_SEASON} roster file")
    body = ctx.dvp["teams"][opp]
    cell = body[pos]
    n = body["games"]
    rank = cell.get(f"{stat}_rank")
    adv["dvp"] = {"season": NBA_SEASON, "opponent": opp, "pos": pos, "stat": stat, "allowed_per_game": cell.get(stat),
                  "league_avg": (ctx.dvp["league"].get(pos) or {}).get(stat), "games": n,
                  "rank": rank if n >= MIN_DVP_GAMES else None, "of": cell.get(f"{stat}_of"),
                  "rank_withheld": None if n >= MIN_DVP_GAMES else f"only {n} games (needs {MIN_DVP_GAMES})",
                  "through": ctx.dvp["through"], "source": ctx.dvp["source"],
                  "scope": "all players at the position the opponent faced, per game (not only the prop's player)"}


def _nba_pace_fact(adv: dict[str, Any], ctx: NbaContext, team: str | None, opp: str | None) -> None:
    if not ctx.team_adv:
        return miss(adv, "opp_pace", "no team ratings file as of this slate")
    for name, key, low in (("opp_pace", "pace", False), ("opp_def_rtg", "def_rtg", True)):
        fact = _rank_of(ctx.team_adv, opp or "", key, low_first=low) if opp else None
        if fact:
            fact["asof"] = ctx.team_adv_asof
            fact["rank_meaning"] = "1 = best defence (lowest rating)" if low else "1 = fastest pace"
            adv[name] = fact
        else:
            miss(adv, name, "opponent not in the team ratings file")
    mine = _rank_of(ctx.team_adv, team or "", "pace", low_first=False) if team else None
    if mine:
        mine["asof"] = ctx.team_adv_asof
        adv["team_pace"] = mine


def _nba_minutes_fact(adv: dict[str, Any], ctx: NbaContext, key: str) -> None:
    games = ctx.logs.get(key) or []
    recent = [g["min"] for g in games[:5]]
    start = ctx.starters.get(key)
    if not recent and not start:
        return miss(adv, "exp_min", "no minutes saved for this player and no starter file for the slate")
    adv["exp_min"] = {"value": round(statistics.fmean(recent), 1) if recent else None, "games": len(recent),
                      "basis": "average minutes in his last 5 games played",
                      "starter_prob": (start or {}).get("starter_prob"), "is_starter": (start or {}).get("is_starter"),
                      "starter_source": (start or {}).get("source"), "through": games[0]["date"] if games else None}
    if not start:
        miss(adv, "starter_prob", "player not in the slate's expected-minutes file")


def _nba_injury_facts(adv: dict[str, Any], ctx: NbaContext, key: str, team: str | None, row: Mapping[str, Any]) -> None:
    if not ctx.injuries:
        return miss(adv, "injuries", "no injury row dated today or yesterday on the feed")
    own = ctx.injuries.get((team or "", key))
    evidence = str(row.get("injury") or "").strip().lower() or None
    if own:
        status = INJURY_USE.get(str(own.get("status") or "").strip().upper(), str(own.get("status") or "").lower())
        agree = bool(evidence) and (status in evidence or evidence in status)
        adv["injury_self"] = {"status": status, "feed_date": own.get("date"), "detail": own.get("injury"),
                              "confirmed": agree, "sources": [own.get("source") or "injuries.csv"] + (["row evidence"] if evidence else [])}
    out = []
    for (t, name), r in ctx.injuries.items():
        if t != team or name == key:
            continue
        status = INJURY_USE.get(str(r.get("status") or "").strip().upper())
        if status is None:
            continue
        logs = ctx.logs.get(name) or []
        recent = [g["min"] for g in logs[:10]]
        avg = statistics.fmean(recent) if recent else None
        if avg is None or avg < MIN_TEAMMATE_MIN:
            continue                       # a bench player's absence changes nobody's usage
        out.append({"player": r.get("player"), "status": status, "feed_date": r.get("date"), "detail": r.get("injury"),
                    "avg_min_l10": round(avg, 1), "games_basis": len(recent), "confirmed": False,
                    "sources": [r.get("source") or "injuries.csv"],
                    "from_slate_report": str(r.get("date") or "") >= ctx.slate})
    out.sort(key=lambda d: (d["status"] != "out", -d["avg_min_l10"]))
    if out:
        adv["teammates_out"] = out
    adv.setdefault("teammates_note", "listed from one feed (unconfirmed); only players averaging 15+ minutes over their last 10")


def _nba_history_fact(adv: dict[str, Any], ctx: NbaContext, key: str, row: Mapping[str, Any], stat: str | None,
                      opp: str | None, gaps: Sequence[str], through: str | None, slate: str) -> None:
    games = ctx.logs.get(key) or []
    if stat is None:
        return miss(adv, "history", "no saved history for this market (double-doubles are not tallied)")
    if not games:
        return miss(adv, "history", f"no saved {NBA_SEASON} games for this player")
    block = history_block(games, stat=stat, line=row.get("line"), side=row.get("side"), opponent=opp,
                          windows=WINDOWS["nba"], usage_key="min", through=through, usage_label="minutes",
                          all_dates=ctx.dates)
    lag = (_date.fromisoformat(slate) - _date.fromisoformat(through)).days - 1 if through else None
    block["lag_days"] = lag
    team_games = ctx.team_games.get(games[0]["team"], set())
    played = (ctx.team_adv.get(games[0]["team"]) or {}).get("games")
    block["team_games_saved"], block["team_games_played"] = len(team_games), played
    block["player_games_saved"] = len(games)
    short = played is not None and len(team_games) < played
    block["saved_games_may_be_missing"] = bool(short) or (lag is not None and lag >= 1)
    block["team_games_missing"] = (played - len(team_games)) if short else 0
    block["no_file_days"] = list(gaps)[-10:]      # informational: days with no saved file (some are league off days)
    adv["history"] = block
    if block["saved_games_may_be_missing"]:
        miss(adv, "history_completeness", f"box scores are saved through {through}"
             + (f"; {block['team_games_missing']} of this team's games are not saved" if block["team_games_missing"] else ""))


# ---------------------------------------------------------------------------------------------------------- NHL
class NhlContext:
    def __init__(self, root: Path, slate: str):
        self.root, self.slate = root, slate
        cache = root / "nhl_source" / "data" / "ingestion_cache"
        self.logs: dict[str, list[dict[str, Any]]] = {}
        self.abbr_of_team_name: dict[str, str] = {}
        self.dates: set[str] = set()
        self.games = 0
        self.team_games: dict[str, set[Any]] = {}
        for path in sorted(cache.glob("boxscore_*.json")):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            day = str(doc.get("gameDate") or "")
            if not day or day >= slate or day < NHL_SEASON_START or str(doc.get("gameState") or "").upper() not in ("FINAL", "OFF"):
                continue
            if int(doc.get("gameType") or 0) != 2:
                continue
            self.games += 1
            gid = doc.get("id")
            self.dates.add(day)
            sides = {}
            for side in ("awayTeam", "homeTeam"):
                t = doc.get(side) or {}
                abbr = t.get("abbrev")
                place = ((t.get("placeName") or {}).get("default") or "")
                common = ((t.get("commonName") or {}).get("default") or "")
                if abbr:
                    sides[side] = abbr
                    self.abbr_of_team_name[norm(f"{place} {common}")] = abbr
            stats = doc.get("playerByGameStats") or {}
            for side, other in (("awayTeam", "homeTeam"), ("homeTeam", "awayTeam")):
                team, opp = sides.get(side), sides.get(other)
                self.team_games.setdefault(team or "", set()).add(gid)
                body = stats.get(side) or {}
                for group in ("forwards", "defense", "goalies"):
                    for p in body.get(group) or []:
                        toi = _minutes(p.get("toi"))
                        if toi <= 0:
                            continue
                        rec = {"date": day, "team": team, "opp": opp, "pid": p.get("playerId"), "toi": toi,
                               "group": group}
                        for k in ("goals", "assists", "points", "sog", "hits", "blockedShots", "saves"):
                            if p.get(k) is not None:
                                rec[k] = float(p[k])
                        name = (p.get("name") or {}).get("default") or ""
                        self.logs.setdefault(initial_surname(name), []).append(rec)
        for rows in self.logs.values():
            rows.sort(key=lambda g: g["date"], reverse=True)
        self.dvp, self.dvp_file = self._dvp(root, slate)

    @staticmethod
    def _dvp(root: Path, slate: str) -> tuple[dict[str, Any], str | None]:
        files = sorted((root / "nhl_source" / "data" / "processed").glob("nhl_defense_vs_position_*_asof_*.json"))
        files = [f for f in files if f.stem.rsplit("_", 1)[-1] <= slate.replace("-", "")]
        if not files:
            return {}, None
        try:
            return json.loads(files[-1].read_text(encoding="utf-8")), files[-1].name
        except (OSError, ValueError):
            return {}, None


def attach_nhl(rows: Sequence[dict[str, Any]], slate: str, root: Path | None = None) -> dict[str, int]:
    ctx = NhlContext(root or data_root(), slate)
    counts = {"rows": 0, "dvp": 0, "history": 0}
    through = max(ctx.dates) if ctx.dates else None
    gaps = _gap_days(sorted(ctx.dates), through, slate)
    positions = (ctx.dvp.get("player_positions") or {}) if ctx.dvp else {}
    for row in rows:
        adv: dict[str, Any] = {"sport": "nhl", "slate": slate,
                               "asof": {"box_scores": through, "dvp": (ctx.dvp or {}).get("through")}}
        team = ctx.abbr_of_team_name.get(norm(row.get("team_name") or row.get("team")))
        opp = str(row.get("opponent") or "").strip() or None
        opp = opp if opp and len(opp) <= 4 else ctx.abbr_of_team_name.get(norm(opp), opp)
        stat = NHL_STAT.get(str(row.get("market") or "").upper())
        key = initial_surname(row.get("player"))
        games = _nhl_games(ctx, key, team)
        group = games[0]["group"] if games else None
        pos = ("F" if group == "forwards" else "D" if group == "defense" else "G" if group == "goalies" else None)
        if pos is None:
            parts = str(row.get("player") or "").split()
            pos = positions.get(f"{parts[0][:1]}. {' '.join(parts[1:])}") if len(parts) > 1 else None
        adv["identity"] = {"team": team, "opponent": opp, "pos": pos}
        _nhl_dvp_fact(adv, ctx, opp, pos, stat)
        if not games:
            miss(adv, "history", "no saved 2026-27 games for this player (name or team not matched in the box scores)")
        elif stat is None or not any(g.get(stat) is not None for g in games):
            miss(adv, "history", "no saved history for this market")
        else:
            block = history_block(games, stat=stat, line=row.get("line"), side=row.get("side"), opponent=opp,
                                  windows=WINDOWS["nhl"], usage_key="toi", through=through, usage_label="time on ice (minutes)",
                                  all_dates=sorted(ctx.dates))
            lag = (_date.fromisoformat(slate) - _date.fromisoformat(through)).days - 1 if through else None
            block["lag_days"], block["no_file_days"] = lag, gaps[-10:]
            expected = _nhl_team_games(ctx, opp_side_team=games[0]["team"])
            saved = len(ctx.team_games.get(games[0]["team"], set()))
            block["team_games_saved"], block["team_games_played"] = saved, expected
            short = expected is not None and saved < expected
            block["team_games_missing"] = (expected - saved) if short else 0
            block["saved_games_may_be_missing"] = bool(short) or (lag is not None and lag >= 1)
            if block["saved_games_may_be_missing"]:
                miss(adv, "history_completeness", f"box scores are saved through {through}"
                     + (f"; {block['team_games_missing']} of this team's games are not saved" if short else ""))
            adv["history"] = block
            counts["history"] += 1
        counts["dvp"] += bool(adv.get("dvp"))
        row["adv"] = adv
        counts["rows"] += 1
    return counts


def _nhl_games(ctx: NhlContext, key: str, team: str | None) -> list[dict[str, Any]]:
    """The player's played games, newest first. The cache names most players 'A. Surname' and a few by surname alone; a
    surname-only entry counts only when it is on this team. Two players under one key: the one on this team."""
    surname = key.split(" ", 1)[-1]
    games = list(ctx.logs.get(key) or [])
    if surname != key or not games:
        games += [g for g in ctx.logs.get(surname) or [] if team and g["team"] == team]
    if len({g["pid"] for g in games if g.get("pid")} | {None} - {None}) > 1:
        mine = [g for g in games if g["team"] == team]
        pid = mine[0]["pid"] if mine else None
        games = [g for g in games if g["pid"] == pid] if pid else []
    games.sort(key=lambda g: g["date"], reverse=True)
    return games


def _nhl_team_games(ctx: NhlContext, opp_side_team: str) -> int | None:
    """Games the team has played through the defence-vs-position file's date, from that file."""
    body = (ctx.dvp.get("teams") or {}).get(opp_side_team) or {}
    for pos in ("F", "D"):
        for cell in (body.get(pos) or {}).values():
            if isinstance(cell, Mapping) and cell.get("games"):
                return int(cell["games"])
    return None


def _nhl_dvp_fact(adv: dict[str, Any], ctx: NhlContext, opp: str | None, pos: str | None, stat: str | None) -> None:
    if not ctx.dvp:
        return miss(adv, "dvp", "no 2026-27 NHL defence-vs-position file as of this slate")
    if pos not in ("F", "D") or stat not in ("sog", "goals", "assists", "points"):
        return miss(adv, "dvp", "no defence-vs-position table for this position or market")
    cell = (((ctx.dvp.get("teams") or {}).get(opp or "") or {}).get(pos) or {}).get(stat)
    if not cell:
        return miss(adv, "dvp", "opponent not in the defence-vs-position file")
    n = int(cell.get("games") or 0)
    league = [t[pos][stat]["per_game"] for t in ctx.dvp["teams"].values() if (t.get(pos) or {}).get(stat)]
    adv["dvp"] = {"season": ctx.dvp.get("season"), "opponent": opp, "pos": pos, "stat": stat,
                  "allowed_per_game": cell.get("per_game"), "league_avg": round(statistics.fmean(league), 3) if league else None,
                  "games": n, "rank": cell.get("rank") if n >= MIN_DVP_GAMES else None, "of": cell.get("of"),
                  "rank_withheld": None if n >= MIN_DVP_GAMES else f"only {n} games (needs {MIN_DVP_GAMES})",
                  "through": ctx.dvp.get("through"), "source": ctx.dvp_file,
                  "scope": "all skaters at the position the opponent faced, per game"}
