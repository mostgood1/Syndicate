"""SYNDICATE_WEB_WARM_PATHS (2026-12-10): a fresh web worker asks its own app for the slow sport pages once."""

from __future__ import annotations

import importlib.util
import pathlib
import types

from flask import Flask

_SRC = pathlib.Path(__file__).resolve().parents[1] / "gunicorn.conf.py"
_spec = importlib.util.spec_from_file_location("gunicorn_conf_warm", _SRC)
conf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(conf)


def test_off_unless_paths_are_set(monkeypatch):
    monkeypatch.delenv("SYNDICATE_WEB_WARM_PATHS", raising=False)
    assert conf.page_warm_paths() == []
    assert conf.install_page_warm(types.SimpleNamespace(wsgi=object())) == "disabled"
    monkeypatch.setenv("SYNDICATE_WEB_WARM_PATHS", " /ncaaf, /nfl ,nope, ")
    assert conf.page_warm_paths() == ["/ncaaf", "/nfl"]
    assert conf.install_page_warm(types.SimpleNamespace()) == "no_app"


def test_delay_parses_with_a_safe_default(monkeypatch):
    monkeypatch.setenv("SYNDICATE_WEB_WARM_DELAY_S", "junk")
    assert conf.page_warm_delay_seconds() == 5.0
    monkeypatch.setenv("SYNDICATE_WEB_WARM_DELAY_S", "-3")
    assert conf.page_warm_delay_seconds() == 0.0


def test_warm_requests_each_path_once_and_survives_a_failing_page(monkeypatch):
    app = Flask(__name__)
    seen = []

    @app.get("/ok")
    def ok():
        from flask import request

        seen.append(request.headers.get("X-Syndicate-Warm"))
        return "fine"

    @app.get("/boom")
    def boom():
        raise RuntimeError("x")

    logged = []
    monkeypatch.setattr(conf, "_log", lambda event, payload: logged.append((event, payload)))
    slept = []
    out = conf._warm_pages(app, ["/ok", "/boom", "/missing"], delay_s=2.5, sleep=slept.append)
    assert slept == [2.5]
    assert [(e["path"], e["status"]) for e in out] == [("/ok", 200), ("/boom", 500), ("/missing", 404)]
    assert seen == ["1"]
    assert [ev for ev, _ in logged] == ["WEB_PAGE_WARM"] * 3


def test_post_worker_init_arms_it(monkeypatch):
    monkeypatch.setenv("SYNDICATE_WEB_WARM_PATHS", "/ok")
    started = []
    monkeypatch.setattr(conf.threading, "Thread", lambda **kw: types.SimpleNamespace(start=lambda: started.append(kw)))
    assert conf.install_page_warm(types.SimpleNamespace(wsgi=object())) == "armed"
    assert started and started[0]["daemon"] is True and started[0]["args"][1] == ["/ok"]
