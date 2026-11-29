"""Read-only, nice 19 (lane wncaab-pregame-anchor-capture). WNCAAB games that books priced but whose OWN date shard has no
pre-tip full-game home spread (the re-sim anchor's input). For each, which hypothesis the data supports:
  H1 cadence: a book's line existed before tip (book_updated_at < tip on a captured row) but no sweep caught it pre-tip.
  H2 late posting: the first spread rows' book_updated_at are all at/after the tip.
  H3 filing: a pre-tip spread exists, but in ANOTHER date's shard.
Usage: python3 anchor_gap.py <first Central date> <last Central date> [detail date]"""
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
ROOT = os.path.expanduser("~/syndicate-prod/data/wncaab_source/tracking/book_quotes")
D0, D1 = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
DETAIL = sys.argv[3] if len(sys.argv) > 3 else None


def utc(v):
    t = str(v or "").strip()
    if not t:
        return None
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# every shard from D0-2 to D1+2 (look-ahead runs file other days' games)
games = {}  # event_id -> dict
runs = defaultdict(lambda: {"pre_events": set(), "live_events": set(), "shard": set()})
d = D0 - timedelta(days=2)
while d <= D1 + timedelta(days=2):
    path = os.path.join(ROOT, d.isoformat() + ".jsonl")
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                tip, cap = utc(r.get("commence_time")), utc(r.get("snapshot_ts") or r.get("captured_at"))
                if tip is None or cap is None:
                    continue
                ev = r.get("event_id")
                run = runs[cap.replace(microsecond=0)]
                run["shard"].add(d.isoformat())
                (run["pre_events"] if cap < tip else run["live_events"]).add(ev)
                tipday = tip.astimezone(CT).date()
                if not (D0 <= tipday <= D1):
                    continue
                g = games.setdefault(ev, {"name": f"{r.get('away_team')} @ {r.get('home_team')}", "tip": tip,
                                          "tipday": tipday.isoformat(), "pre_own": 0, "pre_other": defaultdict(int),
                                          "first_spread": None, "first_any": None, "rows": 0, "pre_any_rows": 0})
                g["rows"] += 1
                if g["first_any"] is None or cap < g["first_any"]:
                    g["first_any"] = cap
                if cap < tip:
                    g["pre_any_rows"] += 1
                is_spread = (r.get("market") == "spreads" and r.get("selection") == "home"
                             and str(r.get("segment") or "full") in ("full", "full_game") and r.get("line") is not None)
                if not is_spread:
                    continue
                if cap < tip:
                    if d.isoformat() == g["tipday"]:
                        g["pre_own"] += 1
                    else:
                        g["pre_other"][d.isoformat()] += 1
                bu = utc(r.get("book_updated_at"))
                fs = g["first_spread"]
                if fs is None or cap < fs["cap"]:
                    g["first_spread"] = {"cap": cap, "bu": [bu] if bu else []}
                elif cap == fs["cap"] and bu:
                    fs["bu"].append(bu)
    d += timedelta(days=1)

run_times = sorted(runs)


def last_pre_sweep(tip):
    """The last run before tip that carried ANY pregame WNCAAB event (a sweep that fetched pregame events)."""
    best = None
    for t in run_times:
        if t >= tip:
            break
        if runs[t]["pre_events"]:
            best = t
    return best


def classify(g):
    if g["pre_own"]:
        return "anchored"
    if g["pre_other"]:
        return "H3_other_shard"
    fs = g["first_spread"]
    if fs is None:
        return "never_spread"
    if any(b < g["tip"] for b in fs["bu"]):
        return "H1_book_up_before_tip"
    return "H2_book_after_tip"


tally = defaultdict(lambda: defaultdict(int))
for ev, g in games.items():
    tally[g["tipday"]][classify(g)] += 1
cols = ["anchored", "H3_other_shard", "H1_book_up_before_tip", "H2_book_after_tip", "never_spread"]
print("tipday | games | " + " | ".join(cols))
tot = defaultdict(int)
for day in sorted(tally):
    n = sum(tally[day].values())
    tot["games"] += n
    for c in cols:
        tot[c] += tally[day][c]
    print(f"{day} | {n} | " + " | ".join(str(tally[day][c]) for c in cols))
print(f"ALL | {tot['games']} | " + " | ".join(str(tot[c]) for c in cols))
priced = tot["games"] - tot["never_spread"]
print(f"priced (any full spread row ever) {priced}; anchored {tot['anchored']} ({tot['anchored'] / max(priced, 1):.0%} of priced)")

if DETAIL:
    print()
    print(f"DETAIL {DETAIL}: game | tip Z | class | last pregame sweep before tip (min before) | game in it? | "
          "first spread capture (min after tip) | book_updated_at min..max vs tip (min) | pre-tip rows any market | other shards")
    for ev, g in sorted(games.items(), key=lambda kv: kv[1]["tip"]):
        if g["tipday"] != DETAIL:
            continue
        tip = g["tip"]
        lp = last_pre_sweep(tip)
        in_lp = (ev in runs[lp]["pre_events"]) if lp else False
        fs = g["first_spread"]
        if fs:
            fcap = f"{fs['cap']:%H:%M:%S} ({(fs['cap'] - tip).total_seconds() / 60:+.1f})"
            bu = sorted(fs["bu"])
            bur = (f"{(bu[0] - tip).total_seconds() / 60:+.1f}..{(bu[-1] - tip).total_seconds() / 60:+.1f} ({len(bu)} books)"
                   if bu else "none")
        else:
            fcap, bur = "never", "-"
        lps = f"{lp:%H:%M:%S} ({(tip - lp).total_seconds() / 60:.0f})" if lp else "none"
        other = dict(g["pre_other"]) or "-"
        print(f"{g['name']} | {tip:%H:%M} | {classify(g)} | {lps} | {in_lp} | {fcap} | {bur} | {g['pre_any_rows']} | {other}")
    # sweep instants on the detail day, 12:00Z-24:00Z: pregame / live event counts
    day0 = datetime.fromisoformat(DETAIL + "T12:00:00+00:00")
    print()
    print("runs (captured_at) 12:00Z..24:00Z on the detail day: time | pregame events | live events | shard(s)")
    for t in run_times:
        if day0 <= t < day0 + timedelta(hours=12):
            r = runs[t]
            print(f"  {t:%H:%M:%S} | {len(r['pre_events'])} | {len(r['live_events'])} | {','.join(sorted(r['shard']))}")
