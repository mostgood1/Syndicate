"""Pre-registered grade of the live stat-progress expert's NBA prop lines against the books, by quote age.

Lane `nba-live-prop-grade` (2026-11-14), for `#736` (the Decision Engine; `plan_one_engine_pregame_live.md` section 4
ranks "live props from stat progress" second: a player's pace against his projection is information a slow book may
not price, and it was unmeasured). The first-ranked lead, college halves, was graded by `college_segment_grade.py`
(no edge against fresh books); this grader is its twin and keeps its method.

WHAT IS GRADED
--------------
Every OPINED row of `engine_experts.stat_progress_expert` (`stat_progress/1`, on main `00d55f97a`) for every NBA game
in the official box score (`player_logs.csv`) on the registered dates: at one logged re-sim tick, one player prop line
some book was quoting, the re-sim's P(over) given the banked actual (`p_expert`, Agresti-Coull at n = `simsRun`) beside
the books' de-vigged median at the same instant (`p_prior`), with `prior_age_s` = the age of the NEWEST usable book's
quote at that instant. Each props file is priced against its own `book_quotes` shard plus the neighbouring shards'
quote rows for the same games (a game's quotes can carry two kickoff stamps, `kickoff_shard_date`); the files are
enumerated from the day before the first date to the day after the last (`span`), and the window is applied by game.

    outcome   the player's final line in `<SYNDICATE_DATA_ROOT>/nba_source/data/processed/player_logs.csv`
              (stats.nba.com via nba_api, rebuilt daily; NOT the ESPN box the re-sim banks from), joined on
              (GAME_DATE, home, away) from `MATCHUP` and (team, the engine's own name key `live_resim.normalize_name`).
              points PTS, rebounds REB, assists AST, threes FG3M, steals STL, blocks BLK; combos summed;
              double-double / triple-double = how many of PTS REB AST STL BLK reached 10 (lines 1.5 / 2.5).
    event     final > line ("over"). A final ON the line is a push and is dropped (both numbers are two-way).
    score     d = (p_expert - y)^2 - (p_prior - y)^2 per row, NEGATIVE where the engine beats the books. A cell's
              number is the row-weighted mean of d; its interval a GAME-clustered bootstrap (games resampled with
              replacement; `PREREG["bootstrap"]` draws, fixed seed).

THE REGISTERED DECISION (fixed before any outcome was read; `PREREG`)
--------------------------------------------------------------------
Twelve primary tests: six market groups (`PREREG["groups"]`) x quote age <= 30 s and <= 120 s (cumulative
ceilings). A test PASSES when its cell has >= `min_games` graded games AND the upper bound of its family-wise
interval (Bonferroni: two-sided level 1 - 0.05 / 12) is below 0: the engine beats FRESH books in that group beyond
family-wise noise. Fewer games -> `insufficient` (no decision). Otherwise `no_edge`.

    verdict   no test passes  -> the hypothesis holds: on this evidence the stat-progress expert does not beat fresh
                                 books on any NBA prop group; the interval half-widths say how large an edge this
                                 sample could have missed.
              any test passes -> the hypothesis is falsified for that group; the smallest passing ceiling is the
                                 candidate quote-age ceiling (a candidate for M2 / M3, not a switch: pricing or
                                 betting on it is the user's decision).

Read beside it, never as a decision: d by DISJOINT quote-age bucket; every group pooled; d by clock bucket; the
claimed-vs-realised edge on rows where |p_expert - p_prior| >= 5 pp, betting the engine's side at the books' fair.

A KNOWN HANDICAP, stated before the data: the re-sim publishes P(over) from ~100 draws a tick, so `p_expert` carries
Monte Carlo noise of about p(1-p)/n (~0.0025 Brier at p = 0.5, n = 100) that the books' number does not. It counts
against the engine in d, as it would in any use of that number; each primary cell reports its estimate
(`mc_noise_brier`) beside d, never subtracted from it.

Usage (fleet, read-only, nice 19; env from refresh-worker, see the lane):
    python scripts/nba_live_prop_grade.py --count-only        # counts only: no stat value is read
    python scripts/nba_live_prop_grade.py --grade --json out.json
"""

