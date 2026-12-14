import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import publish_model_scorecard as pub  # noqa: E402

SIG = json.dumps({"core_code": "newhash12345", "scorecard": "model_scorecard/1"}, sort_keys=True)
SAVED = {"grader_signature": "old", "games": {"nba|a": {}, "nba|b": {}}}


def test_guard_off_is_todays_behaviour():
    assert pub.reset_refusal(SAVED, "grader_signature_changed", SIG, env={}) is None


def test_guard_on_refuses_a_reset_over_history():
    why = pub.reset_refusal(SAVED, "grader_signature_changed", SIG, env={pub.RESET_GUARD_ENV: "on"})
    assert why and "2 graded games" in why and "newhash12345" in why


def test_guard_on_accepts_the_named_hash_and_ignores_other_cases():
    env = {pub.RESET_GUARD_ENV: "on", pub.RESET_ACCEPT_ENV: "newhash12345"}
    assert pub.reset_refusal(SAVED, "grader_signature_changed", SIG, env=env) is None
    on = {pub.RESET_GUARD_ENV: "on"}
    assert pub.reset_refusal(SAVED, None, SIG, env=on) is None
    assert pub.reset_refusal({"games": {}}, "grader_signature_changed", SIG, env=on) is None
    assert pub.reset_refusal(None, "grader_signature_changed", SIG, env=on) is None
