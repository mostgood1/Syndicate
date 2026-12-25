"""Reduce the fleet's NFL book-quote history (read-only, `ssh syndicate-ro`) to ONE pregame quote per (event, player, market, line, book, side): the latest
captured at least 5 minutes before kickoff. Usage: python pull_nfl_prop_quotes.py OUT_DIR START END"""
import csv, json, os, subprocess, sys
from datetime import date, timedelta, datetime

BASE = "/home/mostgood/syndicate-prod/data/nfl_source/tracking/book_quotes/"
MARKETS = ("Receiving Yards", "Receptions", "Rushing Yards", "Passing Yards", "Passing TDs", "Rushing Attempts", "Passing Attempts", "Interceptions", "Anytime TD")


def one(d, out):
    cmd = f"zcat {BASE}{d}.jsonl.gz | grep kind.:.prop"
    p = subprocess.Popen(["ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, text=True)
    best = {}
    for line in p.stdout:
        try:
            r = json.loads(line.replace("NaN", "null"))
        except Exception:
            continue
        if r.get("market") not in MARKETS or r.get("price") is None:
            continue
        ct = datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00")); cap = datetime.fromisoformat(r["captured_at"])
        if (ct - cap).total_seconds() < 300:
            continue
        k = (r["event_id"], r["player_name"], r["market"], r.get("line"), r["bookmaker"], r["selection"])
        if k not in best or r["captured_at"] > best[k]["captured_at"]:
            best[k] = r
    p.wait()
    with open(out + ".tmp", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["date", "event_id", "commence_time", "captured_at", "home", "away", "book", "market", "player", "line", "side", "price"])
        for r in best.values():
            w.writerow([d, r["event_id"], r["commence_time"], r["captured_at"], r["home_team"], r["away_team"], r["bookmaker"], r["market"], r["player_name"], r.get("line"), r["selection"], r["price"]])
    os.replace(out + ".tmp", out)


if __name__ == "__main__":
    od, a, b = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3]); os.makedirs(od, exist_ok=True)
    while a <= b:
        o = os.path.join(od, f"nfl_quotes_{a}.csv")
        if not os.path.exists(o):
            one(str(a), o); print("saved", a, flush=True)
        a += timedelta(days=1)
    print("DONE", flush=True)