from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import os
import sys
from dataclasses import dataclass, fields
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Sequence

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

PREREG: dict[str, Any] = {
    "id": "nba_live_prop_grade/1",
    "registered": "2026-11-14, lane nba-live-prop-grade, before any outcome was read",
    "sport": "nba",
    "dates": ("2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16"),
    "expert_version": "stat_progress/1",
    "groups": (
        ("points", ("player_points",)),
        ("rebounds", ("player_rebounds",)),
        ("assists", ("player_assists",)),
        ("threes", ("player_threes",)),
        ("combos", ("player_points_rebounds", "player_points_assists", "player_rebounds_assists",
                    "player_points_rebounds_assists")),
        ("other", ("player_steals", "player_blocks", "player_double_double", "player_triple_double")),
    ),
    "ceilings_s": (30.0, 120.0),
    "age_buckets": ((0.0, 30.0, "0-30s"), (30.0, 120.0, "30-120s"), (120.0, 300.0, "120-300s"),
                    (300.0, 900.0, "300-900s")),
    "min_games": 30,
    "alpha": 0.05,
    "n_tests": 12,
    "bootstrap": 20000,
    "seed": 736,
    "edge_pp": 0.05,
    "outcome_file": "nba_source/data/processed/player_logs.csv",
}

STATUS_PASS = "PASS"
STATUS_NO_EDGE = "no_edge"
STATUS_INSUFFICIENT = "insufficient"

# ----------------------------------------------------------------------------- outcomes

BOX_COLUMNS: dict[str, str] = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "FG3M", "stl": "STL", "blk": "BLK"}
MARKET_STATS: dict[str, tuple[str, ...]] = {
    "player_points": ("pts",), "player_rebounds": ("reb",), "player_assists": ("ast",),
    "player_threes": ("threes",), "player_steals": ("stl",), "player_blocks": ("blk",),
    "player_points_rebounds": ("pts", "reb"), "player_points_assists": ("pts", "ast"),
    "player_rebounds_assists": ("reb", "ast"), "player_points_rebounds_assists": ("pts", "reb", "ast"),
}
# `live_resim.DOUBLE_STATS` / `DOUBLE_THRESHOLD`: the count of these finishing at 10+.
DOUBLE_MARKETS = ("player_double_double", "player_triple_double")
DOUBLE_STATS = ("pts", "reb", "ast", "stl", "blk")
DOUBLE_THRESHOLD = 10


def group_of(market: str, prereg: Mapping[str, Any] = PREREG) -> str | None:
    for name, markets in prereg["groups"]:
        if market in markets:
            return name
    return None


def final_value(market: str, stats: Mapping[str, int | None]) -> int | None:
    """The player's final number for `market`, or None when a stat it needs is missing (never read as 0)."""
    if market in DOUBLE_MARKETS:
        values = [stats.get(s) for s in DOUBLE_STATS]
        if any(v is None for v in values):
            return None
        return sum(1 for v in values if v >= DOUBLE_THRESHOLD)
    keys = MARKET_STATS.get(market)
    if not keys:
        return None
    values = [stats.get(k) for k in keys]
    if any(v is None for v in values):
        return None
    return int(sum(values))


def outcome(line: float, final: int) -> int | None:
    """1 / 0 for OVER, None for a push."""
    if final == line:
        return None
    return 1 if final > line else 0


def _name_key(name: Any) -> str:
    from syndicate.features.nba.live_resim import normalize_name

    return normalize_name(name)


def _int(value: Any) -> int | None:
    try:
        text = str(value).strip()
        return int(float(text)) if text else None
    except ValueError:
        return None


def parse_matchup(matchup: str, team: str) -> tuple[str, str] | None:
    """(home, away) from nba_api's MATCHUP: "AWAY @ HOME" on the away team's row, "HOME vs. AWAY" on the home's."""
    text = str(matchup or "").strip()
    if " @ " in text:
        away, home = (s.strip() for s in text.split(" @ ", 1))
    elif " vs. " in text:
        home, away = (s.strip() for s in text.split(" vs. ", 1))
    else:
        return None
    return (home, away) if team in (home, away) else None


