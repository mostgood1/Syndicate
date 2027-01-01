"""Forward-test watcher for the men's blowout under, per .syndicate/prereg_2026-12-30_blowout_under_forward_test.md (+ amendment 1).

Read-only: ESPN public scoreboard + the saved quote log over the read-only ssh alias. No bets, no credits.

Qualifies (per book, first poll per game and record): men's D1 2nd half, ESPN shows 3:00-6:00 left, lead >= 20,
book's main full-game total minus combined score >= 4.2 * minutes left, under price -125 or better,
line age (read time minus latest book_updated_at) < 60 s. Sportsbooks only.
Rows: FANATICS (first qualifying poll at Fanatics); OTHER (first poll where any non-Fanatics sportsbook qualifies;
highest total, ties best under price then book name). Each row gets the book's first record at/after +30, +45, +60 s.
Also saves the reading at 6:00 left (first poll with <= 6:00) for every 20+ lead.
"""
import json, subprocess, sys, time, os, datetime as dt, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from write_live_total_lines_ncaab import norm_key  # noqa: E402

WOMEN = len(sys.argv) > 1 and sys.argv[1] == "women"
BASE = "wncaab_source" if WOMEN else "ncaab_source"
ROOT = f"/home/mostgood/syndicate-prod/data/{BASE}/tracking/book_quotes"
HB = f"/home/mostgood/syndicate-prod/data/{BASE}/tracking/book_quotes_heartbeat"
OUT = os.environ.get("BLOWOUT_OUT", os.path.expanduser("~/basketball_lookups"))
TAG = "women_" if WOMEN else ""
ROWS = os.path.join(OUT, f"blowout_fwd_{TAG}rows.jsonl")
SNAP = os.path.join(OUT, f"blowout_fwd_{TAG}6min.jsonl")
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/%s-college-basketball/scoreboard?dates=%%s&limit=400&groups=50" % ("womens" if WOMEN else "mens")
PERIOD = 4 if WOMEN else 2          # women's rule: 4th quarter; men's: 2nd half
RATE = 3.8 if WOMEN else 4.2        # points per minute left above the score
MIN_LEFT = 120 if WOMEN else 180    # women 2:00-6:00, men 3:00-6:00
MAX_LEFT = 360
BOOKS = {"fanatics", "draftkings", "fanduel", "betmgm", "caesars", "betrivers", "bovada", "espnbet", "hardrockbet",
         "betonline.ag", "betus", "williamhill_us", "pinnacle", "mybookieag", "lowvig", "circa sports", "fliff"}
FOLLOW = (30, 45, 60)
MISS_S = 300


def T(s):
    return dt.datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00")).timestamp()


def clock_s(c):
    m, s = c.split(":") if ":" in c else ("0", c)
    return int(m) * 60 + float(s)


def get(url):
    return json.load(urllib.request.urlopen(url, timeout=20))


def days(now):
    d = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d")
    # quote files are named by the event's (US) date; read this CT day, the UTC day and the next one
    return sorted({d(now - 6 * 3600), d(now), d(now + 86400)})


def read_quotes(now):
    """All full-game total records of the last tail of each day file."""
    recs = []
    for day in days(now):
        out = subprocess.run(["ssh", "-n", "syndicate-ro", f"tail -n 16000 {ROOT}/{day}.jsonl"], capture_output=True, text=True).stdout
        for l in out.splitlines():
            if '"segment":"full"' in l and '"market":"totals"' in l:
                try:
                    recs.append(json.loads(l))
                except ValueError:
                    pass
    return recs


def read_heartbeat(now):
    out = []
    for day in days(now):
        txt = subprocess.run(["ssh", "-n", "syndicate-ro", f"tail -n 300 {HB}/{day}.jsonl"], capture_output=True, text=True).stdout
        for l in txt.splitlines():
            try:
                out.append(json.loads(l))
            except ValueError:
                pass
    return out


def listed_books(hb, event_id, now):
    # books named in the latest recorder poll(s) of the last 90 s that list this event
    s = set()
    for x in hb:
        if event_id in x.get("events", []) and now - T(x["captured_at"]) < 90:
            s |= set(x.get("books", []))
    return s


