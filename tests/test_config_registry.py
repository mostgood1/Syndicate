"""Row 13b: books as data. config/books.json must equal the in-code constants, absent switch must be byte-identical,
and with the switch on a config edit must reach the reader (reachability, off != on)."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import book_shortlist, config_registry, odds_regions

SPORTS = ("nfl", "ncaaf", "mlb", "nba", "soccer")


@pytest.fixture(autouse=True)
def _fresh():
    config_registry.reset_for_tests()
    yield
    config_registry.reset_for_tests()


def test_config_equals_code_for_every_migrated_value():
    doc = config_registry.load("books")
    assert doc["prop_bookmakers"] == dict(odds_regions.PROP_BOOKMAKERS)
    assert tuple(doc["default_books"]) == book_shortlist.DEFAULT_BOOKS
    assert frozenset(doc["direct_feed_books"]) == book_shortlist.DIRECT_FEED_BOOKS


def test_no_prop_list_is_over_ten_books():
    for sport, value in config_registry.load("books")["prop_bookmakers"].items():
        assert len(value.split(",")) <= 10, sport   # an 11th book bills a second OddsAPI region


@pytest.mark.parametrize("sport", SPORTS)
def test_off_and_on_return_the_same_list(sport):
    off = odds_regions.prop_bookmakers(sport, env={})
    on = odds_regions.prop_bookmakers(sport, env={"SYNDICATE_CONFIG_BOOKS": "on"})
    assert off == on == odds_regions.PROP_BOOKMAKERS[sport]


def test_switch_absent_or_false_never_reads_the_file(tmp_path):
    env = {config_registry.CONFIG_DIR_ENV: str(tmp_path)}            # an empty dir: any read would raise
    assert odds_regions.prop_bookmakers("nfl", env=env) == odds_regions.PROP_BOOKMAKERS["nfl"]
    env["SYNDICATE_CONFIG_BOOKS"] = "0"
    assert odds_regions.prop_bookmakers("nfl", env=env) == odds_regions.PROP_BOOKMAKERS["nfl"]


def test_on_reads_an_edited_config_and_the_per_sport_env_still_wins(tmp_path):
    doc = dict(config_registry.load("books"))
    doc["prop_bookmakers"] = dict(doc["prop_bookmakers"], nfl="draftkings,fanduel")
    (tmp_path / "books.json").write_text(json.dumps(doc), encoding="utf-8")
    env = {config_registry.CONFIG_DIR_ENV: str(tmp_path), "SYNDICATE_CONFIG_BOOKS": "on"}
    assert odds_regions.prop_bookmakers("nfl", env=env) == "draftkings,fanduel"          # config reached the reader
    assert odds_regions.prop_bookmakers("mlb", env=env) == odds_regions.PROP_BOOKMAKERS["mlb"]
    env["SYNDICATE_NFL_PROP_BOOKMAKERS"] = "pinnacle"
    assert odds_regions.prop_bookmakers("nfl", env=env) == "pinnacle"                  # the per-sport env override wins
    env["SYNDICATE_NFL_PROP_BOOKMAKERS"] = ""
    assert odds_regions.prop_bookmakers("nfl", env=env) is None                        # "" still restores regions alone


def test_on_with_a_missing_file_fails_loudly_not_quietly(tmp_path):
    env = {config_registry.CONFIG_DIR_ENV: str(tmp_path), "SYNDICATE_CONFIG_BOOKS": "on"}
    with pytest.raises(FileNotFoundError):
        odds_regions.prop_bookmakers("nfl", env=env)


def test_a_sport_missing_from_config_gets_none_like_a_sport_missing_from_code(tmp_path):
    (tmp_path / "books.json").write_text(json.dumps({"prop_bookmakers": {}}), encoding="utf-8")
    env = {config_registry.CONFIG_DIR_ENV: str(tmp_path), "SYNDICATE_CONFIG_BOOKS": "on"}
    assert odds_regions.prop_bookmakers("wnba", env=env) is None
    assert odds_regions.prop_bookmakers("wnba", env={}) is None


def _shortlist_in_fresh_process(env_extra):
    import os
    import subprocess
    import sys

    code = (
        "import json;from syndicate.features.shared import book_shortlist as b;"
        "print(json.dumps([list(b.DEFAULT_BOOKS), sorted(b.DIRECT_FEED_BOOKS)]))"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith("SYNDICATE_CONFIG")}
    env.update(env_extra)
    out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_book_shortlist_is_byte_identical_off_and_reads_the_config_on(tmp_path):
    from syndicate.features.shared import book_shortlist

    off = _shortlist_in_fresh_process({})
    assert off == [list(book_shortlist.DEFAULT_BOOKS), sorted(book_shortlist.DIRECT_FEED_BOOKS)]
    doc = dict(config_registry.load("books"))
    same = _shortlist_in_fresh_process({"SYNDICATE_CONFIG_BOOKS": "on"})
    assert same == off                                         # on + unedited config == code
    doc["default_books"] = ["draftkings", "kalshi"]
    doc["direct_feed_books"] = ["kalshi"]
    (tmp_path / "books.json").write_text(json.dumps(doc), encoding="utf-8")
    edited = _shortlist_in_fresh_process(
        {"SYNDICATE_CONFIG_BOOKS": "on", config_registry.CONFIG_DIR_ENV: str(tmp_path)}
    )
    assert edited == [["draftkings", "kalshi"], ["kalshi"]]   # off != on: the reader is reachable
