"""Proof for load bundle pages-1225: a worker that imports `syndicate.app` at start-up (the live-odds worker restarts about every 6 hours)
pays almost nothing for the new page blueprints. In a fresh interpreter with the worker's settings: no data file under features/scenario/data
or the most-likely model files is opened at import, nothing is written, and the import adds under 80 MB."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CODE = r"""
import json, os, resource, sys
os.chdir(sys.argv[1])
opened = []
def hook(event, args):
    if event == "open" and args and isinstance(args[0], str):
        p = args[0].replace("\\", "/")
        if "features/scenario/data" in p or p.endswith(("our_chance_model.json", "most_likely_history.json")):
            opened.append(args[0])
sys.addaudithook(hook)
import flask, numpy  # what a worker has loaded anyway
before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
import importlib
for name in ("syndicate.blueprints.scenario", "syndicate.blueprints.most_likely", "syndicate.blueprints.ask_the_syndicate"):
    importlib.import_module(name)
after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"opened": opened, "delta_mb": (after - before) / 1024.0, "files": sorted(os.listdir("."))}))
"""


def test_importing_the_page_blueprints_is_cheap_and_side_effect_free(tmp_path):
    out = subprocess.run([sys.executable, "-c", CODE, str(tmp_path)], cwd=ROOT, capture_output=True, text=True,
                         env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin", "SYNDICATE_HOSTED": "true",
                              "SYNDICATE_SERVICE_NAME": "local-live-odds-worker", "SYNDICATE_DATA_ROOT": str(tmp_path)})
    assert out.returncode == 0, out.stderr[-1000:]
    result = json.loads(out.stdout.strip().splitlines()[-1])
    assert result["opened"] == [], f"a data file is read at import: {result['opened']}"
    assert result["files"] == [], f"the import wrote files: {result['files']}"
    assert result["delta_mb"] < 80, result
