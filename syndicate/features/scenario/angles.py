"""Angle lines for a game page: the two teams, the setting, the people, game shape. Read from the file the fit script writes
(data/nfl_angles_current.json, small); nothing is computed on a request. Display-only for now: the net shift is shown, not
fed into any chance, because past seasons say these move the total by well under a point beyond the closing line."""
from __future__ import annotations

import json
import threading
from pathlib import Path

_LOCK = threading.Lock()
_CACHE: dict = {}
_TO_NFLVERSE = {"LAR": "LA", "WSH": "WAS"}
LABEL = {
    "night": "Night game", "thursday": "Thursday game", "monday": "Monday night", "sunday_night": "Sunday night", "holiday": "Holiday slot",
    "division": "Division game", "late_season": "Late season (week 14+)", "short_rest": "Short rest (5 days or fewer)", "off_bye": "Coming off a bye",
    "dome": "Dome or closed roof", "turf": "Artificial turf", "wind": "Wind", "cold": "Cold (below 35F)", "hot": "Heat (above 85F)",
    "referee_tendency": "Referee crew history", "coach_tendency": "Head coaches' history vs the total", "qb_change": "New starting quarterback",
    "teams_vs_line": "Both teams' last 16 games vs the line", "team_over_tendency": "Both teams' record vs the total",
    "spread_abs": "Size of the spread", "line_level": "Level of the total",
}
GROUP_TITLE = {"the_two_teams": "The two teams", "setting": "The setting", "people": "The people", "game_shape": "Game shape"}
GROUP_ORDER = ["the_two_teams", "setting", "people", "game_shape"]


def _data() -> dict:
    p = Path(__file__).parent / "data" / "nfl_angles_current.json"
    try:
        st = p.stat()
    except OSError:
        return {}
    with _LOCK:
        if _CACHE.get("m") != st.st_mtime:
            _CACHE["d"] = json.loads(p.read_text())
            _CACHE["m"] = st.st_mtime
        return _CACHE["d"]


def _line(a: dict) -> dict:
    rec = a.get("record")
    text = LABEL.get(a["angle"], a["angle"])
    if rec and a["value"] > 0 and a["angle"] not in ("referee_tendency", "coach_tendency", "teams_vs_line", "team_over_tendency", "line_level"):
        record = f'{rec["games"]} past games: {rec["over"]} over, {rec["under"]} under the closing total'
    else:
        record = None
    return {"angle": a["angle"], "label": text, "on": bool(abs(a["value"]) > 1e-9), "tag": a["tag"], "shift_points": a["shift_points"],
            "record": record, "seasons_helped": f'{a["seasons_helped"]} of {a["seasons"]} seasons', "group": a["group"]}


def for_game(home_abbr: str | None, away_abbr: str | None, gameday: str | None, home: str, away: str) -> dict | None:
    d = _data().get("games") or {}
    if not (home_abbr and away_abbr and gameday):
        return None
    h, a = _TO_NFLVERSE.get(home_abbr, home_abbr), _TO_NFLVERSE.get(away_abbr, away_abbr)
    g = d.get(f"{gameday}|{a}|{h}")
    if not g:
        return None
    lines = [_line(x) for x in g["angles"]]
    model = _data().get("model", {})
    t = g["teams"]
    team_text = None
    if t.get("games_used"):
        team_text = (f'{home} score {t["home_for"]} and allow {t["home_against"]} a game; {away} score {t["away_for"]} and allow {t["away_against"]} '
                     f'(last {t["games_used"]} games).')
    groups = []
    for gk in GROUP_ORDER:
        ls = sorted([x for x in lines if x["group"] == gk], key=lambda x: (0 if x["on"] else 1, 0 if x["tag"] == "matters" else 1, -abs(x["shift_points"])))
        if ls:
            groups.append({"key": gk, "title": GROUP_TITLE[gk], "lines": ls, "moves": round(sum(abs(x["shift_points"]) for x in ls), 2)})
    groups.sort(key=lambda x: -x["moves"])
    s = g["setting"]
    live = ""
    try:
        lf = json.loads((Path(__file__).parent / "data" / "nfl_angles_live_fit.json").read_text())
        live = (f' Live version (points still to come, given score and clock, {lf["games"]} games, {lf["models_fitted"]} models): error {lf["baseline_mse"]} '
                f'without the angles vs {lf["with_angles_mse"]} with them, so they add nothing once the game is moving either.')
    except (OSError, ValueError, KeyError):
        pass
    return {"groups": groups, "total_shift": g["total_shift"], "team_text": team_text,
            "setting_text": f'{s.get("weekday")} {s.get("kickoff")} ET, {s.get("roof")}, {s.get("surface")}; coaches {s.get("home_coach")} (home) and {s.get("away_coach")}.',
            "tried": f'{model.get("features_tried")} angles tried, {model.get("models_fitted")} models fitted, {model.get("n_games")} games, {len(model.get("seasons") or [])} seasons tested one at a time.',
            "verdict": (f'Together these move the total {g["total_shift"]:+.1f} points beyond the market line. Past seasons say that is within noise: '
                        f'held-out error {model.get("market_only_mse")} (market alone) vs {model.get("full_model_mse")} (market plus every angle).' + live),
            "missing": ["Tonight's drive, pass-rate and pressure data are not part of this fit yet.", "Players on the field together and unit matchups need play-level participation data (being collected)."]}