@dataclass
class BoxGame:
    date: str
    home: str
    away: str
    players: dict[tuple[str, str], dict[str, int | None]]
    duplicates: int = 0


def load_box(rows: Iterable[Mapping[str, Any]], dates: Sequence[str]) -> dict[tuple[str, str, str], BoxGame]:
    """(GAME_DATE, home, away) -> the game's players: (team, name key) -> stats. Registered dates only."""
    keep = set(dates)
    games: dict[tuple[str, str, str], BoxGame] = {}
    for row in rows:
        d = str(row.get("GAME_DATE") or "")[:10]
        if d not in keep:
            continue
        team = str(row.get("TEAM_ABBREVIATION") or "").strip().upper()
        pair = parse_matchup(row.get("MATCHUP") or "", team)
        name = _name_key(row.get("PLAYER_NAME"))
        if pair is None or not name:
            continue
        game = games.setdefault((d, pair[0], pair[1]), BoxGame(d, pair[0], pair[1], {}))
        key = (team, name)
        if key in game.players:
            game.duplicates += 1
        game.players[key] = {stat: _int(row.get(col)) for stat, col in BOX_COLUMNS.items()}
    return games


def read_box_file(path: Path) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        yield from csv.DictReader(fh)


# ----------------------------------------------------------------------------- rows


@dataclass(slots=True)
class SlimOpinion:
    """The `ExpertOpinion` fields the grade reads, plus three of its inputs."""
    sport: str
    expert_version: str
    event_id: str
    market: str
    line: float | None
    player: str | None
    t: str
    p_expert: float | None
    p_prior: float | None
    prior_age_s: float | None
    clock_bucket: str | None
    delta_logit: float | None
    actual_so_far: float | None = None
    team_side: str | None = None
    sims: float | None = None


_INPUT_FIELDS = ("actual_so_far", "team_side", "sims")


@dataclass(slots=True)
class GradeRow:
    event_id: str
    group: str
    market: str
    player: str
    line: float
    t: str
    p_model: float
    p_books: float
    age_s: float
    clock_bucket: str | None
    y: int | None = None
    sims: float | None = None

    @property
    def d(self) -> float:
        return (self.p_model - self.y) ** 2 - (self.p_books - self.y) ** 2


ROW_COUNTS = ("opined", "duplicate", "out_of_scope", "no_age", "not_a_window_game", "no_team_side",
              "player_not_in_box", "decided_at_tick", "unscorable", "push", "kept")


def build_rows(opinions: Iterable[Any], games: Mapping[str, Mapping[str, Any]],
               box: Mapping[tuple[str, str, str], BoxGame], *, read_scores: bool
               ) -> tuple[list[GradeRow], dict[str, int]]:
    """Opined NBA prop rows -> graded rows. `games`: event id -> {"date", "home", "away"} from the props log.
    `read_scores=False` (the count-only run) keeps every row whose game and player are in the box score WITHOUT reading
    a stat value, so the registration's counts come before any outcome."""
    counts = {k: 0 for k in ROW_COUNTS}
    seen: set[tuple] = set()
    rows: list[GradeRow] = []
    for op in opinions:
        if op.delta_logit is None or op.p_expert is None or op.p_prior is None:
            continue
        counts["opined"] += 1
        group = group_of(op.market)
        if (op.sport != PREREG["sport"] or op.expert_version != PREREG["expert_version"] or group is None
                or op.line is None or not op.player):
            counts["out_of_scope"] += 1
            continue
        key = (op.event_id, op.market, op.player, float(op.line), op.t)
        if key in seen:
            counts["duplicate"] += 1
            continue
        seen.add(key)
        if op.prior_age_s is None:
            counts["no_age"] += 1
            continue
        meta = games.get(str(op.event_id)) or {}
        game = box.get((str(meta.get("date") or ""), str(meta.get("home") or ""), str(meta.get("away") or "")))
        if game is None:
            counts["not_a_window_game"] += 1
            continue
        team = meta.get(op.team_side) if op.team_side in ("home", "away") else None
        if not team:
            counts["no_team_side"] += 1
            continue
        stats = game.players.get((str(team), _name_key(op.player)))
        if stats is None:
            counts["player_not_in_box"] += 1
            continue
        if op.actual_so_far is not None and op.actual_so_far > op.line:
            counts["decided_at_tick"] += 1
            continue
        row = GradeRow(str(op.event_id), group, op.market, str(op.player), float(op.line), op.t, float(op.p_expert),
                       float(op.p_prior), float(op.prior_age_s), op.clock_bucket, sims=op.sims)
        if read_scores:
            final = final_value(op.market, stats)
            if final is None:
                counts["unscorable"] += 1
                continue
            row.y = outcome(row.line, final)
            if row.y is None:
                counts["push"] += 1
                continue
        rows.append(row)
        counts["kept"] += 1
    return rows, counts


