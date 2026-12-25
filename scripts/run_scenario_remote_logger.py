"""Log the scenario page's 'Our view' for ONE live game from a laptop, touching nothing on the live app.

Quotes: `ssh syndicate-ro cat <in-play grid>` (read-only login, one ~1 MB read a minute). Score/clock/drives: ESPN's public game
summary. Pregame total/spread: the local nflverse history pack. Writes only under --out. Stops when ESPN says the game is final
(or after --max-hours). Usage:
    ~/venv/bin/python scripts/run_scenario_remote_logger.py --espn 401873140 --home Philadelphia --away Houston --out ~/scenario_run
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
GRID_DIR = "/home/mostgood/syndicate-prod/data/nfl_source/data/book_grid"


def read_grid(day: str) -> dict | None:
    r = subprocess.run(["ssh", "-n", "syndicate-ro", f"cat {GRID_DIR}/book_grid_inplay_{day}.json"], capture_output=True, timeout=60)
    if r.returncode != 0 or not r.stdout:
        return None
    return json.loads(r.stdout)


def espn_state(eid: str) -> dict | None:
    req = urllib.request.Request(f"https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event={eid}", headers={"User-Agent": "scenario-engine"})
    with urllib.request.urlopen(req, timeout=10) as r:
        d = json.loads(r.read().decode())
    comp = d["header"]["competitions"][0]
    st = comp["status"]
    side = {c["homeAway"]: c for c in comp["competitors"]}
    ls = lambda c: [int(float(x.get("displayValue", x.get("value", 0)))) for x in (c.get("linescores") or [])]
    return {"event_id": eid, "period": st.get("period"), "clock": st.get("displayClock"), "home_pts": int(side["home"]["score"]), "away_pts": int(side["away"]["score"]),
            "home_linescores": ls(side["home"]), "away_linescores": ls(side["away"]), "in_progress": st["type"]["state"] == "in",
            "final": bool(st["type"].get("completed")), "status": st["type"]["description"], "situation": {}}, d


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--espn", required=True); ap.add_argument("--home", required=True); ap.add_argument("--away", required=True)
    ap.add_argument("--out", required=True); ap.add_argument("--day", default=None); ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--max-hours", type=float, default=5.0)
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser(); out.mkdir(parents=True, exist_ok=True)
    os.environ["SYNDICATE_DATA_ROOT"] = str(out / "dataroot")
    from syndicate.features.scenario import answer as A, state as st, tonight
    from syndicate.features.scenario.board import Sources, build_board, view_rows
    import pandas as pd
    sched = pd.read_csv(Path("~/nfl_history_pack/schedules/schedules_games.csv.gz").expanduser())
    last: dict = {}
    t_end = time.time() + a.max_hours * 3600
    day = a.day or time.strftime("%Y-%m-%d", time.gmtime(time.time() - 4 * 3600))
    while time.time() < t_end:
        t0 = time.time()
        try:
            grid = read_grid(day)
            sd = espn_state(a.espn)
            if grid is None or sd is None:
                print("LOGGER no data this tick", flush=True)
            else:
                state, summary = sd
                c = tonight.compact(summary)

                def pregame_for(game):
                    r = sched[(sched.season == 2026) & (sched.gameday == day) & sched.home_team.notna()]
                    for _, x in r.iterrows():
                        from syndicate.features.scenario.teams import nfl_abbr_for
                        if nfl_abbr_for(game["home"]) == x.home_team and nfl_abbr_for(game["away"]) == x.away_team:
                            return {"total": float(x.total_line), "spread": float(x.spread_line), "gameday": str(x.gameday)}
                    return None
                src = Sources(grid=grid, state_for=lambda g: st.summarize(state) if a.home.lower() in g["home"].lower() else None,
                              pregame_for=pregame_for, index=A._index("nfl"), now=time.time(), tonight_for=lambda g: c)
                board = build_board(src, "nfl")
                rows = view_rows(board, last)
                with open(out / f"views_nfl_{day}.jsonl", "a", encoding="utf-8") as fh:
                    for r in rows:
                        fh.write(json.dumps(r, separators=(",", ":"), default=str) + "\n")
                if c:
                    with open(out / f"tonight_{a.espn}.jsonl", "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(c, separators=(",", ":")) + "\n")
                with open(out / f"state_{a.espn}.jsonl", "a", encoding="utf-8") as fh:
                    fh.write(json.dumps({"ts": time.time(), **{k: state[k] for k in ("period", "clock", "home_pts", "away_pts", "home_linescores", "away_linescores", "status")}}) + "\n")
                print(f"LOGGER {state['status']} P{state['period']} {state['clock']} {state['away_pts']}-{state['home_pts']} logged={len(rows)} build_s={time.time() - t0:.1f}", flush=True)
                if state["final"]:
                    print("LOGGER game final, stopping", flush=True)
                    return 0
        except Exception as exc:  # noqa: BLE001
            print(f"LOGGER error {type(exc).__name__}: {exc}", flush=True)
        time.sleep(max(1.0, a.every - (time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
