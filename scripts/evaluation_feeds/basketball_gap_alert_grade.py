"""Grade the "5-point gap" alert for basketball on this season's saved data (read-only, no credits).

Rule (frozen in .syndicate/prereg_2026-12-31_basketball_gap_alert.md BEFORE any result was read):
  a live-resim reading whose own number differs from the books' middle line by >= 5 points, for a total or a
  spread, full game / half / quarter, fires once per game, market, segment and direction. Take OUR side at a
  book's own line and price 45 s after the reading. Flat 1 unit, push void.

Inputs (all saved, none bought): live_evidence/<sport>/<date>.jsonl, book_quotes (totals/spreads, game kind),
ESPN scoreboard linescores. Run:
  gap_grade.py WORKDIR  -> writes WORKDIR/bets.csv and prints the report.
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import difflib
import glob
import gzip
import json
import math
import random
import re
import statistics as st
import sys
from collections import defaultdict

W = sys.argv[1] if len(sys.argv) > 1 else "."
import os
GAP_MIN = float(os.environ.get("GAP_MIN", "5"))
DELAY = 45.0
MAX_AGE = 300.0          # a book's latest quote must be this fresh to count (change-only log)
STRICT_AGE = 120.0
NOT_BETTABLE = {"kalshi", "polymarket", "pinnacle", "matchbook"}
SEG_ORDER = {"nba": ["full", "h1", "h2", "q1", "q2", "q3", "q4"],
             "ncaab": ["full", "h1", "h2"],
             "wncaab": ["full"]}              # the women's quote log carries full-game lines only
HOLD_FROM = "2026-12-22"                      # held-back slates: men's college spreads, women's totals
NBA_TOTALS_FROM = "2026-12-08"
SEED = 20261231
BOOT = 2000


def ep(s):
    s = str(s).replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    d = dt.datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    return d.timestamp()


def norm(n):
    n = n.lower()
    n = re.sub(r"[^a-z0-9 ]", "", n)
    n = n.replace(" state ", " st ").replace("saint", "st")
    n = re.sub(r"\bstate\b", "st", n)
    return " ".join(n.split())


def am_ret(price, win):
    if not win:
        return -1.0
    return price / 100.0 if price > 0 else 100.0 / -price


# ---------------------------------------------------------------- finals
FIN = json.load(open(f"{W}/espn_finals.json"))


def seg_result(sport, eid, seg):
    """(home_pts, away_pts) for a segment, or None."""
    f = FIN.get(f"{sport}|{eid}")
    if not f or not f.get("completed"):
        return None
    try:
        h, a = f["home"], f["away"]
        hl = [float(x) for x in h["ls"]]
        al = [float(x) for x in a["ls"]]
        if seg == "full":
            return float(h["score"]), float(a["score"])
        if sport == "ncaab":
            if len(hl) < 2 or len(hl) != len(al):
                return None
            if seg == "h1":
                return hl[0], al[0]
            if seg == "h2":
                return sum(hl[1:]), sum(al[1:])
            return None
        if len(hl) < 4 or len(hl) != len(al):
            return None
        if seg == "h1":
            return hl[0] + hl[1], al[0] + al[1]
        if seg == "h2":
            return sum(hl[2:]), sum(al[2:])
        if seg in ("q1", "q2", "q3"):
            i = int(seg[1]) - 1
            return hl[i], al[i]
        if seg == "q4":
            return hl[3], al[3]
    except (KeyError, ValueError, TypeError):
        return None
    return None


# ---------------------------------------------------------------- quotes
def load_quotes(sport, timing="captured", only=None, dual=False):
    """ev -> (market, seg) -> book -> sorted list of (ts, line, sel, price). Plus game meta.
    timing="bua": ts is the time the book showed the quote (min of book_updated_at and captured_at); the log captures it up to about a minute later.
    Use it for what a bettor could see AT a moment (entry prices); signals still use the captured time (what the system had seen)."""
    data = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    meta = {}
    for f in sorted(glob.glob(f"{W}/q/{sport}_*.jsonl.gz")):
        for l in gzip.open(f, "rt"):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("line") is None or r.get("price") is None:
                continue
            if only is not None and (r["market"], r["segment"]) not in only:
                continue
            ev = r["event_id"]
            if ev not in meta:
                meta[ev] = (r["home_team"], r["away_team"], ep(r["commence_time"]))
            ts = ep(r["captured_at"]); tb = ts
            if r.get("book_updated_at"):
                tb = min(ts, ep(r["book_updated_at"]))
            if timing == "bua":
                ts = tb
            ent = (ts, float(r["line"]), r["selection"], int(r["price"]), tb) if dual else (ts, float(r["line"]), r["selection"], int(r["price"]))
            data[ev][(r["market"], r["segment"])][r["bookmaker"]].append(ent)
    for ev in data:
        for k in data[ev]:
            for b in data[ev][k]:
                data[ev][k][b].sort()
    if dual:
        # a second view of the SAME tuples, ordered by the time the book showed them (entry prices); shares the tuples, so little extra memory
        data_b = {ev: {k: {b: sorted(v, key=lambda e: e[4]) for b, v in d2.items()} for k, d2 in d1.items()} for ev, d1 in data.items()}
        return data, data_b, meta
    return data, meta


def book_state(entries, T, k=0):
    """Latest (line, sel) -> (price, ts) among entries with time e[k] <= T (k=0 captured time; k=4 book time in dual entries)."""
    n = bisect.bisect_right(entries, T, key=lambda e: e[k])
    state = {}
    for e in entries[:n]:
        state[(e[1], e[2])] = (e[3], e[k])
    return state


def main_line(state, sels):
    """The book's main line: the latest-captured group, then the line whose two prices are nearest -110."""
    if not state:
        return None
    newest = max(ts for _p, ts in state.values())
    lines = {}
    for (line, sel), (price, ts) in state.items():
        if newest - ts <= 90:
            lines.setdefault(line, {})[sel] = price
    best = None
    for line, d in lines.items():
        if not all(s in d for s in sels):
            continue
        cost = sum(abs(abs(d[s]) - 110) for s in sels)
        if best is None or cost < best[0]:
            best = (cost, line, d, newest)
    return None if best is None else (best[1], best[2], best[3])


