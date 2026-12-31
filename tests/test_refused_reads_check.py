import datetime as dt

from scripts import refused_reads_check as r

NOW = dt.datetime(2026, 12, 31, 18, 0, tzinfo=dt.timezone.utc)


def _line(ts, status, ua, path="/api/board/game-chips?x=1", ip="127.0.0.1"):
    return f'{ts}.000Z {ip} - - [31/Dec/2026:12:00:00 -0600] "GET {path} HTTP/1.1" {status} 41 "-" "{ua}" 3ms'


def test_counts_only_recent_script_refusals_from_loopback():
    lines = [_line("2026-12-31T17:50:00", 401, "Python-urllib/3.11"),
             _line("2026-12-31T17:51:00", 403, "curl/8.5.0", "/api/ask/talk"),
             _line("2026-12-31T17:52:00", 401, "Mozilla/5.0 (X11)"),                    # a browser: not this
             _line("2026-12-31T17:53:00", 200, "Python-urllib/3.11"),                    # allowed
             _line("2026-12-31T16:00:00", 401, "Python-urllib/3.11"),                    # outside the window
             _line("2026-12-31T17:54:00", 401, "Python-urllib/3.11", ip="203.0.113.9")]  # not loopback
    got = r.refused(lines, NOW, 60)
    assert sum(got.values()) == 2
    assert ("GET", "/api/board/game-chips", "Python-urllib/3.11") in got


def test_compose_names_the_paths():
    subject, body = r.compose(r.refused([_line("2026-12-31T17:50:00", 401, "Python-urllib/3.11")] * 3, NOW, 60), 60)
    assert "3 scheduled read(s)" in subject and "/api/board/game-chips" in body
