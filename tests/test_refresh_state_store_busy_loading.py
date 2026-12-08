"""BusyLoadingError wait in refresh_state_store._execute_keyvalue_operation (lane fleet-ops-owner, 2026-12-08)."""
import pytest
# --- busy-loading wait (lane fleet-ops-owner, 2026-12-08) -------------------------------------------
def _busy_harness(monkeypatch, outcomes, wait_env):
    import redis

    from syndicate.features.shared import refresh_state_store as rss

    if wait_env is None:
        monkeypatch.delenv("SYNDICATE_KEYVALUE_BUSY_LOADING_WAIT_SECONDS", raising=False)
    else:
        monkeypatch.setenv("SYNDICATE_KEYVALUE_BUSY_LOADING_WAIT_SECONDS", wait_env)
    calls = {"n": 0}

    class _FakeClient:
        pass

    class _Cached:
        def __call__(self):
            return _FakeClient()

        def cache_clear(self):
            pass

    monkeypatch.setattr(rss, "_get_keyvalue_client", _Cached())

    def op(_client):
        i = calls["n"]
        calls["n"] += 1
        o = outcomes[min(i, len(outcomes) - 1)]
        if o == "busy":
            raise redis.exceptions.BusyLoadingError("Redis is loading the dataset in memory")
        return o

    clock = {"t": 0.0}
    slept = []

    def fake_sleep(s):
        slept.append(s)
        clock["t"] += s

    def run():
        return rss._execute_keyvalue_operation(op, _sleep=fake_sleep, _monotonic=lambda: clock["t"])

    return run, calls, slept


def test_busy_loading_off_by_default_raises_after_the_one_immediate_retry(monkeypatch):
    import redis

    run, calls, slept = _busy_harness(monkeypatch, ["busy", "busy", "ok"], None)
    with pytest.raises(redis.exceptions.BusyLoadingError):
        run()
    assert calls["n"] == 2 and slept == []


def test_busy_loading_wait_on_recovers_when_redis_finishes_loading(monkeypatch):
    run, calls, slept = _busy_harness(monkeypatch, ["busy"] * 6 + ["ok"], "60")
    assert run() == "ok"
    assert slept and sum(slept) < 60


def test_busy_loading_wait_gives_up_after_the_budget(monkeypatch):
    import redis

    run, calls, slept = _busy_harness(monkeypatch, ["busy"], "5")
    with pytest.raises(redis.exceptions.BusyLoadingError):
        run()
    assert sum(slept) <= 5.0 + 1e-9


def test_busy_loading_wait_does_not_swallow_other_errors(monkeypatch):
    from syndicate.features.shared import refresh_state_store as rss

    monkeypatch.setenv("SYNDICATE_KEYVALUE_BUSY_LOADING_WAIT_SECONDS", "60")

    def op(_client):
        raise ValueError("not a redis error")

    monkeypatch.setattr(rss, "_get_keyvalue_client", type("C", (), {"__call__": lambda s: object(), "cache_clear": lambda s: None})())
    with pytest.raises(ValueError):
        rss._execute_keyvalue_operation(op, _sleep=lambda s: None)


@pytest.mark.parametrize("raw,expect", [("", 0.0), ("0", 0.0), ("-3", 0.0), ("nan", 0.0), ("abc", 0.0), ("45", 45.0), ("9999", 300.0)])
def test_busy_loading_wait_parse(monkeypatch, raw, expect):
    from syndicate.features.shared import refresh_state_store as rss

    monkeypatch.setenv("SYNDICATE_KEYVALUE_BUSY_LOADING_WAIT_SECONDS", raw)
    assert rss._busy_loading_wait_seconds() == expect
