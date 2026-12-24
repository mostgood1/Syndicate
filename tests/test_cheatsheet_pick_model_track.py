from syndicate.features.shared import cheat_sheets as cs


def _pick(**kw):
    p = {"label": "SYNDICATE PICK", "sport": "nfl", "market": "Rushing Attempts", "p_model": 0.689, "p_market": 0.53}
    p.update(kw)
    return p


def test_nfl_pick_shows_claim_beside_realized(monkeypatch):
    monkeypatch.delenv(cs.PICK_MODEL_TRACK_ENV, raising=False)
    note = cs.pick_model_track(_pick())
    assert note["tone"] == "ctx"
    assert "+16 points over the market" in note["text"] and "62 bets" in note["text"]
    assert "Not proven yet" in note["text"]


def test_nhl_cell_and_thin_sports(monkeypatch):
    monkeypatch.delenv(cs.PICK_MODEL_TRACK_ENV, raising=False)
    note = cs.pick_model_track(_pick(sport="nhl", market="POINTS"))
    assert note["tone"] == "ctx" and "156 bets" in note["text"]
    assert cs.pick_model_track(_pick(sport="nba", market="player_rebounds")) is None
    assert cs.pick_model_track(_pick(sport="ncaaf")) is None


def test_price_play_unmeasured_sport_and_missing_numbers_get_nothing(monkeypatch):
    monkeypatch.delenv(cs.PICK_MODEL_TRACK_ENV, raising=False)
    assert cs.pick_model_track(_pick(label="PRICE PLAY")) is None
    assert cs.pick_model_track(_pick(sport="soccer")) is None
    assert cs.pick_model_track(_pick(p_model=None)) is None


def test_off_key_and_read_time_stamp(monkeypatch):
    picks = [_pick(sport=None), _pick(label="PRICE PLAY")]
    monkeypatch.delenv(cs.PICK_MODEL_TRACK_ENV, raising=False)
    cs._stamp_pick_model_track(picks, "nfl")
    assert "model_track" in picks[0] and "model_track" not in picks[1]
    monkeypatch.setenv(cs.PICK_MODEL_TRACK_ENV, "off")
    assert cs.pick_model_track(_pick()) is None
