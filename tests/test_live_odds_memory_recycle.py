from scripts.run_live_odds_refresh_worker import _memory_recycle_decision as decide

ON = {"SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB": "2048"}


def test_off_by_default_even_when_far_over():
    assert decide(rss_mb=9000, uptime_seconds=99999, children=[], env={}) == (False, "disabled")
    assert decide(rss_mb=9000, uptime_seconds=99999, children=[], env={"SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB": "0"})[1] == "disabled"
    assert decide(rss_mb=9000, uptime_seconds=99999, children=[], env={"SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB": "junk"})[1] == "disabled"


def test_on_fires_only_when_over_old_enough_and_childless():
    assert decide(rss_mb=2500, uptime_seconds=4000, children=[], env=ON) == (True, "recycle")
    assert decide(rss_mb=1500, uptime_seconds=4000, children=[], env=ON) == (False, "below_threshold")
    assert decide(rss_mb=2500, uptime_seconds=60, children=[], env=ON) == (False, "min_uptime")
    assert decide(rss_mb=2500, uptime_seconds=4000, children=[123], env=ON) == (False, "children_running")


def test_unknowns_refuse():
    assert decide(rss_mb=None, uptime_seconds=4000, children=[], env=ON) == (False, "rss_unknown")
    assert decide(rss_mb=2500, uptime_seconds=4000, children=None, env=ON) == (False, "children_unknown")