# ----------------------------------------------------------------------------- the statistics
#
# Copied from `college_segment_grade.py` rather than imported, so this file's blob alone (beside the experts module)
# fixes the computation the registration names.


def cluster_bootstrap(rows: Sequence[GradeRow], value: Callable[[GradeRow], float], *, levels: Sequence[float],
                      draws: int, seed: Sequence[int]) -> dict[str, Any]:
    """Row-weighted mean of `value` with GAME-clustered bootstrap intervals at each two-sided `levels`."""
    import numpy as np

    by_game: dict[str, list[float]] = {}
    for r in rows:
        by_game.setdefault(r.event_id, []).append(value(r))
    out: dict[str, Any] = {"games": len(by_game), "rows": len(rows), "mean": None, "ci": {}}
    if not by_game:
        return out
    sums = np.array([sum(v) for v in by_game.values()], dtype=float)
    ns = np.array([len(v) for v in by_game.values()], dtype=float)
    out["mean"] = float(sums.sum() / ns.sum())
    rng = np.random.default_rng(list(seed))
    idx = rng.integers(0, len(sums), size=(draws, len(sums)))
    means = sums[idx].sum(axis=1) / ns[idx].sum(axis=1)
    for level in levels:
        lo, hi = np.quantile(means, [(1 - level) / 2, 1 - (1 - level) / 2])
        out["ci"][f"{level:.5f}"] = [float(lo), float(hi)]
    return out


def _rnd(x: Any, n: int = 5) -> Any:
    return None if x is None else round(x, n)


def _pp(x: Any) -> Any:
    return None if x is None else round(100.0 * x, 2)


def _side_model(r: GradeRow) -> int:
    """1 when the engine's side is OVER, 0 when it is UNDER."""
    return 1 if r.p_model > r.p_books else 0


def _claimed(r: GradeRow) -> float:
    return abs(r.p_model - r.p_books)


def _realised(r: GradeRow) -> float:
    fair = r.p_books if _side_model(r) else 1.0 - r.p_books
    won = r.y if _side_model(r) else 1 - r.y
    return won - fair


def _mc_noise(cell: Sequence[GradeRow]) -> float | None:
    """The Brier the engine's number pays for its own Monte Carlo noise, about p(1-p)/n per row: read beside d, never
    subtracted from it (the published number is the one any use would read)."""
    noise = [r.p_model * (1.0 - r.p_model) / r.sims for r in cell if r.sims]
    return sum(noise) / len(noise) if noise else None


def _in_bucket(age: float, bi: int, buckets: Sequence[tuple]) -> bool:
    # the first bucket takes a slightly negative age (a book stamp a moment ahead of the capture clock), as the
    # <= 30 s ceiling does; the last is closed at the prior's 900 s bound
    lo, hi, _name = buckets[bi]
    last = bi == len(buckets) - 1
    return (bi == 0 or lo <= age) and (age < hi or (last and age == hi))


def _cell(res: Mapping[str, Any], nominal: float) -> dict[str, Any]:
    n95 = res["ci"].get(f"{nominal:.5f}")
    return {"games": res["games"], "rows": res["rows"], "d_brier": _rnd(res["mean"], 6),
            "ci95": [_rnd(x, 6) for x in n95] if n95 else None}


