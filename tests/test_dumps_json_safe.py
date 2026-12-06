"""`dumps_json_safe` gives the same text as walk-then-dump, and walks only when it must."""
from __future__ import annotations

import json
import math

import pytest

from syndicate.features.shared.json_safety import dumps_json_safe, json_safe_value

KW = dict(sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def _old(value):
    return json.dumps(json_safe_value(value), **KW)


@pytest.mark.parametrize("value", [
    {"a": [1, 2.5, {"b": None, "c": (1, 2)}], "z": "é", "n": 1e308},
    {"rows": [{"x": float("nan")}, {"y": float("inf")}, {"z": -math.inf}]},
    {"o": {1.5: "float key"}, "p": {float("nan"): 1}, "k": [float("nan")]},
    [{"d": __import__("datetime").date(2026, 12, 3)}],
])
def test_same_text_as_walk_then_dump(value):
    text, _ = dumps_json_safe(value, **KW)
    assert text == _old(value)


def test_walks_only_with_a_non_finite_float():
    assert dumps_json_safe({"a": [1.0, 2]}, **KW)[1] is False
    assert dumps_json_safe({"a": [1.0, float("nan")]}, **KW)[1] is True
    assert dumps_json_safe({"a": float("inf")}, **KW) == ('{"a":null}', True)


def test_an_explicit_allow_nan_keeps_the_old_path():
    text, walked = dumps_json_safe({"a": float("nan")}, allow_nan=True, **KW)
    assert (text, walked) == ('{"a":null}', True)


def test_numpy_style_float_subclass():
    class F(float):
        pass
    value = {"a": F(1.25), "b": F("nan")}
    assert dumps_json_safe(value, **KW)[0] == _old(value)


def test_the_query_route_reports_which_path_ran(monkeypatch):
    """off != on on the real exit: the stage line says whether the NaN walk ran, and a NaN still
    reaches the client as null."""
    from syndicate.app import create_app
    import tests.test_intelligence_query_serialize_once as so

    app = create_app()
    app.testing = True
    _, stages = so._post(app, so.PAGE_BODY)
    assert stages and stages[-1]["nan_walk"] is False
    recorded = so._recorded_board

    def with_nan():
        board = recorded()
        board["ranked_all"][0]["nan_probe"] = float("nan")
        return board

    monkeypatch.setattr(so, "_recorded_board", with_nan)
    body, stages = so._post(app, so.PAGE_BODY)
    assert stages[-1]["nan_walk"] is True
    assert b"NaN" not in body and b'"nan_probe":null' in body


def test_the_embed_text_is_unchanged():
    from jinja2.utils import htmlsafe_json_dumps

    from syndicate.blueprints.intelligence import _embed_json_text

    for payload in ({"a": "</script>&'", "b": [1.5, None]}, {"r": [{"line": float("nan")}], "d": __import__("datetime").date(2026, 12, 3)}):
        old = str(htmlsafe_json_dumps(json_safe_value(payload), dumps=lambda obj, **kw: json.dumps(obj, default=str, **kw)))
        assert _embed_json_text(payload) == old


def test_nonfinite_paths_names_the_fields():
    from syndicate.features.shared.json_safety import nonfinite_paths

    tree = {"ranked_all": [{"quote": {"line": float("nan")}}, {"quote": {"line": float("inf")}}, {"x": 1.0}],
            "meta": {"ev": float("-inf")}, "ok": 2.0}
    assert nonfinite_paths(tree) == {"ranked_all[].quote.line": 2, "meta.ev": 1}
    assert nonfinite_paths({"a": [1.0, "b"]}) == {}


def test_the_route_logs_the_paths_once(monkeypatch):
    import syndicate.blueprints.intelligence as intel
    from syndicate.app import create_app
    import tests.test_intelligence_query_serialize_once as so

    app = create_app()
    app.testing = True
    recorded = so._recorded_board

    def with_nan():
        board = recorded()
        board["ranked_all"][0]["nan_probe"] = float("nan")
        return board

    monkeypatch.setattr(so, "_recorded_board", with_nan)
    monkeypatch.setattr(intel, "_nonfinite_logged_at", 0.0)
    lines = []
    monkeypatch.setattr(intel, "_log_nonfinite_paths", lambda p, _real=intel._log_nonfinite_paths: lines.append(1) or _real(p))
    so._post(app, so.PAGE_BODY)
    assert lines == [1]
    assert intel._nonfinite_logged_at > 0


def test_a_nan_line_no_longer_forces_the_walk(monkeypatch):
    """2026-12-05: the only non-finite floats on the served board were row `line`s. Nulled at hydrate, the
    poll takes the fast path, and the bytes are what the walk produced."""
    import syndicate.blueprints.intelligence as intel
    from syndicate.app import create_app
    import tests.test_intelligence_query_serialize_once as so

    app = create_app()
    app.testing = True
    recorded = so._recorded_board

    def with_nan_line():
        board = recorded()
        board["ranked_all"][0]["line"] = float("nan")
        cards = (board.get("board_contract") or {}).get("cards") or []
        assert cards, "the fixture must carry board_contract cards for this test to mean anything"
        cards[0]["line"] = float("nan")
        return board

    monkeypatch.setattr(so, "_recorded_board", with_nan_line)
    body, stages = so._post(app, so.PAGE_BODY)
    assert stages[-1]["nan_walk"] is False
    assert b"NaN" not in body

    payload = {"ranked_all": [{"line": float("inf")}, {"line": 1.5}], "by_sport": {"nba": [{"line": float("nan")}]},
               "board_contract": {"cards": [{"line": float("nan")}]}, "top_live_opportunities": [{"line": float("inf")}]}
    intel._null_nonfinite_row_lines(payload)
    assert payload == {"ranked_all": [{"line": None}, {"line": 1.5}], "by_sport": {"nba": [{"line": None}]},
                       "board_contract": {"cards": [{"line": None}]}, "top_live_opportunities": [{"line": None}]}
