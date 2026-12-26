"""Test the line-move early warning (syndicate/features/live_reader/line_alerts.py) on SAVED games, NFL and NBA. Read-only.

Inputs (local copies of the fleet's per-book quote log): ~/ledgers/nfl_q/q_<date>.jsonl.gz, ~/ledgers/nba_q/q_<date>.jsonl.gz; truth: nflverse 2026 play-by-play
(time_of_day = real clock time of each play) and the cached ESPN NBA play timelines (~/ledgers/nba_espn, wall-clock per play).

DEFINITIONS (written before the result was read)
  event       NFL: touchdown, made field goal, interception, lost fumble. NBA: a team gains a net 8+ points within 150 s (first time the swing reaches 8), merged within 120 s.
  matched     an alert on the same game with  event_time - 20 s <= alert_time <= event_time + 240 s   (alert_time = when OUR collector saw the row, not the book's own time).
  recall      share of events with a matched alert.      false alerts / game: alerts matching no event, per game.
  lead        (event_time + feed_lag) - alert_time, first matched alert per event. feed_lag = how long after the event our score feed would show it:
              ESPN's own lag (NFL 40 s, NBA 31 s, measured 2026-12-26) + our loop (3 s with the proposed 5 s loop; 12 s with today's 20 s loop).
  dates       first half of the game days fit the thresholds (maximise recall with <= 2 false alerts a game); the second half judges them.
"""
from __future__ import annotations

import glob
import gzip
import itertools
import json
import os
import pickle
import statistics as st
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.live_reader.line_alerts import AlertEngine, _ts  # noqa: E402

HOME = Path.home()
CACHE = Path(os.environ.get("ALERT_STUDY_CACHE", "/tmp/claude-1002/alerts_cache"))
LAG = {"nfl": 40.0, "nba": 31.0}
OURS = {"loop5": 3.0, "loop20": 12.0}


def load_rows(sport: str):
    CACHE.mkdir(parents=True, exist_ok=True)
    pk = CACHE / f"{sport}_live_rows.pkl"
    if pk.exists():
        return pickle.load(open(pk, "rb"))
    out = {}
    for f in sorted(glob.glob(str(HOME / "ledgers" / f"{sport}_q" / "q_*.jsonl.gz"))):
        day = Path(f).name[2:12]
        rows = []
        for line in gzip.open(f, "rt"):
            if '"game"' not in line or '"full"' not in line:
                continue
            r = json.loads(line)
            if r.get("kind") == "game" and r.get("segment") == "full" and r.get("market") in ("totals", "spreads", "h2h"):
                rows.append({k: r.get(k) for k in ("captured_at", "book_updated_at", "event_id", "commence_time", "home_team", "away_team", "bookmaker", "market", "selection", "line", "price", "kind", "segment")})
        rows.sort(key=lambda r: r["captured_at"])
        keep = []
        for r in rows:   # live rows only, times parsed once
            r["_t"], r["_ct"], r["_bu"] = _ts(r["captured_at"]), _ts(r["commence_time"]), _ts(r["book_updated_at"] or r["captured_at"])
            if r["_ct"] <= r["_t"] <= r["_ct"] + 4.5 * 3600:
                keep.append(r)
        out[day] = keep
    pickle.dump(out, open(pk, "wb"))
    return out


def nfl_events():
    import pandas as pd
    from syndicate.features.scenario.teams import nfl_abbr_for
    d = pd.read_csv(HOME / "nfl_history_pack/pbp/play_by_play_2026.csv.gz", usecols=["game_id", "game_date", "home_team", "time_of_day", "touchdown", "field_goal_result", "interception", "fumble_lost", "season_type"], low_memory=False)
    d = d[d.time_of_day.notna()]
    d["t"] = d.time_of_day.map(_ts)
    ev = {}
    for gid, g in d.groupby("game_id"):
        m = (g.touchdown == 1) | (g.field_goal_result == "made") | (g.interception == 1) | (g.fumble_lost == 1)
        ts = sorted(g.t[m].tolist())
        merged = []
        for t in ts:
            if not merged or t - merged[-1] > 20:
                merged.append(t)
        ev[(g.home_team.iloc[0], str(g.game_date.iloc[0]))] = {"events": merged, "start": float(g.t.min()), "end": float(g.t.max())}
    return ev, nfl_abbr_for


def nba_events():
    import pandas as pd
    games = pd.read_pickle(str(HOME / "ledgers/nba_espn/games.pkl"))
    ev = {}
    for eid, g in games.items():
        p = HOME / "ledgers/nba_espn" / f"{g['espn']}.json"
        if not p.exists():
            continue
        tl = json.load(open(p))
        if not tl:
            continue
        times = [x["t"] for x in tl]
        diff = [x["h"] - x["a"] for x in tl]
        out, j = [], 0
        for i in range(len(tl)):
            while times[i] - times[j] > 150:
                j += 1
            sw = max(abs(diff[i] - diff[k]) for k in range(j, i + 1))
            if sw >= 8 and (not out or times[i] - out[-1] > 120):
                out.append(times[i])
        ev[eid] = {"events": out, "start": times[0], "end": times[-1]}
    return ev


