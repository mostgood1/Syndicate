#!/usr/bin/env python3
"""Append-only log of NHL starting-goalie status as posted by Daily Faceoff.

The live app overwrites its starting-goalie file, so it cannot say WHEN a starter was confirmed. This logs one row
per team whenever (goalie, status, posted time) changes: the source's own posted time (posted_at) and when we
saw it (seen_at). One request per pass, generic user agent, robots.txt allows the page. Stops fetching once every
game of the slate day has started. Never raises; a failure logs one line and exits 0.
Usage: log_nhl_goalie_status.py [--out-dir DIR] [--date YYYY-MM-DD] [--cron]
"""
import argparse, json, os, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

URL = "https://www.dailyfaceoff.com/starting-goalies/{d}"
UA = "research-collector/1.0"
_NEXT = re.compile(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def central_date(now):
    return (now - timedelta(hours=6)).date().isoformat()  # fixed UTC-6; only picks the page date


def parse_page(html):
    m = _NEXT.search(html or "")
    if not m:
        return None
    try:
        data = ((json.loads(m.group(1)).get("props") or {}).get("pageProps") or {}).get("data")
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def rows_from(data, slate_date, seen_at):
    out = []
    for g in data:
        gt = g.get("dateGmt") or g.get("date") or g.get("gameTime")
        for side, other in (("home", "away"), ("away", "home")):
            team = g.get(side + "TeamName")
            if not team:
                continue
            out.append({"seen_at": seen_at, "slate_date": slate_date, "game_time": gt, "team": team,
                        "home_away": side, "opponent": g.get(other + "TeamName"),
                        "goalie": g.get(side + "GoalieName"), "status": g.get(side + "NewsStrengthName"),
                        "posted_at": g.get(side + "NewsCreatedAt")})
    return out


def last_seen(path, slate_date):
    seen = {}
    try:
        with open(path) as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("slate_date") == slate_date:
                    seen[r["team"]] = (r.get("goalie"), r.get("status"), r.get("posted_at"))
    except FileNotFoundError:
        pass
    return seen


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def run(out_dir, date=None, now=None, fetcher=fetch):
    now = now or datetime.now(timezone.utc)
    date = date or central_date(now)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "nhl_goalie_status_log.jsonl")
    state_path = os.path.join(out_dir, "nhl_goalie_status_state.json")
    try:
        st = json.load(open(state_path))
    except (OSError, ValueError):
        st = {}
    if st.get("date") == date and st.get("last_game_utc"):
        if now.isoformat() > st["last_game_utc"]:
            return "all games started; skipped"
    html = fetcher(URL.format(d=date))
    data = parse_page(html)
    if data is None:
        return "ERROR: page layout changed (no data block)"
    seen_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = rows_from(data, date, seen_at)
    prev = last_seen(path, date)
    new = [r for r in rows if prev.get(r["team"]) != (r["goalie"], r["status"], r["posted_at"])]
    if new:
        with open(path, "a") as f:
            for r in new:
                f.write(json.dumps(r) + "\n")
    times = [r["game_time"] for r in rows if r["game_time"]]
    st = {"date": date, "last_game_utc": (max(times)[:19] + "+00:00") if times else None, "checked_at": seen_at}
    json.dump(st, open(state_path, "w"))
    return "games %d teams %d new rows %d" % (len(data), len(rows), len(new))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.expanduser("~/data_collectors/collected/goalie_log"))
    ap.add_argument("--date")
    ap.add_argument("--cron", action="store_true")
    a = ap.parse_args()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        print(ts, run(a.out_dir, a.date), flush=True)
    except Exception as e:  # noqa: BLE001
        print(ts, "ERROR:", repr(e), flush=True)
