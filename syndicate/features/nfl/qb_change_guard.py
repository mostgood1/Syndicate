"""NFL pregame QB-change EDGE GUARD -- DEFAULT OFF.

WHY (`.syndicate/lanes.md` nfl-qb-change-adj, CHECK 2026-12-09; research
`C:/SyndicateProd/research/nfl_strength/FINDINGS.md`, "Retro test with the real PREGAME source"):
on Phase A (weeks 5-12, 99 games, announced-QB flags from the same ESPN depth-chart + injury
definition `qb_status.py` captures), the close moves 2.4-4.2 points against a side whose announced
QB is not its usual starter and the engine does not. On the 25 flagged games the engine's pregame
spread edge went 9-15-1 ATS (37.5%, vs 47.9% on the other 74), 21 of 25 edges pointed AT the
changed side, and outcome MAE was E0 13.32 vs the close 12.21 (gap 1.11, vs 0.21 unflagged). So a
pregame NFL full-game model edge on such a game is mostly the market's QB information the model
lacks, not a read on the game.

WHAT: on a pregame NFL full-game h2h / spreads row whose game the latest pre-kickoff capture flags
(x != 0), the model edge is WITHHELD the same way the preseason no-skill branch withholds it
(`edge_vs_market_pct` None plus `edge_unavailable_reason`); the probability stays visible. The whole
game, both sides: the engine's margin is off by ~3 points on any flagged game, so an edge in either
direction is uncalibrated. Totals and segments are untouched (the finding is about the margin).

SWITCH `SYNDICATE_NFL_QB_CHANGE_EDGE_GUARD` = on | off. Absent, empty or anything else = OFF, today's
behaviour byte for byte. `on` is a BETTING change (it removes model edges that rank lines): window +
LOAD YES. It needs the capture running (`SYNDICATE_NFL_QB_CHANGE_ADJ` shadow|on on refresh-worker);
with no capture file the guard withholds nothing and counts `no_capture`.

UNKNOWN IS NOT A FLAG: a game whose capture has x None (a feed or match failure) is counted
`unknown`, not withheld -- the guard removes edges only on a positively announced change.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

ENV = "SYNDICATE_NFL_QB_CHANGE_EDGE_GUARD"
GUARD_MARKETS = frozenset({"h2h", "spreads"})
REASON = (
    "announced starting QB differs from the usual starter; the market prices the change and the "
    "model does not, so its edge on this game is not priced (nfl-qb-change-adj, 2026-12-09)"
)


def guard_enabled() -> bool:
    return str(os.environ.get(ENV) or "").strip().lower() == "on"


def _parse_ts(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def _team_key(value: Any) -> str | None:
    if not value:
        return None
    try:
        from syndicate.features.shared.team_aliases import canonical_team

        return canonical_team("nfl", str(value)) or None
    except Exception:  # noqa: BLE001 -- a join, never fatal
        return None


def flags_from_capture_doc(doc: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """(home, away) canonical -> {'x', 'captured_at', 'kickoff'} from the LAST capture before kickoff."""
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for capture in doc.get("captures") or ():
        captured = _parse_ts(capture.get("captured_at"))
        for game in capture.get("games") or ():
            kickoff = _parse_ts(game.get("kickoff"))
            if captured is None or (kickoff is not None and captured >= kickoff):
                continue
            home, away = _team_key(game.get("home")), _team_key(game.get("away"))
            if not home or not away:
                continue
            prior = out.get((home, away))
            if prior is not None and prior["captured_at"] > captured:
                continue
            out[(home, away)] = {"x": game.get("x"), "captured_at": captured, "kickoff": kickoff}
    return out


def load_flags(date_keys: Iterable[str], data_path: Callable[[str], Path] | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """Merge the day files `nfl_source/qb_status_<date>.json` for the given ET dates."""
    if data_path is None:
        from syndicate.features.nfl import sources as S

        data_path = S.data_path
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for key in sorted({str(k) for k in date_keys if k}):
        path = data_path(f"qb_status_{key}.json")
        try:
            doc = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for slot, flag in flags_from_capture_doc(doc).items():
            prior = merged.get(slot)
            if prior is None or flag["captured_at"] >= prior["captured_at"]:
                merged[slot] = flag
    return merged


def apply_qb_change_edge_guard(
    grid: Iterable[dict[str, Any]],
    *,
    now: datetime | None = None,
    flags: Mapping[tuple[str, str], Mapping[str, Any]] | None = None,
    data_path: Callable[[str], Path] | None = None,
) -> dict[str, Any]:
    """Withhold pregame NFL full-game h2h/spreads model edges on QB-change games. Off -> touches nothing."""
    if not guard_enabled():
        return {"qb_change_guard": "off"}
    rows = [row for row in grid if _candidate(row)]
    now = now or datetime.now(timezone.utc)
    if flags is None:
        from syndicate.features.shared.nfl_game_projections import schedule_date_key

        flags = load_flags({schedule_date_key(r.get("commence_time")) for r in rows}, data_path=data_path)
    counts = {"qb_change_guard": "on", "qb_guard_considered": 0, "qb_guard_withheld": 0,
              "qb_guard_unknown": 0, "qb_guard_no_capture": 0}
    # TWO PHASES: decide every row first, write only after the whole slate decided, so an exception
    # anywhere leaves the grid exactly as the joins left it (board owner's condition, 2026-12-09).
    to_withhold: list[tuple[dict[str, Any], int, datetime]] = []
    for row in rows:
        start = _parse_ts(row.get("commence_time"))
        if start is None or start <= now:
            continue  # pregame only; the live anchor already uses the close for strength
        projection = row.get("projection")
        if not isinstance(projection, dict) or projection.get("edge_vs_market_pct") is None:
            continue
        counts["qb_guard_considered"] += 1
        flag = flags.get((_team_key(row.get("home_team")), _team_key(row.get("away_team"))))
        if flag is None:
            counts["qb_guard_no_capture"] += 1
            continue
        x = flag.get("x")
        if x is None:
            counts["qb_guard_unknown"] += 1
            continue
        if int(x) == 0:
            continue
        to_withhold.append((projection, int(x), flag["captured_at"]))
    for projection, x, captured_at in to_withhold:
        projection["qb_change_guard"] = {
            "x": x,
            "withheld_edge_pct": projection.get("edge_vs_market_pct"),
            "captured_at": captured_at.isoformat(),
        }
        projection["edge_vs_market_pct"] = None
        projection["edge_unavailable_reason"] = REASON
        counts["qb_guard_withheld"] += 1
    return counts


def _candidate(row: Mapping[str, Any]) -> bool:
    if str(row.get("kind") or "") == "prop":
        return False
    if str(row.get("market") or "").strip().lower() not in GUARD_MARKETS:
        return False
    return str(row.get("segment") or "full").strip().lower() in {"", "full"}
