"""Reduce the fleet's NBA book-quote history (read-only, `ssh syndicate-ro`) to ONE pregame quote per (event, player, market, line, book, side): the
latest captured at least 5 minutes before tip, from quotes captured 10:00Z+ on the game's Central day. Both sides kept, every priced line (not a sheet pool).
Usage: python pull_nba_prop_quotes.py OUT_DIR START END"""
import csv, io, json, os, subprocess, sys
from datetime import date, timedelta, datetime

BASE = "/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes/"
MK = "-e market.:.player_points. -e market.:.player_rebounds. -e market.:.player_assists. -e market.:.player_threes. -e market.:.player_points_rebounds_assists. -e market.:.player_points_rebounds. -e market.:.player_points_assists. -e market.:.player_rebounds_assists."


def one(d, out):
    cmd = f"zcat {BASE}{d}.jsonl.gz | grep captured_at.:.{d}T[12] | grep {MK}"
    p = subprocess.Popen(["ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, text=True)
    best = {}
    for line in p.stdout:
        try:
            r = json.loads(line.replace("NaN", "null"))
        except Exception:
            continue
        if r.get("line") is None or r.get("price") is None:
            continue
        ct = datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00")); cap = datetime.fromisoformat(r["captured_at"])
        if (ct - cap).total_seconds() < 300:
            continue
        k = (r["event_id"], r["player_name"], r["market"], r["line"], r["bookmaker"], r["selection"])
        if k not in best or r["captured_at"] > best[k]["captured_at"]:
            best[k] = r
    p.wait()
    with open(out + ".tmp", "w", newline="") as f:
        w = csv.writer(f); w.writerow(["date", "event_id", "commence_time", "captured_at", "book", "market", "player", "line", "side", "price"])
        for r in best.values():
            w.writerow([d, r["event_id"], r["commence_time"], r["captured_at"], r["bookmaker"], r["market"], r["player_name"], r["line"], r["selection"], r["price"]])
    os.replace(out + ".tmp", out)


if __name__ == "__main__":
    od, a, b = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3]); os.makedirs(od, exist_ok=True)
    while a <= b:
        o = os.path.join(od, f"quotes_{a}.csv")
        if not os.path.exists(o):
            one(str(a), o); print("saved", a, flush=True)
        a += timedelta(days=1)
    print("DONE", flush=True)
