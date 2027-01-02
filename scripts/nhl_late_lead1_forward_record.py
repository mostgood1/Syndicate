#!/usr/bin/env python3
"""Forward paper record for the registered NHL rule "late lead-1: trailer +1.5 and under" (record only, nothing loaded).

Rule (.syndicate/findings_2027-01-02_nhl_late_lead1_rule.md): first live-ledger snapshot per game with period 3,
margin exactly 1, 180 <= clock remaining <= 600. Entry = the standing price 40 s later, per book (last quote at or
before trigger+40 s, not older than 180 s). Bets logged: trailer +1.5 and under at the main total (the line whose
over and under prices are closest); leader -1.5 and over are logged for information. Result = final score from the
public NHL score feed (the feed already counts a shootout winner's one goal, as DraftKings/Fanatics settle totals).
A trailer +1.5 wins unless the leader wins by 2 or more; a push is a total equal to the line.
Stateless: every pass rebuilds the CSV from the last --days days of saved data. Reads the data root locally
(--data-root) or read-only over ssh. Never writes there. Rows only for games triggered at or after --start.
"""
from __future__ import annotations
import argparse, csv, datetime as dt, gzip, json, subprocess, sys, urllib.request

LO, HI, SEC, STALE = 180, 600, 40, 180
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
        r = subprocess.run(["ssh", args.ssh, f"cat {args.remote_root}/{rel}{suffix}"], capture_output=True, timeout=300)
        if r.returncode == 0 and r.stdout:
            raw = gzip.decompress(r.stdout) if suffix else r.stdout
            return raw.decode("utf-8").splitlines()
    return []


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def triggers(lines, start):
    best = {}
    for line in lines:
        if '"state_period"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("segment") not in (None, "full") or r.get("state_period") != 3 or not r.get("live_state_as_of"):
            continue
        c, hs, as_ = r.get("state_clock_seconds"), r.get("state_home_score"), r.get("state_away_score")
        if c is None or hs is None or as_ is None:
            continue
        if abs(hs - as_) == 1 and LO <= c <= HI:
            t = ts(r["live_state_as_of"])
            if t < start:
                continue
            cur = best.get(r["event_id"])
            if cur is None or t < cur["t"]:
                best[r["event_id"]] = dict(t=t, ev=r["event_id"], home=r["home_team"], away=r["away_team"], date=r["date"], clk=c,
                                           hs=hs, aw=as_, lead="home" if hs > as_ else "away")
    return best


def quotes(args, dates):
    out = {}
    for d in dates:
        for line in read(args, QUOTES.format(d=d)):
            if '"kind":"game"' not in line or ('"market":"totals"' not in line and '"market":"spreads"' not in line):
                continue
            try:
                q = json.loads(line)
            except ValueError:
                continue
            if q.get("segment") not in (None, "full"):
                continue
            out.setdefault(q["event_id"], []).append((ts(q["captured_at"]), q["bookmaker"], q["market"], q["selection"], q["line"], q["price"]))
    for v in out.values():
        v.sort(key=lambda x: x[0])
    return out


def standing(qs, t1):
    last = {}
    for t, b, mk, sel, ln, pr in qs:
        if t > t1:
            break
        if (t1 - t).total_seconds() <= STALE:
            last[(b, mk, sel, ln)] = (t, pr)
    return last


