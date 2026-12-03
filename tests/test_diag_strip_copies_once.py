"""`_drop_unconsumed_row_diagnostics` copies a row at most once and gives the same output as the
old copy-per-step version (2026-12-03), without touching the source rows."""
from __future__ import annotations

import copy
import itertools

import syndicate.blueprints.intelligence as intel


def _old_strip_row(row):
    if not isinstance(row, dict):
        return row
    if any(k in row for k in intel._UNCONSUMED_ROW_DIAGNOSTICS):
        row = {k: v for k, v in row.items() if k not in intel._UNCONSUMED_ROW_DIAGNOSTICS}
    quote = row.get("quote")
    if isinstance(quote, dict) and any(k in quote for k in intel._UNCONSUMED_QUOTE_FIELDS):
        row = dict(row)
        row["quote"] = {k: v for k, v in quote.items() if k not in intel._UNCONSUMED_QUOTE_FIELDS}
    movement = row.get("movement")
    if isinstance(movement, dict) and any(
        movement.get(k) is None for k in intel._ALL_NULL_MOVEMENT_FIELDS if k in movement
    ):
        row = dict(row)
        row["movement"] = {k: v for k, v in movement.items()
                           if not (k in intel._ALL_NULL_MOVEMENT_FIELDS and v is None)}
    for alias, canonical in intel._REBUILDABLE_ROW_ALIASES:
        if alias in row and canonical in row and row[alias] == row[canonical]:
            row = dict(row)
            row.pop(alias, None)
    return row


def _rows():
    diag = sorted(intel._UNCONSUMED_ROW_DIAGNOSTICS)[0]
    qf = sorted(intel._UNCONSUMED_QUOTE_FIELDS)[0]
    mf = sorted(intel._ALL_NULL_MOVEMENT_FIELDS)[0]
    out = []
    for d, q, m, a in itertools.product([0, 1], repeat=4):
        row = {"market": "spreads", "event_id": "e1", "display_name": "X -1.5", "keep": 1}
        if d:
            row[diag] = "x"
        if q:
            row["quote"] = {qf: 1, "price": -110}
        if m:
            row["movement"] = {mf: None, "other": 2}
        if a:
            row.update(market_key="spreads", game_pk="e1", selection="X -1.5")
        out.append(row)
    out.append({"market_key": "a", "market": "b"})
    out.append("not a row")
    return out


def test_same_output_and_sources_untouched():
    rows = _rows()
    before = copy.deepcopy(rows)
    payload = {"ranked_all": rows, "top_opportunities": list(rows)}
    got = intel._drop_unconsumed_row_diagnostics(payload)
    assert rows == before
    want = [_old_strip_row(r) for r in copy.deepcopy(before)]
    assert got["ranked_all"] == want
    assert [list(r) if isinstance(r, dict) else r for r in got["ranked_all"]] == \
           [list(r) if isinstance(r, dict) else r for r in want]  # key order too
    untouched = got["ranked_all"][0]
    assert untouched is rows[0]  # nothing to strip: no copy at all
