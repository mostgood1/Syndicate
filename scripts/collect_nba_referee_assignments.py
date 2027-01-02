#!/usr/bin/env python3
"""Append-only log of the NBA's published referee assignments (official.nba.com/referee-assignments).

The league posts each game day's crews at about 9:00 ET. The page has no history, so this records what it shows and when
we saw it (seen_at); a row is written only when a game's crew changes. One request per pass, generic user agent, robots
allows the page. Never raises. Usage: collect_nba_referee_assignments.py [--out-dir DIR] [--cron]
"""
import argparse, html, json, os, re, urllib.request
from datetime import datetime, timezone

URL = "https://official.nba.com/referee-assignments/"
GAME = re.compile(r"([A-Z][A-Za-z.\' ]+?) @ ([A-Z][A-Za-z.\' ]+?)\s+((?:[A-Z][A-Za-z.\'\-]+(?: [A-Za-z.\'\-]+)*? \(#\d+\)\s*){2,4})")
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def page_text(raw):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", "", raw, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t)))


def parse(raw):
    """-> (page_date_text, [ {away, home, crew_chief, referee, umpire, alternate} ]) for the NBA table only."""
    tx = page_text(raw)
    i = tx.find("NBA Referee Assignments")
    j = tx.find("G League Referee Assignments")
    sec = tx[i:j if j > i else len(tx)]
    m = re.search(r"(%s) \d{1,2}, \d{4}" % MONTHS, sec)
    page_date = m.group(0) if m else None
    sec = sec[m.end():] if m else sec
    k = sec.find("Alternate")
    sec = sec[k + len("Alternate"):] if k >= 0 else sec
    out = []
    for g in GAME.finditer(sec):
        names = [n.strip() for n in re.findall(r"([A-Z][A-Za-z.\'\-]+(?: [A-Za-z.\'\-]+)*?) \(#\d+\)", g.group(3))]
        names += [""] * (4 - len(names))
        out.append({"away": g.group(1).strip(), "home": g.group(2).strip(), "crew_chief": names[0], "referee": names[1],
                    "umpire": names[2], "alternate": names[3]})
    return page_date, out


def run(out_dir, raw, now=None):
    now = now or datetime.now(timezone.utc)
    page_date, games = parse(raw)
    if not page_date or not games:
        return "ERROR: layout changed (no date or no games)"
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "nba_referee_assignments_log.jsonl")
    last = {}
    if os.path.exists(path):
        for line in open(path):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            last[(r["page_date"], r["away"], r["home"])] = (r["crew_chief"], r["referee"], r["umpire"], r["alternate"])
    seen = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    new = [dict(g, page_date=page_date, seen_at=seen) for g in games
           if last.get((page_date, g["away"], g["home"])) != (g["crew_chief"], g["referee"], g["umpire"], g["alternate"])]
    with open(path, "a") as f:
        for r in new:
            f.write(json.dumps(r) + "\n")
    return "page %s games %d new rows %d" % (page_date, len(games), len(new))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=os.path.expanduser("~/data_collectors/collected/nba_referees"))
    ap.add_argument("--cron", action="store_true")
    a = ap.parse_args()
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "research-collector/1.0"})
        print(ts, run(a.out_dir, urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")), flush=True)
    except Exception as e:  # noqa: BLE001
        print(ts, "ERROR:", repr(e), flush=True)