def grade(rows: Sequence[GradeRow], prereg: Mapping[str, Any] = PREREG) -> dict[str, Any]:
    """The registered decision (twelve primary tests) plus the readings beside it."""
    fw_level = 1 - prereg["alpha"] / prereg["n_tests"]
    nominal = 1 - prereg["alpha"]
    draws, seed = prereg["bootstrap"], prereg["seed"]
    d = lambda r: r.d  # noqa: E731
    groups = [name for name, _m in prereg["groups"]]
    primary, by_age, edges, pooled, by_clock = [], [], [], [], []
    for gi, group in enumerate(groups):
        pair = [r for r in rows if r.group == group]
        for ci, ceiling in enumerate(prereg["ceilings_s"]):
            cell = [r for r in pair if r.age_s <= ceiling]
            res = cluster_bootstrap(cell, d, levels=(nominal, fw_level), draws=draws, seed=(seed, gi, ci))
            fw = res["ci"].get(f"{fw_level:.5f}")
            if res["games"] < prereg["min_games"]:
                status = STATUS_INSUFFICIENT
            elif fw is not None and fw[1] < 0:
                status = STATUS_PASS
            else:
                status = STATUS_NO_EDGE
            n95 = res["ci"].get(f"{nominal:.5f}")
            primary.append({
                "group": group, "ceiling_s": ceiling, **_cell(res, nominal),
                "ci_fw": [_rnd(x, 6) for x in fw] if fw else None,
                "half_width95": _rnd((n95[1] - n95[0]) / 2, 6) if n95 else None,
                "brier_model": _rnd(sum((r.p_model - r.y) ** 2 for r in cell) / len(cell), 6) if cell else None,
                "brier_books": _rnd(sum((r.p_books - r.y) ** 2 for r in cell) / len(cell), 6) if cell else None,
                "mc_noise_brier": _rnd(_mc_noise(cell), 6),
                "status": status,
            })
        for bi, (_lo, _hi, name) in enumerate(prereg["age_buckets"]):
            cell = [r for r in pair if _in_bucket(r.age_s, bi, prereg["age_buckets"])]
            res = cluster_bootstrap(cell, d, levels=(nominal,), draws=draws, seed=(seed, gi, 100 + bi))
            by_age.append({"group": group, "age": name, **_cell(res, nominal)})
        for wi, (label, ceiling) in enumerate((("<=120s", 120.0), ("all ages", float("inf")))):
            cell = [r for r in pair if r.age_s <= ceiling and abs(r.p_model - r.p_books) >= prereg["edge_pp"]]
            claimed = cluster_bootstrap(cell, _claimed, levels=(nominal,), draws=draws, seed=(seed, gi, 200 + wi))
            realised = cluster_bootstrap(cell, _realised, levels=(nominal,), draws=draws, seed=(seed, gi, 300 + wi))
            n95 = realised["ci"].get(f"{nominal:.5f}")
            edges.append({"group": group, "ages": label, "games": realised["games"], "rows": realised["rows"],
                          "claimed_pp": _pp(claimed["mean"]), "realised_pp": _pp(realised["mean"]),
                          "realised_ci95_pp": [_pp(x) for x in n95] if n95 else None})
    for ci, ceiling in enumerate(prereg["ceilings_s"]):
        cell = [r for r in rows if r.age_s <= ceiling]
        res = cluster_bootstrap(cell, d, levels=(nominal,), draws=draws, seed=(seed, 900, ci))
        pooled.append({"ceiling_s": ceiling, **_cell(res, nominal)})
    for ki, bucket in enumerate(sorted({str(r.clock_bucket) for r in rows})):
        cell = [r for r in rows if str(r.clock_bucket) == bucket and r.age_s <= 120.0]
        res = cluster_bootstrap(cell, d, levels=(nominal,), draws=draws, seed=(seed, 950, ki))
        by_clock.append({"clock_bucket": bucket, "ages": "<=120s", **_cell(res, nominal)})
    passes = [p for p in primary if p["status"] == STATUS_PASS]
    verdict = {
        "hypothesis": "HOLDS" if not passes else "FALSIFIED",
        "passing": [{"group": p["group"], "ceiling_s": p["ceiling_s"]} for p in passes],
        "insufficient": [{"group": p["group"], "ceiling_s": p["ceiling_s"]}
                         for p in primary if p["status"] == STATUS_INSUFFICIENT],
    }
    return {"prereg": dict(prereg), "family_level": fw_level, "primary": primary, "by_age": by_age, "edges": edges,
            "pooled": pooled, "by_clock": by_clock, "verdict": verdict}


