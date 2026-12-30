#!/usr/bin/env python3
"""Create the Web Push VAPID key pair once, in the data root (private key 0600; never overwritten). Prints only the PUBLIC key. Sends nothing anywhere.
    PYTHONPATH=. python scripts/make_push_keys.py --subject mailto:you@example.com     (the contact the push services may use; keep it out of the repo)"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import webpush  # noqa: E402
from syndicate.features.shared.refresh_state_store import data_root  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--subject", default=None)
ap.add_argument("--root", default=os.environ.get("SYNDICATE_DATA_ROOT") or "")
a = ap.parse_args()
print("public key:", webpush.make_keys(a.root or data_root(), a.subject))
