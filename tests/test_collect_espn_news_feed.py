from scripts.collect_espn_news_feed import COLUMNS, feeds_for, rows_for

PAYLOAD = {"articles": [{
    "id": 1, "type": "HeadlineNews", "headline": "H", "description": "D",
    "published": "2026-12-24T20:16:54Z", "lastModified": "2026-12-24T21:00:00Z",
    "links": {"web": {"href": "https://example.test/a"}},
    "categories": [{"type": "athlete", "athleteId": 7, "description": "A B"},
                   {"type": "team", "teamId": 3, "description": "T"}, {"type": "league", "description": "L"}],
}]}


def test_rows_for_extracts_ids_and_marks_knowable():
    rows = rows_for("ncaam", "NCAAM", PAYLOAD, "2026-12-25T00:00:00Z")
    assert len(rows) == 1 and set(rows[0]) == set(COLUMNS)
    assert rows[0]["athlete_ids"] == "7" and rows[0]["team_ids"] == "3"
    assert rows[0]["knowable_when"] == "published_or_collected_at_later"
    early = rows_for("nba", "NBA", PAYLOAD, "2026-12-24T00:00:00Z")
    assert early[0]["knowable_when"] == "collected_at"


def test_feeds_expand_soccer_and_reject_unknown():
    assert len(feeds_for(["soccer"], ["eng.1", "esp.1"])) == 2
    try:
        feeds_for(["curling"], [])
    except SystemExit:
        return
    raise AssertionError("unknown sport accepted")