# ----------------------------------------------------------------------------- the fleet run


def _runner():
    spec = importlib.util.spec_from_file_location("engine_experts_runner", REPO / "scripts" / "engine_experts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def span(dates: Sequence[str]) -> list[str]:
    """The registered game dates widened by a day each side: a game live past midnight Central can file its ticks
    under the next date."""
    first, last = date.fromisoformat(min(dates)), date.fromisoformat(max(dates))
    return [(first + timedelta(days=k)).isoformat() for k in range(-1, (last - first).days + 2)]


def _neighbours(d: str) -> tuple[str, str]:
    day = date.fromisoformat(d)
    return (day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat()


def collect(dates: Sequence[str], root: Path | None = None
            ) -> tuple[list[SlimOpinion], dict[str, dict[str, Any]], dict[str, Any]]:
    """The expert's NBA prop opinions over every props file in `span`, de-duplicated across files; each file priced
    against its own quote shard plus the neighbouring shards' prop rows for the same games. Also the props log's
    (date, home, away) per ESPN event id, and the run's stats."""
    from syndicate.features.shared import engine_experts as ee
    from syndicate.features.shared import live_evidence_log as lel
    from syndicate.features.shared import live_prop_evidence as lpe

    runner = _runner()
    sport = PREREG["sport"]
    games: dict[str, dict[str, Any]] = {}
    seen: set[tuple] = set()
    opinions: list[SlimOpinion] = []
    stats: dict[str, Any] = {"days": {}, "refusals": {}, "skipped": {}, "duplicates_across_files": 0,
                             "same_pair_neighbour_dates": [], "sims": {}}
    pairs_by_day: dict[str, set[tuple[str, str]]] = {}
    for d in span(dates):
        props_rows = list(lpe.iter_prop_rows(sport, d, root=root))
        if not props_rows:
            stats["days"][d] = {"props_rows": 0}
            continue
        pairs: set[tuple[str, str]] = set()
        for r in props_rows:
            eid = str(r.get("event_id") or "")
            if eid and eid not in games:
                games[eid] = {"date": str(r.get("date") or d)[:10], "home": str(r.get("home") or "").upper(),
                              "away": str(r.get("away") or "").upper(), "file": d}
            hk, ak = ee.team_key(r.get("home_name")), ee.team_key(r.get("away_name"))
            pairs |= {(hk, ak), (ak, hk)}
        pairs_by_day[d] = pairs
        taken = {"own": 0, "neighbour": 0}

        def quote_rows() -> Iterator[Mapping[str, Any]]:
            for q in runner._iter_quote_rows(sport, d):
                taken["own"] += 1
                yield q
            for nd in _neighbours(d):
                for q in runner._iter_quote_rows(sport, nd):
                    if str(q.get("kind") or "") != "prop":
                        continue
                    if (ee.team_key(q.get("home_team")), ee.team_key(q.get("away_team"))) in pairs:
                        taken["neighbour"] += 1
                        yield q

        evidence = [row for day in runner._days_around(d) for row in lel.iter_rows(sport, day, root=root)]
        index = ee.EvidenceIndex(evidence)
        quotes = ee.PropQuoteIndex(quote_rows(), ee.Reader())
        reader, off = ee.Reader(), ee.experts_off()
        n_ops = opined = 0
        # `stat_progress_opinions`' own loop, streamed: a night is ~350k opinions with their inputs (957 MB peak when
        # held as one list), and the grade keeps only the slim fields of the opined ones
        for props_row in props_rows:
            for prop in lpe.expand_props(props_row.get("props") or []):
                o = ee.stat_progress_expert(prop, props_row, quotes, index, reader, off)
                if o.refusal in ("line_not_quoted", "no_quotes_for_player_market"):
                    stats["skipped"][o.refusal] = stats["skipped"].get(o.refusal, 0) + 1
                    continue
                n_ops += 1
                if o.delta_logit is None:
                    stats["refusals"][str(o.refusal)] = stats["refusals"].get(str(o.refusal), 0) + 1
                    continue
                key = (o.event_id, o.market, o.player, o.line, o.t)
                if key in seen:
                    stats["duplicates_across_files"] += 1
                    continue
                seen.add(key)
                opined += 1
                n = _float(o.inputs.get("n"))
                stats["sims"][str(n)] = stats["sims"].get(str(n), 0) + 1
                opinions.append(SlimOpinion(
                    **{f.name: getattr(o, f.name) for f in fields(SlimOpinion) if f.name not in _INPUT_FIELDS},
                    actual_so_far=_float(o.inputs.get("actual_so_far")), team_side=o.inputs.get("team_side"),
                    sims=n))
        stats["days"][d] = {"props_rows": len(props_rows), "quote_rows_own": taken["own"],
                            "quote_rows_neighbour": taken["neighbour"], "prop_quote_rows": quotes.rows,
                            "opinions": n_ops, "opined": opined}
        del quotes, index, evidence
    days = sorted(pairs_by_day)
    for a, b in zip(days, days[1:]):
        common = pairs_by_day[a] & pairs_by_day[b]
        if common and date.fromisoformat(b) - date.fromisoformat(a) == timedelta(days=1):
            stats["same_pair_neighbour_dates"].append({"dates": [a, b], "pairs": sorted(common)})
    stats["opined"] = len(opinions)
    return opinions, games, stats


def _float(x: Any) -> float | None:
    try:
        return None if x is None else float(x)
    except (TypeError, ValueError):
        return None


def box_path() -> Path:
    return Path(os.environ.get("SYNDICATE_DATA_ROOT", "data")) / PREREG["outcome_file"]


def count_table(rows: Sequence[GradeRow], prereg: Mapping[str, Any] = PREREG) -> list[dict[str, Any]]:
    out = []
    for group, _markets in prereg["groups"]:
        pair = [r for r in rows if r.group == group]
        for ceiling in (*prereg["ceilings_s"], 900.0):
            cell = [r for r in pair if r.age_s <= ceiling]
            out.append({"group": group, "ceiling_s": ceiling, "rows": len(cell),
                        "games": len({r.event_id for r in cell})})
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--count-only", action="store_true", help="counts only; no stat value is read")
    mode.add_argument("--grade", action="store_true", help="the registered grade (run once)")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args(argv)

    dates = list(PREREG["dates"])
    opinions, games, stats = collect(dates)
    box = load_box(read_box_file(box_path()), dates)
    rows, counts = build_rows(opinions, games, box, read_scores=bool(args.grade))
    window_games = sorted({r.event_id for r in rows})
    report: dict[str, Any] = {"mode": "grade" if args.grade else "count_only", "dates": dates, "expert_stats": stats,
                              "row_counts": counts, "box_games": len(box),
                              "box_duplicates": sum(g.duplicates for g in box.values()),
                              "window_games": len(window_games), "counts": count_table(rows)}
    print("STATS", json.dumps(stats, sort_keys=True))
    print("ROWS", json.dumps(counts, sort_keys=True), "box_games", len(box), "window_games", len(window_games),
          "box_duplicates", report["box_duplicates"])
    for c in report["counts"]:
        print("COUNT", json.dumps(c, sort_keys=True))
    if args.grade:
        g = grade(rows)
        report.update(g)
        for key in ("primary", "by_age", "pooled", "by_clock", "edges"):
            for item in g[key]:
                print(key.upper(), json.dumps(item, sort_keys=True))
        print("VERDICT", json.dumps(g["verdict"], sort_keys=True))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
