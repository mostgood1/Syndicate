#!/usr/bin/env python3
"""Shim: the writer lives in syndicate/features/shared/signal_score_jobs.py (so a load bundle can carry it). Same arguments as before."""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from syndicate.features.shared.signal_score_jobs import rules_main  # noqa: E402

if __name__ == "__main__":
    sys.exit(rules_main())
