"""F and B triggers for 2026-27 games from the cached ESPN plays (real wall-clock times), and the COUNT of triggers that have an in-play prop quote for that player
captured 0..60 s after the trigger (before any result is read). Rules: findings file addendum 08:40Z.  Usage: python scripts/nba_inplay_triggers.py count"""
import glob, gzip, json, os, sys
from datetime import datetime, timedelta, timezone
from collections import defaultdict

import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import nba_leg_model as m  # noqa: E402

IN = os.path.expanduser("~/nba_universe_legs/inplay")
NOT_PERSONAL = ("Technical Foul", "Double Technical Foul", "Free Throw - Technical")


def sec_of(period, clock):
    try:
        c = str(clock); left = float(c) if ":" not in c else int(c.split(":")[0]) * 60 + float(c.split(":")[1])
    except ValueError:
        return None
    return (period - 1) * 720 + (720 - left) if period <= 4 else 2880 + (period - 5) * 300 + (300 - left)


def utc(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def triggers_of(doc):
    """[{'game','kind','player','team','k','sec','wall'}]  F: a starter's 2nd foul in Q1, 3rd before halftime, 4th before the end of Q3 (earliest);
    B: first play at 9:00 or less left in Q4 with a lead of 20 or more (per game; applies to both teams' starters)."""
    out = []; starters = {x["id"]: t for t, xs in doc["starters"].items() for x in xs}
    pf = defaultdict(int); done = set(); b_done = False
    for p in doc["plays"]:
        sec = sec_of(p["period"], p["clock"]); w = utc(p.get("wallclock"))
        if sec is None or w is None:
            continue
        ty = p.get("type") or ""
        if "Foul" in ty and ty not in NOT_PERSONAL and p["ath"] and p["ath"][0]:
            a = p["ath"][0]; pf[a] += 1; n = pf[a]
            if a in starters and a not in done and ((n == 2 and sec <= 720) or (n == 3 and sec < 1440) or (n == 4 and sec < 2160)):
                done.add(a); out.append({"game": doc["id"], "kind": "F", "player": a, "team": starters[a], "k": n, "sec": sec, "wall": w})
        if not b_done and sec >= 2340 and p.get("home") is not None and abs((p["home"] or 0) - (p["away"] or 0)) >= 20:
            b_done = True; out.append({"game": doc["id"], "kind": "B", "player": None, "team": None, "k": int(p["home"] - p["away"]), "sec": sec, "wall": w})
    return out


def load_triggers():
    rows = []
    for f in sorted(glob.glob(f"{IN}/plays/*.json.gz")):
        doc = json.load(gzip.open(f, "rt"))
        for t in triggers_of(doc):
            t.update(date=doc["date"], tip=utc(doc["tip"]), home=doc["teams"]["home"]["name"], away=doc["teams"]["away"]["name"])
            t["names"] = {x["id"]: x["name"] for xs in doc["starters"].values() for x in xs}
            rows.append(t)
    return rows


def count():
    trig = load_triggers()
    q = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{IN}/quotes_*.csv"))], ignore_index=True)
    q["cap"] = pd.to_datetime(q.captured_at, utc=True, format="ISO8601"); q["key"] = q.player.map(m.nk)
    print(f"in-play prop rows {len(q)} over {q.commence_time.nunique()} tips; by book:", q.book.value_counts().to_dict())
    ev = q.groupby(["event_id", "book", "market", "key"]).cap.apply(lambda s: s.sort_values().diff().dt.total_seconds().median())
    print("median seconds between recorded changes per (game, book, market, player):", ev.groupby("book").median().round(0).to_dict())
    q = q.sort_values("cap")
    idx = {k: (g.cap.values.astype("datetime64[s]").astype("int64"), g) for k, g in q.groupby(["home", "key"])}
    for D in (0, 30, 60):
        nF = nF60 = 0; games_f = set()
        for t in trig:
            if t["kind"] != "F":
                continue
            nF += 1
            key = m.nk(t["names"].get(t["player"], ""))
            hit = idx.get((t["home"], key))
            if hit is None:
                continue
            w = int((t["wall"] + timedelta(seconds=D)).timestamp())
            i = hit[0].searchsorted(w, side="left"); j = hit[0].searchsorted(w + 60, side="right")
            if j > i:
                nF60 += 1; games_f.add(t["game"])
        print(f"feed delay assumed {D:>2}s: F triggers {nF}; with a quote for the player captured 0-60 s after the trigger: {nF60} in {len(games_f)} games", flush=True)
    nB = sum(1 for t in trig if t["kind"] == "B")
    print("B triggers (blowouts):", nB, "(starters of those games with a quote 0-60 s after: computed with the results step)")


if __name__ == "__main__":
    count()
