"""Per sport and market (totals, spreads, h2h), per QUOTE-AGE bin: Brier model vs market and realised edge, split by
whether the GAME STATE was frozen (state older than 120 s at the build: halftime, timeouts, reviews) or moving.
READ-ONLY. Todo #780; findings .syndicate/findings_2026-11-10_live_totals_grade.md (the quote-age section).

Ledger conventions this relies on (checked on rows, 2026-11-10): `model_home_win_prob` is P(over) on totals,
P(home margin > line) on spreads (the `line` is a threshold on the HOME margin, so the home spread is -line),
P(home wins) on h2h. It is the SERVED number (after any #780 k scale or #816 calibration). Run on the fleet host,
like live_totals_grade.py:
    wsl -d Ubuntu-24.04 -- env MARKETS=totals,spreads,h2h nice -n 19 python3 /mnt/c/<repo>/scripts/live_gameline_age_grade.py </dev/null

PRICED WINDOW (lane live-gameline-post-ceiling-grade, todo #780's post-ceiling re-grade, 2026-11-29):
    --priced-after <UTC ISO>   keep only rows whose `recorded_at` (the board build that priced the row) is >= it;
    --priced-before <UTC ISO>  ... and < it. A naive timestamp is UTC. With a bound set, a row with no readable
    `recorded_at` is dropped (counted as outside). Absent (the default) = every row, the old population.
    e.g. --priced-after 2026-11-11T18:11:24Z = only rows priced after the 120 s quote ceiling loaded.

Per sport and market it prints, in order: COVERAGE (priced rows, ledger dates, states, games, finals matched,
graded states / games / nights, per date), ALL GRADED (claimed edge, realised edge = hit - fair, realised - claimed,
Brier model - market; game-clustered 95% intervals), the quote-age table (now with the claimed edge per bin), ONE BET
PER GAME (the game's first state with |edge| >= 10 pp, against the -110 break-even 0.524; live_totals_grade.one_bet),
and for totals the ENGINE READ (live_totals_grade.engine_read: mean and line RMSE, implied vs actual sd).

THE PREREG_780 WINDOW IS HELD OUT here as it is in live_totals_grade.py's default mode: NCAAB TOTALS rows on ledger
dates >= live_totals_grade.PREREG_FROM are not read (counted as held out), because the one-bet line and the 0-30 s bin
print close cousins of the registered cell (lane ncaab-live-edge20-prereg). PREREG_780_INCLUDE=1 reads them, only
after the registered grade has run. NCAAB spreads / h2h and every other sport are not held out.
"""
import glob
import json
import os
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_totals_grade as g  # noqa: E402

BINS = ((0, 30), (30, 60), (60, 90), (90, 120), (120, 180), (180, 300), (300, 601))
DEFAULT_ESPN_CACHE = "/mnt/c/tmp/livegrade/espn"
ONE_BET_EDGE_PP = 10.0
# Only the fields the grade reads are kept per state, so a full slate of ledgers fits in a small footprint.
KEEP = ("event_id", "date", "home_team", "away_team", "line", "model_home_win_prob", "market_fair_prob",
        "quote_age_seconds", "recorded_at", "live_state_as_of", "home_score", "away_score", "model_total_mean",
        "model_margin_mean")


def ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except Exception:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _utc_epoch_arg(text):
    """argparse type: an ISO timestamp -> epoch seconds. Naive = UTC."""
    import argparse
    d = ts(str(text).strip())
    if d is None:
        raise argparse.ArgumentTypeError(f"not an ISO timestamp: {text!r}")
    return d.timestamp()


def parse_priced_window(argv):
    """(priced_after epoch | None, priced_before epoch | None) from a command line."""
    import argparse
    p = argparse.ArgumentParser(description="Grade priced live game-line rows by quote age (todo #780).")
    p.add_argument("--priced-after", type=_utc_epoch_arg, default=None,
                   help="keep rows whose recorded_at >= this UTC ISO time")
    p.add_argument("--priced-before", type=_utc_epoch_arg, default=None,
                   help="keep rows whose recorded_at < this UTC ISO time")
    a = p.parse_args(argv)
    if a.priced_after is not None and a.priced_before is not None and a.priced_after >= a.priced_before:
        p.error("--priced-after must be earlier than --priced-before")
    return a.priced_after, a.priced_before


