"""Order candidates: every value-floor prop row, written to disk for the order path.

Props census 2026-12-06 (execution): the order shortlist reached ~15% of prop
rows (NBA 384 of 2,420). The cause is that the order path reads the DISPLAY
shortlist, which is bounded by `SYNDICATE_LAYER2_ROWS_PER_SPORT` (400), the
`SYNDICATE_LAYER2_ROWS_TOTAL` water-fill (1,600) and a per-game cap. Those
bound what a person reads and one keyvalue write (8 MB ceiling); raising them
risks a silent board freeze, so they stay.

Instead the board build writes, beside the shortlist, every PROP row that
passed the same pre-bucket rules and its sport's value floor, before those
display caps. It goes to disk under `SYNDICATE_DATA_ROOT`, never to keyvalue.

OWNERSHIP: board (this writer) and execution (the reader). This module only
WRITES. Nothing reads it until execution's reader lands behind its own flag,
so turning the writer on changes no bet: it is betting change NO on its own.
The reader is the betting change.

Flag: `SYNDICATE_LAYER2_ORDER_CANDIDATES` -- absent/0/off = off (default).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

FLAG = "SYNDICATE_LAYER2_ORDER_CANDIDATES"
ARTIFACT_VERSION = 1
_ON = {"1", "on", "true", "yes"}


def enabled() -> bool:
    return str(os.environ.get(FLAG) or "").strip().lower() in _ON


def order_candidates_path(date_str: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / "layer2" / "order_candidates" / f"order_candidates_{str(date_str).strip()}.json"


def write_order_candidates(rows: Iterable[Mapping[str, Any]], date_str: str, *, now: datetime | None = None) -> dict[str, Any]:
    """Write the artifact atomically and return a SMALL summary for the shortlist payload.

    Never raises: a failed write costs this artifact, not the board.
    """
    materialised = [dict(row) for row in rows]
    by_sport: dict[str, int] = {}
    for row in materialised:
        sport = str(row.get("sport") or "unknown").strip().lower() or "unknown"
        by_sport[sport] = by_sport.get(sport, 0) + 1
    generated_at = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    summary: dict[str, Any] = {
        "enabled": True,
        "rows": len(materialised),
        "rows_by_sport": dict(sorted(by_sport.items())),
        "generated_at": generated_at,
    }
    try:
        path = order_candidates_path(date_str)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": ARTIFACT_VERSION,
            "date": str(date_str).strip(),
            "generated_at": generated_at,
            "rows_by_sport": summary["rows_by_sport"],
            "rows": materialised,
        }
        tmp = path.with_name(path.name + f".tmp{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, default=str, separators=(",", ":"))
        os.replace(tmp, path)
        summary["path"] = str(path)
        summary["bytes"] = path.stat().st_size
    except Exception as exc:  # noqa: BLE001 -- never fatal to the board build
        summary["error"] = f"{type(exc).__name__}: {exc}"
        try:
            tmp.unlink()  # type: ignore[possibly-undefined]
        except Exception:  # noqa: BLE001
            pass
    print(
        f"[layer2_shortlist] ORDER_CANDIDATES rows={summary['rows']} by_sport={summary['rows_by_sport']} "
        f"bytes={summary.get('bytes')} error={summary.get('error')!r}",
        flush=True,
    )
    return summary


def read_order_candidates(date_str: str) -> dict[str, Any] | None:
    """For execution's reader and for tests. None when absent or unreadable."""
    try:
        with open(order_candidates_path(date_str), encoding="utf-8") as handle:
            payload = json.load(handle)
    except Exception:  # noqa: BLE001
        return None
    return payload if isinstance(payload, dict) else None
