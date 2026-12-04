"""
Context: Syndicate Simulation System
See: docs/ai_context/architecture.md

Role:
- Recursively replaces non-finite floats (NaN/Infinity/-Infinity) with
  None so a response tree is safe to serialize as strict JSON.

Constraints:
- Pure, stateless, no I/O -- safe to call from any response path.
"""

from __future__ import annotations

import math


def json_safe_value(value: object) -> object:
    """Recursively replace NaN/Infinity/-Infinity with None.

    Found live 2026-07-31 (syndicate/blueprints/intelligence.py's board
    response): a pandas-derived line/odds value reached a response as a
    real Python float('nan'). Python's json.dumps happily serializes that
    as the bareword `NaN` -- valid to Python's own lenient json.loads, but
    not valid JSON per spec, so a browser's strict JSON.parse throws a
    SyntaxError on the ENTIRE payload the instant it hits that one token,
    anywhere in the tree, with the fetch itself reporting success (200)
    and no console/network error to point at the real cause.

    Recurred live 2026-08-04 in a second, unrelated response path
    (syndicate/blueprints/ask_the_syndicate.py's /api/syndicate/query --
    the Ask-the-Syndicate board embed) that had never been wired through
    the original fix, which only covered syndicate/blueprints/intelligence.py's
    own response paths. Moved here (out of blueprints/intelligence.py) and
    wired into the Flask app's own JSON provider (syndicate/app.py) so
    every jsonify() call across every current and future blueprint is
    covered automatically -- not a call-site-by-call-site defensive net
    that a new blueprint can silently fall outside of again.
    """
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {key: json_safe_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe_value(item) for item in value]
    return value


def dumps_json_safe(value: object, **kwargs: object) -> tuple[str, bool]:
    """`json.dumps(json_safe_value(value), **kwargs)`, without the walk when it is not needed.

    Returns `(text, walked)`. The common tree holds no non-finite float, and then the walk only
    copies every dict and list for nothing: measured 2026-12-03 on the board page's poll (58.8 MB
    of JSON), the walk took 4.0 s and the dump 2.8 s. So the dump runs FIRST with
    `allow_nan=False`, which raises `ValueError` at the first NaN / Infinity (value or float key);
    only then is the tree walked and dumped as before. The text is byte-identical either way: the
    walk changes nothing but non-finite floats, and a tree with none dumps the same with or
    without it. A caller that sets `allow_nan` itself gets the old path unchanged.
    """
    import json

    if "allow_nan" in kwargs:
        return json.dumps(json_safe_value(value), **kwargs), True  # type: ignore[arg-type]
    try:
        return json.dumps(value, allow_nan=False, **kwargs), False  # type: ignore[arg-type]
    except ValueError:
        return json.dumps(json_safe_value(value), **kwargs), True  # type: ignore[arg-type]


def nonfinite_paths(value: object, limit: int = 8) -> dict[str, int]:
    """Where the non-finite floats in a tree sit, as generalised paths (list indices folded to `[]`) with counts.

    Diagnostic only (2026-12-04): after `dumps_json_safe` loaded, all 12 board polls read still had to walk, so
    something on the board carries a NaN / Infinity. This names the field so it can be fixed at its writer. The
    `limit` most common paths are returned.
    """
    counts: dict[str, int] = {}
    stack: list[tuple[object, str]] = [(value, "")]
    while stack:
        node, path = stack.pop()
        if isinstance(node, float):
            if not math.isfinite(node):
                counts[path or "$"] = counts.get(path or "$", 0) + 1
        elif isinstance(node, dict):
            for key, item in node.items():
                if isinstance(item, (dict, list, tuple, float)):
                    stack.append((item, f"{path}.{key}" if path else str(key)))
        elif isinstance(node, (list, tuple)):
            for item in node:
                if isinstance(item, (dict, list, tuple, float)):
                    stack.append((item, f"{path}[]"))
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:limit])
