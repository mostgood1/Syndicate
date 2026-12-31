#!/usr/bin/env python3
"""Write the small FINALS file Ask reads to settle the college bets a person saved: scenario/ask_finals.json.

Why it exists: Ask settled a saved bet only while its game was still in the live box file, which drops a game after the night, so Wednesday's bets stayed "open" forever. This writer looks at
the saved college bets in Ask's own ledger (<data root>/ask_ledger.json, rows with an event id), and for each game that is not yet recorded as final asks ESPN's free public summary (men's
league first, then women's; the teams must match by name as well as id) and writes the final score and the first-half score. Nothing is sent anywhere, no book or paid odds source is called,
and the web only reads the file. Run every few minutes while saved bets are open (a cron line); a game already final in the file is never fetched again.
    python scripts/write_ask_finals.py --once        one pass
    python scripts/write_ask_finals.py --loop 300    until Ctrl-C
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

LEAGUES = (("mens", "mens-college-basketball"), ("womens", "womens-college-basketball"))
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/{lg}/summary?event={eid}"
LOOKBACK_DAYS = 14


def _get(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "syndicate-ask-finals/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _num(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def record_from_summary(d: dict, league: str) -> dict | None:
    """One game's record from an ESPN summary (pure: tested on a stored shape). League 'mens' has two halves, 'womens' four quarters (first half = quarters 1 and 2)."""
    try:
        comp = d["header"]["competitions"][0]
        st = comp["status"]["type"]
        side = {c["homeAway"]: c for c in comp["competitors"]}
        out = {"league": league, "away": side["away"]["team"]["displayName"], "home": side["home"]["team"]["displayName"], "away_pts": _num(side["away"]["score"]),
               "home_pts": _num(side["home"]["score"]), "final": bool(st.get("completed")), "state": st.get("state"), "date": str(comp.get("date") or "")[:10], "start": str(comp.get("date") or "")}
        ls = {k: [_num(x.get("displayValue")) for x in (side[k].get("linescores") or [])] for k in side}
        need = 1 if league == "mens" else 2
        if all(len(ls[k]) >= need and None not in ls[k][:need] for k in ls) and (out["final"] or all(len(ls[k]) > need for k in ls)):
            out["h1_away"], out["h1_home"] = sum(ls["away"][:need]), sum(ls["home"][:need])
        return out
    except (KeyError, TypeError, ValueError, IndexError):
        return None


def wanted(ledger: dict, now: datetime) -> dict[str, dict]:
    """{event id: {away, home, date}} for the saved college bets in the last LOOKBACK_DAYS."""
    out: dict = {}
    cut = (now - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    for r in ledger.get("predictions") or []:
        f = r.get("features_snapshot") or {}
        if f.get("source") != "ask" or not f.get("college") or not f.get("event_id"):
            continue
        if str(f.get("game_date") or "9999") < cut:
            continue
        out[str(f["event_id"])] = {"away": f.get("away"), "home": f.get("home"), "date": f.get("game_date")}
    return out


def one_pass(root: Path, fetch=_get, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    out = root / "scenario" / "ask_finals.json"
    try:
        ledger = json.loads((root / "ask_ledger.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ledger = {}
    prev: dict = {}
    try:
        prev = json.loads(out.read_text(encoding="utf-8")).get("games") or {}
    except (OSError, ValueError):
        pass
    games = dict(prev)
    for eid, w in wanted(ledger, now).items():
        if (prev.get(eid) or {}).get("final"):
            continue
        for league, lg in LEAGUES:
            try:
                rec = record_from_summary(fetch(SUM.format(lg=lg, eid=eid)), league)
            except Exception as exc:  # noqa: BLE001
                print(f"ASK_FINALS_FETCH_FAILED {eid} {lg} {type(exc).__name__}: {exc}", flush=True)
                continue
            if rec and rec["away"] == w["away"] and rec["home"] == w["home"]:
                games[eid] = {**rec, "checked": now.isoformat(timespec="seconds")}
                break
            time.sleep(0.6)
    doc = {"updated": now.isoformat(timespec="seconds"), "source": "ESPN public summary", "games": games}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    return len(games)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0)
    a = ap.parse_args()
    if a.root:
        root = Path(a.root)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    while True:
        try:
            print(f"ASK_FINALS games={one_pass(root)}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"ASK_FINALS_FAILED {type(exc).__name__}: {exc}", flush=True)
        if a.once or not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    raise SystemExit(main())
