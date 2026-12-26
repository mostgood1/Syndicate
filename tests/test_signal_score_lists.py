"""Signal-score lists: needs per line, the display rank, bounded memory, empty Opportunity/Place with their reason, default off."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import syndicate.features.shared.signal_score_counts as ssc
import syndicate.features.shared.signal_score_lists as ssl

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def _rec(i, *, sport="nba", home="Hawks", away="Magic", mp=0.55, fp=0.6, bq=3, vc=None, ba=10, side="over", market="player_points", player="p", line=20.5, ct="2026-12-26T23:00:00Z"):
    key = f"ev1|{market}|{player}{i}|full|{side}|{line}"
    return {"k": key, "sport": sport, "kind": "prop", "gs": "pregame", "mp": mp, "fp": fp, "bq": bq, "vc": vc, "ba": ba, "px": -110, "bk": "draftkings",
            "t": "2026-12-26T10:00:00Z", "ct": ct, "ht": home, "at": away, "n2": 1.5}


def test_needs_name_every_rule_and_never_count_unknown_as_met():
    n = ssl.needs_for(_rec(1), "pregame")
    assert [x["need"] for x in n["opportunity"]] == ["has_sim", "cell_not_a_measured_loser", "two_or_more_books", "fresh_quote", "proven_signal"]
    assert n["unmet_for_opportunity"] == 1  # only the proven signal
    place = {x["need"]: x["status"] for x in n["place"]}
    assert place["price_gate"] == "unknown" and place["no_same_game_contradiction"] == "unknown" and place["opportunity"] == "unmet"


def test_unmet_counts_each_gap():
    bad = _rec(2, mp=None, vc=ssc.LOSES, bq=1, ba=99999)
    n = ssl.needs_for(bad, "pregame")
    assert n["unmet_for_opportunity"] == 5
    assert ssl.needs_for(_rec(3, ba=None), "pregame")["opportunity"][3]["status"] == "unknown"


def test_rank_puts_fewest_unmet_first_and_caps_lopsided_chance():
    good, nosim, lopsided = _rec(1, fp=0.55), _rec(2, mp=None, fp=0.99), _rec(3, fp=0.99, bq=3)
    ranks = sorted([("good", ssl.rank_key(good, "pregame")), ("nosim", ssl.rank_key(nosim, "pregame")), ("lop", ssl.rank_key(lopsided, "pregame"))], key=lambda x: x[1])
    assert ranks[-1][0] == "nosim"  # more unmet needs sorts last
    assert ssl.rank_key(lopsided, "pregame") < ssl.rank_key(good, "pregame")  # same needs, same books: higher chance first, but capped at 0.90


def test_builder_is_bounded_and_dedupes():
    b = ssl.ListsBuilder("2026-12-26")
    for i in range(500):
        b.add(_rec(i))
        b.add(_rec(i))  # repeat sighting
    files = b.files(now=NOW)
    assert b.lines == 500
    game = files["games"]["nba|2026-12-26|magic@hawks"]
    assert len(game["lines"]) == ssl.GAME_CAP and game["truncated"] is True
    cell = next(x for x in files["top"]["lists"] if x["stage"] == "all")
    assert len(cell["items"]) == ssl.TOP_N
    assert len(files["top"]["per_game"]["nba|2026-12-26|magic@hawks"]) == ssl.PER_GAME_TOP


def test_empty_opportunity_and_place_say_why_and_every_line_carries_needs():
    b = ssl.ListsBuilder("2026-12-26"); b.add(_rec(1))
    top = b.files(now=NOW)["top"]
    for stage, code in (("opportunity", "no_proven_signal"), ("place", "no_opportunity")):
        lst = next(x for x in top["lists"] if x["stage"] == stage)
        assert lst["items"] == [] and lst["empty_because"] == code and lst["empty_text"] == ssc.REASON_TEXT[code]
    item = next(x for x in top["lists"] if x["stage"] == "all")["items"][0]
    assert item["needs"]["opportunity"] and item["unmet_for_opportunity"] == 1 and item["p_use"] == item["p_market"]


def test_p_use_is_null_with_fewer_than_two_books():
    o = ssl.line_object(_rec(1, bq=1), "2026-12-26")
    assert o["p_market"] is None and o["p_use"] is None and o["score"] is None


def test_game_id_map_uses_certain_rows_only(tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("odds_event_id,match_odds,espn_id,kalshi_milestone_id\nev1,certain,401,K1\nev2,probable,402,K2\n")
    m = ssl.load_game_id_map(str(f))
    assert set(m) == {"ev1"}
    o = ssl.line_object(_rec(1), "2026-12-26", m)
    assert o["box_game_id"] == "401" and o["kalshi_milestone_id"] == "K1"
    assert ssl.load_game_id_map(str(tmp_path / "missing.csv")) == {}


def test_refresh_writes_lists_only_when_their_own_flag_is_on(tmp_path, monkeypatch):
    reports = tmp_path / "r"; pop = reports / "intelligence" / "opportunity_population"; pop.mkdir(parents=True)
    (pop / "2026-12-26__nba__part000.jsonl").write_text("\n".join(json.dumps(_rec(i)) for i in range(5)) + "\n")
    monkeypatch.setenv(ssc.ENV_FLAG, "on"); monkeypatch.delenv(ssl.ENV_FLAG, raising=False)
    ssc._last_lists.clear()
    out = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=reports, data_root=tmp_path / "d")
    assert "lists" not in out and not (tmp_path / "d" / "signal_score" / "top.json").exists()
    monkeypatch.setenv(ssl.ENV_FLAG, "on")
    out = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=reports, data_root=tmp_path / "d")
    assert out["lists"]["games_written"] == 1
    base = tmp_path / "d" / "signal_score"
    assert json.loads((base / "top.json").read_text())["lists"] and json.loads((base / "graded.json").read_text())["stages"]
    assert (base / "games" / "nba_2026_12_26_magic_hawks.json").exists()
    assert not list(base.rglob("*.tmp*"))


def test_stale_game_files_are_removed(tmp_path, monkeypatch):
    b = ssl.ListsBuilder("2026-12-26"); b.add(_rec(1))
    ssl.write_files(b.files(now=NOW), tmp_path)
    stale = tmp_path / "signal_score" / "games" / "old_game.json"; stale.write_text("{}")
    assert ssl.write_files(b.files(now=NOW), tmp_path)["games_removed"] == 1 and not stale.exists()


def test_a_lists_failure_never_breaks_the_counts(tmp_path, monkeypatch):
    reports = tmp_path / "r"; pop = reports / "intelligence" / "opportunity_population"; pop.mkdir(parents=True)
    (pop / "2026-12-26__nba__part000.jsonl").write_text(json.dumps(_rec(1)) + "\n")
    monkeypatch.setenv(ssc.ENV_FLAG, "on"); monkeypatch.setenv(ssl.ENV_FLAG, "on"); ssc._last_lists.clear()
    monkeypatch.setattr(ssl, "write_files", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk")))
    out = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=reports, data_root=tmp_path / "d")
    assert out["status"] == "written" and "lists_error" in out and (tmp_path / "d" / "signal_score" / "counts.json").exists()


def test_each_run_overwrites_and_only_one_small_daily_copy_is_kept(tmp_path, monkeypatch):
    import os, time
    reports = tmp_path / "r"; pop = reports / "intelligence" / "opportunity_population"; pop.mkdir(parents=True)
    (pop / "2026-12-26__nba__part000.jsonl").write_text(json.dumps(_rec(1)) + "\n")
    monkeypatch.setenv(ssc.ENV_FLAG, "on"); monkeypatch.setenv(ssl.ENV_FLAG, "on")
    root = tmp_path / "d"
    daily = root / "signal_score" / "daily"; daily.mkdir(parents=True)
    old, fresh_other = daily / "2026-11-01.json", daily / "2026-12-20.json"
    old.write_text("{}"); fresh_other.write_text("{}")
    orphan = daily / "2026-12-26.json.tmp999"; orphan.write_text("x"); os.utime(orphan, (time.time() - 7200,) * 2)
    for _ in range(3):
        ssc._last_lists.clear()
        ssc.refresh_counts("2026-12-26", now=NOW, reports_root=reports, data_root=root)
    base = root / "signal_score"
    files = sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file())
    assert files == ["counts.json", "daily/2026-12-20.json", "daily/2026-12-26.json", "games/nba_2026_12_26_magic_hawks.json", "graded.json", "top.json"]
