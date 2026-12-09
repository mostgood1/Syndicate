"""Display-only projections for the UEFA club competitions (UCL / UEL / UECL).

WHY THIS EXISTS. The three UEFA cups were registered for fixtures, odds, the live scoreboard and the venue
joins with NO MODEL (`sources.UEFA_COMPETITIONS`, 2026-10-15): every production rating is fitted per domestic
league, so a cup tie between leagues has no common scale. The October research (todo #699,
`.syndicate/findings_2026-10-16_uefa_*`) built that scale -- production's `compute_team_ratings` times a
cross-league slope `beta` plus a per-league offset, and a penalised Poisson fit for the clubs outside our ten
leagues -- and found the model does NOT beat the de-vigged close (#699 NO-GO). So the user's ask
(2026-12-08, "yeah thats the whole point of our app") is a projection for every UEFA game that is SHOWN and
GRADED, never priced.

HOW THE EDGE IS WITHHELD. Not by a flag every consumer must honour: the projection is written to its own file,
`<league>/api/projections/uefa_projections_<date>.json`, which no recommendations, board, Kalshi/Polymarket join
or execution reader opens (`tests/test_uefa_projections.py` pins that no such module names the directory).
`recommendations_<date>.json` is still never written for a UEFA league, so `build_soccer_artifacts.py`'s refusal
and every guard keyed on it are unchanged.

SWITCH. `SYNDICATE_SOCCER_UEFA_PROJECTIONS`: "1"/"true"/"on"/"yes" = on. Absent or anything else = off =
today's behaviour exactly (no ratings job, no projection file, the cards keep the "No model" copy).

THE MODEL (the October registration's, unchanged):
    log lam_home = mu + eta*(1 - neutral) + A_home - D_away
    log lam_away = mu                     + A_away - D_home
In-scope club: `A = beta*attack + o_L`, `D = beta*defence + o_L` from production's current domestic rating.
Out-of-scope club: the fitted `(A, D)` of `uefa_outscope_ratings` (club deviation + association effect + mean).
Independent Poisson, goals truncated at 10.
"""
from __future__ import annotations

import json
import math
import os
import unicodedata
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

UEFA_PROJECTIONS_ENV = "SYNDICATE_SOCCER_UEFA_PROJECTIONS"
PROJECTIONS_DIRNAME = "projections"
MODEL_DIRNAME = "uefa_model"
RATINGS_LATEST = "ratings_latest.json"
MAX_GOALS = 10
TOTAL_LINES: tuple[float, ...] = (0.5, 1.5, 2.5, 3.5, 4.5)
SOURCE_LABEL = "uefa_cross_league_poisson"
#: What every card and grader shows next to the numbers: this is a projection, not a priced edge.
DISPLAY_NOTE = ("Display-only projection: domestic ratings on a cross-league scale. It is graded every night "
                "but never priced or bet; the October backtest found it does not beat the closing line.")