def priced_in_window(r, after=None, before=None):
    """True when row r was priced (`recorded_at`) inside [after, before). Both None = every row (the old
    population). With a bound set, a row whose `recorded_at` cannot be read is OUT: it cannot be shown to be in."""
    if after is None and before is None:
        return True
    d = ts(r.get("recorded_at")) if r.get("recorded_at") else None
    if d is None:
        return False
    t = d.timestamp()
    return (after is None or t >= after) and (before is None or t < before)


def window_label(after, before):
    if after is None and before is None:
        return "off (every row)"

    def f(x):
        return datetime.fromtimestamp(x, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"recorded_at in [{f(after) if after is not None else '-inf'}, {f(before) if before is not None else '+inf'})"


def prereg_held_out(sport, market, r):
    """The registered cell's window (NCAAB totals, ledger dates >= PREREG_FROM), as live_totals_grade holds it out."""
    return (sport == g.PREREG_SPORT and market == "totals" and str(r.get("date") or "") >= g.PREREG_FROM
            and os.environ.get("PREREG_780_INCLUDE") != "1")


def finals_detail(sport, d):
    path, groups = g.ESPN[sport]
    out = {}
    for gr in groups:
        data = g.fetch(f"https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d.strftime('%Y%m%d')}&limit=500" + (f"&groups={gr}" if gr else ""),
                       os.path.join(g.CACHE, sport, f"{d:%Y%m%d}_{gr}.json"), fresh_after=g.final_cutoff(d)) or {}
        for ev in data.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            if not ((comp.get("status") or ev.get("status") or {}).get("type") or {}).get("completed"):
                continue
            teams = {c.get("homeAway"): c for c in comp.get("competitors") or []}
            if "home" not in teams or "away" not in teams:
                continue
            try:
                hs, as_ = float(teams["home"]["score"]), float(teams["away"]["score"])
            except Exception:
                continue
            names = []
            for side in ("home", "away"):
                t = teams[side].get("team") or {}
                names.append({g.norm(t.get(k)) for k in ("displayName", "shortDisplayName", "location", "name") if t.get(k)}
                             | {g.norm(f"{t.get('location','')}{t.get('name','')}")})
            out[ev.get("id")] = (names[0], names[1], (hs, as_))
    return out


def ledger_home_margin(r, idx_entry):
    """Final margin in the LEDGER's home orientation, or None when the orientation is ambiguous."""
    hn, an, (hs, as_) = idx_entry
    straight = g.side_hit(r.get("home_team"), hn) and g.side_hit(r.get("away_team"), an)
    flipped = g.side_hit(r.get("home_team"), an) and g.side_hit(r.get("away_team"), hn)
    if straight and not flipped:
        return hs - as_
    if flipped and not straight:
        return as_ - hs
    return None


def load(sport, markets, after=None, before=None):
    """One pass over the sport's ledgers. Per market: distinct states (event, live_state_as_of, line; the first row
    of each kept), priced-row counts, rows outside the window, rows held out, priced rows per ledger date."""
    out = {m: {"states": {}, "rows": 0, "outside": 0, "held_out": 0, "row_dates": defaultdict(int)} for m in markets}
    for f in sorted(glob.glob(f"{g.DATA}/{sport}_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl")):
        with open(f) as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                m = r.get("market")
                if m not in out or r.get("segment") != "full" or not r.get("priceable"):
                    continue
                if r.get("model_home_win_prob") is None or r.get("market_fair_prob") is None:
                    continue
                if m != "h2h" and r.get("line") is None:
                    continue
                b = out[m]
                if not priced_in_window(r, after, before):
                    b["outside"] += 1
                    continue
                if prereg_held_out(sport, m, r):
                    b["held_out"] += 1
                    continue
                b["rows"] += 1
                b["row_dates"][r.get("date")] += 1
                b["states"].setdefault((r.get("event_id"), r.get("live_state_as_of"), r.get("line")),
                                       {k: r.get(k) for k in KEEP})
    return out


def grade(sport, market, states):
    """Grade each state against its game's ESPN final. Returns (graded rows, stats)."""
    idx = {}
    for ds in sorted({r["date"] for r in states.values()}):
        d0 = date.fromisoformat(ds)
        i = {}
        for d in (d0, d0 + timedelta(days=1)):
            i.update(finals_detail(sport, d))
        idx[ds] = i
    fin = {}
    st = {"dirchk": [0, 0], "score_gt_final": set(), "no_age": 0}
    rows = []
    for (eid, _, ln), r in states.items():
        if eid not in fin:
            h = g.match(idx[r["date"]], r.get("home_team"), r.get("away_team"))
            if h:
                e = idx[r["date"]][h]
                fin[eid] = (e[2][0] + e[2][1], ledger_home_margin(r, e))
            else:
                fin[eid] = None
        if fin[eid] is None:
            continue
        F, M = fin[eid]
        sc = None
        try:
            sc = float(r["home_score"]) + float(r["away_score"])
            if sc > F:
                st["score_gt_final"].add(eid)
                continue
        except Exception:
            pass
        if market == "totals":
            ln = float(ln)
            if F == ln:
                continue
            y = 1.0 if F > ln else 0.0
        elif market == "spreads":
            if M is None:
                continue
            ln = float(ln)
            if M - ln == 0:
                continue
            y = 1.0 if M - ln > 0 else 0.0
            mm = r.get("model_margin_mean")
            if mm is not None:
                st["dirchk"][0] += 1
                st["dirchk"][1] += (float(r["model_home_win_prob"]) > 0.5) == (float(mm) - ln > 0)
        else:
            if M is None or M == 0:
                continue
            y = 1.0 if M > 0 else 0.0
        pm, pf = float(r["model_home_win_prob"]), float(r["market_fair_prob"])
        qa = r.get("quote_age_seconds")
        rec, st_ = ts(r.get("recorded_at")), ts(r.get("live_state_as_of"))
        if qa is None or rec is None or st_ is None:
            st["no_age"] += 1
            continue
        over = pm > pf
        mt = r.get("model_total_mean")
        rows.append(dict(g=eid, date=r["date"], t=r.get("live_state_as_of"), rec=r.get("recorded_at"), pm=pm, pf=pf, y=y, over=over,
                         win=y if over else 1 - y, psf=pf if over else 1 - pf, psm=pm if over else 1 - pm,
                         edge=abs(pm - pf) * 100, qa=float(qa),
                         frozen="frozen" if (rec - st_).total_seconds() > 120 else "moving",
                         ln=ln, final=F, mt=float(mt) if (market == "totals" and mt is not None) else None,
                         prog=(sc / ln) if (market == "totals" and sc is not None and ln) else None))
    st["matched"] = sum(1 for v in fin.values() if v is not None)
    st["unmatched"] = sum(1 for v in fin.values() if v is None)
    return rows, st


def report(sport, market, b):
    states = b["states"]
    dates = sorted(d for d in b["row_dates"] if d)
    print(f"\n## {sport} {market}")
    print(f"  COVERAGE: priced rows {b['rows']} on {len(dates)} ledger dates"
          f"{f' ({dates[0]}..{dates[-1]})' if dates else ''}; outside the priced window {b['outside']}; "
          f"held out (PREREG_780 window) {b['held_out']}; distinct states {len(states)} on "
          f"{len({k[0] for k in states})} games")
    if not states:
        return
    rows, st = grade(sport, market, states)
    games = {x["g"] for x in rows}
    nights = sorted({x["date"] for x in rows})
    print(f"  finals: matched {st['matched']} games, unmatched {st['unmatched']}, score>final dropped "
          f"{len(st['score_gt_final'])}; no quote age / timestamps {st['no_age']}"
          + (f"; spreads direction check {st['dirchk'][1]}/{st['dirchk'][0]}" if market == "spreads" else ""))
    print(f"  GRADED: {len(rows)} states / {len(games)} games / {len(nights)} nights")
    if not rows:
        return
    per = defaultdict(lambda: [0, set()])
    for x in rows:
        per[x["date"]][0] += 1
        per[x["date"]][1].add(x["g"])
    print("  per date (states/games): " + ", ".join(f"{d[5:]} {n}/{len(gs)}" for d, (n, gs) in sorted(per.items())))
    claimed = sum(x["psm"] - x["psf"] for x in rows) / len(rows)
    re_ = g.cl_mean([(x["g"], x["win"] - x["psf"]) for x in rows])
    gap = g.cl_mean([(x["g"], x["win"] - x["psm"]) for x in rows])
    bd = g.cl_mean([(x["g"], (x["pm"] - x["y"]) ** 2 - (x["pf"] - x["y"]) ** 2) for x in rows])
    print(f"  ALL GRADED: claimed {claimed:+.3f}, realised (hit - fair) {g.fmt(re_[0], re_[1])}, realised - claimed "
          f"{g.fmt(gap[0], gap[1])}; Brier model - market {g.fmt(bd[0], bd[1])} "
          f"[model {sum((x['pm'] - x['y']) ** 2 for x in rows) / len(rows):.4f}, "
          f"market {sum((x['pf'] - x['y']) ** 2 for x in rows) / len(rows):.4f}]; hit {sum(x['win'] for x in rows) / len(rows):.3f}")
    cells = defaultdict(list)
    for x in rows:
        for lo, hi in BINS:
            if lo <= x["qa"] < hi:
                cells[(x["frozen"], lo, hi)].append(x)
                break
    total_rows = sum(len(c) for c in cells.values())
    print("   state   quote age   states games  share  Brier mkt  Brier model  model-mkt (95%)     realised edge (95%)  claimed")
    for frozen in ("moving", "frozen"):
        for lo, hi in BINS:
            c = cells.get((frozen, lo, hi)) or []
            if not c:
                continue
            cbd = g.cl_mean([(x["g"], (x["pm"] - x["y"]) ** 2 - (x["pf"] - x["y"]) ** 2) for x in c])
            cre = g.cl_mean([(x["g"], x["win"] - x["psf"]) for x in c])
            print(f"   {frozen:<7} {lo:>4}-{hi - 1 if hi > 600 else hi:<4}s {len(c):>7} {len({x['g'] for x in c}):>5}  {len(c) / total_rows:>5.1%}"
                  f"  {sum((x['pf'] - x['y']) ** 2 for x in c) / len(c):>9.4f}  {sum((x['pm'] - x['y']) ** 2 for x in c) / len(c):>11.4f}"
                  f"  {g.fmt(cbd[0], cbd[1]):>17}  {g.fmt(cre[0], cre[1]):>20}  {sum(x['psm'] - x['psf'] for x in c) / len(c):+.3f}")
    g.one_bet(rows, f"first state |edge|>={ONE_BET_EDGE_PP:g}pp", lambda x: x["edge"] >= ONE_BET_EDGE_PP)
    if market == "totals":
        g.engine_read(rows)


def main(argv=None):
    after, before = parse_priced_window(sys.argv[1:] if argv is None else argv)
    g.CACHE = os.environ.get("ESPN_CACHE", DEFAULT_ESPN_CACHE)
    markets = os.environ.get("MARKETS", "totals").split(",")
    print(f"priced window: {window_label(after, before)}")
    for sport in os.environ.get("SPORTS", "ncaab,wncaab,nba,ncaaf").split(","):
        loaded = load(sport, markets, after, before)
        for market in markets:
            report(sport, market, loaded[market])
        del loaded


if __name__ == "__main__":
    main()
