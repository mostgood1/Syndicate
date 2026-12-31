"""NHL game-line reasons ("Why we're looking") from stored team files, same rules and same output shape as `nba_reasons` / `college_reasons`.

Display only: nothing here feeds a probability, a price, a stage or a bet. Game lines only (totals, puck line, moneyline; full game; pregame). The matchup-signal
file (`matchup_signals_nhl.py`) holds player signals only, so it gives a game line nothing.

SOURCES under `nhl_source/data/processed/` (the current-season files; the `*_latest.csv` ones are August's and are not used):
  - `team_xg_2026-2027.csv`: expected goals for and against per 60 minutes (xgf60, xga60) and games played;
  - `team_elo_2026-2027.csv`: Elo rating (a second, independent strength read);
  - `starting_goalies_<date>.csv`: today's expected starter and its status (context only, a name is not a fact about the result).
The files carry no date column, so the as-of date is the file's modified date.

A fact must be CLEAR: totals need the matchup's expected goals to differ from the league's by one standard deviation of a matchup (team sd / root 2) with a floor; strength
needs the xG-net gap to be 1.5 team-sds AND the Elo gap to agree in direction (one read alone is context). For the puck line (+/-1.5) the implied margin (xG-net gap per game)
must beat the number by PUCK_CUSHION goals. Injuries (two agreeing sources), rest and travel, and the referee crew are not stored here and are always listed as missing.
"""
from __future__ import annotations

import csv
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from syndicate.features.shared.college_reasons import CLEAR_SD, STRENGTH_SD, _dir, _fact

SCHEMA = "sport_reason/1"
TITLE = "Why we're looking"
NOTE = "Facts about the game, not proof: they have not been tested as predictors of the result."
NO_REASON = "No sport reason stored"
MISSING = (
    {"what": "injuries", "why": "no NHL injury source stored for the funnel; two agreeing sources are needed before it counts"},
    {"what": "rest and travel", "why": "back-to-back and travel are not stored in the team files"},
    {"what": "referee crew", "why": "no referee source stored"},
)
GOALS_FLOOR = 0.15      # expected goals per game between the two teams
NET_FLOOR = 0.25        # xG-net gap, goals per 60
PUCK_CUSHION = 0.5      # goals of room beyond the puck line an implied margin must show


def _canon(name: Any) -> str:
    from syndicate.features.shared.team_aliases import canonical_team

    return canonical_team("nhl", str(name or "")) or "?" + re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _sd(vals: list[float]) -> float:
    if len(vals) < 5:
        return 0.0
    m = sum(vals) / len(vals)
    return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5


def _rows(path: Path) -> list[dict[str, str]]:
    try:
        with open(path, newline="", encoding="utf-8") as fh:
            return list(csv.DictReader(fh))
    except OSError:
        return []


