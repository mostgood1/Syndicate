"""Plain facts about a player's rotation, from past games: usual minutes, when he sits, and his minutes and points with and without key teammates.

The file is built offline by scripts/nba_rotation_facts.py from the rotation study (no number is changed, each comes with its game count) and sits next to this module. It is facts,
not a forecast: the study found the table no better than the live model's minutes, so nothing here feeds a chance. Shown before a prop ticket so the person sees the pattern."""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).parent / "data" / "nba_rotation_facts.json"
MIN_SIT_N = 15            # games he sat in, at least, before the rest pattern is said
MIN_GAP_S = 60            # exit and return clocks closer than this are the same stoppage, not a rest
MIN_BUCKET_N = 10         # games behind a Q4 minutes figure, at least
MIN_SPLIT_N = 5           # games without a teammate, at least


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


@lru_cache(maxsize=1)
def _load() -> tuple[dict, dict]:
    try:
        doc = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, {}
    players = doc.get("players") or {}
    by_name = {_norm(p["name"]): p for p in players.values()}
    return doc, by_name


def player(name: str) -> dict | None:
    return _load()[1].get(_norm(name))


def clock(sec: float) -> str:
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


def facts_for(name: str) -> list[str]:
    """Up to four plain sentences about one player; empty when the table does not know him."""
    p = player(name)
    if not p:
        return []
    last = p["name"].split()[-1]
    out = [f"{p['name']}: usually {p['avg_min']:.0f} minutes ({p['games']} games)."]
    q4 = p.get("q4min") or {}
    bits = []
    for k, word in (("close", "close games"), ("blow", "blowouts")):
        v = q4.get(k) or [None, 0]
        if v[0] is not None and v[1] >= MIN_BUCKET_N:
            bits.append(f"{v[0]:.1f} in {word} (n={v[1]})")
    if bits:
        out.append(f"In the fourth he plays about " + " and ".join(bits) + ".")
    for key, word in (("q2", "second"), ("q4", "fourth")):
        r = p.get(key) or [None, 0, None, None]
        if r[0] is not None and r[1] >= MIN_SIT_N and r[2] is not None and r[3] is not None and r[2] - r[3] >= MIN_GAP_S and r[0] >= 0.3:
            out.append(f"He sits in the {word} quarter in {round(r[0] * 100)}% of games (n={r[1]}), usually out at about {clock(r[2])} left and back at about {clock(r[3])} left.")
    ww = [s for s in p.get("with_without") or [] if s["n_wo"] >= MIN_SPLIT_N and s.get("name")][:2]
    for s in ww:
        out.append(f"Without {s['name']} ({s['n_wo']} games): {s['min_wo']:.0f} min and {s['pts_wo']:.1f} pts a game; with him ({s['n_w']} games): {s['min_w']:.0f} min and {s['pts_w']:.1f} pts.")
    return out if len(out) > 1 else out


def block_for(names: list[str], limit: int = 3) -> dict | None:
    """One text block for the players on a ticket, or None when none is known. Each player once, at most `limit` players."""
    seen, lines = set(), []
    for n in names:
        if _norm(n) in seen:
            continue
        seen.add(_norm(n))
        f = facts_for(n)
        if f:
            lines += f
        if len(seen) >= limit:
            break
    if not lines:
        return None
    doc = _load()[0]
    return {"type": "text", "text": "Rotation facts, counted from past games" + (f" through {str(doc.get('through'))[5:]}" if doc.get("through") else "") + " (regulation only; counts, not a forecast):\n" + "\n".join(lines)}
