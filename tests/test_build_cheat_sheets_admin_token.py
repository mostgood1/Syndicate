"""The builder proves it is the owner to the whole-site sign-in (measured 2026-12-31: no 12-31 sheet, every read refused)."""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_cheat_sheets_tok", ROOT / "scripts" / "build_cheat_sheets.py")
bcs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bcs)


class _Resp:
    def __init__(self, doc):
        self._b = json.dumps(doc).encode()

    def read(self, *a):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _capture(monkeypatch):
    seen = []

    def fake(req, timeout=None):
        seen.append(req)
        return _Resp({"rows": []})

    monkeypatch.setattr(bcs.urllib.request, "urlopen", fake)
    return seen


def test_rows_read_sends_the_token_to_loopback(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    seen = _capture(monkeypatch)
    bcs.fetch_rows("http://127.0.0.1:10000", "nba", None)
    assert seen[0].get_header("X-admin-token") == "t0k"


def test_token_is_never_sent_over_plain_http_off_box(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    seen = _capture(monkeypatch)
    bcs.fetch_rows("http://example.com", "nba", None)
    assert isinstance(seen[0], str)  # no header, so the plain URL goes out as it always did


def test_no_token_leaves_the_request_unchanged(monkeypatch):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("SYNDICATE_ADMIN_TOKEN", raising=False)
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    import _base_url

    monkeypatch.setattr(_base_url, "admin_token", lambda *a, **k: "", raising=False)
    assert bcs._auth_headers("http://127.0.0.1:10000/x") == {}
