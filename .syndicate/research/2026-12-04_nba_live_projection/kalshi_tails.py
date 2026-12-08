"""READ-ONLY: are Kalshi's pregame NBA spread/total ladders mispriced in the tails? (lane nba-live-projection, 2026-12-08)

For settled KXNBASPREAD / KXNBATOTAL markets on games 11-20..12-07 that were listed before tip: the last hourly candle
ending at or before tip with a two-sided book (spread <= 10c) gives the mid and ask. Reference: Normal around the book
consensus (margin sd 13.7, total sd from the dump's residuals). Graded on Kalshi's own result. Reports calibration by
distance from the consensus mean, and the paper ROI of buying the side our Normal prefers at Kalshi's ask when the gap
is >= 5c. Venue fee not modelled (reported separately)."""
import json, math, sys, time, urllib.request, collections, statistics as st
from datetime import datetime, timezone, timedelta
from statistics import NormalDist

N = NormalDist()
API = "https://api.elections.kalshi.com/trade-api/v2"
games = json.load(open(sys.argv[1]))
SD_M = 13.7
r = [g["yt"] - g["mut"] for g in games if g.get("mut") is not None]
SD_T = st.pstdev(r); BIAS_T = st.mean(r)
print("total sd %.2f bias %.2f (n %d)" % (SD_T, BIAS_T, len(r)))


def get(path):
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers={"User-Agent": "research-client"}), timeout=30) as f:
                return json.load(f)
        except Exception as e:
            time.sleep(1 + 2 * i)
    return None


def city_match(word, full):
    return full.lower().startswith(word.lower()) or word.lower() in full.lower()


bykey = collections.defaultdict(list)
for g in games:
    if g["tip"] >= "2026-11-20":
        bykey[g["tip"]].append(g)

out = []
for series in ("KXNBASPREAD", "KXNBATOTAL"):
    cursor, markets = "", []
    while True:
        d = get(f"/markets?series_ticker={series}&status=settled&limit=1000&min_close_ts={int(datetime(2026, 11, 20, tzinfo=timezone.utc).timestamp())}" + (f"&cursor={cursor}" if cursor else ""))
        if not d:
            break
        markets += d.get("markets", [])
        cursor = d.get("cursor")
        if not cursor:
            break
    print(series, "settled markets", len(markets), flush=True)
    ev_title = {}
    for m in markets:
        et = m["event_ticker"]
        if et not in ev_title:
            e = get(f"/events/{et}") or {}
            ev_title[et] = (e.get("event") or {}).get("title", "")
            time.sleep(0.05)
        title = ev_title[et]  # "Brooklyn vs Chicago: ..." (away vs home by ticker order)
        try:
            pair = title.split(":")[0].split(" vs ")
            a_city, h_city = pair[0].strip(), pair[1].strip()
        except Exception:
            continue
        g = None
        close_date = m["close_time"][:10]
        for day in (close_date, (datetime.fromisoformat(close_date) - timedelta(days=1)).date().isoformat()):
            for c in bykey.get(day, []):
                if city_match(h_city, c["home"]) and city_match(a_city, c["away"]):
                    g = c
        if g is None:
            continue
        tip = datetime.fromisoformat(g["ct"].replace("Z", "+00:00"))
        if datetime.fromisoformat(m["open_time"].replace("Z", "+00:00")) >= tip - timedelta(minutes=30):
            continue
        S = float(m["floor_strike"])
        if series == "KXNBASPREAD":
            club = m["yes_sub_title"].split(" wins")[0]
            cm = g["mu"] if city_match(club, g["home"]) else -g["mu"] if city_match(club, g["away"]) else None
            if cm is None:
                continue
            ours = 1 - N.cdf((S - cm) / SD_M); z = (S - cm) / SD_M
        else:
            if g.get("mut") is None:
                continue
            mu = g["mut"] + BIAS_T * 0  # no bias correction: market-consistent reference
            ours = 1 - N.cdf((S - mu) / SD_T); z = (S - mu) / SD_T
        if abs(z) > 2.6:
            continue
        ts1 = int(tip.timestamp()); ts0 = ts1 - 6 * 3600
        c = get(f"/series/{series}/markets/{m['ticker']}/candlesticks?start_ts={ts0}&end_ts={ts1}&period_interval=60") or {}
        time.sleep(0.05)
        best = None
        for k in c.get("candlesticks", []):
            if k["end_period_ts"] > ts1:
                continue
            try:
                b, a = float(k["yes_bid"]["close_dollars"]), float(k["yes_ask"]["close_dollars"])
            except (KeyError, TypeError, ValueError):
                continue
            if 0 < b < a < 1 and a - b <= 0.10:
                best = (b, a)
        if best is None:
            continue
        y = 1.0 if m["result"] == "yes" else 0.0
        out.append({"s": series, "z": z, "ours": ours, "bid": best[0], "ask": best[1], "mid": (best[0] + best[1]) / 2, "y": y,
                    "tip": g["tip"], "t": m["ticker"]})
    print(series, "graded", sum(1 for o in out if o["s"] == series), flush=True)

json.dump(out, open("C:/tmp/oversight_nba_live/kalshi_tails.json", "w"))
c_ = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c_(p)) + (1 - y) * math.log(1 - c_(p)))
for s in ("KXNBASPREAD", "KXNBATOTAL"):
    v = [o for o in out if o["s"] == s]
    print("\n", s, "n", len(v), "games", len({o["t"].split("-")[1] for o in v}))
    for lo, hi in ((0, .5), (.5, 1), (1, 1.5), (1.5, 2), (2, 2.7)):
        b = [o for o in v if lo <= abs(o["z"]) < hi]
        if len(b) < 15:
            continue
        print(f"  |z| {lo}-{hi}: n {len(b):4d} hit {st.mean(o['y'] for o in b):.3f} kalshi mid {st.mean(o['mid'] for o in b):.3f} "
              f"ours {st.mean(o['ours'] for o in b):.3f} | LL kalshi {st.mean(ll(o['mid'], o['y']) for o in b):.4f} ours {st.mean(ll(o['ours'], o['y']) for o in b):.4f}")
    bets = []
    for o in v:
        if o["ours"] - o["ask"] >= 0.05:
            bets.append((o["ask"], o["y"]))
        elif (1 - o["ours"]) - (1 - o["bid"]) >= 0.05:
            bets.append((1 - o["bid"], 1 - o["y"]))
    if bets:
        roi = st.mean((y - p) / p for p, y in bets)
        print(f"  paper: {len(bets)} bets at gap >= 5c, ROI {roi:+.3f} (pre-fee), mean price {st.mean(p for p, _ in bets):.3f}")
