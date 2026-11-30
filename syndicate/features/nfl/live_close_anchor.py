"""NFL LIVE CLOSE ANCHOR: the live win probability anchored to the closing spread and moved by in-game yards per play.

`[2026-11-29, lane nfl-closegame-study, todo #879, user "Proceed with the option" (build it switched off on a branch)]`
Findings: `.syndicate/findings_2026-11-30_nfl_closegame_study.md` (candidate C5).

ABSENT IS OFF. `SYNDICATE_NFL_LIVE_CLOSE_ANCHOR`:
- absent, `off`, or any value not listed below: nothing here runs, and the snapshot is byte-identical to today's.
- `shadow`: the anchored number is computed and published BESIDE the game (`closeAnchor` on the game entry, a tally in
  `coverage.close_anchor`); every lane, refusal and price is exactly today's. Costs a kickoff re-sim per game and one
  quote-log read per ten minutes on refresh-worker; prices nothing.
- `on` (also 1 / true / yes): the anchored number IS the lane's `modelHomeWinProb`, INCLUDING inside
  `UNINFORMATIVE_BAND`, where today's lane refuses. That is a BETTING CHANGE: it loads only in a betting-change window,
  with the user's explicit yes, and only after the blind Phase B grade (#879) passes. Phase A could not pass it.

--------------------------------------------------------------------------
WHAT IS COMPUTED (frozen at the Phase A fit; do NOT refit without a new pre-registration)
--------------------------------------------------------------------------
    r   = share of regulation still to play            ((4 - period) x 900 + clock) / 3600
    M   = closing consensus home margin                each book's last full-game home spread before commence, median
    E0  = the engine's own mean home margin at kickoff same ratings, sims and event seeds, once per game per process
    ypp = home - away yards per play so far            ESPN summary `totalYards / totalOffensivePlays` per team
    mu, s = mean and sd of the live re-sim's final home margins (the 120 draws it already ran)

    P(home) = Phi( (mu + (M + W x ypp x (1 - r) - E0) x r) / (K x s) )        K = 1.25, W = 6.0

At kickoff that is the market's margin; the shift shrinks as the clock runs; yards per play moves the strength the
anchor assumes, by as much as the game so far has shown. The normal replaces the 120-draw histogram's Monte Carlo noise
(candidate C3's gain). Measured on weeks 5-12 (development only): inside 0.35-0.65 Brier dB vs the in-play market
+0.0010 (se 0.0106), against +0.0200 for the plain anchor and +0.0326 for today's engine.

--------------------------------------------------------------------------
WHAT IT REFUSES (and then the lane is exactly today's, band guard included)
--------------------------------------------------------------------------
- `q4_switch_off` (mode `on` only): r < 0.25, the fourth quarter, unless `SYNDICATE_NFL_LIVE_CLOSE_ANCHOR_Q4=on`.
  Shadow computes it everywhere. Phase A2 (in-quarter states, weeks 5-12, C5 frozen, no refit) found Q4 no worse:
  in band +0.0035 (se 0.0160) vs the market and -0.0277 (se 0.0132) vs today's engine; Phase B decides Q4 on its own.
- `no_closing_spread`, `no_yards_per_play`, `no_kickoff_margin`, `kickoff_margin_pending` (at most
  `MAX_KICKOFF_SIMS_PER_TICK` kickoff re-sims a tick, #241), `no_distribution`, `no_event_id`.

WHAT IT LEAVES ALONE: totals, spreads, the margin means (`projection`), the draws, and every refusal that is not the band.
`price_moneyline` still smooths the published number once more (Agresti-Coull over `simsRun`); the study found that
second smoothing costs nothing (S1), so it is left as it is.
"""

from __future__ import annotations

import json
import math
import os
import time
from datetime import date, timedelta
from typing import Any, Callable, Iterable, Mapping, Optional

SWITCH_ENV = "SYNDICATE_NFL_LIVE_CLOSE_ANCHOR"
Q4_SWITCH_ENV = "SYNDICATE_NFL_LIVE_CLOSE_ANCHOR_Q4"
_ON = frozenset({"1", "true", "on", "yes"})
_SHADOW = frozenset({"shadow"})

#: Frozen at the Phase A all-weeks fit (prereg `C:\\tmp\\nfl_closegame\\prereg.md`). Changing either needs a new grade.
K_DISPERSION = 1.25
W_YPP_POINTS = 6.0
#: Below this share left (the fourth quarter) `on` serves only with the Q4 switch; see `q4_enabled`.
MIN_REMAINING_SHARE = 0.25
MAX_KICKOFF_SIMS_PER_TICK = 4
_QUOTES_TTL_S = 600.0
_ENGINE_ENV_PREFIX = "SYNDICATE_NFL_LIVE_"
SOURCE = "book_quotes_close+live_kickoff_resim+espn_yards_per_play"

