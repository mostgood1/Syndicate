"""Load and validate the question bank (bank/*.json). Pure data, no network, no model."""
from __future__ import annotations

import json
import re
from pathlib import Path

BANK_DIR = Path(__file__).parent / "bank"
SPORTS = {"nfl", "nba", "nhl", "mlb", "ncaaf", "ncaab", "wnba", "soccer"}
PHASES = {"pregame", "live", "after"}
DATA = {"have", "partial", "missing"}
EFFORT = {"S", "M", "L"}
REQUIRED = ("id", "group", "sports", "phases", "title", "phrasings", "pulls", "answers_from", "good_answer", "follow_ups", "data", "freq", "effort")


def load() -> list[dict]:
    out: list[dict] = []
    for f in sorted(BANK_DIR.glob("*.json")):
        out.extend(json.loads(f.read_text(encoding="utf-8"))["types"])
    return out


def problems(types: list[dict]) -> list[str]:
    errs: list[str] = []
    ids = [t.get("id") for t in types]
    for t in types:
        i = t.get("id", "?")
        for k in REQUIRED:
            if k not in t:
                errs.append(f"{i}: missing {k}")
        if t.get("data") not in DATA:
            errs.append(f"{i}: bad data {t.get('data')}")
        if t.get("effort") not in EFFORT:
            errs.append(f"{i}: bad effort")
        if not (isinstance(t.get("freq"), int) and 1 <= t["freq"] <= 5):
            errs.append(f"{i}: freq must be 1..5")
        if not set(t.get("sports", [])) <= SPORTS or not t.get("sports"):
            errs.append(f"{i}: bad sports")
        if not set(t.get("phases", [])) <= PHASES or not t.get("phases"):
            errs.append(f"{i}: bad phases")
        if len(t.get("phrasings", [])) < 5:
            errs.append(f"{i}: needs at least 5 phrasings")
        if len(set(t.get("phrasings", []))) != len(t.get("phrasings", [])):
            errs.append(f"{i}: duplicate phrasings")
    slots = {"player", "player2", "team", "opp", "stat", "line", "price", "n", "sport"}
    for t in types:
        for ph in t.get("phrasings", []) + t.get("verbatim", []):
            for m in re.findall(r"\{(\w+)\}", ph):
                if m not in slots and ph in t.get("phrasings", []):
                    errs.append(f"{t['id']}: unknown slot {{{m}}}")
    if len(ids) != len(set(ids)):
        errs.append("duplicate ids")
    known = set(ids)
    for t in types:
        for f in t.get("follow_ups", []):
            if f not in known:
                errs.append(f"{t['id']}: follow-up {f} not in bank")
    return errs
