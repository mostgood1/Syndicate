"""Saved prop pulls fill a missing DraftKings/Fanatics price on a candidate: exact match only, before kickoff, <= 90 min old, stamped."""
import json
from datetime import datetime, timedelta, timezone

from syndicate.features.scenario import saved_pulls as SP
from syndicate.features.scenario import ticket_sources as S
from syndicate.features.scenario import ticket_talk as T

NOW = datetime(2026, 12, 27, 17, 25, tzinfo=timezone.utc)
KICK = "2026-12-27T18:00:00Z"


def cand(player="Jerry Jeudy", market="Receptions", line=4.5, side="over", price=None, ev="E1", commence=KICK):
    return {"family": "prop", "market": market, "player": player, "side": side, "line": line, "event_id": ev, "commence_time": commence,
            "matchup": "CLE @ BAL", "dk_fanatics": price}


def pull(book="draftkings", player="Jerry Jeudy", base="player_receptions", line=4.5, price=-140, at="2026-12-27T16:42:00+00:00", ev="E1", side="over"):
    return {"captured_at": at, "event_id": ev, "bookmaker": book, "base_market": base, "player": player, "side": side, "line": line, "price": price}


def test_fills_exact_match_and_stamps_capture_time():
    c = [cand()]
    n = SP.overlay(c, [pull()], now=NOW)
    q = c[0]["dk_fanatics"]
    assert n["filled"] == 1 and q["price"] == -140 and q["book"] == "draftkings" and q["captured_at"] == "2026-12-27T16:42:00Z" and q["source"] == "saved pull"
    assert q["age_seconds"] == 43 * 60


def test_takes_the_better_of_the_two_books():
    c = [cand()]
    SP.overlay(c, [pull(price=-140), pull(book="fanatics", price=-120)], now=NOW)
    assert c[0]["dk_fanatics"]["book"] == "fanatics"


def test_latest_capture_per_book_wins():
    c = [cand()]
    SP.overlay(c, [pull(price=-200, at="2026-12-27T16:00:00+00:00"), pull(price=-150, at="2026-12-27T16:50:00+00:00")], now=NOW)
    assert c[0]["dk_fanatics"]["price"] == -150


def test_never_overwrites_a_grid_price():
    grid = {"book": "draftkings", "price": -110, "label": "DraftKings"}
    c = [cand(price=grid)]
    SP.overlay(c, [pull()], now=NOW)
    assert c[0]["dk_fanatics"] == grid


def test_not_after_kickoff_and_not_older_than_90_minutes():
    started, old = [cand()], [cand()]
    assert SP.overlay(started, [pull()], now=NOW + timedelta(minutes=40))["filled"] == 0 and started[0]["dk_fanatics"] is None
    assert SP.overlay(old, [pull(at="2026-12-27T15:50:00+00:00")], now=NOW)["filled"] == 0 and old[0]["dk_fanatics"] is None


def test_line_player_market_and_side_must_match_exactly():
    for p in (pull(line=5.5), pull(player="Jerry Jeudy Jr."), pull(base="player_reception_yds"), pull(ev="E2")):
        c = [cand()]
        n = SP.overlay(c, [p], now=NOW)
        if p["player"] == "Jerry Jeudy Jr.":
            assert n["filled"] == 1          # a suffix is the same player
        else:
            assert n["filled"] == 0 and c[0]["dk_fanatics"] is None
    under = [cand(side="under")]
    assert SP.overlay(under, [pull(side="over")], now=NOW)["filled"] == 0          # an over quote never prices an under
    assert SP.overlay(under, [pull(side="under")], now=NOW)["filled"] == 1


def test_two_spellings_that_could_match_get_no_price():
    c = [cand(player="Mike Williams")]
    n = SP.overlay(c, [pull(player="Mike Williams"), pull(player="Mike Williams Jr.")], now=NOW)
    assert n["ambiguous_name"] == 1 and c[0]["dk_fanatics"] is None


