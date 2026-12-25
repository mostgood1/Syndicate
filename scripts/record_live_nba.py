"""Record live NBA data for the live-prop test (read-only; nothing is written to the fleet). Every INTERVAL seconds: the fleet's in-play grid (prop and game cards with
quote ages), ESPN's public scoreboard, and the box score of every game in progress. Saves one gzip JSON line per poll in OUT_DIR/live_<date>.jsonl.gz-ish (plain appends of gz members).
Usage: python record_live_nba.py OUT_DIR [interval_seconds] [stop_utc_iso]"""
import gzip, json, subprocess, sys, time, urllib.request
from datetime import datetime, timezone

GRID = "/home/mostgood/syndicate-prod/data/nba_source/data/book_grid/book_grid_inplay_{d}.json"
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event="


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-client/1.0"}), timeout=30))


def main():
    out, iv = sys.argv[1], float(sys.argv[2]) if len(sys.argv) > 2 else 60
    stop = datetime.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else None
    while stop is None or datetime.now(timezone.utc) < stop:
        t0 = time.time(); rec = {"polled_at": datetime.now(timezone.utc).isoformat()}
        try:
            day = (datetime.now(timezone.utc).astimezone().date()).isoformat()
            from datetime import timedelta
            now = datetime.now(timezone.utc)
            for d in {(now + timedelta(days=k)).strftime("%Y-%m-%d") for k in (-1, 0)}:
                r = subprocess.run(["ssh", "syndicate-ro", f"cat {GRID.format(d=d)}"], capture_output=True, text=True, timeout=60)
                if r.returncode == 0 and len(r.stdout) > 1000:
                    g = json.loads(r.stdout); rec.setdefault("grids", {})[d] = {"generated_at": g.get("grid_generated_at"), "cards": [
                        {k: c.get(k) for k in ("event_id", "kind", "market", "segment", "player_name", "side", "line", "odds", "home_team", "away_team", "commence_time")} | {"quote": {
                            k: (c.get("quote") or {}).get(k) for k in ("bookmaker", "book_age_seconds", "quote_seen_age_seconds", "fair_probability", "books_quoting", "book_prices")}} for c in g.get("cards", [])]}
            sb = get(SB); rec["scoreboard"] = [{"id": e["id"], "name": e["shortName"], "state": e["status"]["type"]["state"], "period": e["status"]["period"], "clock": e["status"]["displayClock"],
                                                "score": [c["score"] for c in e["competitions"][0]["competitors"]]} for e in sb["events"]]
            rec["boxes"] = {e["id"]: get(SUM + e["id"])["boxscore"] for e in sb["events"] if e["status"]["type"]["state"] == "in"}
        except Exception as exc:
            rec["error"] = f"{type(exc).__name__}: {exc}"[:200]
        with gzip.open(f"{out}/live_nba_{rec['polled_at'][:10]}.jsonl.gz", "ab") as f:
            f.write((json.dumps(rec, separators=(",", ":")) + "\n").encode())
        time.sleep(max(1, iv - (time.time() - t0)))


if __name__ == "__main__":
    main()
