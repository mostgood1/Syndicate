#!/usr/bin/env python3
"""Forward record for the registered NHL rule "late lead-2 over" (record only).

Rule (.syndicate/findings_2026-12-30_nhl_live_spot_hunt.md): first live-ledger snapshot per
game with period 3, margin exactly 2, 180 <= clock remaining <= 420. Entry = the main
total standing 45 s later, per book (last quote at or before trigger+45 s, not older than
180 s; main line = the line whose over and under prices are closest). Result = final
regulation+OT goals (shootout goal removed) from the public NHL score feed.

Stateless: every pass rebuilds the whole CSV from the last --days days of saved data,
so a paused session or a missed run loses nothing. Reads the data root locally
(--data-root) or read-only over ssh (--ssh HOST --remote-root PATH). Never writes there.
No alerts, nothing is loaded.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, gzip, json, subprocess, sys, urllib.request

LO, HI, SEC, STALE = 180, 420, 45, 180
LEDGER = "nhl_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl"
QUOTES = "nhl_source/tracking/book_quotes/{d}.jsonl"


def read(args, rel):
    if args.data_root:
        for p in (f"{args.data_root}/{rel}", f"{args.data_root}/{rel}.gz"):
            try:
                op = gzip.open if p.endswith(".gz") else open
                with op(p, "rt", encoding="utf-8") as fh:
                    return fh.read().splitlines()
            except OSError:
                continue
        return []
    for suffix in ("", ".gz"):
        r = subprocess.run(["ssh", args.ssh, f"cat {args.remote_root}/{rel}{suffix}"],
                           capture_output=True, timeout=300)
        if r.returncode == 0 and r.stdout:
            raw = gzip.decompress(r.stdout) if suffix else r.stdout
            return raw.decode("utf-8").splitlines()
    return []


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def triggers(lines):
    best = {}
    for line in lines:
        if '"state_period"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("segment") != "full" or r.get("state_period") != 3 or not r.get("live_state_as_of"):
            continue
        c, hs, as_ = r.get("state_clock_seconds"), r.get("state_home_score"), r.get("state_away_score")
        if c is None or hs is None or as_ is None:
            continue
        if abs(hs - as_) == 2 and LO <= c <= HI:
            t = ts(r["live_state_as_of"])
            cur = best.get(r["event_id"])
            if cur is None or t < cur["t"]:
                best[r["event_id"]] = dict(t=t, ev=r["event_id"], home=r["home_team"], away=r["away_team"],
                                           date=r["date"], clk=c, hs=hs, aw=as_)
    return best


def quotes(args, dates):
    out = {}
    for d in dates:
        for line in read(args, QUOTES.format(d=d)):
            if '"kind":"game"' not in line or '"segment":"full"' not in line or '"market":"totals"' not in line:
                continue
            try:
                q = json.loads(line)
            except ValueError:
                continue
            out.setdefault(q["event_id"], []).append(
                (ts(q["captured_at"]), q["bookmaker"], q["selection"], q["line"], q["price"]))
    for v in out.values():
        v.sort(key=lambda x: x[0])
    return out


def entry(qs, t1):
    last = {}
    for t, b, sel, ln, pr in qs:
        if t > t1:
            break
        if (t1 - t).total_seconds() <= STALE:
            last[(b, ln, sel)] = (t, pr)
    res = {}
    for b in {k[0] for k in last}:
        best = None
        for ln in {k[1] for k in last if k[0] == b}:
            o, u = last.get((b, ln, "over")), last.get((b, ln, "under"))
            if o and u:
                d = abs(dec(o[1]) - dec(u[1]))
                if best is None or d < best[0]:
                    best = (d, ln, o[1], u[1], max(o[0], u[0]))
        if best:
            res[b] = best[1:]
    return res


def finals(day):
    try:
        req = urllib.request.Request(f"https://api-web.nhle.com/v1/score/{day}", headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=20) as r:
            js = json.load(r)
    except Exception:
        return {}
    out = {}
    for g in js.get("games", []):
        if g.get("gameState") not in ("OFF", "FINAL"):
            continue
        tot = g["homeTeam"]["score"] + g["awayTeam"]["score"]
        if (g.get("gameOutcome") or {}).get("lastPeriodType") == "SO":
            tot -= 1
        out[(g["homeTeam"]["name"]["default"], g["awayTeam"]["name"]["default"])] = tot
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--today", default=None, help="YYYY-MM-DD (UTC) override")
    ap.add_argument("--data-root")
    ap.add_argument("--ssh", default="syndicate-ro")
    ap.add_argument("--remote-root", default="/home/mostgood/syndicate-prod/data")
    a = ap.parse_args()
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).date()
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(a.days, -1, -1)]
    trig = {}
    for d in days:
        trig.update(triggers(read(a, LEDGER.format(d=d))))
    qdays = days + [(today + dt.timedelta(days=1)).isoformat()]
    qs = quotes(a, qdays)
    fin = {}
    for d in days:
        fin.update(finals(d))
    rows = []
    for ev, t in sorted(trig.items(), key=lambda kv: kv[1]["t"]):
        t1 = t["t"] + dt.timedelta(seconds=SEC)
        ent = entry(qs.get(ev, []), t1)
        total = next((v for (h, w), v in fin.items() if t["home"].endswith(h) and t["away"].endswith(w)), None)
        for b, (ln, po, pu, qt) in sorted(ent.items()):
            if total is None:
                roi = ""
            elif total == ln:
                roi = 0.0
            else:
                roi = round(dec(po) - 1, 4) if total > ln else -1.0
            rows.append(dict(ledger_date=t["date"], event_id=ev, home=t["home"], away=t["away"],
                             trigger_at=t["t"].strftime("%Y-%m-%dT%H:%M:%SZ"), clock_left=t["clk"],
                             home_score=t["hs"], away_score=t["aw"], book=b, line=ln, over_price=po,
                             under_price=pu, quote_at=qt.strftime("%Y-%m-%dT%H:%M:%SZ"),
                             final_goals="" if total is None else total, over_roi=roi))
        if not ent:
            rows.append(dict(ledger_date=t["date"], event_id=ev, home=t["home"], away=t["away"],
                             trigger_at=t["t"].strftime("%Y-%m-%dT%H:%M:%SZ"), clock_left=t["clk"],
                             home_score=t["hs"], away_score=t["aw"], book="(no quote)", line="",
                             over_price="", under_price="", quote_at="",
                             final_goals="" if total is None else total, over_roi=""))
    cols = ["ledger_date", "event_id", "home", "away", "trigger_at", "clock_left", "home_score",
            "away_score", "book", "line", "over_price", "under_price", "quote_at", "final_goals", "over_roi"]
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
    print(f"triggers={len(trig)} rows={len(rows)} -> {a.out}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
