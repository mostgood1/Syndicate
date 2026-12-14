"""The inlined compare in `encode_row_refs` gives the SAME encoding as before.

Lane board-memory-owner, 2026-12-08: the row_refs stage was p50 257 ms on the
fleet's requests that send `row_refs`. The per-field loop now checks identity and
same-typed scalars inline and calls `_same_on_wire` only for containers, and
`_key_order` takes a C-level set union when keys are sorted. Neither may change a
byte: this file holds the old loop as the reference and compares on randomized
rows that hit every branch (-0.0, NaN, bool vs int, nested key order, missing,
dropped and extra keys, duplicate and absent pick ids).
"""

from __future__ import annotations

import json
import math
import random

import pytest

from syndicate.features.shared import response_row_refs as rr


def _reference_encode(response, *, sort_keys=True):
    """`encode_row_refs` as it was on main 9aecc6ebb (only the loop body differs)."""
    source = response.get(rr.ROW_REF_SOURCE)
    index_of = {}
    for i, row in enumerate(source):
        pid = row.get(rr.ROW_REF_KEY)
        if isinstance(pid, str) and pid:
            index_of[pid] = None if pid in index_of else i
    out = dict(response)
    refs = {}
    for path in rr.ROW_REF_LISTS:
        parent, child = rr._split_path(path)
        container = out if child is None else out.get(parent)
        leaf = parent if child is None else child
        if not isinstance(container, dict):
            continue
        rows = container.get(leaf)
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
            continue
        seen = {}
        for row in rows:
            for key in row:
                seen.setdefault(key, None)
        if any(not isinstance(k, str) for k in seen):
            continue
        order = sorted(seen) if sort_keys else rr._key_order(rows, sort_keys=False)
        if order is None:
            continue
        in_order = set(order)
        index, patches, drops = [], [], {}
        for n, row in enumerate(rows):
            pid = row.get(rr.ROW_REF_KEY)
            i = index_of.get(pid) if isinstance(pid, str) else None
            if i is None:
                index.append(None)
                patches.append(dict(row))
                continue
            base = source[i]
            patch = {}
            for k, v in row.items():
                bv = base.get(k, rr._MISSING)
                if bv is rr._MISSING or not rr._same_value(v, bv, 0):
                    patch[k] = v
            gone = [k for k in base if k in in_order and k not in row]
            index.append(i)
            patches.append(patch or None)
            if gone:
                drops[str(n)] = gone
        spec = {"from": rr.ROW_REF_SOURCE, "index": index, "order": order, "patch": patches}
        if drops:
            spec["drop"] = drops
        refs[path] = spec
        if child is None:
            out[leaf] = None
        else:
            container = dict(container)
            container[leaf] = None
            out[parent] = container
    if not refs:
        return response
    out[rr.RESPONSE_KEY] = refs
    return out


_SCALARS = [0, 1, True, False, 0.0, -0.0, 1.5, float("nan"), "a", "", None]


def _value(rnd, depth=0):
    roll = rnd.random()
    if depth < 2 and roll < 0.15:
        keys = rnd.sample(["x", "y", "z", "w"], rnd.randint(0, 3))
        return {k: _value(rnd, depth + 1) for k in keys}
    if depth < 2 and roll < 0.25:
        return [_value(rnd, depth + 1) for _ in range(rnd.randint(0, 3))]
    return rnd.choice(_SCALARS)


def _variant(rnd, value):
    """The same object, an equal copy, a reordered copy, or something else."""
    roll = rnd.random()
    if roll < 0.4:
        return value
    if roll < 0.6:
        return json.loads(json.dumps(value)) if not _has_nan(value) else value
    if roll < 0.7 and isinstance(value, dict) and len(value) > 1:
        return dict(reversed(list(value.items())))
    return _value(rnd)


def _has_nan(value):
    if isinstance(value, float):
        return math.isnan(value)
    if isinstance(value, dict):
        return any(_has_nan(v) for v in value.values())
    if isinstance(value, list):
        return any(_has_nan(v) for v in value)
    return False


def _board(seed):
    rnd = random.Random(seed)
    keys = [f"k{n}" for n in range(12)]
    ranked = []
    for i in range(60):
        row = {"pick_id": rnd.choice([f"p{i}", f"p{i}", f"p{i}", "dup", None])}
        for k in rnd.sample(keys, rnd.randint(4, 12)):
            row[k] = _value(rnd)
        ranked.append(row)

    def derived(n):
        out = []
        for _ in range(n):
            base = rnd.choice(ranked)
            row = {}
            for k, v in base.items():
                if rnd.random() < 0.1:
                    continue  # dropped key
                row[k] = _variant(rnd, v)
            if rnd.random() < 0.3:
                row[rnd.choice(["extra", "k3", "gate"])] = _value(rnd)
            if rnd.random() < 0.05:
                row["pick_id"] = "unknown"
            out.append(row)
        return out

    return {
        "ranked_all": ranked,
        "top_opportunities": derived(40),
        "top_live_opportunities": derived(20),
        "board_contract": {"cards": derived(50), "meta": 1},
    }


def _wire(value):
    return json.dumps(value, sort_keys=False, default=str)


@pytest.mark.parametrize("seed", range(40))
def test_fast_path_matches_the_old_loop_byte_for_byte(seed):
    board = _board(seed)
    for sort_keys in (True, False):
        assert _wire(rr.encode_row_refs(board, sort_keys=sort_keys)) == _wire(
            _reference_encode(board, sort_keys=sort_keys)
        )


@pytest.mark.parametrize("seed", range(10))
def test_fast_path_still_round_trips(seed):
    board = _board(seed)
    encoded = rr.encode_row_refs(board, sort_keys=False)
    rebuilt = rr.decode_row_refs(json.loads(_wire(encoded)))
    assert _wire(rebuilt) == _wire(json.loads(_wire(board)))


def test_non_string_key_still_sends_the_list_whole():
    board = {"ranked_all": [{"pick_id": "a", "v": 1}], "top_opportunities": [{"pick_id": "a", 1: 2}]}
    assert rr.encode_row_refs(board, sort_keys=True) is board
