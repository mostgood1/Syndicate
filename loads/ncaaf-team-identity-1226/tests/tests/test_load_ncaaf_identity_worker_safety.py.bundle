"""Worker-safety proof for the NCAAF team-identity load (loads/ncaaf-team-identity-1226).

`ncaaf/cards.py` is imported by the refresh-worker (it publishes the rail chips). The change must be a pure READ of two team-identity snapshots with a
loud log line, change nothing a model reads, and write nothing.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

from syndicate.features.ncaaf import cards as C


def test_the_new_path_helper_only_reads_and_only_serves_the_two_identity_snapshots():
    src = inspect.getsource(C._identity_artifact_path)
    assert not re.search(r"\.(write|mkdir|touch|unlink|rename|replace)\(|open\([^)]*['\"][wa]", src)
    callers = re.findall(r"_identity_artifact_path\(\"(\w+)\", \"(\w+\.csv)\"\)", Path(C.__file__).read_text(encoding="utf-8"))
    assert sorted(callers) == [("team_branding", "ncaaf_team_branding.csv"), ("team_registry", "ncaaf_team_registry.csv")]


def test_every_model_input_snapshot_still_reads_the_checkout_path_it_read_before():
    text = Path(C.__file__).read_text(encoding="utf-8")
    for folder in ("roster", "transfers", "returning_production", "coach_continuity"):
        assert re.search(rf"_processed_artifact_path\(\"{folder}\"", text), folder