def uefa_projections_enabled() -> bool:
    return str(os.environ.get(UEFA_PROJECTIONS_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}


def model_dir(source_root: Path | str) -> Path:
    return Path(source_root) / MODEL_DIRNAME


def projection_path(source_root: Path | str, league: str, iso_date: str) -> Path:
    return Path(source_root) / league / "api" / PROJECTIONS_DIRNAME / f"uefa_projections_{iso_date}.json"


def normalise_name(name: Any) -> str:
    text = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    for token in (".", "-", "'"):
        text = text.replace(token, " ")
    return " ".join(text.split())


# --------------------------------------------------------------------------- goals model


def _poisson_pmf(lam: float, max_goals: int = MAX_GOALS) -> list[float]:
    out = [math.exp(-lam)]
    for k in range(1, max_goals + 1):
        out.append(out[-1] * lam / k)
    return out


def rates(home: tuple[float, float], away: tuple[float, float], *, mu: float, eta: float,
          neutral: bool = False) -> tuple[float, float]:
    (ha, hd), (aa, ad) = home, away
    lam_home = math.exp(mu + eta * (0.0 if neutral else 1.0) + ha - ad)
    lam_away = math.exp(mu + aa - hd)
    return lam_home, lam_away


def project_rates(lam_home: float, lam_away: float) -> dict[str, Any]:
    """1X2, totals over each line, both-teams-to-score and the most likely scores from two Poisson rates."""
    ph, pa = _poisson_pmf(lam_home), _poisson_pmf(lam_away)
    cells = [(i, j, x * y) for i, x in enumerate(ph) for j, y in enumerate(pa)]
    total = sum(p for _, _, p in cells)
    home = sum(p for i, j, p in cells if i > j) / total
    draw = sum(p for i, j, p in cells if i == j) / total
    away = sum(p for i, j, p in cells if i < j) / total
    totals = {f"over_{line:g}": round(sum(p for i, j, p in cells if i + j > line) / total, 4) for line in TOTAL_LINES}
    btts = sum(p for i, j, p in cells if i > 0 and j > 0) / total
    top = sorted(cells, key=lambda c: -c[2])[:8]
    return {
        "expected_goals": {"home": round(lam_home, 3), "away": round(lam_away, 3), "total": round(lam_home + lam_away, 3)},
        "win_probability": {"home": round(home, 4), "draw": round(draw, 4), "away": round(away, 4)},
        "totals": totals,
        "btts_yes": round(btts, 4),
        "top_scores": [{"score": f"{i}-{j}", "probability": round(p / total, 4)} for i, j, p in top],
    }


# --------------------------------------------------------------------------- ratings table


class RatingsTable:
    """The weekly ratings artifact (`scripts/build_uefa_ratings.py`): every club on a common (A, D) scale."""

    def __init__(self, payload: Mapping[str, Any]):
        self.payload = dict(payload)
        self.mu = float(payload["mu"])
        self.eta = float(payload["eta"])
        self.prior = (float(payload["prior"]["A"]), float(payload["prior"]["D"]))
        self.clubs: list[dict[str, Any]] = [dict(c) for c in payload.get("clubs") or []]
        self._by_name: dict[str, dict[str, Any]] = {}
        for club in self.clubs:
            for name in [club.get("name"), *(club.get("aliases") or [])]:
                key = normalise_name(name)
                if key:
                    self._by_name.setdefault(key, club)

    @classmethod
    def load(cls, source_root: Path | str) -> "RatingsTable | None":
        path = model_dir(source_root) / RATINGS_LATEST
        try:
            return cls(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def club(self, name: Any) -> dict[str, Any] | None:
        key = normalise_name(name)
        if not key:
            return None
        hit = self._by_name.get(key)
        if hit is not None:
            return hit
        # One-sided containment ("Bayern Munich" vs "FC Bayern Munich"), only when it names one club.
        cands = {id(c): c for k, c in self._by_name.items() if len(key) >= 5 and len(k) >= 5 and (key in k or k in key)}
        return next(iter(cands.values())) if len(cands) == 1 else None

    def side(self, name: Any) -> tuple[tuple[float, float], str]:
        club = self.club(name)
        if club is None:
            return self.prior, "prior_unmatched"
        return (float(club["A"]), float(club["D"])), str(club.get("kind") or "rated")


def build_fixture_projection(table: RatingsTable, *, home_team: str, away_team: str,
                             neutral: bool = False) -> dict[str, Any]:
    home, home_kind = table.side(home_team)
    away, away_kind = table.side(away_team)
    lam_home, lam_away = rates(home, away, mu=table.mu, eta=table.eta, neutral=neutral)
    out = project_rates(lam_home, lam_away)
    out["inputs"] = {"home": {"A": round(home[0], 4), "D": round(home[1], 4), "kind": home_kind},
                     "away": {"A": round(away[0], 4), "D": round(away[1], 4), "kind": away_kind},
                     "neutral": bool(neutral)}
    return out


def build_payload(league: str, iso_date: str, fixtures: Iterable[Mapping[str, Any]], table: RatingsTable,
                  *, generated_at: str) -> dict[str, Any]:
    matches = []
    for fx in fixtures:
        home, away = str(fx.get("home_team") or ""), str(fx.get("away_team") or "")
        if not home or not away:
            continue
        proj = build_fixture_projection(table, home_team=home, away_team=away, neutral=bool(fx.get("neutral")))
        matches.append({"event_id": str(fx.get("event_id") or ""), "kickoff": fx.get("date") or fx.get("kickoff"),
                        "home_team": home, "away_team": away, **proj})
    unmatched = sorted({m[s + "_team"] for m in matches for s in ("home", "away")
                        if m["inputs"][s]["kind"] == "prior_unmatched"})
    return {
        "league": league, "date": iso_date, "generated_at": generated_at,
        "display_only": True, "priced": False, "edge": "withheld",
        "source": SOURCE_LABEL, "note": DISPLAY_NOTE,
        "ratings_as_of": table.payload.get("as_of"), "ratings_generated_at": table.payload.get("generated_at"),
        "matches": matches, "unmatched_clubs": unmatched,
    }


#: path -> (mtime_ns, payload). Keyed on the file's mtime, not on wall-clock, so a rewrite is seen at once and a
#: test's tmp file is never served stale (the conftest note on time-keyed caches does not apply).
_READ_CACHE: dict[str, tuple[int, dict[str, Any] | None]] = {}


def read_projection(source_root: Path | str, league: str, iso_date: str) -> dict[str, Any] | None:
    path = projection_path(source_root, league, iso_date)
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        return None
    hit = _READ_CACHE.get(str(path))
    if hit is not None and hit[0] == mtime:
        return hit[1]
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = None
    if len(_READ_CACHE) > 256:
        _READ_CACHE.clear()
    _READ_CACHE[str(path)] = (mtime, payload)
    return payload


def projection_for_event(source_root: Path | str, league: str, dates: Sequence[str], event_id: str
                         ) -> dict[str, Any] | None:
    for iso in dates:
        payload = read_projection(source_root, league, iso)
        for match in (payload or {}).get("matches") or []:
            if str(match.get("event_id")) == str(event_id):
                return match
    return None


def card_projection(league: str, kickoff: Any, event_id: str, *, source_root: Path | str | None = None
                    ) -> dict[str, Any] | None:
    """The projection a card shows for one UEFA fixture, or None (switch off, no file, no row).

    The file is keyed by the CENTRAL slate date, and a fixture's `date` is UTC, so the UTC day and the day before
    are both tried."""
    if not uefa_projections_enabled() or not event_id:
        return None
    from datetime import date as _date, timedelta as _td
    text = str(kickoff or "")[:10]
    try:
        day = _date.fromisoformat(text)
    except ValueError:
        return None
    if source_root is None:
        from syndicate.features.soccer import sources
        source_root = sources._source_roots()[0]
    return projection_for_event(source_root, league, [day.isoformat(), (day - _td(days=1)).isoformat()], event_id)