def above_others(q_all, book, line):
    others = sorted(v["under"]["line"] for bk, v in q_all.items() if bk != book)
    if not others:
        return None
    return round(line - others[len(others) // 2], 1)


def latest_by_book(recs, hk, ak):
    last = {}
    for x in recs:
        if x["bookmaker"] not in BOOKS:
            continue
        if norm_key(x["home_team"]) == hk and norm_key(x["away_team"]) == ak and x["selection"] in ("over", "under"):
            k = (x["bookmaker"], x["selection"])
            if k not in last or x["captured_at"] >= last[k]["captured_at"]:
                last[k] = x
    out = {}
    for (bk, sel), x in last.items():
        out.setdefault(bk, {})[sel] = x
    return {bk: d for bk, d in out.items() if "under" in d and "over" in d and d["under"]["line"] == d["over"]["line"]}


def qualify(books, total_score, left_s, now, rate=None, listed=None):
    """Return {book: row} for books meeting gap, price and age. Pure function (tested)."""
    need = (rate if rate else 4.2) * left_s / 60
    res = {}
    for bk, d in books.items():
        u, o = d["under"], d["over"]
        upd = u.get("book_updated_at") or u["captured_at"]
        age = now - T(upd)
        gap = u["line"] - total_score
        if listed is not None and bk not in listed:
            continue
        if gap >= need and u["price"] >= -125 and age < 60:
            res[bk] = {"book": bk, "line": u["line"], "under": u["price"], "over": o["price"], "age_s": round(age), "gap": round(gap, 1), "need": round(need, 1)}
    return res


def pick_other(q, women=False):
    c = [r for bk, r in q.items() if women or bk != "fanatics"]
    if not c:
        return None
    return sorted(c, key=lambda r: (-r["line"], -r["under"], r["book"]))[0]


def follow_reads(recs, hk, ak, book, t0):
    out = {}
    for s in FOLLOW:
        c = [x for x in recs if x["bookmaker"] == book and x["selection"] in ("under", "over") and norm_key(x["home_team"]) == hk
             and norm_key(x["away_team"]) == ak and T(x["captured_at"]) >= t0 + s]
        u = sorted([x for x in c if x["selection"] == "under"], key=lambda x: x["captured_at"])
        if u:
            out[str(s)] = {"captured_at": u[0]["captured_at"], "line": u[0]["line"], "under": u[0]["price"]}
        else:
            # the log is change-only: no new record means the quote was unchanged (carried), report the standing one
            c2 = [x for x in recs if x["bookmaker"] == book and x["selection"] == "under" and norm_key(x["home_team"]) == hk
                  and norm_key(x["away_team"]) == ak]
            c2.sort(key=lambda x: x["captured_at"])
            out[str(s)] = {"captured_at": c2[-1]["captured_at"], "line": c2[-1]["line"], "under": c2[-1]["price"], "carried": True} if c2 else None
    return out


def log(path, rec):
    with open(path, "a") as f:
        f.write(json.dumps(rec) + "\n")


def run_once(state):
    now = time.time()
    evs = []
    for d in {dt.datetime.fromtimestamp(now - 6 * 3600, dt.timezone.utc).strftime("%Y%m%d"),
              dt.datetime.fromtimestamp(now - 30 * 3600, dt.timezone.utc).strftime("%Y%m%d")}:
        try:
            evs += get(SB % d)["events"]
        except Exception as e:
            print("scoreboard error", e, flush=True)
    min_date = os.environ.get("BLOWOUT_MIN_DATE", "2026-12-30")
    us_date = lambda e: dt.datetime.fromtimestamp(T(e["date"].replace("Z", "+00:00").replace("T", " ")) - 6 * 3600, dt.timezone.utc).strftime("%Y-%m-%d")
    live = [e for e in evs if e["status"]["type"]["state"] == "in" and e["status"]["period"] == PERIOD and us_date(e) >= min_date]
    hot = []
    for e in live:
        c = e["competitions"][0]["competitors"]
        h = [x for x in c if x["homeAway"] == "home"][0]
        a = [x for x in c if x["homeAway"] == "away"][0]
        hs, as_ = int(h["score"]), int(a["score"])
        left = clock_s(e["status"]["displayClock"])
        if abs(hs - as_) >= 20 and left <= MAX_LEFT:
            hot.append((e, h, a, hs, as_, left))
    pending = [r for r in state["pending"] if now < r["t0"] + 330]
    if hot or pending:
        recs = read_quotes(now)
        hb = read_heartbeat(now) if WOMEN else []
    else:
        recs, hb = [], []
    for e, h, a, hs, as_, left in hot:
        gid = e["id"]
        hk, ak = norm_key(h["team"]["displayName"]), norm_key(a["team"]["displayName"])
        lead = abs(hs - as_)
        tot = hs + as_
        books = latest_by_book(recs, hk, ak)
        name = f"{a['team']['displayName']} {as_} at {h['team']['displayName']} {hs}"
        if gid not in state["snap"]:
            state["snap"].add(gid)
            log(SNAP, {"t": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(), "game": name, "event_id": gid,
                       "clock": e["status"]["displayClock"], "lead": lead, "total": tot,
                       "books": {bk: {"line": d["under"]["line"], "under": d["under"]["price"], "over": d["over"]["price"],
                                      "book_updated_age_s": round(now - T(d["under"].get("book_updated_at") or d["under"]["captured_at"]))}
                                 for bk, d in books.items()}})
        if left < MIN_LEFT:
            continue
        listed = None
        if WOMEN and books:
            ev_id = list(books.values())[0]["under"]["event_id"]
            listed = listed_books(hb, ev_id, now)
        q = qualify(books, tot, left, now, RATE, listed)
        for bk, rw in q.items():
            rw["above_others"] = above_others({b: d for b, d in books.items() if now - T(d["under"].get("book_updated_at") or d["under"]["captured_at"]) < 120}, bk, rw["line"])
        stalled = state["clk"].get(gid, (None, 0))
        if stalled[0] != left:
            state["clk"][gid] = (left, now)
        if WOMEN:
            rows_to_log = (("WOMEN", pick_other({k: v for k, v in q.items()}, women=True)),)
        else:
            rows_to_log = (("FANATICS", q.get("fanatics")), ("OTHER", pick_other(q)))
        for rec_name, row in rows_to_log:
            key = (gid, rec_name)
            if row and key not in state["done"]:
                state["done"].add(key)
                group = "30+" if lead >= 30 else "20-29"
                rec = {"record": rec_name, "group": group, "game": name, "event_id": gid, "clock": e["status"]["displayClock"],
                       "lead": lead, "score_total": tot, "t0": now, "t": dt.datetime.fromtimestamp(now, dt.timezone.utc).isoformat(),
                       "clock_stalled_s": round(now - state["clk"][gid][1]), "row": row, "hk": hk, "ak": ak, "follow": None, "final": None}
                state["pending"].append(rec)
                print("TRIGGER", rec_name, group, name, e["status"]["displayClock"], "lead", lead, "total", tot, row,
                      "STALLED %ds" % rec["clock_stalled_s"] if rec["clock_stalled_s"] >= 40 else "", flush=True)
    for r in list(state["pending"]):
        if r["follow"] is None and now >= r["t0"] + 60 + 25:
            r["follow"] = follow_reads(recs, r["hk"], r["ak"], r["row"]["book"], r["t0"])
            r["follow_done"] = True
    # finals + persistence
    for r in list(state["pending"]):
        if r.get("follow_done") and not r.get("logged_follow"):
            r["logged_follow"] = True
            print("FOLLOW", r["record"], r["game"], json.dumps(r["follow"]), flush=True)
    state["pending"] = [r for r in state["pending"] if now < r["t0"] + 330 or not r.get("follow_done")]
    for r in list(state["open"]):
        pass
    # grade finals for every logged row
    for gid_rec in list(state["rows"]):
        r = state["rows"][gid_rec]
        ev = [e for e in evs if e["id"] == r["event_id"]]
        if ev and ev[0]["status"]["type"]["state"] == "post" and not r.get("graded"):
            tot = sum(int(x["score"]) for x in ev[0]["competitions"][0]["competitors"])
            r["final_total"] = tot
            r["result"] = "WIN" if tot < r["row"]["line"] else ("PUSH" if tot == r["row"]["line"] else "LOSS")
            r["graded"] = True
            log(ROWS, {k: v for k, v in r.items() if k not in ("hk", "ak")})
            print("FINAL", r["record"], r["game"], tot, r["row"]["line"], r["result"], flush=True)
    for r in state["pending"]:
        k = (r["event_id"], r["record"])
        state["rows"].setdefault(k, r)


def main():
    state = {"pending": [], "snap": set(), "done": set(), "clk": {}, "rows": {}, "open": []}
    os.makedirs(OUT, exist_ok=True)
    while True:
        try:
            if time.time() - state.get("hb", 0) > 600:
                state["hb"] = time.time()
                print("ALIVE", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "women" if WOMEN else "men", flush=True)
            run_once(state)
            with open(os.path.join(OUT, f"blowout_fwd_{TAG}heartbeat.txt"), "w") as hbf:
                hbf.write(str(time.time()))
        except Exception as ex:
            print("watcher error", repr(ex), flush=True)
        time.sleep(20)


if __name__ == "__main__":
    main()
