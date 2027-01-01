"""Rest gate for NFL game cards: DISPLAY ONLY, DEFAULT OFF (`SYNDICATE_NFL_REST_GATE`).

Why it exists: the projection rates each team from season play-by-play whoever plays, and the 2027-01-01 resting-starters test (51 team cells, 21 prop
cells) could neither size nor rule out a correction. So this does not adjust a number. It labels a game, and withholds the model cross-check on that
game's candidates, when the number cannot be trusted:

  * CONFIRMED: at least `THRESHOLD` (4) of a team's usual starters are unavailable, on two sources. A starter counts when nflverse's report and
    ESPN both say Out or Doubtful (`confirmed` in nfl_status.json), or he is on the reserve list on both, or ESPN's announced inactive list has him AND
    the report lists him Out, Doubtful or Questionable.
  * LIKELY (early warning, not confirmed): the team has locked the top seed by win bounds (`scripts/build_nfl_rest_context.py`). Tie-breakers are
    ignored, so this says "may rest starters", never "will".

Effect when on, on an NFL candidate of a flagged game only: adds `rest_gate` {level, note}; at CONFIRMED it also sets `sim_view` to None and `sim_note`
to the reason. It never changes `p`, `p_market`, a price, a rank, or whether a candidate exists. Off or no data: nothing changes (byte-identical).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ENV = "SYNDICATE_NFL_REST_GATE"
THRESHOLD = 4
CONTEXT_MAX_AGE_SECONDS = 3 * 86400
_cache: dict[str, Any] = {}


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return str((env if env is not None else os.environ).get(ENV) or "").strip().lower() in ("1", "on", "true", "yes")


def nk(name: Any) -> str:
    s = re.sub(r"[^a-z ]", "", str(name or "").lower().replace(".", "").replace("-", " "))
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", s).strip()


def _load(path: Path, max_age: float | None = None, now: datetime | None = None) -> dict | None:
    try:
        mt = path.stat().st_mtime
        hit = _cache.get(str(path))
        if not hit or hit[0] != mt:
            hit = (mt, json.loads(path.read_text(encoding="utf-8")))
            _cache[str(path)] = hit
        doc = hit[1]
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    if max_age is not None:
        try:
            built = datetime.fromisoformat(str(doc.get("built")).replace("Z", "+00:00"))
            if built.tzinfo is None:
                built = built.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            return None
        if ((now or datetime.now(timezone.utc)) - built).total_seconds() > max_age:
            return None
    return doc


def unavailable_starters(team_entry: Mapping[str, Any] | None, starters: set[str]) -> list[str]:
    """Usual starters the status file shows unavailable on two sources. Pure. `team_entry` is one team's block of nfl_status.json."""
    out: list[str] = []
    for x in (team_entry or {}).get("injuries") or []:
        name = nk(x.get("name"))
        if name not in starters or name in out:
            continue
        st = str(x.get("status") or "").lower()
        if x.get("active_per_inactives"):
            continue  # the announced inactive list beats the report: he is playing
        two = bool(x.get("confirmed"))
        down_report = st in ("out", "doubtful") and two
        down_reserve = x.get("list") == "reserve" and two
        down_inactive = bool(x.get("inactive")) and st in ("out", "doubtful", "questionable") and bool(x.get("nflverse"))
        if down_report or down_reserve or down_inactive:
            out.append(name)
    return out


def assess_team(team_entry: Mapping[str, Any] | None, ctx_team: Mapping[str, Any] | None) -> dict[str, Any]:
    starters = set((ctx_team or {}).get("starters") or [])
    gone = unavailable_starters(team_entry, starters) if starters else []
    if len(gone) >= THRESHOLD:
        return {"level": "confirmed", "count": len(gone), "names": gone}
    if (ctx_team or {}).get("motivation") == "top_seed_locked":
        return {"level": "likely", "count": len(gone), "names": gone}
    return {"level": "none", "count": len(gone), "names": gone}


def assess_game(status_game: Mapping[str, Any] | None, ctx: Mapping[str, Any] | None, away: str, home: str, status_doc: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Worst of the two teams. Pure. Returns {level, note, teams}; level is 'none' when nothing applies or the inputs are missing."""
    teams = (ctx or {}).get("teams") or {}
    inv = {v: k for k, v in ((status_doc or {}).get("abbr_map") or {}).items()}
    res: dict[str, dict] = {}
    for abbr in (away, home):
        block = None
        for form in (abbr, inv.get(abbr)):
            if form and form in ((status_game or {}).get("teams") or {}):
                block = status_game["teams"][form]
                break
        res[abbr] = assess_team(block, teams.get(abbr))
    order = {"none": 0, "likely": 1, "confirmed": 2}
    worst = max(res, key=lambda t: order[res[t]["level"]])
    level = res[worst]["level"]
    parts = []
    for abbr, r in res.items():
        if r["level"] == "confirmed":
            parts.append(f"{abbr} has {r['count']} usual starters out or inactive on two sources")
        elif r["level"] == "likely":
            parts.append(f"{abbr} has locked the top seed by win totals and may rest starters (not confirmed)")
    note = ""
    if level == "confirmed":
        note = "Starters resting or out: " + "; ".join(parts) + ". The model rates teams from the season's plays whoever plays, so its number is not reliable for this game."
    elif level == "likely":
        note = "Early warning, not confirmed: " + "; ".join(parts) + "."
    return {"level": level, "note": note, "teams": res}


def apply_to_candidates(cands: list[dict], *, status_doc: Mapping[str, Any] | None, ctx: Mapping[str, Any] | None, away_home_of) -> int:
    """Mutates NFL candidates in place (see module note). `away_home_of(cand) -> (away_abbr, home_abbr) | None`. Returns how many candidates were flagged."""
    if not status_doc or not ctx:
        return 0
    games = status_doc.get("games") or {}
    inv = {v: k for k, v in (status_doc.get("abbr_map") or {}).items()}
    cache: dict[tuple, dict] = {}
    n = 0
    for c in cands:
        pair = away_home_of(c)
        if not pair:
            continue
        key = tuple(pair)
        if key not in cache:
            sg = None
            for a in (key[0], inv.get(key[0])):
                for h in (key[1], inv.get(key[1])):
                    if a and h and f"{a} @ {h}" in games:
                        sg = games[f"{a} @ {h}"]
            cache[key] = assess_game(sg, ctx, key[0], key[1], status_doc)
        r = cache[key]
        if r["level"] == "none":
            continue
        c["rest_gate"] = {"level": r["level"], "note": r["note"]}
        if r["level"] == "confirmed":
            c["sim_view"] = None
            c["sim_note"] = r["note"]
        n += 1
    return n


def context_path(root=None) -> Path:
    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    return Path(root) / "scenario" / "nfl_rest_context.json"


def load_context(root=None, *, now: datetime | None = None) -> dict | None:
    return _load(context_path(root), CONTEXT_MAX_AGE_SECONDS, now)