def consensus(per_book, T, market, k=0):
    sels = ("over", "under") if market == "totals" else ("home", "away")
    out = {}
    for bk, entries in per_book.items():
        if bk in NOT_BETTABLE:
            continue
        m = main_line(book_state(entries, T, k), sels)
        if m and T - m[2] <= MAX_AGE:
            out[bk] = m
    return out


# ---------------------------------------------------------------- stats
def boot_roi(items, rng):
    """items: list of (game, ret). Cluster bootstrap by game."""
    byg = defaultdict(list)
    for g, r in items:
        byg[g].append(r)
    games = list(byg)
    sums = [sum(byg[g]) for g in games]
    cnt = [len(byg[g]) for g in games]
    n = len(games)
    tot, c = sum(sums), sum(cnt)
    roi = tot / c if c else float("nan")
    if n < 2:
        return roi, (float("nan"), float("nan")), 1.0, 1.0, n
    ests = []
    for _ in range(BOOT):
        s = cc = 0
        for _i in range(n):
            j = rng.randrange(n)
            s += sums[j]
            cc += cnt[j]
        ests.append(s / cc if cc else 0.0)
    ests.sort()
    lo, hi = ests[int(0.025 * BOOT)], ests[int(0.975 * BOOT) - 1]
    p_good = max(1.0 / BOOT, sum(1 for e in ests if e <= 0) / BOOT)   # one-sided: ROI > 0
    p_lose = max(1.0 / BOOT, sum(1 for e in ests if e >= 0) / BOOT)   # one-sided: ROI < 0
    return roi, (lo, hi), p_good, p_lose, n


def bh(ps, q=0.10):
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    m = len(ps)
    k = 0
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / m:
            k = rank
    return {order[r] for r in range(k)}


# ---------------------------------------------------------------- main
def remaining_frac(sport, period, clock):
    per = 720.0 if sport == "nba" else (600.0 if sport == "wncaab" else 1200.0)
    n = 4 if sport != "ncaab" else 2
    left = max(0, n - period) * per + max(0.0, clock)
    return min(1.0, left / (n * per))