def _day(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%d")


class Context:
    def __init__(self, root: Path | str, date: str) -> None:
        self.root, self.date = Path(root), date
        self.teams: dict[str, dict[str, float]] = {}
        self.goalies: dict[str, dict[str, str]] = {}
        self.league: dict[str, float] = {}
        d = self.root / "nhl_source" / "data" / "processed"
        self.files = {"xg": "nhl_source/data/processed/team_xg_2026-2027.csv", "elo": "nhl_source/data/processed/team_elo_2026-2027.csv",
                      "goalie": f"nhl_source/data/processed/starting_goalies_{date}.csv"}
        self.as_of: dict[str, str | None] = {"xg": None, "elo": None, "goalie": None}
        xg, elo, gl = d / "team_xg_2026-2027.csv", d / "team_elo_2026-2027.csv", d / f"starting_goalies_{date}.csv"
        for r in _rows(xg):
            try:
                self.teams[_canon(r["abbr"])] = {"xgf": float(r["xgf60"]), "xga": float(r["xga60"]), "games": float(r.get("games") or 0)}
            except (KeyError, TypeError, ValueError):
                continue
        if xg.exists():
            self.as_of["xg"] = _day(xg)
        for r in _rows(elo):
            try:
                self.teams.setdefault(_canon(r["abbr"]), {})["elo"] = float(r["elo"])
            except (KeyError, TypeError, ValueError):
                continue
        if elo.exists():
            self.as_of["elo"] = _day(elo)
        for r in _rows(gl):
            self.goalies[_canon(r.get("team"))] = r
        if gl.exists():
            self.as_of["goalie"] = _day(gl)
        full = [t for t in self.teams.values() if "xgf" in t and t.get("games", 0) >= 10]
        if len(full) >= 5:
            self.league = {"goals": sum(t["xgf"] for t in full) / len(full), "xgf_sd": _sd([t["xgf"] for t in full]), "xga_sd": _sd([t["xga"] for t in full]),
                           "net_sd": _sd([t["xgf"] - t["xga"] for t in full]), "elo_sd": _sd([t["elo"] for t in full if "elo" in t])}


def reason_for(ctx: Context, meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """`meta`: sport, ht, at, market (totals|spreads|h2h), side, line, phase. None for anything but NHL full-game pregame lines."""
    if str(meta.get("sport")) != "nhl" or str(meta.get("phase") or "pregame") != "pregame" or meta.get("market") not in ("totals", "spreads", "h2h"):
        return None
    th, ta = ctx.teams.get(_canon(meta.get("ht"))), ctx.teams.get(_canon(meta.get("at")))
    lg, side, market, line = ctx.league, str(meta.get("side")), str(meta.get("market")), meta.get("line")
    facts: list[dict] = []
    missing: list[dict] = list(MISSING)
    if not th or not ta or "xgf" not in th or "xgf" not in ta or not lg:
        missing.insert(0, {"what": "team ratings", "why": f"no usable expected-goals row for both teams in {ctx.files['xg']}"})
    else:
        fx, ax = ctx.files["xg"], ctx.as_of["xg"]
        at_line = f", for the {side} {line:g}" if market == "totals" and isinstance(line, (int, float)) else ""
        if market == "totals" and side in ("over", "under"):
            # goals expected in the game (both sides, per 60) against twice the league's per-team rate
            exp = (th["xgf"] + ta["xga"]) / 2 + (ta["xgf"] + th["xga"]) / 2
            diff = exp - 2 * lg["goals"]
            bar = max(GOALS_FLOOR, CLEAR_SD * (lg["xgf_sd"] ** 2 + lg["xga_sd"] ** 2) ** 0.5 / 2 ** 0.5)
            if abs(diff) >= bar:
                hi = diff > 0
                facts.append(_fact(f"Expected goals are {'high' if hi else 'low'}: these two attacks against these two defences work out to about {exp:.1f} goals a game between them, against {2 * lg['goals']:.1f} for a typical matchup{at_line}.",
                                   _dir("over" if hi else "under", side), "goals", fx, ax))
            else:
                facts.append(_fact(f"Expected goals are about average: {exp:.1f} a game between the two teams, against {2 * lg['goals']:.1f} for a typical matchup.", "neutral", "goals", fx, ax))
        elif market in ("spreads", "h2h") and side in ("home", "away"):
            gap = (th["xgf"] - th["xga"]) - (ta["xgf"] - ta["xga"])          # goals per 60 (about per game)
            stronger = "home" if gap > 0 else "away"
            name = meta["ht"] if stronger == "home" else meta["at"]
            elo_gap = (th["elo"] - ta["elo"]) if "elo" in th and "elo" in ta else None
            elo_agrees = elo_gap is not None and (elo_gap > 0) == (gap > 0) and abs(elo_gap) >= CLEAR_SD * (lg.get("elo_sd") or 0) / 2 ** 0.5
            if abs(gap) >= max(NET_FLOOR, STRENGTH_SD * lg["net_sd"]) and elo_agrees:
                phrase = (f"{name} is clearly stronger (expected-goal difference per 60: {meta['ht']} {th['xgf'] - th['xga']:+.2f}, {meta['at']} {ta['xgf'] - ta['xga']:+.2f}; "
                          f"Elo {meta['ht']} {th['elo']:.0f}, {meta['at']} {ta['elo']:.0f}; about {abs(gap):.1f} goals a game)")
                if market == "h2h":
                    facts.append(_fact(phrase + ".", _dir(stronger, side), "strength", fx, ax))
                elif isinstance(line, (int, float)):
                    cover = (abs(gap) if side == stronger else -abs(gap)) + line
                    if cover >= PUCK_CUSHION:
                        facts.append(_fact(phrase + f", which clears the {line:+g} on this side by about {cover:.1f} goals.", "for", "strength", fx, ax))
                    elif cover <= -PUCK_CUSHION:
                        facts.append(_fact(phrase + f", which falls short of the {line:+g} on this side by about {-cover:.1f} goals.", "against", "strength", fx, ax))
                    else:
                        facts.append(_fact(phrase + f", but that is within {PUCK_CUSHION:g} goal of the number ({line:+g} on this side), so it is context for the puck line.", "neutral", "strength", fx, ax))
            else:
                why = "the two reads (expected goals and Elo) do not both point clearly the same way" if abs(gap) >= max(NET_FLOOR, STRENGTH_SD * lg["net_sd"]) else "the teams are close in expected-goal difference"
                facts.append(_fact(f"No clear strength edge: {why} ({meta['ht']} {th['xgf'] - th['xga']:+.2f}, {meta['at']} {ta['xgf'] - ta['xga']:+.2f} per 60).", "neutral", "strength", fx, ax))
        for who, team in (("home", meta.get("ht")), ("away", meta.get("at"))):
            g = ctx.goalies.get(_canon(team))
            if g and g.get("goalie"):
                facts.append(_fact(f"Starting goalie, {who}: {g['goalie']} ({g.get('status') or 'status unknown'}).", "neutral", "goalie", ctx.files["goalie"], ctx.as_of["goalie"]))
    for_ = [x for x in facts if x["direction"] == "for"]
    against = [x for x in facts if x["direction"] == "against"]
    context = [x for x in facts if x["direction"] == "neutral"]
    if for_:
        text = " ".join(x["text"] for x in for_) + (" Against it: " + " ".join(x["text"] for x in against) if against else "")
    else:
        text = NO_REASON + (". Against it: " + " ".join(x["text"] for x in against) if against else "")
    return {"schema": SCHEMA, "real": bool(for_), "text": text, "for": for_, "against": against, "context": context, "missing": missing, "general": False,
            "phase": "pregame", "title": TITLE, "note": NOTE}


def lookup(ctx: Context):
    """f(rec) -> reason dict | None for a population record (cached per game, market, side and line)."""
    from syndicate.features.shared import signal_score_counts as ssc
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key

    cache: dict[tuple, dict | None] = {}

    def find(rec: Mapping[str, Any]) -> dict | None:
        if rec.get("sport") != "nhl" or ssc._kind(rec) != "game" or ssc._phase(rec) != "pregame":
            return None
        kp = parse_population_key(str(rec.get("k") or ""))
        if not kp or kp["market"] not in ("totals", "spreads", "h2h") or kp.get("segment", "full") not in ("full", "", None):
            return None
        key = (rec.get("ht"), rec.get("at"), kp["market"], kp["side"], kp["line"])
        if key not in cache:
            cache[key] = reason_for(ctx, {"sport": "nhl", "ht": rec.get("ht"), "at": rec.get("at"), "market": kp["market"], "side": kp["side"], "line": kp["line"], "phase": "pregame"})
        return cache[key]
    return find
