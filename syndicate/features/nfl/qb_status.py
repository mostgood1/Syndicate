"""NFL pregame QB-change adjustment: the announced starter vs the usual one -- DEFAULT OFF.

SPEC: `.syndicate/findings_2026-12-08_nfl_qb_change_prereg.md` (filed before week 15). Phase A
(weeks 5-12, 99 games, 29 flagged): when a team's announced starting QB is not its usual starter, the close
moves ~2.9 points against that side and the engine does not price it.

FROZEN DEFINITIONS (no refit on forward data):
  * q = 2.86 points.
  * USUAL starter: the QB with the most pass attempts in the most of the team's earlier 2026 REG games
    (nflverse pbp); ties go to the most recent starter.
  * ANNOUNCED starter: ESPN depth-chart QB1, moved down past any QB ESPN lists Out or Doubtful.
  * x = (-1 if the home side is flagged) + (+1 if the away side is flagged); both flagged -> 0.
  * E0_adj = E0 + q * x, E0 the engine's kickoff home margin (the projection CSV's `margin_mean`).

SWITCH `SYNDICATE_NFL_QB_CHANGE_ADJ` = off | shadow | on. Absent, empty or anything else = OFF (unknown never
maps onto a permissive value). `shadow` captures and RECORDS E0_adj beside E0 and changes nothing served or bet.
`on` is reserved for after the pre-registered look passes (a BETTING change: window + LOAD YES); until the
served path is built it behaves exactly as `shadow` and says so in its record.

CAPTURES ARE NEVER BACKFILLED: a game is captured only while it has not kicked off, every capture carries its
own `captured_at`, and the grade uses the last capture before kickoff.
"""
from __future__ import annotations

import csv
import json
import os
import re
import time
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

ENV = "SYNDICATE_NFL_QB_CHANGE_ADJ"
Q_POINTS = 2.86
PREREG = ".syndicate/findings_2026-12-08_nfl_qb_change_prereg.md"
UNAVAILABLE = frozenset({"out", "doubtful"})
#: ESPN abbreviation -> nflverse pbp code (= generate_smartsim2_nfl_projections._PBP_TEAM_CODE_ALIASES).
ESPN_TO_PBP = {"LAR": "LA", "WSH": "WAS"}
ESPN_SITE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
USER_AGENT = "syndicate-nfl-qb-status/1.0"


def qb_change_mode() -> str:
    raw = str(os.environ.get(ENV) or "").strip().lower()
    return raw if raw in {"shadow", "on"} else "off"


# ---------------------------------------------------------------------------
# USUAL STARTER (pbp)
# ---------------------------------------------------------------------------