def run():
    rows = []
    stats = defaultdict(int)
    for sport in ("nba", "ncaab", "wncaab"):
        ENTRY_TIMING = os.environ.get("ENTRY_TIMING", "captured")   # "bua": entry prices as the book showed them (see findings_2027-01-01_book_time_correction.md)
        qdata, qdata_b, qmeta = load_quotes(sport, dual=True)
        EK = 4 if ENTRY_TIMING == "bua" else 0
        by_day = defaultdict(list)
        for ev, (h, a, ct) in qmeta.items():
            by_day[dt.datetime.fromtimestamp(ct, dt.timezone.utc).strftime("%Y-%m-%d")].append((ev, norm(h) + "|" + norm(a), ct))
        ticks = defaultdict(list)
        names = {}
        for f in sorted(glob.glob(f"{W}/le/{sport}/*.jsonl")):
            for l in open(f):
                try:
                    r = json.loads(l)
                except ValueError:
                    continue
                if r.get("source") != "live_resim" or not r.get("state") or r.get("carried"):
                    continue
                ticks[r["event_id"]].append(r)
                names[r["event_id"]] = (r["home_name"], r["away_name"], r["date"])
        for eid, tk in ticks.items():
            tk.sort(key=lambda r: r["observed_at"])
            hn, an, date = names[eid]
            key = norm(hn) + "|" + norm(an)
            d0 = dt.datetime.strptime(date, "%Y-%m-%d")
            cands = []
            for k in (-1, 0, 1):
                cands += by_day.get((d0 + dt.timedelta(days=k)).strftime("%Y-%m-%d"), [])
            skey = norm(an) + "|" + norm(hn)          # neutral-site games: ESPN and the books can disagree on "home"
            def score(c):
                return max(difflib.SequenceMatcher(None, key, c[1]).ratio(), difflib.SequenceMatcher(None, skey, c[1]).ratio())
            best = max(cands, key=score, default=None)
            if not best or score(best) < 0.82:
                stats[f"{sport}_unmatched"] += 1
                continue
            swapped = difflib.SequenceMatcher(None, skey, best[1]).ratio() > difflib.SequenceMatcher(None, key, best[1]).ratio()
            if swapped:
                stats[f"{sport}_matched_home_away_swapped"] += 1
            stats[f"{sport}_matched"] += 1
            qev = qdata[best[0]]
            qev_b = qdata_b[best[0]]
            fired = set()
            tip = ep(tk[0]["observed_at"])
            for r in tk:
                s = r["state"]
                if s.get("scoreSource") == "pbp_lagging_header":
                    stats["lagging_ticks_skipped"] += 1
                    continue
                T = ep(r["observed_at"])
                if T - ep(r["as_of"]) > 90:
                    stats["stale_ticks_skipped"] += 1
                    continue
                period, clock = s["period"], float(s["clockSeconds"])
                pregame = (period == 1 and clock >= (720 if sport == "nba" else 600 if sport == "wncaab" else 1200) - 20)
                phase = "tip" if pregame else "live"
                rem = remaining_frac(sport, period, clock)
                for seg in SEG_ORDER[sport]:
                    sg = r["segments"].get(seg) if seg != "full" else {"total_mean": r["proj"]["total"], "settled": False}
                    if not sg or sg.get("settled"):
                        continue
                    for market in ("totals", "spreads"):
                        if swapped and market == "spreads":
                            continue                    # a swapped game's spread would need its sign flipped; not graded
                        per_book = qev.get((market, seg))
                        if not per_book:
                            continue
                        if market == "totals":
                            ours = sg.get("total_mean")
                        else:
                            if seg == "full":
                                ours = r["proj"]["homeMargin"]
                            else:
                                md = sg.get("margin_dist")
                                tot = sum(md.values()) if md else 0
                                ours = sum(float(k) * v for k, v in md.items()) / tot if tot else None
                        if ours is None:
                            continue
                        con = consensus(per_book, T, market)
                        if len(con) < 3:
                            continue
                        lines = [v[0] for v in con.values()]
                        if market == "totals":
                            mkt = st.median(lines)
                            gap = ours - mkt
                            side = "over" if gap > 0 else "under"
                        else:
                            mkt = -st.median(lines)          # market expected home margin
                            gap = ours - mkt
                            side = "home" if gap > 0 else "away"
                        if abs(gap) < GAP_MIN:
                            continue
                        plen = 720.0 if sport == "nba" else 600.0 if sport == "wncaab" else 1200.0
                        nper = 2 if sport == "ncaab" else 4
                        elapsed = (period - 1) * plen + (plen - clock)
                        lo_, hi_ = {"full": (0, nper * plen), "h1": (0, nper * plen / 2), "h2": (nper * plen / 2, nper * plen)}.get(seg) or ((int(seg[1]) - 1) * plen, int(seg[1]) * plen)
                        segleft = max(0.0, min(1.0, (hi_ - elapsed) / (hi_ - lo_)))
                        fk = (market, seg, side)
                        if fk in fired:
                            continue
                        fired.add(fk)
                        # held-back and regime exclusions
                        if date >= HOLD_FROM and ((sport == "ncaab" and market == "spreads") or (sport == "wncaab" and market == "totals")):
                            stats["held_back_skipped"] += 1
                            continue
                        if sport == "nba" and market == "totals" and date < NBA_TOTALS_FROM:
                            stats["nba_totals_before_1208_skipped"] += 1
                            continue
                        res = seg_result(sport, eid, seg)
                        if res is None:
                            stats["no_result"] += 1
                            continue
                        hp, ap = res
                        # entry quotes at T+45
                        T1 = T + DELAY
                        per_book_e = qev_b.get((market, seg)) if EK else per_book
                        con1 = consensus(per_book_e, T1, market, EK)
                        if len(con1) < 3:
                            stats["no_entry_consensus"] += 1
                            continue
                        mid1 = st.median([v[0] for v in con1.values()])
                        choices = {}
                        for bk, (line, d, ts) in con1.items():
                            price = d[side]
                            choices[bk] = (line, price, T1 - ts)
                        def settle(bk):
                            line, price, age = choices[bk]
                            if market == "totals":
                                x = (hp + ap) - line
                                if x == 0:
                                    return None
                                return am_ret(price, (x > 0) == (side == "over"))
                            # spreads: the book's main line is the HOME line; away line is its negative
                            if side == "home":
                                x = (hp - ap) + line
                            else:
                                x = (ap - hp) - line
                            if x == 0:
                                return None
                            return am_ret(price, x > 0)
                        def favour(bk):
                            line = choices[bk][0]
                            if market == "totals":
                                return line if side == "under" else -line
                            return line if side == "home" else -line      # higher is better for the bettor
                        # best other book
                        others = [b for b in choices if b != "fanatics"]
                        if not others:
                            continue
                        best_o = max(others, key=lambda b: (favour(b), choices[b][1]))
                        med_o = st.median([choices[b][0] for b in others])
                        extra = [("book:" + b, b) for b in sorted(choices)] if os.environ.get("PERBOOK") and (sport == "wncaab" or os.environ.get("PERBOOK") == "all") else []
                        for tag, bk in (("fanatics", "fanatics"), ("best_other", best_o), ("median_other", None), *extra):
                            if bk is None:
                                # the book whose line sits nearest the other books' median (a typical book)
                                bk = min(others, key=lambda b: abs(choices[b][0] - med_o))
                            if bk not in choices:
                                continue
                            ret = settle(bk)
                            if ret is None:
                                stats["push_void"] += 1
                                continue
                            line, price, age = choices[bk]
                            def fav(x):
                                return x if ((market == "totals" and side == "under") or (market == "spreads" and side == "home")) else -x
                            rest = [choices[b2][0] for b2 in choices if b2 != bk]
                            better_by = fav(line) - fav(st.median(rest)) if rest else 0.0
                            con2 = consensus(per_book_e, T + 90, market, EK)
                            l0 = con[bk][0] if bk in con else None
                            l45 = con1[bk][0] if bk in con1 else None
                            l90 = con2[bk][0] if bk in con2 else None
                            ret90 = None
                            if market == "totals" and bk in con2:
                                x2 = (hp + ap) - con2[bk][0]
                                ret90 = None if x2 == 0 else round(am_ret(con2[bk][1][side], (x2 > 0) == (side == "over")), 4)
                            rows.append(dict(
                                lead=abs(s["homeScore"] - s["awayScore"]), period=period,
                                stay45=int(l0 is not None and l45 == l0), stay90=int(l0 is not None and l90 == l0),
                                ret90="" if ret90 is None else ret90, line0="" if l0 is None else l0,
                                sport=sport, date=date, game=eid, market=market, segment=seg, side=side, phase=phase,
                                book=tag, bookname=bk, gap=round(abs(gap), 2), gapband=("3-5" if abs(gap) < 5 else "5-7" if abs(gap) < 7 else "7-10" if abs(gap) < 10 else "10+"), segleft=round(segleft, 3),
                                rem=("tip" if pregame else ">75%" if rem > .75 else "50-75%" if rem > .5 else "25-50%" if rem > .25 else "<=25%"),
                                line=line, price=price, age=round(age), better_by=round(better_by, 2),
                                agree=int((ours < line) if (market == "totals" and side == "under") else
                                          (ours > line) if (market == "totals") else
                                          ((ours > -line) if side == "home" else (ours < -line))),
                                ret=round(ret, 4), strict=int(age <= STRICT_AGE)))
    return rows, stats


