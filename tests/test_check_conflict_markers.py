import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

import check_conflict_markers as ccm  # noqa: E402

OPEN, MID, CLOSE = "<" * 7, "=" * 7, ">" * 7   # built here so this file carries no marker line itself


def test_a_marker_pair_is_found():
    text = f"a = 1\n{OPEN} HEAD\nb = 2\n{MID}\nb = 3\n{CLOSE} branch\n"
    assert ccm.markers_in(text) == [2]


def test_a_lone_equals_line_is_not_a_marker():
    assert ccm.markers_in("Title\n=======\ntext\n") == []


def test_an_open_without_a_close_is_not_flagged():
    assert ccm.markers_in(f"{OPEN} not a pair\nok\n") == []


def test_indented_marker_text_in_code_is_ignored():
    assert ccm.markers_in(f'    "{OPEN} Updated upstream"\n    "{CLOSE} Stashed"\n') == []


def test_the_repo_has_no_real_markers():
    assert ccm.scan(ccm.tracked_files()) == {}
