"""NFL game-line reasons ("Why we're looking") from the stored play-by-play team ratings, same rules and same output shape as the college, NBA and NHL ones.

Display only: nothing here feeds a probability, a price, a stage or a bet. Game lines only (totals, spread, moneyline; full game; pregame).

SOURCE: `nfl_source/smartsim2_ratings_<season>_wk<week>.json`, the team ratings the week's projections were built from (offense and defense per team, from this
season's plays through the previous week blended with last season; `rating_source` is per team and anything but `current_season_blend` / `current_season_rolling` is
refused as stale). `nfl_source/current_week.json` names the week; the newest ratings file at or before it is used. The file's `generated_at` is the as-of date.
Ratings are centred on the league (mean 0). Higher offense is better; higher defense is better. Their unit is not published, so NO fact here is turned into points:
strength and scoring are stated in standard deviations of the league's teams, and a SPREAD is never counted as a reason (a gap in team-sds does not say whether it beats a
number) -- it is shown as context with the gap, and the moneyline and totals carry the reasons.

Wording is a fan's: league ranks from these same ratings (1 = best of the 32 teams); the standard-deviation figures ride in each fact's `detail`.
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

from syndicate.features.shared.college_reasons import CLEAR_SD, STRENGTH_SD, _dir, _fact, compose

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


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _nick(name: Any) -> str:
    """'Dallas Cowboys' -> 'Cowboys'; the team's own name for a fan, falling back to what we were given."""
    parts = str(name or "").split()
    return parts[-1] if parts else "home team"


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
        self.ranks: dict[str, dict[str, int]] = {}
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
            ranked = lambda key: {t: i + 1 for i, (t, _v) in enumerate(sorted(self.teams.items(), key=lambda kv: -key(kv[1])))}   # 1 = best
            self.ranks = {"off": ranked(lambda v: v["off"]), "def": ranked(lambda v: v["def"]), "net": ranked(lambda v: v["off"] + v["def"])}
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
        H, A = _nick(meta.get("ht")), _nick(meta.get("at"))
        rk = ctx.ranks
        hk, ak = _canon(meta.get("ht")), _canon(meta.get("at"))
        if market == "totals" and side in ("over", "under"):
            score = (th["off"] - ta["def"]) + (ta["off"] - th["def"])      # both offences against the other's defence, league = 0
            bar = CLEAR_SD * lg["score_sd"] * 2 ** 0.5                       # one matchup sd: two teams' (offence - defence) terms added
            z = score / (lg["score_sd"] * 2 ** 0.5) if lg["score_sd"] else 0.0
            words = (f"The {H}' offense ranks {_ord(rk['off'][hk])} and faces the {_ord(rk['def'][ak])}-ranked defense; the {A}' offense ranks {_ord(rk['off'][ak])} "
                     f"against the {_ord(rk['def'][hk])}-ranked defense")
            detail = {"matchup_sds_from_typical": round(z, 2), "ranks": {"home_off": rk["off"][hk], "home_def": rk["def"][hk], "away_off": rk["off"][ak], "away_def": rk["def"][ak]}}
            if abs(score) >= bar:
                hi = score > 0
                facts.append(_fact(f"{words}. Points to a {'high' if hi else 'low'}-scoring game.", _dir("over" if hi else "under", side), "scoring", f, a, detail=detail))
            else:
                facts.append(_fact(f"{words}. About an average scoring matchup.", "neutral", "scoring", f, a, detail=detail))
        elif market in ("spreads", "h2h") and side in ("home", "away"):
            nh, na = th["off"] + th["def"], ta["off"] + ta["def"]
            gap = nh - na
            z = abs(gap) / lg["net_sd"] if lg["net_sd"] else 0.0
            stronger = "home" if gap > 0 else "away"
            sk, wk = (hk, ak) if stronger == "home" else (ak, hk)
            sn, wn = (H, A) if stronger == "home" else (A, H)
            words = (f"The {sn} rank {_ord(rk['net'][sk])} in net rating (offense {_ord(rk['off'][sk])}, defense {_ord(rk['def'][sk])}) against the {wn}' {_ord(rk['net'][wk])} "
                     f"(offense {_ord(rk['off'][wk])}, defense {_ord(rk['def'][wk])})")
            detail = {"net_rating_gap_team_sds": round(z, 2), "ranks_net": {"home": rk["net"][hk], "away": rk["net"][ak]}}
            if z >= STRENGTH_SD:
                if market == "h2h":
                    facts.append(_fact(f"{words}. Far stronger.", _dir(stronger, side), "strength", f, a, detail=detail))
                else:
                    facts.append(_fact(f"{words}. Far stronger, but our ratings carry no points scale, so this does not say whether they beat the spread: context only.", "neutral", "strength", f, a, detail=detail))
            else:
                facts.append(_fact(f"{words}. Close in net rating.", "neutral", "strength", f, a, detail=detail))
        for team, who in ((meta.get("ht"), "home"), (meta.get("at"), "away")):
            t = ctx.qb.get(_canon(team)) or {}
            ann, usual = (t.get("announced") or {}).get("name"), (t.get("usual") or {}).get("name")
            if ann and usual and t.get("flag"):
                facts.append(_fact(f"Quarterback, {who}: {ann} is announced; the usual starter is {usual}. The ratings above are the whole team's, not the quarterback's.", "neutral", "qb", ctx.qb_file, ctx.qb_as_of))
    return compose(facts, missing, meta, "pregame", no_reason=NO_REASON, title=TITLE, note=NOTE, schema=SCHEMA)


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