def test_reader_keeps_only_recent_book_rows(tmp_path):
    d = tmp_path / "nfl_source" / "tracking" / "alt_ladders"
    d.mkdir(parents=True)
    rows = [pull(), pull(book="bovada"), pull(at="2026-12-26T19:12:00+00:00")]
    (d / "2026-12-27.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\nnot json\n")
    got = SP.read_saved_pulls("nfl", "2026-12-27", now=NOW, root=tmp_path)
    assert len(got) == 1 and got[0]["bookmaker"] == "draftkings"
    assert SP.read_saved_pulls("nfl", "2026-12-28", now=NOW, root=tmp_path) == []


def test_ask_carries_the_capture_time_and_drops_a_saved_price_after_kickoff():
    game = {"home": "Baltimore Ravens", "away": "Cleveland Browns", "home_abbr": "BAL", "away_abbr": "CLE", "event_id": "E1"}
    future = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    q = {"book": "draftkings", "price": -140, "captured_at": "2026-12-27T16:42:00Z", "source": "saved pull"}
    c = {**cand(commence=future), "dk_fanatics": q}
    c["matchup"] = "CLE @ BAL"
    offers = S.offers_for(game, [c])
    assert offers and offers[0]["prices"] == {"draftkings": -140} and offers[0]["asof"] == {"draftkings": "2026-12-27T16:42:00Z"}
    c2 = {**c, "commence_time": "2020-01-01T00:00:00Z"}
    assert S.offers_for(game, [c2])[0]["prices"] == {}
    leg = T.with_offer({"kind": "player", "player": "Jerry Jeudy", "stat": "rec", "side": "over", "line": 4.5, "plus": 5, "price": None, "book": None, "source": "ours"}, offers, "draftkings")
    assert leg["price"] == -140 and leg["asof"] == "2026-12-27T16:42:00Z"
    assert T.pulled_minutes(None) is None and T.pulled_minutes("2026-12-27T16:42:00Z") > 0


def test_book_quotes_state_gives_overs_and_unders_and_never_an_in_play_quote(tmp_path):
    d = tmp_path / "nfl_source" / "tracking" / "book_quotes"
    d.mkdir(parents=True)
    state = {
        "nfl|prop|E1|draftkings|full|Receptions|over|Jerry Jeudy|4.5": [4.5, -140, "2026-12-27T16:42:00+00:00"],
        "nfl|prop|E1|draftkings|full|Receptions|under|Jerry Jeudy|4.5": [4.5, 110, "2026-12-27T16:42:00+00:00"],
        "nfl|prop|E1|draftkings|full|Anytime TD|yes|Jerry Jeudy|": [None, 300, "2026-12-27T16:42:00+00:00"],
        "nfl|prop|E1|bovada|full|Receptions|over|Jerry Jeudy|4.5": [4.5, -150, "2026-12-27T16:42:00+00:00"],
        "nfl|game|E1|draftkings|full|totals|over||43.5": [43.5, -110, "2026-12-27T16:42:00+00:00"],
    }
    (d / "2026-12-27.state.json").write_text(json.dumps(state))
    rows = SP.read_book_quotes("nfl", "2026-12-27", now=NOW, root=tmp_path)
    assert sorted(r["side"] for r in rows) == ["over", "under"]
    over, under = [cand(), cand(side="under")]
    SP.overlay([over, under], rows, now=NOW)
    assert over["dk_fanatics"]["price"] == -140 and under["dk_fanatics"]["price"] == 110
    # the latest-quote file keeps only the newest quote: once it is stamped at or after kickoff it is an in-play quote and is dropped
    live = [cand()]
    live_rows = [dict(rows[0], captured_at="2026-12-27T18:03:00+00:00")]
    assert SP.overlay(live, live_rows, now=datetime(2026, 12, 27, 17, 59, tzinfo=timezone.utc))["filled"] == 0
    assert SP.read_book_quotes("nfl", "2026-12-28", now=NOW, root=tmp_path) == []