_QUOTE_SOURCES: dict[str, tuple[float, Any]] = {}
_CLOSE_CACHE: dict[tuple, tuple[float, int]] = {}
_E0_CACHE: dict[tuple, float] = {}


def q4_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    """`SYNDICATE_NFL_LIVE_CLOSE_ANCHOR_Q4=on` lets `on` serve the fourth quarter too. Absent = refused: Phase B
    decides Q1-Q3 and Q4 as separate segments (prereg amendment A2)."""
    raw = str((env if env is not None else os.environ).get(Q4_SWITCH_ENV, "") or "").strip().lower()
    return raw in _ON


def mode(env: Optional[Mapping[str, str]] = None) -> str:
    """`off` | `shadow` | `on`. Anything unrecognised is `off`: an unknown value must not reach the priced branch."""
    raw = str((env if env is not None else os.environ).get(SWITCH_ENV, "") or "").strip().lower()
    if raw in _ON:
        return "on"
    if raw in _SHADOW:
        return "shadow"
    return "off"


# --------------------------------------------------------------------------
# THE MATH
# --------------------------------------------------------------------------

def remaining_share(period: Any, clock_seconds: Any) -> float:
    try:
        p, c = int(period), float(clock_seconds)
    except (TypeError, ValueError):
        return 0.0
    if p > 4:
        return 0.0
    return max(0.0, min(1.0, ((4 - p) * 900 + max(0.0, min(900.0, c))) / 3600.0))


def _phi(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def margin_moments(dist: Mapping[Any, Any]) -> Optional[tuple[float, float]]:
    n = sum(int(c) for c in dist.values())
    if n <= 0:
        return None
    mu = sum(int(k) * int(c) for k, c in dist.items()) / n
    var = sum(int(c) * (int(k) - mu) ** 2 for k, c in dist.items()) / n
    return mu, math.sqrt(var)


def anchored_win_prob(*, mu: float, sd: float, market_margin: float, kickoff_margin: float, ypp_diff: float,
                      remaining: float, k: float = K_DISPERSION, w: float = W_YPP_POINTS) -> float:
    """Candidate C5 exactly as graded (`C:\\tmp\\nfl_closegame\\phase_a.py` `c34`)."""
    strength = float(market_margin) + float(w) * float(ypp_diff) * (1.0 - float(remaining))
    centre = float(mu) + (strength - float(kickoff_margin)) * float(remaining)
    spread = float(k) * float(sd)
    if spread <= 0.0:
        return 1.0 if centre > 0 else (0.0 if centre < 0 else 0.5)
    return _phi(centre / spread)


# --------------------------------------------------------------------------
# THE THREE INPUTS
# --------------------------------------------------------------------------

def _stat(stats: Any, name: str) -> Optional[float]:
    for row in stats or ():
        if isinstance(row, Mapping) and row.get("name") == name:
            try:
                return float(str(row.get("displayValue")).replace(",", ""))
            except (TypeError, ValueError):
                return None
    return None


def yards_per_play_diff(summary: Any) -> Optional[tuple[float, int]]:
    """(home - away yards per play, total offensive plays) from an ESPN summary's `boxscore.teams`, or None.

    Computed as `totalYards / totalOffensivePlays` per team (ESPN's own `yardsPerPlay` is rounded to 0.1). A side with
    no offensive play yet makes the whole read None: zero plays is not zero yards per play."""
    teams = ((summary or {}).get("boxscore") or {}).get("teams") if isinstance(summary, Mapping) else None
    sides: dict[str, float] = {}
    plays_total = 0
    for team in teams or ():
        if not isinstance(team, Mapping):
            continue
        side = str(team.get("homeAway") or "").strip().lower()
        yards = _stat(team.get("statistics"), "totalYards")
        plays = _stat(team.get("statistics"), "totalOffensivePlays")
        if side not in ("home", "away") or yards is None or not plays:
            return None
        sides[side] = yards / plays
        plays_total += int(plays)
    if set(sides) != {"home", "away"}:
        return None
    return sides["home"] - sides["away"], plays_total


def anchor_dates(date_str: str) -> list[str]:
    """The tick's UTC date, then the day before: shards are named by the Central kickoff date, which is never later."""
    text = str(date_str or "")[:10]
    try:
        d = date.fromisoformat(text)
    except ValueError:
        return [text] if text else []
    return [d.isoformat(), (d - timedelta(days=1)).isoformat()]


def _prefiltered_spread_rows(sport: str, date_str: str) -> Iterable[Mapping[str, Any]]:
    """Only full-game home spread rows, filtered on the raw line BEFORE parsing. A Sunday NFL shard is ~185 MB and
    holds ~55k spread rows among ~10x as many others; parsing all of it every ten minutes is a cost #241 forbids."""
    from syndicate.features.shared.odds_book_quotes import _open_book_quotes_text, resolve_book_quotes_path

    path = resolve_book_quotes_path(sport, date_str)
    if not path.is_file():
        return []
    out = []
    with _open_book_quotes_text(path) as handle:
        for line in handle:
            if '"spreads"' not in line or '"home"' not in line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, Mapping):
                out.append(row)
    return out


