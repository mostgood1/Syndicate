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
        finals[(h["team"]["displayName"], a["team"]["displayName"], d.isoformat())] = float(h["score"]) - float(a["score"])
    d += timedelta(days=1)
print("espn finals", len(finals), flush=True)

games = {}
d = date(2026, 10, 20)
while d <= date(2026, 12, 8):
    last = {}
    for q in iter_book_quotes("nba", d.isoformat()):
        if q.get("kind") != "game" or q.get("market") != "spreads" or str(q.get("segment") or "full") != "full":
            continue
        ts, ct = str(q.get("snapshot_ts") or ""), str(q.get("commence_time") or "")
        if not ts or not ct or ts.replace("Z", "+00:00") >= ct.replace("Z", "+00:00"):
            continue
        k = (q["event_id"], q["bookmaker"], q["selection"])
        if k not in last or ts > last[k][0]:
            last[k] = (ts, q)
    per = collections.defaultdict(dict)
    for (ev, bk, sel), (ts, q) in last.items():
        per[(ev, bk)][sel] = q
    mus = collections.defaultdict(list)
    for (ev, bk), sides in per.items():
        if "home" not in sides or "away" not in sides:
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
        games[ev] = {"mu": st.median(m for m, _ in lst), "y": y, "tip": et, "books": len(lst)}
    d += timedelta(days=1)
print("games joined", len(games), flush=True)


def cell_of(y):
    side = 0 if y > 0 else 1
    m = abs(y)
    for i, (lo, hi) in enumerate(BUCKETS):
        if m >= lo and (hi is None or m <= hi):
            return side * 5 + i


def probs(mu, sd, f=0.0, g=0.0):
    out = []
    for cm in (mu, -mu):
        ps = []
        for lo, hi in BUCKETS:
            upper = 1.0 if hi is None else N.cdf((hi + 0.5 - cm) / sd)
            p = upper - N.cdf((lo - 0.5 - cm) / sd)
            if lo == 1:
                p += 0.5 * (N.cdf((0.5 - cm) / sd) - N.cdf((-0.5 - cm) / sd))
            ps.append(p)
        mv = f * ps[0]; ps[0] -= mv; ps[1] += mv
        mv2 = g * ps[3]; ps[3] -= mv2; ps[4] += mv2
        out += ps
    s = sum(out)
    return [p / s for p in out]


def score(gs, sd, f=0.0, g=0.0):
    return -sum(math.log(max(probs(x["mu"], sd, f, g)[cell_of(x["y"])], 1e-9)) for x in gs) / len(gs)


tr = [x for x in games.values() if x["tip"] < "2026-11-20"]
te = [x for x in games.values() if x["tip"] >= "2026-11-20"]
print("train", len(tr), "test", len(te))
print("resid mean %.2f sd %.2f" % (st.mean(x["y"] - x["mu"] for x in games.values()), st.pstdev(x["y"] - x["mu"] for x in games.values())))
for name, gs in (("train", tr), ("test", te)):
    print(name, "base sd13.5 LL %.4f" % score(gs, 13.5))
best = min(((score(tr, sd, f), sd, f) for sd in (12.5, 13.0, 13.5, 14.0, 14.5) for f in [i / 20 for i in range(0, 11)]))
print("train best LL %.4f sd %.1f f %.2f -> test LL %.4f (base %.4f)" % (best[0], best[1], best[2], score(te, best[1], best[2]), score(te, 13.5)))
bf = min(((score(tr, 13.5, f), f) for f in [i / 20 for i in range(0, 11)]))
print("sd 13.5, train best f %.2f -> test LL %.4f" % (bf[1], score(te, 13.5, bf[1])))
bg = min(((score(tr, 13.5, bf[1], g), g) for g in [i / 20 for i in range(0, 11)]))
print("plus g (16-20 -> 21+) train best %.2f -> test LL %.4f" % (bg[1], score(te, 13.5, bf[1], bg[1])))
for name, gs in (("train", tr), ("test", te)):
    cnt = collections.Counter(cell_of(x["y"]) % 5 for x in gs)
    for f in (0.0, bf[1]):
        exp = [0.0] * 5
        for x in gs:
            p = probs(x["mu"], 13.5, f)
            for i in range(10):
                exp[i % 5] += p[i]
        print(name, "f %.2f" % f, " ".join("%s real %.3f model %.3f" % (BUCKETS[i], cnt[i] / (2 * len(gs)), exp[i] / (2 * len(gs))) for i in range(5)))
json.dump(list(games.values()), open("/home/amyn/tmp_kot/wm_games.json", "w"))
