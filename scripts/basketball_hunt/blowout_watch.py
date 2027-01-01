"""Read-only men's college blowout-under watcher. Prints HEADSUP / TRIGGER lines, logs to a jsonl, logs finals.

Rule (coordinator, 2026-12-29): lead >=20, 3:00-7:00 left in 2nd half, live total line minus score >= 4.2 * minutes left.
Heads-up: lead >=18 with <= ~9:30 left. One heads-up and one trigger per game. Fanatics reported first.
No bets, no credits; reads ESPN public scoreboard and the saved quote log over the read-only ssh alias.
"""
import json, subprocess, sys, time, datetime as dt, urllib.request, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from write_live_total_lines_ncaab import norm_key  # noqa: E402

ROOT = "/home/mostgood/syndicate-prod/data/ncaab_source/tracking/book_quotes"
LOG = os.path.expanduser("~/basketball_lookups/blowout_triggers.jsonl")
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates=%s&limit=400&groups=50"
T = lambda s: dt.datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00")).timestamp()


def get(url):
    return json.load(urllib.request.urlopen(url, timeout=20))


def clock_s(c):
    m, s = c.split(":") if ":" in c else ("0", c)
    return int(m) * 60 + float(s)


def quotes(day):
    out = ""
    for d in day:
        out += subprocess.run(["ssh", "-n", "syndicate-ro", f"tail -n 14000 {ROOT}/{d}.jsonl"], capture_output=True, text=True).stdout
    last = {}
    for l in out.splitlines():
        if '"segment":"full"' in l and '"market":"totals"' in l:
            x = json.loads(l)
            last[(norm_key(x["home_team"]), norm_key(x["away_team"]), x["bookmaker"], x["selection"])] = x
    return last


def main():
    heads, trig, done, h7, lastclk = set(), {}, set(), set(), {}
    while True:
        now = time.time()
        days = {dt.datetime.fromtimestamp(now - 6 * 3600, dt.timezone.utc).strftime("%Y%m%d")}
        evs = []
        for d in days:
            try:
                evs += get(SB % d)["events"]
            except Exception as e:
                print("scoreboard error", e, flush=True)
        live = [e for e in evs if e["status"]["type"]["state"] == "in" and e["status"]["period"] == 2]
        for e in evs:
            if e["id"] in trig and e["id"] not in done and e["status"]["type"]["state"] == "post":
                c = e["competitions"][0]["competitors"]
                tot = sum(int(x["score"]) for x in c)
                t = trig[e["id"]]
                res = "WIN" if tot < t["fanatics_line"] else ("PUSH" if tot == t["fanatics_line"] else "LOSS") if t.get("fanatics_line") else "NO-FANATICS-LINE"
                rec = {"final": e["name"], "total": tot, "fanatics_line": t.get("fanatics_line"), "fanatics_under_price": t.get("fanatics_under_price"), "result": res}
                print("FINAL", json.dumps(rec), flush=True)
                open(LOG, "a").write(json.dumps(rec) + "\n")
                done.add(e["id"])
        if live:
            try:
                q = quotes(sorted({dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%d"), dt.datetime.fromtimestamp(now - 6 * 3600, dt.timezone.utc).strftime("%Y-%m-%d")}))
            except Exception as ex:
                q = {}
                print("quote error", ex, flush=True)
        for e in live:
            c = e["competitions"][0]
            h = [x for x in c["competitors"] if x["homeAway"] == "home"][0]
            a = [x for x in c["competitors"] if x["homeAway"] == "away"][0]
            hs, as_ = int(h["score"]), int(a["score"])
            lead = abs(hs - as_)
            left = clock_s(e["status"]["displayClock"])
            ck = lastclk.get(e["id"])
            if ck is None or ck[0] != left:
                lastclk[e["id"]] = (left, now)
            stalled = (now - lastclk[e["id"]][1]) >= 40
            if lead >= 30 and left <= 420 and e["id"] not in h7:
                h7.add(e["id"])
                print("HEADSUP7", e["shortName"], hs, as_, e["status"]["displayClock"], flush=True)
            if lead < 18 or left > 9.6 * 60:
                continue
            hk, ak = norm_key(h["team"]["displayName"]), norm_key(a["team"]["displayName"])
            books = {}
            for (hh, aa, bk, sel), x in q.items():
                if hh == hk and aa == ak and sel in ("over", "under"):
                    books.setdefault(bk, {})[sel] = x
            rows = []
            for bk, d in books.items():
                if "under" in d and "over" in d:
                    u = d["under"]
                    age = int(now - T(u.get("book_updated_at") or u["captured_at"]))
                    rows.append((bk, u["line"], u["price"], d["over"]["price"], age, int(now - T(u["captured_at"]))))
            tot = hs + as_
            need = 4.2 * left / 60
            line = f"{a['team']['displayName']} {as_} at {h['team']['displayName']} {hs}, 2H {e['status']['displayClock']}, lead {lead}, total {tot}"
            fan = [r for r in rows if r[0] == "fanatics"]
            other = sorted([r for r in rows if r[0] != "fanatics" and r[4] < 120], key=lambda r: -r[1])
            gap = lambda r: round(r[1] - tot, 1)
            gid = e["id"]
            if lead >= 18 and gid not in heads and left <= 9.6 * 60:
                heads.add(gid)
                print("HEADSUP", line, "fanatics", fan, flush=True)
            if stalled and lead >= 20 and 180 <= left <= 360 and gid not in trig:
                print("CLOCKSTALLED", line, flush=True)
                continue
            if lead >= 20 and 180 <= left <= 360 and gid not in trig:
                cand = fan + other
                ok = [r for r in cand if gap(r) >= need and r[4] < 60]
                if ok:
                    f = fan[0] if fan else None
                    trig[gid] = {"fanatics_line": f[1] if f else None, "fanatics_under_price": f[2] if f else None}
                    rec = {"group": "30+" if lead >= 30 else "20-29", "t": dt.datetime.now(dt.timezone.utc).isoformat(), "game": line, "need": round(need, 1), "fanatics": fan, "other": other[:3]}
                    print("TRIGGER", "GROUP", "30+" if lead >= 30 else "20-29", line, "need", round(need, 1), "fanatics(book,line,under,over,book_age_s,captured_age_s)", fan, "other", other[:3], flush=True)
                    open(LOG, "a").write(json.dumps(rec) + "\n")
        time.sleep(25)


while True:
    try:
        main()
    except Exception as ex:
        print("watcher error", repr(ex), flush=True)
        time.sleep(10)