def _quote_map(date_str: str, clock: Callable[[], float] = time.monotonic,
               rows_for: Optional[Callable[[str], Iterable[Mapping[str, Any]]]] = None) -> Mapping[Any, Any]:
    hit = _QUOTE_SOURCES.get(str(date_str))
    if hit is not None and clock() - hit[0] < _QUOTES_TTL_S:
        return hit[1]
    from syndicate.features.ncaab.live_resim import home_spread_quotes

    try:
        rows = (rows_for or (lambda d: _prefiltered_spread_rows("nfl", d)))(str(date_str))
        quotes = home_spread_quotes("nfl", str(date_str), rows=rows)
    except Exception:  # noqa: BLE001 -- an unreadable log is "no closing spread", named by the caller
        quotes = {}
    _QUOTE_SOURCES[str(date_str)] = (clock(), quotes)
    return quotes


def closing_home_margin_for(dates: Iterable[str], home: str, away: str, *,
                            rows_for: Optional[Callable[[str], Iterable[Mapping[str, Any]]]] = None,
                            now: Any = None) -> Optional[tuple[float, int]]:
    """(closing consensus home margin, books) for the game, or None. Cached for good once every quote it used is
    before a commence that has passed: a close cannot change after kickoff."""
    from datetime import datetime, timezone

    from syndicate.features.ncaab.live_resim import _join_key, closing_home_margin

    h, a = _join_key("nfl", home), _join_key("nfl", away)
    cache_key = (h, a, tuple(dates))
    if cache_key in _CLOSE_CACHE:
        return _CLOSE_CACHE[cache_key]
    current = now or datetime.now(timezone.utc)
    for d in dates:
        quotes = _quote_map(str(d), rows_for=rows_for)
        for key, flip in (((h, a), False), ((a, h), True)):
            rows = quotes.get(key) or ()
            close = closing_home_margin(rows, tip=None)
            if close is None:
                continue
            margin = -float(close[0]) if flip else float(close[0])
            commences = [c for _s, _b, _l, c in rows if c is not None]
            if commences and max(commences) <= current:
                _CLOSE_CACHE[cache_key] = (margin, int(close[1]))
            return margin, int(close[1])
    return None


def engine_key() -> tuple:
    """Every NFL live-engine setting in the process environment (this switch excluded), so a cached E0 always comes
    from the same engine as the lane's draws."""
    return tuple(sorted((k, str(v)) for k, v in os.environ.items()
                        if k.startswith(_ENGINE_ENV_PREFIX) and k != SWITCH_ENV))


# --------------------------------------------------------------------------
# THE TICK'S CALL (one per game, inside `build_live_lens_snapshot`'s loop)
# --------------------------------------------------------------------------

class TickContext:
    """Per-tick state: the mode, the kickoff sims this tick has spent, the ESPN summaries already fetched, a tally."""

    def __init__(self, *, mode_: str, date_str: str, summaries: Optional[Mapping[str, Any]] = None,
                 max_kickoff_sims: int = MAX_KICKOFF_SIMS_PER_TICK, fetch_summary: Any = None,
                 rows_for: Optional[Callable[[str], Iterable[Mapping[str, Any]]]] = None) -> None:
        self.mode = mode_
        self.date_str = str(date_str or "")
        self.summaries = dict(summaries or {})
        self.max_kickoff_sims = int(max_kickoff_sims)
        self.kickoff_sims = 0
        self.fetch_summary = fetch_summary
        self.rows_for = rows_for
        self.tally: dict[str, int] = {}

    def count(self, key: str) -> None:
        self.tally[key] = self.tally.get(key, 0) + 1

    def summary_for(self, event_id: str) -> Any:
        if event_id in self.summaries:
            return self.summaries[event_id]
        fetch = self.fetch_summary
        if fetch is None:
            from syndicate.features.nfl.live_player_box import _fetch_summary as fetch
        try:
            summary = fetch(event_id)
        except Exception:  # noqa: BLE001
            summary = None
        self.summaries[event_id] = summary
        return summary

    def coverage(self) -> dict[str, Any]:
        return {"mode": self.mode, "kickoff_sims": self.kickoff_sims, **dict(sorted(self.tally.items()))}


