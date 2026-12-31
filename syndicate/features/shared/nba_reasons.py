"""NBA game-line reasons ("Why we're looking") from stored team files, under the same rules as `college_reasons`.

Display only: nothing here feeds a probability, a price, a stage or a bet. A reason is a set of FACTS that point at the picked side (`for`) or the other one
(`against`), each naming its file and as-of date. The price is never a reason, and our own projection is never the only one. Game lines only (totals, spreads,
moneyline, full game, pregame): the stored matchup-signal files (`matchup_signals.py`) cover player props, and the only supported one there (UNDER bias) is a
bet-type effect that applies to every under, so it is not a reason for a game.

SOURCE: `nba_source/data/processed/team_advanced_stats_2027_asof_<YYYYMMDD>.csv` (the newest file on or before the date): pace, offensive and defensive rating per
team, blended with last season (prior_games, current games). Teams join through the shared `team_aliases.canonical_team("nba", ...)` map.

A fact must be CLEAR to count, as for college: tempo and scoring are the two teams averaged against the league mean at one standard deviation of a matchup
(team sd / root 2); the strength gap needs 1.5 team-sds; for a spread the implied margin (gap x pace / 100) must beat the number by SPREAD_CUSHION points.
Rest and travel, injuries (two agreeing sources needed) and the referee crew are not stored here and are always listed as missing.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Mapping

from syndicate.features.shared.college_reasons import CLEAR_SD, SPREAD_CUSHION, STRENGTH_SD, _dir, _fact

SCHEMA = "sport_reason/1"
TITLE = "Why we're looking"
NOTE = "Facts about the game, not proof: they have not been tested as predictors of the result."
NO_REASON = "No sport reason stored"
MISSING = (
    {"what": "injuries", "why": "no NBA injury source stored for the funnel; two agreeing sources are needed before it counts"},
    {"what": "rest and travel", "why": "back-to-back and travel are not stored in the team file"},
    {"what": "referee crew", "why": "no referee source stored"},
)
TEMPO_FLOOR, SCORING_FLOOR, NET_FLOOR = 1.0, 1.5, 2.0   # possessions, points per 100 possessions, points per 100 possessions


def _canon(name: Any) -> str:
    from syndicate.features.shared.team_aliases import canonical_team

    return canonical_team("nba", str(name or "")) or "?" + re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _sd(vals: list[float]) -> float:
    if len(vals) < 5:
        return 0.0
    m = sum(vals) / len(vals)
    return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5


class Context:
    def __init__(self, root: Path | str, date: str) -> None:
        self.root, self.date = Path(root), date
        self.teams: dict[str, dict[str, float]] = {}
        self.league: dict[str, float] = {}
        self.file, self.as_of = None, None
        d = self.root / "nba_source" / "data" / "processed"
        want = date.replace("-", "")
        files = sorted(p for p in d.glob("team_advanced_stats_2027_asof_*.csv") if p.stem[-8:] <= want) if d.exists() else []
        if not files:
            return
        path = files[-1]
        self.file, self.as_of = f"nba_source/data/processed/{path.name}", f"{path.stem[-8:-4]}-{path.stem[-4:-2]}-{path.stem[-2:]}"
        try:
            with open(path, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    try:
                        t = {k: float(r[k]) for k in ("pace", "off_rtg", "def_rtg")}
                    except (KeyError, TypeError, ValueError):
                        continue
                    t["net"] = t["off_rtg"] - t["def_rtg"]
                    self.teams[_canon(r.get("team"))] = t
        except OSError:
            self.teams = {}
        if len(self.teams) >= 5:
            vs = list(self.teams.values())
            self.league = {"pace": sum(v["pace"] for v in vs) / len(vs), "pace_sd": _sd([v["pace"] for v in vs]),
                           "rtg": sum(v["off_rtg"] for v in vs) / len(vs), "off_sd": _sd([v["off_rtg"] for v in vs]), "def_sd": _sd([v["def_rtg"] for v in vs]),
                           "net_sd": _sd([v["net"] for v in vs])}


def reason_for(ctx: Context, meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """`meta`: sport, ht, at, market (totals|spreads|h2h), side, line, phase. None for anything but NBA full-game pregame lines."""
    if str(meta.get("sport")) != "nba" or str(meta.get("phase") or "pregame") != "pregame" or meta.get("market") not in ("totals", "spreads", "h2h"):
        return None
    th, ta = ctx.teams.get(_canon(meta.get("ht"))), ctx.teams.get(_canon(meta.get("at")))
    lg, side, market, line = ctx.league, str(meta.get("side")), str(meta.get("market")), meta.get("line")
    facts: list[dict] = []
    missing: list[dict] = list(MISSING)
    if not th or not ta or not lg:
        missing.insert(0, {"what": "team ratings", "why": f"no usable team row for both teams in {ctx.file or 'the NBA team file (none on or before this date)'}"})
    else:
        f, a = ctx.file, ctx.as_of
        at_line = f", for the {side} {line:g}" if market == "totals" and isinstance(line, (int, float)) else ""
        if market == "totals" and side in ("over", "under"):
            comb = (th["pace"] + ta["pace"]) / 2
            diff = comb - lg["pace"]
            bar = max(TEMPO_FLOOR, CLEAR_SD * lg["pace_sd"] / 2 ** 0.5)
            if abs(diff) >= bar:
                both = all((t["pace"] - lg["pace"]) * diff > 0 for t in (th, ta))
                facts.append(_fact(f"{'Both teams play' if both else 'Together the two teams play'} {'fast' if diff > 0 else 'slow'}: about {comb:.0f} possessions a game between them, against {lg['pace']:.0f} for a typical team{at_line}.",
                                   _dir("over" if diff > 0 else "under", side), "tempo", f, a))
            else:
                facts.append(_fact(f"Tempo is about average: {comb:.0f} possessions a game between the two teams, against {lg['pace']:.0f} for a typical team.", "neutral", "tempo", f, a))
            # points scored per 100 possessions: each team's offence against the other's defence, against the league's rating
            exp = (th["off_rtg"] + ta["def_rtg"]) / 2 + (ta["off_rtg"] + th["def_rtg"]) / 2
            sc = exp / 2 - lg["rtg"]
            sc_bar = max(SCORING_FLOOR, CLEAR_SD * (lg["off_sd"] ** 2 + lg["def_sd"] ** 2) ** 0.5 / 2 / 2 ** 0.5)
            if abs(sc) >= sc_bar:
                hi = sc > 0
                facts.append(_fact(f"Scoring: these two offences against these two defences work out to about {exp / 2:.0f} points per 100 possessions each, against {lg['rtg']:.0f} for a typical team ({'high' if hi else 'low'}-scoring matchup){at_line}.",
                                   _dir("over" if hi else "under", side), "scoring", f, a))
        elif market in ("spreads", "h2h") and side in ("home", "away"):
            gap = th["net"] - ta["net"]
            stronger = "home" if gap > 0 else "away"
            name = meta["ht"] if stronger == "home" else meta["at"]
            if abs(gap) >= max(NET_FLOOR, STRENGTH_SD * lg["net_sd"]):
                implied = abs(gap) * ((th["pace"] + ta["pace"]) / 2) / 100
                phrase = f"{name} is far stronger (net rating per 100 possessions: {meta['ht']} {th['net']:+.1f}, {meta['at']} {ta['net']:+.1f}; about {implied:.0f} points a game before home court)"
                if market == "h2h":
                    facts.append(_fact(phrase + ".", _dir(stronger, side), "strength", f, a))
                elif isinstance(line, (int, float)):
                    cover = (implied if side == stronger else -implied) + line
                    if cover >= SPREAD_CUSHION:
                        facts.append(_fact(phrase + f", which clears the {line:+g} on this side by about {cover:.0f} points.", "for", "strength", f, a))
                    elif cover <= -SPREAD_CUSHION:
                        facts.append(_fact(phrase + f", which falls short of the {line:+g} on this side by about {-cover:.0f} points.", "against", "strength", f, a))
                    else:
                        facts.append(_fact(phrase + f", but that is within {SPREAD_CUSHION:g} points of the number ({line:+g} on this side), so it is context for the spread.", "neutral", "strength", f, a))
            else:
                facts.append(_fact(f"The teams are close in strength (net rating {meta['ht']} {th['net']:+.1f}, {meta['at']} {ta['net']:+.1f}).", "neutral", "strength", f, a))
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
        if rec.get("sport") != "nba" or ssc._kind(rec) != "game" or ssc._phase(rec) != "pregame":
            return None
        kp = parse_population_key(str(rec.get("k") or ""))
        if not kp or kp["market"] not in ("totals", "spreads", "h2h") or kp.get("segment", "full") not in ("full", "", None):
            return None
        key = (rec.get("ht"), rec.get("at"), kp["market"], kp["side"], kp["line"])
        if key not in cache:
            cache[key] = reason_for(ctx, {"sport": "nba", "ht": rec.get("ht"), "at": rec.get("at"), "market": kp["market"], "side": kp["side"], "line": kp["line"], "phase": "pregame"})
        return cache[key]
    return find