def game_starters(pbp_rows: Iterable[Mapping[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """(game_id, team) -> {'week', 'gsis', 'name'}: the passer with the most pass attempts, REG season only."""
    attempts: dict[tuple[str, str], Counter] = defaultdict(Counter)
    names: dict[str, str] = {}
    weeks: dict[str, int] = {}
    for row in pbp_rows:
        if str(row.get("season_type") or "") != "REG":
            continue
        if str(row.get("pass_attempt") or "") not in {"1", "1.0"}:
            continue
        gsis, team, gid = row.get("passer_player_id"), row.get("posteam"), row.get("game_id")
        if not gsis or not team or not gid:
            continue
        attempts[(gid, team)][gsis] += 1
        names[gsis] = str(row.get("passer_player_name") or "")
        try:
            weeks[gid] = int(float(row.get("week") or 0))
        except (TypeError, ValueError):
            continue
    out = {}
    for key, counter in attempts.items():
        gsis = counter.most_common(1)[0][0]
        out[key] = {"week": weeks.get(key[0], 0), "gsis": gsis, "name": names.get(gsis, "")}
    return out


def usual_starters(starters: Mapping[tuple[str, str], Mapping[str, Any]], *, before_week: int) -> dict[str, dict[str, Any]]:
    """team -> {'gsis', 'name', 'games', 'starts'} over games in weeks < before_week; ties -> most recent."""
    by_team: dict[str, list[tuple[int, str, str]]] = defaultdict(list)
    for (_gid, team), s in starters.items():
        if int(s["week"]) < before_week:
            by_team[team].append((int(s["week"]), s["gsis"], s["name"]))
    out = {}
    for team, rows in by_team.items():
        rows.sort()
        counts = Counter(g for _w, g, _n in rows)
        top = max(counts.values())
        tied = {g for g, c in counts.items() if c == top}
        week, gsis, name = next(r for r in reversed(rows) if r[1] in tied)
        out[team] = {"gsis": gsis, "name": name, "games": len(rows), "starts": top}
    return out


def read_pbp_rows(path: Path) -> Iterable[dict[str, str]]:
    csv.field_size_limit(10 ** 9)
    keep = ("season_type", "pass_attempt", "passer_player_id", "passer_player_name", "posteam", "game_id", "week")
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            yield {k: row.get(k) for k in keep}


def roster_espn_ids(path: Path) -> dict[str, str]:
    """gsis_id -> espn_id from the nflverse roster (the join between pbp and ESPN)."""
    out = {}
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            gsis, espn = str(row.get("gsis_id") or "").strip(), str(row.get("espn_id") or "").strip()
            if gsis and espn:
                out[gsis] = espn.split(".")[0]
    return out


# ---------------------------------------------------------------------------
# ANNOUNCED STARTER (ESPN)
# ---------------------------------------------------------------------------


def depth_chart_qbs(payload: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The QB depth order from an ESPN team `depthcharts` payload: [{'espn_id', 'name', 'status'}]."""
    for formation in payload.get("depthchart") or ():
        positions = formation.get("positions") if isinstance(formation, Mapping) else None
        qb = (positions or {}).get("qb") if isinstance(positions, Mapping) else None
        if not isinstance(qb, Mapping):
            continue
        out = []
        for athlete in qb.get("athletes") or ():
            if not isinstance(athlete, Mapping):
                continue
            statuses = [str(i.get("status") or "") for i in athlete.get("injuries") or () if isinstance(i, Mapping)]
            out.append({"espn_id": str(athlete.get("id") or ""), "name": str(athlete.get("displayName") or ""),
                        "status": statuses[0] if statuses else ""})
        if out:
            return out
    return []


def league_injury_status(payload: Mapping[str, Any]) -> dict[str, str]:
    """espn athlete id -> status from ESPN's league `injuries` feed (the id is read off the player-card link)."""
    out = {}
    for team in payload.get("injuries") or ():
        for row in (team.get("injuries") or ()) if isinstance(team, Mapping) else ():
            if not isinstance(row, Mapping):
                continue
            athlete = row.get("athlete") if isinstance(row.get("athlete"), Mapping) else {}
            athlete_id = str(athlete.get("id") or "")
            if not athlete_id:
                for link in athlete.get("links") or ():
                    m = re.search(r"/id/(\d+)/", str((link or {}).get("href") or ""))
                    if m:
                        athlete_id = m.group(1)
                        break
            if athlete_id:
                out[athlete_id] = str(row.get("status") or "")
    return out


def announced_starter(depth: list[dict[str, Any]], league_status: Mapping[str, str]) -> dict[str, Any] | None:
    """QB1, moved down past any QB listed Out or Doubtful (depth-chart OR league feed). None if all are."""
    for qb in depth:
        status = qb.get("status") or league_status.get(qb.get("espn_id") or "", "")
        if str(status).strip().lower() not in UNAVAILABLE:
            return {**qb, "status": status, "skipped": depth.index(qb)}
    return None


def _fold(name: str) -> str:
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", text)


def same_player(announced: Mapping[str, Any], usual: Mapping[str, Any], gsis_to_espn: Mapping[str, str]) -> bool | None:
    """True/False; None when neither the id join nor the name fallback can decide."""
    espn = gsis_to_espn.get(str(usual.get("gsis") or ""))
    if espn and announced.get("espn_id"):
        return espn == announced["espn_id"]
    # pbp names are "P.Mahomes"; ESPN "Patrick Mahomes": first initial + last name.
    usual_name = str(usual.get("name") or "")
    parts = str(announced.get("name") or "").split()
    if "." not in usual_name or len(parts) < 2:
        return None
    first, last = usual_name.split(".", 1)
    return _fold(first)[:1] == _fold(parts[0])[:1] and _fold(last) == _fold(" ".join(parts[1:]))


def qb_change_x(home_flag: bool | None, away_flag: bool | None) -> int | None:
    if home_flag is None or away_flag is None:
        return None
    return (-1 if home_flag else 0) + (1 if away_flag else 0)


# ---------------------------------------------------------------------------
# CAPTURE
# ---------------------------------------------------------------------------


def fetch_json(url: str, timeout: float = 20.0) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed ESPN host
        return json.loads(resp.read().decode("utf-8"))


def pregame_events(scoreboard: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Scoreboard events not yet kicked off: [{'event_id', 'kickoff', 'home', 'away', 'home_id', 'away_id'}]."""
    out = []
    for event in scoreboard.get("events") or ():
        comp = (event.get("competitions") or [{}])[0]
        state = str(((comp.get("status") or event.get("status") or {}).get("type") or {}).get("state") or "")
        if state != "pre":
            continue
        sides = {}
        for c in comp.get("competitors") or ():
            team = c.get("team") or {}
            abbr = str(team.get("abbreviation") or "")
            sides[c.get("homeAway")] = (ESPN_TO_PBP.get(abbr, abbr), str(team.get("id") or ""))
        if "home" in sides and "away" in sides:
            out.append({"event_id": str(event.get("id") or ""), "kickoff": str(event.get("date") or ""),
                        "home": sides["home"][0], "away": sides["away"][0],
                        "home_id": sides["home"][1], "away_id": sides["away"][1]})
    return out


def projection_margins(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
    """(home, away) -> {'game_id', 'e0'} from the week's projection CSV (pbp team codes)."""
    out = {}
    if not path.exists():
        return out
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            try:
                out[(row["home_team"], row["away_team"])] = {"game_id": row.get("game_id"),
                                                             "e0": float(row["margin_mean"]),
                                                             "generated_at": row.get("generated_at")}
            except (KeyError, TypeError, ValueError):
                continue
    return out


def build_capture(
    *,
    events: list[dict[str, Any]],
    usual: Mapping[str, Mapping[str, Any]],
    gsis_to_espn: Mapping[str, str],
    depth_for: Callable[[str], list[dict[str, Any]]],
    league_status: Mapping[str, str],
    e0_for: Mapping[tuple[str, str], Mapping[str, Any]],
    mode: str,
    now: datetime,
) -> dict[str, Any]:
    """One capture: per team the announced and usual starters and the flag; per game x, E0, E0_adj."""
    teams: dict[str, dict[str, Any]] = {}
    games = []
    for ev in events:
        flags = {}
        for side in ("home", "away"):
            team, team_id = ev[side], ev[f"{side}_id"]
            if team not in teams:
                try:
                    depth = depth_for(team_id)
                    error = None
                except Exception as exc:  # noqa: BLE001 - one team's feed must not drop the slate
                    depth, error = [], f"{type(exc).__name__}: {exc}"
                announced = announced_starter(depth, league_status) if depth else None
                u = usual.get(team)
                flag = None
                if announced and u:
                    same = same_player(announced, u, gsis_to_espn)
                    flag = None if same is None else (not same)
                teams[team] = {"announced": announced, "usual": dict(u) if u else None,
                               "depth": [q["name"] for q in depth], "flag": flag, "error": error}
            flags[side] = teams[team]["flag"]
        x = qb_change_x(flags["home"], flags["away"])
        proj = e0_for.get((ev["home"], ev["away"])) or {}
        e0 = proj.get("e0")
        games.append({**ev, "game_id": proj.get("game_id"), "home_flag": flags["home"], "away_flag": flags["away"],
                      "x": x, "e0": e0, "e0_adj": (round(e0 + Q_POINTS * x, 3) if e0 is not None and x is not None
                                                    else None),
                      "projection_generated_at": proj.get("generated_at")})
    return {"captured_at": now.astimezone(timezone.utc).isoformat(), "mode": mode, "q": Q_POINTS,
            "served_change": False,  # shadow AND (until built) on: nothing served or bet changes
            "spec": PREREG, "teams": teams, "games": games}


def append_capture(path: Path, capture: Mapping[str, Any]) -> int:
    """Append to the day's file (never rewrite an earlier capture). Returns the capture count."""
    doc = {"captures": []}
    if path.exists():
        try:
            doc = json.loads(path.read_text(encoding="utf-8")) or {"captures": []}
        except (OSError, ValueError):
            # A corrupt day file is kept aside, never silently overwritten.
            path.rename(path.with_suffix(f".corrupt.{int(time.time())}.json"))
            doc = {"captures": []}
    doc.setdefault("captures", []).append(dict(capture))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)
    return len(doc["captures"])
