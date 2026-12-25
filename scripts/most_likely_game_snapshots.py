"""Read-only: for each day, the last NBA full-game quote per (event, book, market, selection, line) captured at least 5 minutes before tip, from the fleet's
daily change log (read over the read-only ssh, filtered server-side to full-game rows of four books). Writes one small JSON per day.
Usage: python most_likely_game_snapshots.py <out_dir> <date> [<date> ...]"""
import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

R = "/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes"


def main(out: str, dates: list[str]) -> None:
    for d in dates:
        f = Path(out) / f"{d}.json"
        if f.exists():
            continue
        cmd = (f"zcat {R}/{d}.jsonl.gz | grep -e '\"kind\":\"game\"' | grep -e '\"segment\":\"full\"' | grep -e draftkings -e fanatics -e fanduel -e betmgm")
        p = subprocess.Popen(["ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, text=True)
        last: dict[tuple, list] = {}
        meta: dict[str, list] = {}
        for line in p.stdout:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r["price"] is None:
                continue
            tip = datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00"))
            cap = datetime.fromisoformat(r["captured_at"].replace("Z", "+00:00"))
            if cap > tip - timedelta(minutes=5):
                continue
            ln = r.get("line")
            ln = None if ln is None or ln != ln else float(ln)
            k = (r["event_id"], r["bookmaker"], r["market"], r["selection"], ln)
            if k not in last or r["captured_at"] >= last[k][2]:
                last[k] = [float(r["price"]), ln, r["captured_at"]]
            meta[r["event_id"]] = [r["home_team"], r["away_team"], r["commence_time"]]
        p.wait()
        f.write_text(json.dumps({"meta": meta, "q": [list(k) + v for k, v in last.items()]}, separators=(",", ":")))
        print(d, len(meta), len(last), flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])