def finals(day):
    try:
        req = urllib.request.Request(f"https://api-web.nhle.com/v1/score/{day}", headers={"User-Agent": "curl/8"})
        with urllib.request.urlopen(req, timeout=20) as r:
            js = json.load(r)
    except Exception:
        return {}
    out = {}
    for g in js.get("games", []):
        if g.get("gameState") in ("OFF", "FINAL"):
            out[(g["homeTeam"]["name"]["default"], g["awayTeam"]["name"]["default"])] = (g["homeTeam"]["score"], g["awayTeam"]["score"])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--start", default="2027-01-02T04:30:00Z", help="only games triggered at or after this (UTC)")
    ap.add_argument("--today", default=None)
    ap.add_argument("--data-root")
    ap.add_argument("--ssh", default="syndicate-ro")
    ap.add_argument("--remote-root", default="/home/mostgood/syndicate-prod/data")
    a = ap.parse_args()
    start = ts(a.start)
    today = dt.date.fromisoformat(a.today) if a.today else dt.datetime.now(dt.timezone.utc).date()
    days = [(today - dt.timedelta(days=i)).isoformat() for i in range(a.days, -1, -1)]
    trig = {}
    for d in days:
        trig.update(triggers(read(a, LEDGER.format(d=d)), start))
    qs = quotes(a, days + [(today + dt.timedelta(days=1)).isoformat()])
    fin = {}
    for d in days:
        fin.update(finals(d))
    rows = []
    for ev, t in sorted(trig.items(), key=lambda kv: kv[1]["t"]):
        st = standing(qs.get(ev, []), t["t"] + dt.timedelta(seconds=SEC))
        res = next((v for (h, w), v in fin.items() if t["home"].endswith(h) and t["away"].endswith(w)), None)
        lead, trail = t["lead"], "away" if t["lead"] == "home" else "home"
        base = dict(ledger_date=t["date"], event_id=ev, home=t["home"], away=t["away"], trigger_at=t["t"].strftime("%Y-%m-%dT%H:%M:%SZ"),
                    clock_left=t["clk"], home_score=t["hs"], away_score=t["aw"], leader=lead)
        margin = "" if res is None else ((res[0] - res[1]) if lead == "home" else (res[1] - res[0]))
        total = "" if res is None else res[0] + res[1]
        books = sorted({k[0] for k in st} & {"draftkings", "fanatics"})
        out_any = False
        for b in books:
            tr = st.get((b, "spreads", trail, 1.5))
            ld = st.get((b, "spreads", lead, -1.5))
            ml = None
            for ln in {k[3] for k in st if k[0] == b and k[1] == "totals"}:
                o, u = st.get((b, "totals", "over", ln)), st.get((b, "totals", "under", ln))
                if o and u and (ml is None or abs(dec(o[1]) - dec(u[1])) < ml[0]):
                    ml = (abs(dec(o[1]) - dec(u[1])), ln, o[1], u[1])
            if not (tr or ld or ml):
                continue
            out_any = True
            row = dict(base, book=b, trailer_plus15_price=tr[1] if tr else "", leader_minus15_price=ld[1] if ld else "",
                       total_line=ml[1] if ml else "", over_price=ml[2] if ml else "", under_price=ml[3] if ml else "",
                       final_margin_leader="" if margin == "" else margin, final_total=total)
            if margin != "":
                row["trailer_roi"] = "" if not tr else round(dec(tr[1]) - 1, 4) if margin < 2 else -1.0
                row["leader_roi"] = "" if not ld else round(dec(ld[1]) - 1, 4) if margin >= 2 else -1.0
                if ml and total != ml[1]:
                    row["under_roi"] = round(dec(ml[3]) - 1, 4) if total < ml[1] else -1.0
                    row["over_roi"] = round(dec(ml[2]) - 1, 4) if total > ml[1] else -1.0
                elif ml:
                    row["under_roi"] = row["over_roi"] = 0.0
            rows.append(row)
        if not out_any:
            rows.append(dict(base, book="(no quote)"))
    cols = ["ledger_date", "event_id", "home", "away", "trigger_at", "clock_left", "home_score", "away_score", "leader", "book",
            "trailer_plus15_price", "leader_minus15_price", "total_line", "over_price", "under_price", "final_margin_leader", "final_total",
            "trailer_roi", "under_roi", "leader_roi", "over_roi"]
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"triggers={len(trig)} rows={len(rows)} -> {a.out}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
