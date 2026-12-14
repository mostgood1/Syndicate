"""READ-ONLY: NBA winning-margin bucket calibration (lane nba-live-projection, 2026-12-08).

Per game: closing pregame consensus home margin from the book-quote log (main spreads, last pregame quote per book,
de-vigged pair, mu = -L + sd*Phi^-1(p_home_cover), median over books); ESPN final margin incl. OT. Scores the
ten-cell multinomial (both clubs x 1-5..21+) under: base Normal (sd 13.5, tie mass to each 1-5), sd refit, and a
one-parameter shift f moving a fraction of each club's 1-5 mass to its 6-10 bucket. Train tips < 11-20, test >= 11-20."""
import json, math, os, statistics as st, sys, time, urllib.request, collections
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
from statistics import NormalDist
from syndicate.features.shared.odds_book_quotes import iter_book_quotes

N = NormalDist()
CACHE = "/home/amyn/tmp_kot/espn_box"; os.makedirs(CACHE, exist_ok=True)
BUCKETS = ((1, 5), (6, 10), (11, 15), (16, 20), (21, None))


def fetch(url, path):
    if os.path.exists(path):
        return json.load(open(path))
    for i in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-client"}), timeout=30) as r:
                d = json.load(r)
            json.dump(d, open(path, "w")); return d
        except Exception:
            time.sleep(2 + 3 * i)
    return None


def american_to_p(a):
    a = float(a)
    return 100 / (a + 100) if a > 0 else -a / (-a + 100)


finals = {}  # (home, away, et_date) -> home margin
d = date(2026, 10, 20)
while d <= date(2026, 12, 8):
    s = d.strftime("%Y%m%d")
    sb = fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={s}", f"{CACHE}/sb_{d.isoformat()}.json") or {}
    for ev in sb.get("events", []):
        if not ev.get("status", {}).get("type", {}).get("completed"):
            continue
        comp = ev["competitions"][0]["competitors"]
        h = next(c for c in comp if c["homeAway"] == "home"); a = next(c for c in comp if c["homeAway"] == "away")
        finals[(h["team"]["displayName"], a["team"]["displayName"], d.isoformat())] = (float(h["score"]) - float(a["score"]), float(h["score"]) + float(a["score"]))
    d += timedelta(days=1)
print("espn finals", len(finals), flush=True)

games = {}
d = date(2026, 10, 20)
while d <= date(2026, 12, 8):
    last = {}
    for q in iter_book_quotes("nba", d.isoformat()):
        if q.get("kind") != "game" or q.get("market") not in ("spreads", "totals") or str(q.get("segment") or "full") != "full":
            continue
        ts, ct = str(q.get("snapshot_ts") or ""), str(q.get("commence_time") or "")
        if not ts or not ct or ts.replace("Z", "+00:00") >= ct.replace("Z", "+00:00"):
            continue
        k = (q["event_id"], q["market"], q["bookmaker"], q["selection"])
        if k not in last or ts > last[k][0]:
            last[k] = (ts, q)
    per = collections.defaultdict(dict)
    for (ev, mk, bk, sel), (ts, q) in last.items():
        per[(ev, mk, bk)][sel] = q
    mus = collections.defaultdict(list); tots = collections.defaultdict(list)
    for (ev, mk, bk), sides in per.items():
        if mk == "totals" and "over" in sides and "under" in sides and sides["over"]["line"] == sides["under"]["line"]:
            po, pu = american_to_p(sides["over"]["price"]), american_to_p(sides["under"]["price"])
            tots[ev].append(float(sides["over"]["line"]) + 18.0 * N.inv_cdf(po / (po + pu)))
            continue
        if mk != "spreads" or "home" not in sides or "away" not in sides:
            continue
        h, a = sides["home"], sides["away"]
        if abs(float(h["line"]) + float(a["line"])) > 1e-6:
            continue
        ph, pa = american_to_p(h["price"]), american_to_p(a["price"])
        p = ph / (ph + pa)
        mus[ev].append((-float(h["line"]) + 13.5 * N.inv_cdf(p), h))
    for ev, lst in mus.items():
        q = lst[0][1]
        ct = q["commence_time"]
        # ESPN dates are US Eastern; tip minus 5h
        from datetime import datetime
        et = (datetime.fromisoformat(ct.replace("Z", "+00:00")) - timedelta(hours=5)).date().isoformat()
        y = finals.get((q["home_team"], q["away_team"], et))
        if y is None:
            continue
        games[ev] = {"mu": st.median(m for m, _ in lst), "y": y[0], "yt": y[1], "tip": et, "books": len(lst),
                     "home": q["home_team"], "away": q["away_team"], "ct": ct,
                     "mut": st.median(tots[ev]) if tots.get(ev) else None}
    d += timedelta(days=1)
print("games joined", len(games), flush=True)


json.dump(list(games.values()), open("/home/amyn/tmp_kot/wm_games2.json", "w"))
import statistics
r=[g["yt"]-g["mut"] for g in games.values() if g["mut"] is not None]
print("total resid n", len(r), "mean %.2f sd %.2f" % (statistics.mean(r), statistics.pstdev(r)))
