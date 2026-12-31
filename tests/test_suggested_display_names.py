"""Amyn 2026-12-31: Suggested needs a reason of ours; a price-only play is Better price. Display only: the stored labels
(grading and the record key on them) never change."""
from syndicate.features.shared import cheat_sheets as cs


def test_stored_labels_unchanged_and_shown_under_the_new_names():
    assert cs.PICK_LABEL == "SYNDICATE PICK" and cs.PRICE_PLAY_LABEL == "PRICE PLAY"
    assert cs.DISPLAY_LABEL == {"SYNDICATE PICK": "SUGGESTED", "PRICE PLAY": "BETTER PRICE"}


def test_label_comes_from_the_one_rule():
    backed = {"sport": "nba", "market": "h2h", "p_model": 0.60, "p_market": 0.50, "sim_view": "agrees"}
    price_only = {"sport": "nba", "market": "h2h", "p_model": 0.505, "p_market": 0.50}
    assert cs.pick_label(backed) == "SYNDICATE PICK"
    assert cs.pick_label(price_only) == "PRICE PLAY"
    assert cs.pick_label({"sport": "nba", "p_model": None, "p_market": 0.5}) == "PRICE PLAY"


def test_graphic_prints_the_new_name():
    from syndicate.features.shared import play_cards as pc
    import inspect
    src = inspect.getsource(pc)
    assert "cs.DISPLAY_LABEL.get(fields[\"label\"]" in src


def test_record_says_which_definition():
    assert "Suggested = a price edge plus a reason of ours" in cs.RECORD_DEFINITION
    assert cs.RECORD_NAMES["picks"][0] == "Suggested picks"
