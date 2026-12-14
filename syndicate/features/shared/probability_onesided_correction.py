"""Correct the one-sided prop fair (`book_margin_model`) by its measured real/fair ratio. Default OFF.

WHY. `book_margin_model` de-vigs a one-sided price as `implied x (1 - hold)`. That removes the book's average
margin but not the favourite-longshot margin, so long shots stay too likely: on 11-09..12-06 the pooled real/fair
ran about 0.5 at fair < 0.02 and 0.8-0.9 at 0.2-0.45 (`.syndicate/findings_2026-12-08_onesided_fair_vs_outcomes.md`;
NHL goals 0.53 [0.44, 0.61] on 8,563 rows / 199 games). Admission EV on a yes/over priced off that fair is then
overstated; Kalshi NHL goals live orders claimed +3.8% and realised -15.5%.

WHAT. Evaluation's nightly feed (`scripts/evaluation_feeds/onesided_fair_calibration.py`, job `onesided-fair`) writes
`<data root>/evaluation/onesided_fair/onesided_fair_latest.json`: per `sport|market` and fair band, real/fair with a
game-clustered CI, plus a held-out Brier check of the band correction per market. This module reads it and scales a
one-sided fair by that band's ratio, ONLY where every one of these holds (anything else returns the fair unchanged):

  * the feed is readable, version 1, `fair_method` book_margin_model, and generated within `MAX_AGE_HOURS`;
  * the market's held-out check PASSES (`holdout.markets[m].passes`: the corrected fair beat the raw one out of sample);
  * the band cell clears the feed's own size floor and reads `fair_high` (its CI95 upper bound is below 1);
  * the factor is in [`MIN_FACTOR`, 1).

It only ever LOWERS a fair (never raises one): the measured failure is overstatement, and a lower fair can only
shrink admission EV. A missing, stale or failing feed means no correction, i.e. today's behaviour.

SWITCH `SYNDICATE_ONESIDED_FAIR_CORRECTION` (read per call):
  * `off` / absent: nothing is read and nothing is written. Byte-identical rows.
  * `shadow`: the corrected value is written BESIDE the fair (`fair_probability_corrected`, `correction`) and the fair
    itself is untouched. Display/record only.
  * `on`: the fair becomes the corrected value; the raw one is kept as `fair_probability_raw`. This moves admission
    EV, so it is a BETTING CHANGE (betting-change window + LOAD YES).

Owner: decision-engine (lane syndicate-decision-engine). Read by `book_margin_model.apply_margin_model`.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

SWITCH = "SYNDICATE_ONESIDED_FAIR_CORRECTION"
MODES = ("off", "shadow", "on")
FEED_RELATIVE = ("evaluation", "onesided_fair", "onesided_fair_latest.json")
FEED_VERSION = 1
FAIR_METHOD = "book_margin_model"
MAX_AGE_HOURS = 72.0
MIN_FACTOR = 0.30

_lock = threading.Lock()
_cache: dict[str, Any] = {"path": None, "mtime": None, "doc": None}


def mode(env: Mapping[str, str] | None = None) -> str:
    raw = str((os.environ if env is None else env).get(SWITCH) or "").strip().lower()
    return raw if raw in MODES else "off"


def feed_path(data_root: str | os.PathLike[str] | None = None) -> Path:
    if data_root is None:
        from syndicate.features.shared.refresh_state_store import data_root as _data_root

        data_root = _data_root()
    return Path(data_root).joinpath(*FEED_RELATIVE)


def load_feed(path: Path) -> dict[str, Any] | None:
    """The feed document, re-read only when its mtime changes. None when absent or unreadable."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    with _lock:
        if _cache["path"] == str(path) and _cache["mtime"] == mtime:
            return _cache["doc"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = None
    if not isinstance(doc, dict):
        doc = None
    with _lock:
        _cache.update(path=str(path), mtime=mtime, doc=doc)
    return doc


def _band_label(edges: list[float], p: float) -> str | None:
    for j in range(len(edges) - 1):
        if p < edges[j + 1]:
            return f"{edges[j]:.2f}-{min(edges[j + 1], 1.0):.2f}"
    return None


def _feed_refusal(doc: Mapping[str, Any] | None, now: datetime) -> str | None:
    if not doc:
        return "feed_absent"
    if doc.get("version") != FEED_VERSION or doc.get("fair_method") != FAIR_METHOD:
        return "feed_version"
    try:
        made = datetime.strptime(str(doc.get("generated_at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return "feed_undated"
    if (now - made).total_seconds() > MAX_AGE_HOURS * 3600:
        return "feed_stale"
    return None


def factor_for(doc: Mapping[str, Any] | None, *, sport: Any, market: Any, fair: float,
               now: datetime | None = None) -> tuple[float | None, str]:
    """(factor, reason). factor is None when no correction applies; reason says why, for the counter."""
    now = now or datetime.now(timezone.utc)
    refused = _feed_refusal(doc, now)
    if refused:
        return None, refused
    assert doc is not None
    key = f"{str(sport or '').strip().lower()}|{str(market or '').strip().lower()}"
    held = ((doc.get("holdout") or {}).get("markets") or {}).get(key)
    if not isinstance(held, Mapping):
        return None, "market_not_held_out"
    if held.get("passes") is not True:
        return None, "holdout_not_passed"
    edges = doc.get("band_edges")
    if not isinstance(edges, list) or len(edges) < 2:
        return None, "feed_version"
    label = _band_label([float(e) for e in edges], fair)
    cell = (((doc.get("markets") or {}).get(key) or {}).get("bands") or {}).get(label or "")
    if not isinstance(cell, Mapping):
        return None, "band_absent"
    if cell.get("verdict") != "fair_high":
        return None, "band_not_fair_high"
    ratio = cell.get("ratio")
    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not (MIN_FACTOR <= float(ratio) < 1.0):
        return None, "factor_out_of_range"
    return float(ratio), "corrected"


def correct_entry(entry: dict[str, Any], *, sport: Any, market: Any, doc: Mapping[str, Any] | None,
                  current_mode: str, american_price, now: datetime | None = None) -> str:
    """Apply the switch's mode to one `modelled_fair[side]` entry in place. Returns the reason (for counting)."""
    if current_mode == "off":
        return "off"
    fair = entry.get("fair_probability")
    if isinstance(fair, bool) or not isinstance(fair, (int, float)) or not (0.0 < float(fair) < 1.0):
        return "no_fair"
    factor, reason = factor_for(doc, sport=sport, market=market, fair=float(fair), now=now)
    if factor is None:
        return reason
    corrected = round(float(fair) * factor, 4)
    info = {"factor": round(factor, 4), "source": "onesided_fair_latest", "mode": current_mode,
            "feed_generated_at": (doc or {}).get("generated_at")}
    if current_mode == "shadow":
        entry["fair_probability_corrected"] = corrected
        entry["correction"] = info
    else:
        entry["fair_probability_raw"] = float(fair)
        entry["fair_probability"] = corrected
        entry["fair_price"] = american_price(corrected)
        entry["correction"] = info
    return reason
