"""H2F walk-forward (prereg_2026-12-26_ncaab_h2_fresh_totals.md): men's NCAAB second-half live totals, fresh state, own per-day c, one bet per game,
graded at the first DraftKings/Fanatics price >= 30 s after the flag. Read-only against the fleet (ssh syndicate-ro), one slate at a time.
Usage (memory cap): ulimit -v 1500000; nice python scripts/ncaab_h2_fresh_totals_walkforward.py --first 2026-11-13 --dev-from 2026-12-08 --last 2026-12-23 --out OUT.json
"""
from __future__ import annotations

import argparse, bisect, collections, datetime as dt, difflib, json, math, random, re, subprocess, sys, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.college_basketball.total_prob_calibration import TotalCalibration  # noqa: E402

B = "/home/mostgood/syndicate-prod/data/ncaab_source"
BK = ("draftkings", "fanatics")
STATE_MAX, QUOTE_MAX, TRAIN_DAYS = 120.0, 30.0, 25
TS = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T")).timestamp()
lg = lambda p: math.log(min(1 - 1e-4, max(1e-4, p)) / (1 - min(1 - 1e-4, max(1e-4, p))))


def norm(s):
    s = re.sub(r"[^a-z0-9 ]+", " ", s.lower().replace("'", "").replace(".", "").replace("&", "and"))
    return " ".join({"st": "state", "saint": "state", "univ": "", "university": ""}.get(w, w) for w in s.split())


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def lines(cmd):
    p = subprocess.Popen(["nice", "ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
    for l in p.stdout:
        try:
            yield json.loads(l)
        except ValueError:
            pass
    p.wait()


def finals(d):
    out = []
    for k in (0, 1):
        u = f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d + dt.timedelta(days=k):%Y%m%d}&limit=500&groups=50"
        try:
            ev = json.load(urllib.request.urlopen(u, timeout=30)).get("events", [])
        except Exception:  # noqa: BLE001
            continue
        for e in ev:
            c = e["competitions"][0]; t = {x["homeAway"]: x for x in c["competitors"]}
            if c["status"]["type"].get("completed"):
                out.append((TS(e["date"]), norm(t["home"]["team"]["displayName"]), norm(t["away"]["team"]["displayName"]), float(t["home"]["score"]), float(t["away"]["score"])))
    return out


def day_rows(d):
    """rows of the second half, fresh state, fresh quote; per-event meta; matched final totals."""
    rows, meta, run = [], {}, {}
    for r in lines(f"grep -a -e '\"market\":\"totals\"' {B}/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl"):
        if r.get("segment") != "full":
            continue
        e = r["event_id"]; t = TS(r["recorded_at"]); meta.setdefault(e, (r["home_team"], r["away_team"], t))
        if r.get("state_home_score") is not None:
            a, b = run.get(e, (0, 0)); run[e] = (max(a, float(r["state_home_score"])), max(b, float(r["state_away_score"])))
        pu, pm, asof, qa = r.get("model_home_win_prob_uncalibrated"), r.get("market_fair_prob"), r.get("live_state_as_of"), r.get("quote_age_seconds")
        if r.get("game_state") != "live" or r.get("state_period") != 2 or pu is None or pm is None or not asof or qa is None or r.get("line") is None:
            continue
        sage = t - TS(asof)
        if sage > STATE_MAX or qa > QUOTE_MAX:
            continue
        rows.append((e, t, float(r["line"]), float(pu), float(pm), float(r.get("prob_std_err") or 0.035)))
    F = finals(d); sim = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio(); fin = {}
    for e in {x[0] for x in rows}:
        h, a, t0 = meta[e]; h, a = norm(h), norm(a); best = (0, None)
        for t, fh, fa, hs, as_ in F:
            if not -2 * 3600 <= t0 - t <= 6 * 3600:
                continue
            for s, v in ((min(sim(h, fh), sim(a, fa)), (hs, as_)), (min(sim(h, fa), sim(a, fh)), (as_, hs))):
                if s > best[0]:
                    best = (s, v)
        if best[0] >= .72 and run.get(e, (0, 0))[0] <= best[1][0] and run.get(e, (0, 0))[1] <= best[1][1]:
            fin[e] = best[1][0] + best[1][1]
    return rows, fin


def fit_c(train):
    """train: (event, line, pu, pm, y). Weighted Newton, a = 0; (c, var_c)."""
    g = collections.Counter(r[0] for r in train); c, h = 0.3, 0.0
    for _ in range(40):
        gr = h = 0.0
        for e, L, pu, pm, y in train:
            w = 1.0 / g[e]; x = lg(pu) - lg(pm); p = 1 / (1 + math.exp(-(lg(pm) + c * x)))
            gr += w * (y - p) * x; h += w * p * (1 - p) * x * x
        if h <= 0:
            break
        c += gr / (h + 1e-9)
    return c, (1.0 / h if h > 0 else 1e9)


def boot(vals_by_game, n=2000, seed=20261226):
    keys = list(vals_by_game); rnd = random.Random(seed); ms = []
    for _ in range(n):
        s = [x for k in rnd.choices(keys, k=len(keys)) for x in vals_by_game[k]]
        ms.append(sum(s) / len(s))
    ms.sort()
    return ms[int(.025 * n)], ms[int(.975 * n)]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--first", required=True); ap.add_argument("--dev-from", required=True)
    ap.add_argument("--last", required=True); ap.add_argument("--out", required=True); ap.add_argument("--no-price", action="store_true")
    a = ap.parse_args()
    d0, dv, d1 = (dt.date.fromisoformat(x) for x in (a.first, a.dev_from, a.last))
    days = {}
    d = d0
    while d <= d1:
        rows, fin = day_rows(d)
        days[d] = (rows, fin); print("day", d, len(rows), "rows", len(fin), "finals", file=sys.stderr, flush=True); d += dt.timedelta(days=1)
    flags = []
    d = dv
    while d <= d1:
        train = [(e, L, pu, pm, 1.0 if fin[e] > L else 0.0) for dd in range(1, TRAIN_DAYS + 1) if (d - dt.timedelta(days=dd)) in days
                 for (rows, fin) in [days[d - dt.timedelta(days=dd)]] for (e, t, L, pu, pm, se) in rows if e in fin and fin[e] != L]
        rows, fin = days[d]
        if len({r[0] for r in train}) < 100:
            d += dt.timedelta(days=1); continue
        c, var_c = fit_c(train)
        cal = TotalCalibration(league="ncaab", phase="live", as_of=d, a=0.0, c=c, var_c=var_c, games=float(len({r[0] for r in train})))
        seen = set()
        for e, t, L, pu, pm, se in sorted(rows, key=lambda r: r[1]):
            if e in seen or e not in fin or fin[e] == L:
                continue
            pc = cal.apply(pu, pm); err = cal.std_err(pu, pm, se)
            if abs(pc - pm) >= 2 * err:
                seen.add(e); over = pc > pm
                flags.append(dict(day=str(d), e=e, t=t, L=L, over=over, pm=pm if over else 1 - pm, pc=pc if over else 1 - pc, c=round(c, 3), y=(fin[e] > L) == over, tot=fin[e]))
        d += dt.timedelta(days=1)
    print("flags", len(flags), file=sys.stderr)
    if not a.no_price:
        by_day = collections.defaultdict(list)
        for f in flags:
            by_day[f["day"]].append(f)
        for day, fl in by_day.items():
            ev = {f["e"] for f in fl}; q = collections.defaultdict(lambda: ([], [], [])); polls = collections.defaultdict(list)
            g = " ".join(f"-e '\"bookmaker\":\"{b}\"'" for b in BK)
            for r in lines(f"zcat -f {B}/tracking/book_quotes/{day}.jsonl.gz | grep -a {g}"):
                if r.get("event_id") in ev and r.get("market") == "totals" and r.get("segment") == "full":
                    h = q[(r["event_id"], r["bookmaker"], r["selection"])]; h[0].append(TS(r["captured_at"])); h[1].append(float(r["line"])); h[2].append(float(r["price"]))
            for r in lines(f"cat {B}/tracking/book_quotes_heartbeat/{day}.jsonl"):
                for e in ev.intersection(r["events"]):
                    for b in BK:
                        if b in r["books"]:
                            polls[(e, b)].append(TS(r["captured_at"]))
            for f in fl:
                best = None
                for b in BK:
                    P = sorted(polls[(f["e"], b)]); i = bisect.bisect_left(P, f["t"] + 30)
                    if i == len(P) or P[i] - f["t"] > 330:
                        continue
                    s = []
                    for sel in ("over", "under"):
                        h = q.get((f["e"], b, sel)); k = bisect.bisect_right(h[0], P[i] + 1) - 1 if h else -1
                        if k >= 0:
                            s.append((h[1][k], h[2][k], P[i] - h[0][k]))
                    if len(s) < 2 or s[0][0] != s[1][0] or min(s[0][2], s[1][2]) > 20:
                        continue
                    me, op = (s[0], s[1]) if f["over"] else (s[1], s[0])
                    k = (-me[0] if f["over"] else me[0], dec(me[1]))
                    if best is None or k > best[0]:
                        best = (k, me[0], dec(me[1]), dec(op[1]))
                if best:
                    _, L2, a2, o2 = best
                    if f["tot"] == L2:
                        ret, win = 0.0, None
                    else:
                        win = (f["tot"] > L2) == f["over"]; ret = (a2 - 1) if win else -1.0
                    f["real"] = dict(line=L2, dec=a2, opp=o2, win=win, ret=ret, chance=(1 / a2) / (1 / a2 + 1 / o2))
    res = {"flags": flags}
    Path(a.out).write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