def report(rows, stats):
    rng = random.Random(SEED)
    out = []
    P = out.append
    P(f"bets {len(rows)} stats {dict(stats)}")
    splits = []

    def add(name, sel):
        items = [(r["game"], r["ret"]) for r in rows if sel(r)]
        if not items:
            return
        roi, ci, pg, pl, n = boot_roi(items, rng)
        hit = sum(1 for _g, r in items if r > 0) / len(items)
        splits.append(dict(name=name, bets=len(items), games=n, roi=roi, lo=ci[0], hi=ci[1], pg=pg, pl=pl, hit=hit))

    def grp(label, key, vals, base=lambda r: True):
        for v in vals:
            add(f"{label}={v}", lambda r, v=v: base(r) and key(r) == v)

    for tag in ("fanatics", "best_other", "median_other"):
        b = lambda r, tag=tag: r["book"] == tag
        add(f"[{tag}] ALL", b)
        grp(f"[{tag}] league", lambda r: r["sport"], ("nba", "ncaab", "wncaab"), b)
        grp(f"[{tag}] phase", lambda r: r["phase"], ("tip", "live"), b)
        grp(f"[{tag}] market", lambda r: r["market"], ("totals", "spreads"), b)
        grp(f"[{tag}] segment", lambda r: ("full" if r["segment"] == "full" else "half" if r["segment"] in ("h1", "h2") else "quarter"),
            ("full", "half", "quarter"), b)
        grp(f"[{tag}] gap", lambda r: r["gapband"], ("5-7", "7-10", "10+"), b)
        grp(f"[{tag}] time left", lambda r: r["rem"], ("tip", ">75%", "50-75%", "25-50%", "<=25%"), b)
        grp(f"[{tag}] side", lambda r: r["side"], ("over", "under", "home", "away"), b)
        for sp in ("nba", "ncaab", "wncaab"):
            for mk in ("totals", "spreads"):
                for ph in ("tip", "live"):
                    add(f"[{tag}] {sp} {mk} {ph}", lambda r, sp=sp, mk=mk, ph=ph, b=b: b(r) and r["sport"] == sp and r["market"] == mk and r["phase"] == ph)
        add(f"[{tag}] line age<=120s", lambda r, b=b: b(r) and r["strict"])
        add(f"[{tag}] book line >=2 better than others, our number agrees", lambda r, b=b: b(r) and r["better_by"] >= 2 and r["agree"])
        add(f"[{tag}] book line >=2 better than others, our number disagrees", lambda r, b=b: b(r) and r["better_by"] >= 2 and not r["agree"])
        add(f"[{tag}] book line within 2 of others", lambda r, b=b: b(r) and r["better_by"] < 2)
        add(f"[{tag}] women's full-game UNDER, first half (Q1-Q2)",
            lambda r, b=b: b(r) and r["sport"] == "wncaab" and r["segment"] == "full" and r["market"] == "totals" and r["side"] == "under"
            and r["rem"] in ("tip", ">75%", "50-75%"))
    elig = [s for s in splits if s["games"] >= 30]
    P(f"splits tested {len(splits)}, with >=30 games {len(elig)}")
    good = bh([s["pg"] for s in elig])
    lose = bh([s["pl"] for s in elig])
    P(f"name | bets | games | ROI | 95% | hit | verdict (BH 10% over the {len(elig)} splits with >=30 games)")
    for i, s in enumerate(elig):
        v = "GOOD (survives correction)" if i in good else "LOSES (survives correction)" if i in lose else \
            ("lower bound >0 raw only" if s["lo"] > 0 else "upper bound <0 raw only" if s["hi"] < 0 else "")
        P(f"{s['name']} | {s['bets']} | {s['games']} | {s['roi']*100:+.1f}% | [{s['lo']*100:+.1f},{s['hi']*100:+.1f}] | {s['hit']*100:.0f}% | {v}")
    P("-- thinner splits (<30 games), not corrected, read-only")
    for s in splits:
        if s["games"] < 30:
            P(f"{s['name']} | {s['bets']} | {s['games']} | {s['roi']*100:+.1f}% | [{s['lo']*100:+.1f},{s['hi']*100:+.1f}]")
    return "\n".join(out)


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[2] == "report":
        rows = list(csv.DictReader(open(f"{W}/bets.csv")))
        for r in rows:
            for k in ("gap", "line", "price", "age", "better_by", "ret"):
                r[k] = float(r[k])
            r["agree"], r["strict"] = int(r["agree"]), int(r["strict"])
        print(report(rows, json.load(open(f"{W}/stats.json"))))
        sys.exit(0)
    rows, stats = run()
    if rows:
        with open(f"{W}/bets.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    json.dump(stats, open(f"{W}/stats.json", "w"))
    txt = report(rows, stats)
    open(f"{W}/gap_report.txt", "w").write(txt)
    print(txt)