def _refuse(ctx: TickContext, reason: str, block: dict[str, Any]) -> dict[str, Any]:
    ctx.count(f"refused:{reason}")
    block["refusal"] = reason
    return block


def resolve(result: Any, *, state: Any, home_name: str, away_name: str, ratings: tuple[float, float, float, float],
            sims: int, ctx: TickContext, env: Optional[Mapping[str, str]] = None) -> tuple[Any, Optional[dict[str, Any]]]:
    """-> (the result the lane is built from, the game's `closeAnchor` block or None).

    `result` came from `resim_live_game(..., band_guard=False)`. When that run fell inside the band its dict carries
    `_band_refusal`, the exact refusal the guard would have returned: it is popped here and returned unless the mode is
    `on` AND the anchor applied. So `shadow` (and any refused anchor) leaves every lane exactly today's."""
    from syndicate.features.nfl import live_resim as lr

    if not isinstance(result, dict):
        return result, None
    band_refusal = result.pop("_band_refusal", None)
    block: dict[str, Any] = {"mode": ctx.mode, "source": SOURCE,
                             "engineHomeWinProb": result.get("model_home_win_prob"),
                             "insideUninformativeBand": band_refusal is not None}

    def fallback() -> Any:
        return band_refusal if band_refusal is not None else result

    r = remaining_share(getattr(state, "period", None), getattr(state, "clock_seconds", None))
    block["remainingShare"] = round(r, 4)
    late = r < MIN_REMAINING_SHARE
    moments = margin_moments(result.get("margin_dist") or {})
    if moments is None:
        return fallback(), _refuse(ctx, "no_distribution", block)
    event_id = str(getattr(state, "event_id", "") or "").strip()
    if not event_id:
        return fallback(), _refuse(ctx, "no_event_id", block)
    close = closing_home_margin_for(anchor_dates(ctx.date_str), home_name, away_name, rows_for=ctx.rows_for)
    if close is None:
        return fallback(), _refuse(ctx, "no_closing_spread", block)
    ypp = yards_per_play_diff(ctx.summary_for(event_id))
    if ypp is None:
        return fallback(), _refuse(ctx, "no_yards_per_play", block)

    ho, hd, ao, ad = (float(x) for x in ratings)
    cache_key = (event_id, state.home_team, state.away_team, int(sims), ho, hd, ao, ad, engine_key())
    e0 = _E0_CACHE.get(cache_key)
    if e0 is None:
        if ctx.kickoff_sims >= ctx.max_kickoff_sims:
            return fallback(), _refuse(ctx, "kickoff_margin_pending", block)
        ctx.kickoff_sims += 1
        kick = lr.NflLiveGameState(away_team=state.away_team, home_team=state.home_team, period=1, clock_seconds=900,
                                   home_score=0, away_score=0, possession_owner=None, event_id=event_id)
        try:
            kr = lr.resim_live_game(kick, home_offense=ho, home_defense=hd, away_offense=ao, away_defense=ad,
                                    sims=int(sims), env=env, band_guard=False)
        except Exception:  # noqa: BLE001 -- a failed kickoff sim is named, never a crash of the tick
            kr = None
        if isinstance(kr, dict):
            kr.pop("_band_refusal", None)
            km = margin_moments(kr.get("margin_dist") or {})
            if km is not None and math.isfinite(km[0]):
                e0 = float(km[0])
                _E0_CACHE[cache_key] = e0
        if e0 is None:
            return fallback(), _refuse(ctx, "no_kickoff_margin", block)

    mu, sd = moments
    p = anchored_win_prob(mu=mu, sd=sd, market_margin=close[0], kickoff_margin=e0, ypp_diff=ypp[0], remaining=r)
    block.update({"anchoredHomeWinProb": round(p, 6), "marketHomeMargin": round(close[0], 2), "books": close[1],
                  "kickoffHomeMargin": round(e0, 3), "yardsPerPlayDiff": round(ypp[0], 4), "offensivePlays": ypp[1],
                  "engineMarginMean": round(mu, 4), "engineMarginSd": round(sd, 4),
                  "k": K_DISPERSION, "w": W_YPP_POINTS})
    ctx.count("anchored")
    if ctx.mode != "on":
        return fallback(), block
    if late and not q4_enabled(env):
        # Computed and recorded (shadow evidence), not served: the fourth quarter is its own Phase B segment.
        return fallback(), _refuse(ctx, "q4_switch_off", block)
    published = dict(result)
    published["engine_model_home_win_prob"] = result.get("model_home_win_prob")
    published["model_home_win_prob"] = round(p, 6)
    published["point_estimator"] = "close_anchor_c5"
    published["close_anchor"] = block
    ctx.count("published")
    return published, block
