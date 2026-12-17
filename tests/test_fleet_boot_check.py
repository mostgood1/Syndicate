from scripts import fleet_boot_check as f


def _boom(*a):
    raise OSError("down")


def test_all_pass():
    r = f.run("http://x", 100, fetch=lambda u: 200, dbsize=lambda: 500, resolve=lambda h: True)
    assert r["ok"] and len(r["checks"]) == 3


def test_empty_redis_fails():
    r = f.run("http://x", 100, fetch=lambda u: 200, dbsize=lambda: 0, resolve=lambda h: True)
    assert not r["ok"] and [c["name"] for c in r["checks"] if not c["ok"]] == ["redis_dbsize"]


def test_unknown_probes_fail_closed():
    r = f.run("http://x", 100, fetch=_boom, dbsize=_boom, resolve=_boom)
    assert not any(c["ok"] for c in r["checks"])


def test_bad_status_and_dns_fail():
    r = f.run("http://x", 1, fetch=lambda u: 503, dbsize=lambda: 5, resolve=lambda h: False)
    assert [c["ok"] for c in r["checks"]] == [False, True, False]
