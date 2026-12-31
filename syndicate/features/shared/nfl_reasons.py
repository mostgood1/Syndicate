"""NFL game-line reasons ("Why we're looking") from the stored play-by-play team ratings, same rules and same output shape as the college, NBA and NHL ones.

Display only: nothing here feeds a probability, a price, a stage or a bet. Game lines only (totals, spread, moneyline; full game; pregame).

SOURCE: `nfl_source/smartsim2_ratings_<season>_wk<week>.json`, the team ratings the week's projections were built from (offense and defense per team, from this
season's plays through the previous week blended with last season; `rating_source` is per team and anything but `current_season_blend` / `current_season_rolling` is
refused as stale). `nfl_source/current_week.json` names the week; the newest ratings file at or before it is used. The file's `generated_at` is the as-of date.
Ratings are centred on the league (mean 0). Higher offense is better; higher defense is better. Their unit is not published, so NO fact here is turned into points:
strength and scoring are stated in standard deviations of the league's teams, and a SPREAD is never counted as a reason (a gap in team-sds does not say whether it beats a
number) -- it is shown as context with the gap, and the moneyline and totals carry the reasons.

A fact must be CLEAR: strength = the two teams' (offense + defense) gap at 1.5 team-sds of that sum; scoring = the matchup's offence-minus-defence sum at one matchup
standard deviation. The announced starting QB (qb_status) is shown as context only when it differs from the team's usual starter. WEATHER, roof and surface are not stored
(the schedule carries none), who is OUT is not stored (injuries need two agreeing sources), and rest, travel and referees are not stored: all always listed as missing,
because our own ratings cannot see the players who are out.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping

from syndicate.features.shared.college_reasons import CLEAR_SD, STRENGTH_SD, _dir, _fact

SCHEMA = "sport_reason/1"
TITLE = "Why we're looking"
NOTE = "Facts about the game, not proof: they have not been tested as predictors of the result."
NO_REASON = "No sport reason stored"
FRESH = ("current_season_blend", "current_season_rolling")
MISSING = (
    {"what": "who is out", "why": "no NFL injury source stored for the funnel; two agreeing sources are needed, and our ratings cannot see the players who are out"},
    {"what": "weather, roof and surface", "why": "no forecast is stored with a time (schedule_*.csv carries none)"},
    {"what": "rest, travel and referee crew", "why": "not stored"},
)


def _canon(name: Any) -> str:
    from syndicate.features.shared.team_aliases import canonical_team

    return canonical_team("nfl", str(name or "")) or "?" + re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def _sd(vals: list[float]) -> float:
    if len(vals) < 5:
        return 0.0
    m = sum(vals) / len(vals)
    return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


class Context:
    def __init__(self, root: Path | str, date: str) -> None:
        self.root, self.date = Path(root), date
        self.teams: dict[str, dict[str, float]] = {}
        self.league: dict[str, float] = {}
        self.file, self.as_of, self.qb_file, self.qb_as_of = None, None, None, None
        self.qb: dict[str, dict] = {}
        d = self.root / "nfl_source"
        cw = _read(d / "current_week.json") or {}
        try:
            season, week = int(cw["season"]), int(cw["week"])
        except (KeyError, TypeError, ValueError):
            return
        for wk in range(week, 0, -1):
            doc = _read(d / f"smartsim2_ratings_{season}_wk{wk}.json")
            if isinstance(doc, dict) and isinstance(doc.get("teams"), dict):
                self.file, self.as_of = f"nfl_source/smartsim2_ratings_{season}_wk{wk}.json", str(doc.get("generated_at") or "")[:10]
                for team, r in doc["teams"].items():
                    if isinstance(r, dict) and r.get("rating_source") in FRESH:
                        try:
                            self.teams[_canon(team)] = {"off": float(r["offense"]), "def": float(r["defense"])}
                        except (KeyError, TypeError, ValueError):
                            continue
                break
        if len(self.teams) >= 10:
            vs = list(self.teams.values())
            self.league = {"net_sd": _sd([v["off"] + v["def"] for v in vs]), "score_sd": _sd([v["off"] - v["def"] for v in vs])}
        qbs = sorted(d.glob("qb_status_*.json"))
        doc = _read(qbs[-1]) if qbs else None
        caps = (doc or {}).get("captures") or []
        if caps and isinstance(caps[-1].get("teams"), dict):
            for team, t in caps[-1]["teams"].items():
                self.qb[_canon(team)] = t
            self.qb_file, self.qb_as_of = f"nfl_source/{qbs[-1].name}", str(caps[-1].get("captured_at") or "")[:10]


def reason_for(ctx: Context, meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """`meta`: sport, ht, at, market (totals|spreads|h2h), side, line, phase. None for anything but NFL full-game pregame lines."""
    if str(meta.get("sport")) != "nfl" or str(meta.get("phase") or "pregame") != "pregame" or meta.get("market") not in ("totals", "spreads", "h2h"):
        return None
    th, ta = ctx.teams.get(_canon(meta.get("ht"))), ctx.teams.get(_canon(meta.get("at")))
    lg, side, market, line = ctx.league, str(meta.get("side")), str(meta.get("market")), meta.get("line")
    facts: list[dict] = []
    missing: list[dict] = list(MISSING)
    if not th or not ta or not lg:
        missing.insert(0, {"what": "team ratings", "why": f"no current-season rating for both teams in {ctx.file or 'the NFL ratings file (none found)'}"})
    else:
        f, a = ctx.file, ctx.as_of
        if market == "totals" and side in ("over", "under"):
            score = (th["off"] - ta["def"]) + (ta["off"] - th["def"])      # both offences against the other's defence, league = 0
            bar = CLEAR_SD * lg["score_sd"] * 2 ** 0.5                       # one matchup sd: two teams' (offence - defence) terms added
            z = score / (lg["score_sd"] * 2 ** 0.5) if lg["score_sd"] else 0.0
            at_line = f", for the {side} {line:g}" if isinstance(line, (int, float)) else ""
            if abs(score) >= bar:
                hi = score > 0
                facts.append(_fact(f"Scoring: these two offences against these two defences rate {abs(z):.1f} standard deviations {'above' if hi else 'below'} a typical matchup (play-by-play ratings through last week){at_line}.",
                                   _dir("over" if hi else "under", side), "scoring", f, a))
            else:
                facts.append(_fact("Scoring is about average for the matchup on the play-by-play ratings.", "neutral", "scoring", f, a))
        elif market in ("spreads", "h2h") and side in ("home", "away"):
            nh, na = th["off"] + th["def"], ta["off"] + ta["def"]
            gap = nh - na
            z = abs(gap) / lg["net_sd"] if lg["net_sd"] else 0.0
            stronger = "home" if gap > 0 else "away"
            name = meta["ht"] if stronger == "home" else meta["at"]
            if z >= STRENGTH_SD:
                phrase = f"{name} is far stronger on the play-by-play ratings through last week: {z:.1f} team standard deviations apart in net rating (offence plus defence)"
                if market == "h2h":
                    facts.append(_fact(phrase + ".", _dir(stronger, side), "strength", f, a))
                else:
                    facts.append(_fact(phrase + ", which does not by itself say whether it beats the spread (our ratings carry no points scale), so it is context here.", "neutral", "strength", f, a))
            else:
                facts.append(_fact(f"The teams are close in net rating ({z:.1f} team standard deviations apart).", "neutral", "strength", f, a))
        for team, who in ((meta.get("ht"), "home"), (meta.get("at"), "away")):
            t = ctx.qb.get(_canon(team)) or {}
            ann, usual = (t.get("announced") or {}).get("name"), (t.get("usual") or {}).get("name")
            if ann and usual and t.get("flag"):
                facts.append(_fact(f"Quarterback, {who}: {ann} is announced; the usual starter is {usual}. The ratings above are the whole team's, not the quarterback's.", "neutral", "qb", ctx.qb_file, ctx.qb_as_of))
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
        if rec.get("sport") != "nfl" or ssc._kind(rec) != "game" or ssc._phase(rec) != "pregame":
            return None
        kp = parse_population_key(str(rec.get("k") or ""))
        if not kp or kp["market"] not in ("totals", "spreads", "h2h") or kp.get("segment", "full") not in ("full", "", None):
            return None
        key = (rec.get("ht"), rec.get("at"), kp["market"], kp["side"], kp["line"])
        if key not in cache:
            cache[key] = reason_for(ctx, {"sport": "nfl", "ht": rec.get("ht"), "at": rec.get("at"), "market": kp["market"], "side": kp["side"], "line": kp["line"], "phase": "pregame"})
        return cache[key]
    return find
