"""Replay a football recording (sun_poll.py rows) through the live feed Writer offline, on a fake clock. No network.

Checks the writer's LOGIC on real recorded games: does the file show every score the scoreboard showed, how much later than the recorded Kalshi
sighting, which source wins, and what a recorded 429 costs. It cannot measure Kalshi's own speed; the recording does that.

  python scripts/live_feed_replay.py /home/syndicate-dev/recordings/sun/sun.jsonl [--sport nfl]
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics as st
import sys
import tempfile
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.live_feed import feed as F  # noqa: E402


def replay(rows: list[dict], sport: str = "nfl") -> dict:
    kal = [r for r in rows if r.get("src") == "kalshi"]
    esp = [r for r in rows if r.get("src") == "espn_sb"]
    errs = sorted(r["t"] for r in rows if r.get("kerr") == 429)
    mid = {t: f"m{i}" for i, t in enumerate(sorted({r["title"] for r in kal}))}
    kstate: dict[str, dict] = {}
    estate: dict[str, dict] = {}
    ev = sorted([(r["t"], "k", r) for r in kal] + [(r["t"], "e", r) for r in esp], key=lambda x: x[0])
    clock = [ev[0][0] - 1]
    pending_429 = list(errs)

    class Http:
        def __init__(self):
            self.calls = 0

        def get(self, url, timeout=8.0):
            self.calls += 1
            if "/milestones?" in url:
                return {"milestones": [{"id": mid[t], "title": t, "details": {"league": F.LEAGUE[sport], "status": "inprogress"}} for t in mid]}
            if "/live_data/batch" in url:
                if pending_429 and pending_429[0] <= clock[0]:
                    pending_429.pop(0)
                    raise urllib.error.HTTPError(url, 429, "slow", {"Retry-After": "0"}, None)
                ids = [p.split("=")[1] for p in url.split("?")[1].split("&")]
                return {"live_datas": [{"milestone_id": i, "details": kstate[i]} for i in ids if i in kstate]}
            if "scoreboard" in url:
                return {"events": [{"competitions": [{"competitors": [
                    {"homeAway": "home", "score": s["score"].split("-")[1], "team": {"abbreviation": s["teams"].split("@")[1]}},
                    {"homeAway": "away", "score": s["score"].split("-")[0], "team": {"abbreviation": s["teams"].split("@")[0]}}]}],
                    "status": {"type": {"state": "in"}, "period": s.get("per"), "displayClock": s.get("clock")}} for s in estate.values()]}
            raise AssertionError(url)

    http = Http()
    shared = F.KalshiShared(http, lambda: clock[0])
    root = Path(tempfile.mkdtemp())
    w = F.Writer(sport, root, http=http, clock=lambda: clock[0], shared=shared)
    first_feed: dict[tuple, float] = {}
    source_at: dict[tuple, str] = {}
    i, t = 0, ev[0][0]
    end = ev[-1][0] + 30
    while t < end:
        clock[0] = t
        while i < len(ev) and ev[i][0] <= t:
            _, kind, r = ev[i]
            i += 1
            if kind == "k":
                a, h = r["score"].split("-")
                kstate[mid[r["title"]]] = {"away_points": int(a), "home_points": int(h), "quarter": r.get("q"), "clock": r.get("clock"), "status": "inprogress",
                                           "last_play": {"description": r.get("desc")}, "last_updated_ts": r.get("upd")}
            else:
                estate[r["id"]] = r
        w.step(t)
        for key, g in ((w.doc or {}).get("games") or {}).items():
            sc = (key, f"{g['away_pts']}-{g['home_pts']}")
            if sc not in first_feed:
                first_feed[sc] = t
                source_at[sc] = g["source"]
        t += 0.5
    # references
    abbr = {r["teams"]: r["teams"] for r in esp}
    esp_first: dict[tuple, float] = {}
    for r in esp:
        esp_first.setdefault((r["teams"], r["score"]), r["t"])
    kal_first: dict[tuple, float] = {}
    for r in kal:
        away, home = F._title_teams(r["title"], sport)
        kal_first.setdefault((f"{away}@{home}", r["score"]), r["t"])
    both = [k for k in esp_first if k in first_feed]
    return {
        "games": len({k[0] for k in esp_first}), "espn_score_changes": len(esp_first), "kalshi_score_changes": len(kal_first), "recorded_429": len(errs),
        "espn_scores_never_in_feed": [k for k in esp_first if k not in first_feed][:10],
        "feed_scores_not_on_espn_or_kalshi": [k for k in first_feed if k not in esp_first and k not in kal_first][:10],
        "feed_minus_recorded_kalshi_s": [first_feed[k] - kal_first[k] for k in kal_first if k in first_feed],
        "feed_minus_espn_s": [first_feed[k] - esp_first[k] for k in both],
        "source_when_first_shown": dict(collections.Counter(source_at.values())),
        "requests_made": http.calls, "seconds": round(end - ev[0][0]),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--sport", default="nfl")
    a = ap.parse_args(argv)
    rows = [json.loads(line) for line in open(a.path)]
    out = replay(rows, a.sport)
    for k, v in out.items():
        if isinstance(v, list) and v and isinstance(v[0], float):
            v = f"n={len(v)} median {st.median(v):.1f} p90 {sorted(v)[int(.9 * len(v)) - 1]:.1f} min {min(v):.1f} max {max(v):.1f}"
        print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
