import importlib.util
import json
from pathlib import Path
from zoneinfo import ZoneInfo

SPEC = importlib.util.spec_from_file_location("wltn", Path(__file__).resolve().parents[1] / "scripts" / "write_live_total_lines_ncaab.py")
W = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(W)

NAMES = W.name_map([{"games": [{"event_id": "4001", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Campbell Fighting Camels"}},
                               {"event_id": "4002", "home": {"name": "UConn Huskies"}, "away": {"name": "Delaware State Hornets"}},
                               {"event_id": "4003", "home": {"name": "Twin Team"}, "away": {"name": "Other"}}, {"event_id": "4004", "home": {"name": "Twin Team"}, "away": {"name": "Other"}}]}])
CT = W._ts("2026-12-29T20:00:00+00:00")


def row(home, away, seg, book, side, line, price, at, ct="2026-12-29T20:00:00+00:00"):
    return json.dumps({"kind": "game", "market": "totals", "segment": seg, "selection": side, "line": line, "price": price, "bookmaker": book, "home_team": home, "away_team": away,
                       "commence_time": ct, "book_updated_at": at})


def test_exact_match_only_and_skips_are_counted():
    lines = [row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", "over", 150.5, -110, "2026-12-29T21:00:30+00:00"),
             row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", "under", 150.5, -110, "2026-12-29T21:00:30+00:00"),
             row("Duke", "Campbell", "full", "draftkings", "over", 150.5, -110, "2026-12-29T21:00:30+00:00"),
             row("Delaware State Hornets", "UConn Huskies", "full", "draftkings", "over", 140.5, -110, "2026-12-29T21:00:30+00:00"),
             row("Twin Team", "Other", "full", "draftkings", "over", 130.5, -110, "2026-12-29T21:00:30+00:00")]
    g, sk = W.build(W.fleet_quotes(lines), NAMES, 0)
    assert set(g) == {"4001"} and g["4001"]["g"]["fresh"] and g["4001"]["g"]["line"] == 150.5 and g["4001"]["g"]["book"] == "draftkings"
    assert sk == {"no_exact_name_match": 1, "swapped_home_away": 1, "ambiguous_names": 1}


def test_h1_and_game_segments_and_pregame_quotes_are_not_live():
    lines = [row("Duke Blue Devils", "Campbell Fighting Camels", "h1", "draftkings", "over", 70.5, -115, "2026-12-29T21:00:00+00:00"),
             row("Duke Blue Devils", "Campbell Fighting Camels", "h1", "draftkings", "under", 70.5, -105, "2026-12-29T21:00:00+00:00"),
             row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", "over", 150.5, -110, "2026-12-29T19:00:00+00:00")]   # before tip
    g, _ = W.build(W.fleet_quotes(lines), NAMES, 0)
    assert "h1" in g["4001"] and "g" not in g["4001"] and g["4001"]["h1"]["over"] == -115 and g["4001"]["h1"]["under"] == -105


def test_suspended_book_drops_out_and_median_is_used_without_a_preferred_book():
    base = "2026-12-29T21:10:"
    lines = []
    for book, at, line in (("bovada", "10+00:00", 150.5), ("betmgm", "20+00:00", 151.5), ("betrivers", "30+00:00", 150.5), ("fanduel", "40+00:00", 150.5)):
        for side in ("over", "under"):
            lines.append(row("Duke Blue Devils", "Campbell Fighting Camels", "full", book, side, line, -110, base + at))
    for side in ("over", "under"):   # a preferred book that stopped updating 10 minutes ago
        lines.append(row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", side, 149.5, -110, "2026-12-29T21:00:00+00:00"))
    g, _ = W.build(W.fleet_quotes(lines), NAMES, 0)
    e = g["4001"]["g"]
    assert e["fresh"] and e["book"].startswith("median of 4") and e["line"] == 150.5
    assert [b["live"] for b in e["books"] if b["book"] == "draftkings"] == [False]


def test_probe_events_decimal_prices_become_american_and_freshest_source_wins():
    ev = {"events": [{"id": "x", "home_team": "Duke Blue Devils", "away_team": "Campbell Fighting Camels", "commence_time": "2026-12-29T20:00:00Z",
                      "bookmakers": [{"key": "draftkings", "last_update": "2026-12-29T21:05:00Z", "markets": [{"key": "totals", "outcomes": [
                          {"name": "Over", "price": 1.91, "point": 151.5}, {"name": "Under", "price": 1.91, "point": 151.5}]}]}]}]}
    fleet = [row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", s, 150.5, -110, "2026-12-29T21:01:00+00:00") for s in ("over", "under")]
    g, _ = W.build(list(W.fleet_quotes(fleet)) + list(W.probe_quotes([json.dumps(ev)])), NAMES, 0)
    e = g["4001"]["g"]
    assert e["line"] == 151.5 and e["source"] == "probe" and e["over"] == -110 and W.american(2.5) == 150


def test_default_off_writes_nothing(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv(W.ENV, raising=False)
    monkeypatch.setattr("sys.argv", ["x", "--root", str(tmp_path), "--once"])
    assert W.main() == 0
    assert not (tmp_path / "scenario").exists()


def test_normalized_key_is_opt_in_and_still_needs_both_names():
    names = W.name_map([{"games": [{"event_id": "9", "home": {"name": "Michigan State Spartans"}, "away": {"name": "Gonzaga Bulldogs"}}]}], W.norm_key)
    lines = [row("Michigan St Spartans", "Gonzaga Bulldogs", "full", "draftkings", s, 150.5, -110, "2026-12-29T21:00:30+00:00") for s in ("over", "under")]
    g, sk = W.build(W.fleet_quotes(lines), names, 0, W.norm_key)
    assert "9" in g and not sk
    strict, sk2 = W.build(W.fleet_quotes(lines), W.name_map([{"games": [{"event_id": "9", "home": {"name": "Michigan State Spartans"}, "away": {"name": "Gonzaga Bulldogs"}}]}]), 0)
    assert strict == {} and sk2 == {"no_exact_name_match": 2}


def test_st_at_the_start_is_saint_elsewhere_state_and_aliases_apply():
    assert W.norm_key("St John's Red Storm") == W.norm_key("St. John's Red Storm") == "saint johns red storm"
    assert W.norm_key("Michigan St Spartans") == W.norm_key("Michigan State Spartans") == "michigan state spartans"
    assert W.norm_key("St Francis Red Flash") != W.norm_key("State Francis Red Flash")
    assert W.norm_key("GW Revolutionaries") == W.norm_key("George Washington Revolutionaries")
    assert W.norm_key("Texas A&M-CC Islanders") == W.norm_key("Texas A&M-Corpus Christi Islanders")


def test_two_games_that_could_fit_are_skipped_with_normalized_names():
    sb = [{"games": [{"event_id": "1", "home": {"name": "Michigan State Spartans"}, "away": {"name": "Gonzaga Bulldogs"}},
                     {"event_id": "2", "home": {"name": "Michigan St Spartans"}, "away": {"name": "Gonzaga Bulldogs"}}]}]
    names = W.name_map(sb, W.norm_key)
    lines = [row("Michigan St Spartans", "Gonzaga Bulldogs", "full", "draftkings", s, 150.5, -110, "2026-12-29T21:00:30+00:00") for s in ("over", "under")]
    g, sk = W.build(W.fleet_quotes(lines), names, 0, W.norm_key)
    assert g == {} and sk == {"ambiguous_names": 2}


def test_nhl_mode_names_games_from_the_nhl_box_and_writes_its_own_file(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo
    monkeypatch.setenv(W.ENV, "1")
    monkeypatch.setattr(W, "FOLDER", W.FOLDER); monkeypatch.setattr(W, "OUTNAME", W.OUTNAME); monkeypatch.setattr(W, "NBA", W.NBA); monkeypatch.setattr(W, "BOX", W.BOX); monkeypatch.setattr(W, "NHL", W.NHL)
    now = datetime.now(timezone.utc)
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nhl.json").write_text(json.dumps({"games": {"77": {"home": "Dallas Stars", "away": "New York Rangers"}}}))
    q = tmp_path / "nhl_source" / "tracking" / "book_quotes"
    q.mkdir(parents=True)
    at = (now - timedelta(seconds=20)).isoformat(timespec="seconds")
    rows = [row("Dallas Stars", "New York Rangers", "full", "fanatics", s, 5.5, p, at, ct=(now - timedelta(hours=1)).isoformat(timespec="seconds")) for s, p in (("over", -120), ("under", 100))]
    (q / f"{now.astimezone(ZoneInfo('America/New_York')).date().isoformat()}.jsonl").write_text("\n".join(rows) + "\n")  # the log is named by US Eastern game date (write_live_total_lines.quote_files), not the UTC date
    monkeypatch.setattr("sys.argv", ["x", "--root", str(tmp_path), "--nhl", "--once"])
    assert W.main() == 0
    doc = json.loads((tmp_path / "scenario" / "live_total_lines_nhl.json").read_text())
    books = doc["games"]["77"]["g"]["books"]
    assert books and books[0]["book"] == "fanatics" and books[0]["line"] == 5.5


def test_ncaaf_mode_matches_a_neutral_site_bowl_in_either_order_and_reads_the_utc_date_file(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv(W.ENV, "1")
    for k in ("FOLDER", "OUTNAME", "NBA", "BOX", "FOOTBALL"):
        monkeypatch.setattr(W, k, getattr(W, k))
    now = datetime.now(timezone.utc)
    (tmp_path / "scenario").mkdir()
    # ESPN lists Nebraska as home; the quote log lists Florida as home
    (tmp_path / "scenario" / "live_box_ncaaf.json").write_text(json.dumps({"games": {"88": {"home": "Nebraska Cornhuskers", "away": "Florida Gators"}}}))
    q = tmp_path / "ncaaf_source" / "tracking" / "book_quotes"
    q.mkdir(parents=True)
    at = (now - timedelta(seconds=20)).isoformat(timespec="seconds")
    rows = [row("Florida Gators", "Nebraska Cornhuskers", "full", "fanatics", s, 47.5, p, at, ct=(now - timedelta(hours=1)).isoformat(timespec="seconds")) for s, p in (("over", -110), ("under", -110))]
    (q / f"{(now + timedelta(days=1)).date().isoformat()}.jsonl").write_text("\n".join(rows) + "\n")
    monkeypatch.setattr("sys.argv", ["x", "--root", str(tmp_path), "--ncaaf", "--once"])
    assert W.main() == 0
    doc = json.loads((tmp_path / "scenario" / "live_total_lines_ncaaf.json").read_text())
    assert doc["games"]["88"]["g"]["books"][0]["line"] == 47.5


def _nhl_row(home, away, side, line, price, captured, book="fanatics", ct="2026-12-31T23:10:00+00:00"):
    """A real NHL quote row: `book_updated_at` is null (measured 2026-12-31: 18,793 of 18,793 rows)."""
    return json.dumps({"captured_at": captured, "book_updated_at": None, "kind": "game", "market": "totals", "segment": "full", "selection": side, "line": line, "price": price,
                       "bookmaker": book, "home_team": home, "away_team": away, "commence_time": ct})


def test_nhl_rows_without_book_updated_at_are_used_flagged_as_checked_and_dropped_rows_are_counted(monkeypatch):
    monkeypatch.setattr(W, "NHL", True)
    lines = [_nhl_row("Utah Mammoth", "Colorado Avalanche", "over", 4.5, -120, "2027-01-01T00:37:10Z"),
             _nhl_row("Utah Mammoth", "Colorado Avalanche", "under", 4.5, 100, "2027-01-01T00:37:10Z"),
             _nhl_row("Utah Mammoth", "Colorado Avalanche", "over", None, -120, "2027-01-01T00:37:10Z"),      # no line
             _nhl_row("Utah Mammoth", "Colorado Avalanche", "over", 4.5, -120, "not a time"),                 # unreadable stamp
             "{broken"]
    drops: dict = {}
    qs = list(W.fleet_quotes(lines, drops))
    assert len(qs) == 2 and qs[0][-1] == "fleet_checked"
    assert drops == {"missing_line_or_price": 1, "unparseable_time_or_number": 1, "unreadable_json_line": 1}
    names = W.name_map([{"games": [{"event_id": "9", "home": {"name": "Utah Mammoth"}, "away": {"name": "Colorado Avalanche"}}]}])
    g, _sk = W.build(qs, names, 0, W.key, None, drops)
    e = g["9"]["g"]
    assert e["fresh"] and e["book"] == "fanatics" and e["line"] == 4.5 and e["at_is_checked"] is True and e["books"][0]["at_is_checked"] is True and e["source"] == "fleet"


def test_rows_with_a_book_time_are_unchanged_and_carry_no_checked_flag():
    lines = [row("Duke Blue Devils", "Campbell Fighting Camels", "full", "draftkings", s, 150.5, -110, "2026-12-29T21:00:30+00:00") for s in ("over", "under")]
    g, _ = W.build(W.fleet_quotes(lines), NAMES, 0)
    assert "at_is_checked" not in g["4001"]["g"] and "at_is_checked" not in g["4001"]["g"]["books"][0]
    assert g["4001"]["g"]["source"] == "fleet"


def test_pre_tip_rows_are_counted_not_silently_dropped(monkeypatch):
    monkeypatch.setattr(W, "NHL", True)
    lines = [_nhl_row("Utah Mammoth", "Colorado Avalanche", s, 4.5, -110, "2026-12-31T20:00:00Z") for s in ("over", "under")]
    drops: dict = {}
    names = W.name_map([{"games": [{"event_id": "9", "home": {"name": "Utah Mammoth"}, "away": {"name": "Colorado Avalanche"}}]}])
    g, _ = W.build(W.fleet_quotes(lines), names, 0, W.key, None, drops)
    assert g == {} and drops == {"before_tip_off": 2}


def test_nhl_mode_joins_st_louis_and_montreal_spellings_and_writes_drop_counts(monkeypatch, tmp_path):
    from datetime import datetime, timedelta, timezone
    monkeypatch.setenv(W.ENV, "1")
    for k in ("FOLDER", "OUTNAME", "NBA", "BOX", "NHL"):
        monkeypatch.setattr(W, k, getattr(W, k))
    now = datetime.now(timezone.utc)
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nhl.json").write_text(json.dumps({"games": {"1": {"home": "Vegas Golden Knights", "away": "St. Louis Blues"},
                                                                                        "2": {"home": "Tampa Bay Lightning", "away": "Montreal Canadiens"}}}))
    q = tmp_path / "nhl_source" / "tracking" / "book_quotes"
    q.mkdir(parents=True)
    at = (now - timedelta(seconds=20)).isoformat(timespec="seconds")
    ct = (now - timedelta(hours=1)).isoformat(timespec="seconds")
    rows = [_nhl_row(h, a, s, 5.5, -110, at, ct=ct) for h, a in (("Vegas Golden Knights", "St Louis Blues"), ("Tampa Bay Lightning", "Montréal Canadiens")) for s in ("over", "under")]
    (q / f"{now.astimezone(ZoneInfo('America/New_York')).date().isoformat()}.jsonl").write_text("\n".join(rows) + "\n")     # the writer reads ET-dated files (a UTC-dated name fails between 00:00Z and 05:00Z)
    monkeypatch.setattr("sys.argv", ["x", "--root", str(tmp_path), "--nhl", "--once"])
    assert W.main() == 0
    doc = json.loads((tmp_path / "scenario" / "live_total_lines_nhl.json").read_text())
    assert set(doc["games"]) == {"1", "2"} and doc["rows_read"] == 4 and doc["dropped"] == {} and doc["games"]["1"]["g"]["at_is_checked"] is True


def test_other_leagues_still_ignore_a_row_with_no_book_time_but_now_count_it():
    lines = [_nhl_row("Duke Blue Devils", "Campbell Fighting Camels", s, 150.5, -110, "2026-12-29T21:00:30+00:00") for s in ("over", "under")]
    drops: dict = {}
    assert list(W.fleet_quotes(lines, drops)) == [] and drops == {"no_book_updated_at": 2}


def test_spread_row_with_no_book_time_is_skipped_for_every_league(monkeypatch):
    """A college or NBA spread row with no book_updated_at used to be skipped; _at_of raises LookupError for it, which must not end the pass."""
    monkeypatch.setattr(W, "NHL", False)
    base = {"kind": "game", "market": "spreads", "segment": "full", "selection": "home", "line": -3.5, "price": -110, "bookmaker": "draftkings", "home_team": "Duke", "away_team": "Campbell", "commence_time": "2026-12-29T20:00:00+00:00"}
    bad = json.dumps(dict(base, book_updated_at=None), separators=(",", ":"))
    missing = json.dumps(dict(base), separators=(",", ":"))
    good = json.dumps(dict(base, book_updated_at="2026-12-29T21:00:30+00:00"), separators=(",", ":"))
    got = list(W.spread_quotes([bad, missing, good, bad]))
    assert len(got) == 1 and got[0][4] == "draftkings"
