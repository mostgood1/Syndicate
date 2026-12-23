"""The one-day probe must never print the API key, a URL or a header, on any path (errors included)."""
import importlib.util
import sys
from pathlib import Path

import pytest
import requests

SPEC = importlib.util.spec_from_file_location(
    "ncaab_props_price_probe", Path(__file__).resolve().parent.parent / "scripts" / "ncaab_props_price_probe.py")
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)
KEY = "SECRETKEY123456"


class _Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._b, self.headers = status, body, headers or {}

    def json(self):
        return self._b


def _run(monkeypatch, capsys, get, argv):
    monkeypatch.setenv("ODDS_API_KEY", KEY)
    monkeypatch.setattr(probe.requests, "get", get)
    monkeypatch.setattr(sys, "argv", ["probe", *argv])
    try:
        probe.main()
    except SystemExit as exc:
        print(exc.code)
    out = capsys.readouterr()
    return out.out + out.err


def test_http_error_prints_no_key(monkeypatch, capsys):
    assert KEY not in _run(monkeypatch, capsys, lambda *a, **k: _Resp(401), ["--date", "2026-12-30"])


def test_network_error_prints_no_key(monkeypatch, capsys):
    def boom(url, **k):
        raise requests.ConnectionError(f"failed {url}?apiKey={k['params']['apiKey']}")
    assert KEY not in _run(monkeypatch, capsys, boom, ["--date", "2026-12-30"])


def test_dry_run_makes_only_the_free_call_and_counts(monkeypatch, capsys):
    calls = []

    def get(url, **k):
        calls.append(url)
        return _Resp(200, [{"id": "a"}, {"id": "b"}])
    out = _run(monkeypatch, capsys, get, ["--date", "2026-12-30"])
    assert len(calls) == 1 and calls[0].endswith("/events")
    assert "events=2" in out and "worst_case_credits=24" in out and KEY not in out


def test_live_stops_before_passing_cap(monkeypatch, capsys, tmp_path):
    n = []

    def get(url, **k):
        if url.endswith("/events"):
            return _Resp(200, [{"id": str(i)} for i in range(5)])
        n.append(url)
        return _Resp(200, {"bookmakers": []}, {"x-requests-last": "12"})
    out = _run(monkeypatch, capsys, get, ["--date", "2026-12-30", "--live", "--max-credits", "24", "--out-dir", str(tmp_path)])
    assert len(n) == 2 and "STOP" in out and KEY not in out


def test_live_requires_cap(monkeypatch, capsys):
    out = _run(monkeypatch, capsys, lambda *a, **k: _Resp(200, []), ["--date", "2026-12-30", "--live"])
    assert "--max-credits" in out
