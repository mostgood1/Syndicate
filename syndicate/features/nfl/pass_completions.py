"""NFL pass-completions prop inputs (lane football-model-rungs, coordinator relay 2026-12-06: "build the NFL
pass-completions prop model ... default-off, with anchored rungs like the others").

No book on the OddsAPI feed quotes completions, so the board has no main row to anchor to. Kalshi (KXNFLPASSCOMP)
and Polymarket (`pcmp`) list them. The model is the vetted PASSING ATTEMPTS model times the QB's completion rate:

    completions | attempts ~ Binomial(attempts, cp)
    mean = cp * A                     var = A * cp * (1 - cp) + cp^2 * sd_A^2

`A` / `sd_A` are the attempts mean (anchored to the attempts main line's fair on the board) and spread. `cp` is the
QB's official completion rate over real play-by-play BEFORE the week, regressed toward the league rate with
`PRIOR_ATTEMPTS` attempts of weight (prior season appended when the current one is thin).

The per-QB `cp` lives in a small artifact this module reads (`TABLE_NAME_FMT`), written on the fleet by
`scripts/build_nfl_pass_completion_inputs.py`, so the board never reads play-by-play.
"""
from __future__ import annotations

import json
import math
from typing import Any, Iterable, Mapping

TABLE_NAME_FMT = "nfl_pass_completion_inputs_{season}_wk{week}.json"
PRIOR_ATTEMPTS = 150.0
MIN_OWN_ATTEMPTS = 40


def is_official_attempt(play: Mapping[str, Any], pid: str) -> bool:
    """The same OFFICIAL attempt rule as `player_stats._STAT_EXTRACTORS["passing_attempts"]` (no sacks, no 2-pt)."""
    return (play.get("passer_player_id") == pid and play.get("pass_attempt") == "1" and play.get("sack") != "1"
            and play.get("two_point_attempt") != "1")


def completion_counts(plays: Iterable[Mapping[str, Any]], pid: str, *, before_week: int | None = None) -> tuple[int, int]:
    """(completions, attempts) for one passer, official attempts only."""
    comp = att = 0
    for play in plays:
        if before_week is not None and int(play.get("week") or 0) >= before_week:
            continue
        if is_official_attempt(play, pid):
            att += 1
            if play.get("complete_pass") == "1":
                comp += 1
    return comp, att


def league_completion_rate(plays: Iterable[Mapping[str, Any]], *, before_week: int | None = None) -> float | None:
    comp = att = 0
    for play in plays:
        if before_week is not None and int(play.get("week") or 0) >= before_week:
            continue
        if (play.get("pass_attempt") == "1" and play.get("sack") != "1" and play.get("two_point_attempt") != "1"
                and play.get("passer_player_id")):
            att += 1
            comp += play.get("complete_pass") == "1"
    return comp / att if att else None


def regressed_rate(comp: int, att: int, league: float, prior: float = PRIOR_ATTEMPTS) -> float:
    return (comp + prior * league) / (att + prior)


def completion_distribution(att_mean: float, att_sd: float | None, cp: float) -> tuple[float, float]:
    """(mean, sd) of completions given an attempts (mean, sd) and a completion rate."""
    sd_a = float(att_sd) if att_sd and att_sd > 0 else 0.0
    var = att_mean * cp * (1.0 - cp) + (cp * sd_a) ** 2
    return cp * att_mean, math.sqrt(max(var, 1e-9))


def p_over(mean: float, sd: float, line: float) -> float:
    """P(completions > line) for a half-point line, normal approximation."""
    from statistics import NormalDist

    return 1.0 - NormalDist(mean, sd).cdf(line)


def name_key(name: Any) -> str:
    return " ".join(str(name or "").replace(".", " ").split()).casefold()


_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def load_table(season: Any = None, week: Any = None) -> dict[str, Any] | None:
    """The newest table on disk (or the named season/week), cached on mtime; None when absent."""
    from syndicate.features.nfl.sources import nfl_artifact_output_root

    root = nfl_artifact_output_root()
    if season is not None and week is not None:
        paths = [root / TABLE_NAME_FMT.format(season=int(season), week=int(week))]
    else:
        paths = sorted(root.glob("nfl_pass_completion_inputs_*_wk*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in paths:
        try:
            mtime = path.stat().st_mtime
        except OSError:
            continue
        hit = _CACHE.get(str(path))
        if hit and hit[0] == mtime:
            return hit[1]
        try:
            table = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        _CACHE[str(path)] = (mtime, table)
        return table
    return None