def run(sport, rows_by_day, days, params, truth_for_row, pulled=False):
    """-> (alerts list of dicts with game key)"""
    out = []
    for day in days:
        eng = AlertEngine(sport, params)
        last_tick = {}
        for r in rows_by_day[day]:
            a = eng.push(r)
            out += a
            if pulled:
                t = r["_t"]
                if t - last_tick.get("t", 0) >= 15:
                    last_tick["t"] = t
                    out += eng.silent(t)
    return out


def score(sport, alerts, truth, key_of_event, lag_extra, win=(20.0, 240.0)):
    """truth: game key -> {"events","start","end"}; alerts must carry event_id mapped by key_of_event."""
    by = defaultdict(list)
    for a in alerts:
        k = key_of_event.get(a["event_id"])
        if k in truth:
            by[k].append(a)
    n_ev = hit = false = 0
    leads = []
    for k, g in truth.items():
        al = sorted(by.get(k, []), key=lambda a: a["t"])
        al = [a for a in al if g["start"] - 600 <= a["t"] <= g["end"] + 600]
        used = set()
        for W in g["events"]:
            n_ev += 1
            m = [a for a in al if W - win[0] <= a["t"] <= W + win[1]]
            if m:
                hit += 1
                leads.append(W + LAG[sport] + lag_extra - m[0]["t"])
                used.update(id(a) for a in m)
        false += sum(1 for a in al if id(a) not in used and not any(W - win[1] <= a["t"] <= W + win[0] for W in g["events"]))
    return {"events": n_ev, "recall": hit / n_ev if n_ev else 0.0, "false_per_game": false / max(1, len(truth)), "games": len(truth),
            "lead_median": st.median(leads) if leads else None, "lead_p25": sorted(leads)[len(leads) // 4] if leads else None,
            "share_lead_over_10": sum(1 for x in leads if x > 10) / len(leads) if leads else None, "n_leads": len(leads)}


GRID = {"K": (3, 4, 5), "W": (30.0, 60.0), "totals": (3.5, 5.0, 7.0), "spreads": (2.0, 3.0, 4.0), "h2h": (0.06, 0.10, 0.15)}


def main():
    out = []
    P = lambda *a: (print(*a, flush=True), out.append(" ".join(str(x) for x in a)))
    for sport in ("nfl", "nba"):
        rows = load_rows(sport)
        if sport == "nfl":
            ev, abbr = nfl_events()
            keymap = {}
            for day, rs in rows.items():
                for r in rs:
                    if r["event_id"] in keymap:
                        continue
                    a = abbr(r["home_team"])
                    a = {"LAR": "LA", "WSH": "WAS"}.get(a, a)
                    ct = r["commence_time"][:10]
                    for gd in (ct, day):
                        if (a, gd) in ev:
                            keymap[r["event_id"]] = (a, gd)
                            break
            truth_all = {k: v for k, v in ev.items() if k in set(keymap.values())}
        else:
            ev = nba_events()
            keymap = {eid: eid for eid in ev}
            truth_all = ev
        days = sorted(rows)
        mid = len(days) // 2
        train, test = days[:mid], days[mid:]
        def truth_for(daylist):
            ks = {keymap[r["event_id"]] for d in daylist for r in rows[d] if r["event_id"] in keymap}
            return {k: truth_all[k] for k in ks if k in truth_all}
        ttr, tte = truth_for(train), truth_for(test)
        P(f"== {sport}: {len(days)} game days; fit on {train[0]}..{train[-1]} ({len(ttr)} games), judged on {test[0]}..{test[-1]} ({len(tte)} games)")
        best = None
        names = list(GRID)
        for combo in itertools.product(*GRID.values()):
            p = dict(zip(names, combo)); p.update({"cooldown": 120.0 if sport == "nfl" else 90.0, "silent_s": 150.0 if sport == "nfl" else 90.0})
            al = run(sport, rows, train, p, None)
            s = score(sport, al, ttr, keymap, OURS["loop5"])
            if s["false_per_game"] <= 2.0 and (best is None or (s["recall"], -s["false_per_game"]) > (best[0]["recall"], -best[0]["false_per_game"])):
                best = (s, p)
        if best is None:
            P("no setting keeps false alerts under 2 a game on the fitting dates"); continue
        s, p = best
        P("chosen on fitting dates:", {k: p[k] for k in names}, "recall", round(s["recall"], 3), "false/game", round(s["false_per_game"], 2), "events", s["events"])
        for label, extra in (("with the 5 s loop", OURS["loop5"]), ("with today's 20 s loop", OURS["loop20"])):
            al = run(sport, rows, test, p, None)
            s2 = score(sport, al, tte, keymap, extra)
            P(f"JUDGED on held-out dates {label}:", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s2.items()})
        al = run(sport, rows, test, p, None, pulled=True)
        pulled = [a for a in al if a["kind"] == "market_pulled"]
        s3 = score(sport, pulled, tte, keymap, OURS["loop5"])
        P("market_pulled alone on held-out dates:", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s3.items()})
    Path(__file__).with_name("live_line_alerts_results_2026-12-26.txt").write_text("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
