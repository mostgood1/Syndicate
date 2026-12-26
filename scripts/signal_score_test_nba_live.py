#!/usr/bin/env python3
"""Registered test (rules: .syndicate/signal_scoring_prereg_2026-12-26.md, amendment A2): NBA LIVE props and live game lines.

Joins the live quote ledger (~/ledgers/nba_q) to ESPN play-by-play (~/ledgers/nba_espn, wall-clock per play) and final box scores
(~/espn_nba_box). At 7 checkpoints per game (6,12,...,42 elapsed minutes) it builds a price-free state score and compares it with
the market's own chance at that moment. Leak guards: signals use plays with t <= T_dec - D (D = 60 s, our feed delay); the market
prior uses quotes captured <= T_dec; the money result prices at the FIRST DraftKings/Fanatics/FanDuel quote AFTER T_dec (<= 150 s).
Read-only; one job; memory a few hundred MB. Run: nice -n 19 python scripts/signal_score_test_nba_live.py --out result.json
"""
from __future__ import annotations

import argparse, csv, glob, gzip, json, math, os, random, re, statistics, sys
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(__file__))
from signal_score_test_nba_props import STAT, GROUP, nk, imp, dec, logit, SHIFT_A, SHIFT_B, fit_ridge, predict, cluster_ci, logloss  # noqa: E402

SPLIT = "2026-12-01"
D = 60.0            # feed delay allowance, seconds
CHECK = [6, 12, 18, 24, 30, 36, 42]
ABBR = {"Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI",
        "Cleveland Cavaliers": "CLE", "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET", "Golden State Warriors": "GS",
        "Houston Rockets": "HOU", "Indiana Pacers": "IND", "Los Angeles Clippers": "LAC", "LA Clippers": "LAC", "Los Angeles Lakers": "LAL",
        "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NO",
        "New York Knicks": "NY", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
        "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SA", "Toronto Raptors": "TOR", "Utah Jazz": "UTAH",
        "Washington Wizards": "WSH"}
FAMS = {"state": [0, 4, 5], "fouls": [1], "script": [2, 6], "shooting": [3]}
FEATS = ["d_proj", "foul_trouble", "blowout", "hot_cold", "on_floor", "min_share", "pace"]
GFEATS = ["d_state", "foul_diff", "blowout", "hot_cold3", "time_share"]


def elapsed(per, left):
    return (per - 1) * 720 + (720 - left) if per <= 4 else 2880 + (per - 5) * 300 + (300 - left)


def load_box_days(path):
    box = defaultdict(list); games = {}
    for f in sorted(glob.glob(os.path.join(path, "box_*.csv"))):
        with open(f, newline="") as fh:
            for r in csv.DictReader(fh):
                try:
                    mins = float(r["min"]); dnp = int(float(r.get("dnp") or 0))
                except ValueError:
                    continue
                row = {"date": r["date"], "game_id": r["game_id"], "team": r["team"], "home": int(float(r["home"] or 0)), "start": int(float(r["starter"] or 0)),
                       "min": mins, "pts": float(r["pts"] or 0), "reb": float(r["reb"] or 0), "ast": float(r["ast"] or 0), "threes": float(r["threes"] or 0), "dnp": dnp,
                       "name": nk(r["player_name"])}
                if dnp != 1 and mins > 0:
                    box[row["name"]].append(row)
                games.setdefault(r["game_id"], []).append(row)
    for v in box.values():
        v.sort(key=lambda x: x["date"])
    return box, games


def base_rates(box, name, date):
    prior = [h for h in box.get(name, []) if h["date"] < date][-10:]
    if len(prior) < 5:
        return None
    mn = statistics.fmean(h["min"] for h in prior)
    if mn < 8:
        return None
    return {"min": mn, **{k: statistics.fmean(h[k] for h in prior) / mn for k in ("pts", "reb", "ast", "threes")}}


def parse_state(plays, cutoff_t, roster, starters):
    """State from plays with t <= cutoff_t. Returns dict or None."""
    cur = defaultdict(lambda: defaultdict(float)); floor = {tm: set(s) for tm, s in starters.items()}
    fl_time = defaultdict(float); last_e = 0.0; h = a = 0; e_now = 0.0; team_stat = defaultdict(lambda: defaultdict(float))
    for p in plays:
        if p["t"] > cutoff_t:
            break
        e = elapsed(p["per"], p["left"]); dt = max(0.0, e - last_e)
        for tm, s in floor.items():
            for nm in s:
                fl_time[nm] += dt
        last_e = e; e_now = e; h, a = p["h"], p["a"]
        txt = p["txt"].replace("\n", " ")
        m = re.match(r"^(.+?) enters the game for (.+)$", txt)
        if m:
            i, o = nk(m.group(1)), nk(m.group(2)); tm = roster.get(i) or roster.get(o)
            if tm:
                floor.setdefault(tm, set()).discard(o); floor[tm].add(i)
            continue
        m = re.match(r"^(.+?) (makes|misses) (.*)$", txt)
        if m:
            nm = nk(m.group(1)); rest = m.group(3); tm = roster.get(nm)
            if not tm:
                continue
            made = m.group(2) == "makes"; three = "three point" in rest; ft = "free throw" in rest
            if made:
                cur[nm]["pts"] += 3 if three else (1 if ft else 2)
                if three:
                    cur[nm]["threes"] += 1
                am = re.search(r"\((.+?) assists\)", rest)
                if am:
                    cur[nk(am.group(1))]["ast"] += 1
            if three:
                team_stat[tm]["3pa"] += 1; team_stat[tm]["3pm"] += 1 if made else 0
            continue
        m = re.match(r"^(.+?) (offensive|defensive) rebound$", txt)
        if m:
            cur[nk(m.group(1))]["reb"] += 1; continue
        if " foul" in txt and "turnover" not in txt:
            m = re.match(r"^(.+?) (?:\w+ )*?\w*\s?foul", txt)
            if m:
                nm = nk(m.group(1)); cur[nm]["fouls"] += 1
                tm = roster.get(nm)
                if tm:
                    team_stat[tm]["fouls"] += 1
    return {"cur": cur, "floor": floor, "fl_time": fl_time, "h": h, "a": a, "e": e_now, "ts": team_stat}


def build_rows(day_file, box, games, plays_dir, date):
    out_p, out_g = [], []
    live = defaultdict(list)  # event -> tuples
    meta = {}
    with gzip.open(day_file, "rt") as fh:
        for l in fh:
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("kind") not in ("prop", "game") or r.get("selection") not in ("over", "under", "home", "away"):
                continue
            ct = r["commence_time"].replace("Z", "+00:00")
            try:
                tip = datetime.fromisoformat(ct).timestamp(); cap = datetime.fromisoformat(r["captured_at"]).timestamp()
            except ValueError:
                continue
            if cap < tip or cap > tip + 4 * 3600:
                continue
            mk = r["market"]
            if r["kind"] == "prop" and mk not in STAT:
                continue
            if r["kind"] == "game" and (r["segment"] != "full" or mk not in ("totals", "spreads", "h2h")):
                continue
            ln = r.get("line"); ln = None if ln is None or ln != ln else float(ln)
            live[r["event_id"]].append((cap, r["bookmaker"], r["kind"], mk, nk(r["player_name"]) if r.get("player_name") else "", ln, r["selection"], int(r["price"])))
            meta[r["event_id"]] = (r["home_team"], r["away_team"], r["date"])
    for ev, q in live.items():
        home, away, d = meta[ev]
        hb, ab = ABBR.get(home), ABBR.get(away)
        gid = next((g for g, rs in games.items() if rs[0]["date"] == d and {x["team"] for x in rs} == {hb, ab}), None)
        if not gid:
            continue
        pf = os.path.join(plays_dir, f"{gid}.json")
        if not os.path.exists(pf):
            continue
        plays = json.load(open(pf))
        if len(plays) < 200:
            continue
        rs = games[gid]; roster = {x["name"]: x["team"] for x in rs}
        starters = defaultdict(set)
        for x in rs:
            if x["start"]:
                starters[x["team"]].add(x["name"])
        final = {x["name"]: x for x in rs if x["dnp"] != 1}
        fh_, fa_ = plays[-1]["h"], plays[-1]["a"]
        q.sort(key=lambda z: z[0])
        caps = [z[0] for z in q]
        for e_min in CHECK:
            tdec = next((p["t"] for p in plays if elapsed(p["per"], p["left"]) >= e_min * 60), None)
            if tdec is None:
                continue
            st = parse_state(plays, tdec - D, roster, starters)
            if st is None or st["e"] < e_min * 60 - 240:
                continue
            # quotes: latest per key within 120 s before tdec; first DK/FD/Fanatics after tdec within 150 s
            latest = {}; after = {}
            import bisect
            lo = bisect.bisect_left(caps, tdec - 120); mid = bisect.bisect_right(caps, tdec); hi = bisect.bisect_right(caps, tdec + 150)
            for z in q[lo:mid]:
                latest[(z[3], z[4], z[5], z[1], z[6])] = z[7]
            for z in q[mid:hi]:
                if z[1] in ("draftkings", "fanatics", "fanduel"):
                    after.setdefault((z[3], z[4], z[5], z[6]), []).append(z[7])
            groups = defaultdict(dict)
            for (mk, pl, ln, bk, sel), px in latest.items():
                groups[(mk, pl, ln)].setdefault(bk, {})[sel] = px
            by_mp = defaultdict(list)
            for (mk, pl, ln), books in groups.items():
                sides = ("over", "under") if mk in STAT or mk == "totals" else ("home", "away")
                fairs = []
                for bk, s in books.items():
                    if sides[0] in s and sides[1] in s:
                        a_, b_ = imp(s[sides[0]]), imp(s[sides[1]])
                        fairs.append(a_ / (a_ + b_))
                if len(fairs) >= 2:
                    by_mp[(mk, pl)].append((abs(statistics.median(fairs) - 0.5), ln, statistics.median(fairs), sides))
            for (mk, pl), cands in by_mp.items():
                _, ln, fair, sides = min(cands, key=lambda z: z[0])  # main line
                if mk in STAT:
                    row = prop_row(ev, gid, d, e_min, mk, pl, ln, fair, st, final, box, roster, rs, after)
                    if row:
                        out_p.append(row)
                else:
                    row = game_row(ev, gid, d, e_min, mk, ln, fair, st, fh_, fa_, hb, ab, after, sides)
                    if row:
                        out_g.append(row)
    return out_p, out_g


def prop_row(ev, gid, d, e_min, mk, pl, ln, fair, st, final, box, roster, rs, after):
    if ln is None or pl not in final or pl not in roster:
        return None
    br = base_rates(box, pl, d)
    if not br:
        return None
    f = STAT[mk]; tm = roster[pl]
    cur = st["cur"][pl]; played = st["fl_time"][pl] / 60.0
    cur_stat = f({"pts": cur["pts"], "reb": cur["reb"], "ast": cur["ast"], "threes": cur["threes"]})
    rate = f({"pts": br["pts"], "reb": br["reb"], "ast": br["ast"], "threes": br["threes"]})
    rem_min = max(0.0, br["min"] - played)
    elapsed_min = st["e"] / 60.0
    margin = (st["h"] - st["a"]) * (1 if any(x["team"] == tm and x["home"] for x in rs) else -1)
    left_min = max(0.0, 48.0 - elapsed_min)
    proj = cur_stat + rate * rem_min
    scale = max(1.0, ln)
    fouls = cur["fouls"]
    exp_pts = br["pts"] * max(played, 0.0)
    on = 1.0 if pl in st["floor"].get(tm, set()) else 0.0
    x = [(proj - ln) / scale, fouls / 6.0, abs(margin) / (left_min + 6.0), (cur["pts"] - exp_pts) / 10.0, on, played / max(br["min"], 1.0),
         ((st["h"] + st["a"]) / max(elapsed_min, 1.0) - 4.6) / 4.6]
    fin = f(final[pl]); 
    if fin == ln:
        return None
    return {"ev": ev, "gid": gid, "date": d, "e": e_min, "kind": "prop", "mk": mk, "pl": pl, "line": ln, "fair": fair, "x": x, "y": 1.0 if fin > ln else 0.0,
            "px": {"over": after.get((mk, pl, ln, "over")), "under": after.get((mk, pl, ln, "under"))}}


def game_row(ev, gid, d, e_min, mk, ln, fair, st, fh_, fa_, hb, ab, after, sides):
    elapsed_min = st["e"] / 60.0; left_min = max(0.0, 48.0 - elapsed_min)
    h, a = st["h"], st["a"]; ts = st["ts"]
    hot = lambda tm: ts[tm]["3pm"] - 0.36 * ts[tm]["3pa"]
    fdiff = (ts[hb]["fouls"] - ts[ab]["fouls"]) / 10.0
    if mk == "totals":
        if ln is None:
            return None
        pace_total = (h + a) / max(elapsed_min, 1.0) * 48.0
        x = [(pace_total - ln) / ln, (ts[hb]["fouls"] + ts[ab]["fouls"]) / 24.0, abs(h - a) / (left_min + 6.0), (hot(hb) + hot(ab)) / 4.0, left_min / 48.0]
        fin = fh_ + fa_
        if fin == ln:
            return None
        y = 1.0 if fin > ln else 0.0
    elif mk == "spreads":
        if ln is None:
            return None
        x = [((h - a) + ln) / (math.sqrt(left_min) * 2.0 + 1.0), fdiff, abs(h - a) / (left_min + 6.0), (hot(hb) - hot(ab)) / 4.0, left_min / 48.0]
        marg = (fh_ - fa_) + ln
        if marg == 0:
            return None
        y = 1.0 if marg > 0 else 0.0   # side 'home' covers
    else:
        x = [((h - a)) / (math.sqrt(left_min) * 2.0 + 1.0), fdiff, abs(h - a) / (left_min + 6.0), (hot(hb) - hot(ab)) / 4.0, left_min / 48.0]
        y = 1.0 if fh_ > fa_ else 0.0
    side_pos = "over" if mk == "totals" else "home"; side_neg = "under" if mk == "totals" else "away"
    return {"ev": ev, "gid": gid, "date": d, "e": e_min, "kind": "game", "mk": mk, "pl": "", "line": ln, "fair": fair, "x": x, "y": y,
            "px": {"over": after.get((mk, "", ln, side_pos)), "under": after.get((mk, "", ln, side_neg))}}


def evaluate(name, rows, fams, feat_names, res):
    fit = [r for r in rows if r["date"] < SPLIT]; test = [r for r in rows if r["date"] >= SPLIT]
    res[name] = {"fit": len(fit), "test": len(test), "games_test": len({r["gid"] for r in test})}
    if len(fit) < 1000 or len(test) < 1000:
        res[name]["status"] = "UNREADABLE (fewer than 1,000 fit or test rows)"; return
    mA = fit_ridge([r["x"] for r in fit], [r["y"] for r in fit], [0.0] * len(fit))
    mC = fit_ridge([r["x"] for r in fit], [r["y"] for r in fit], [logit(r["fair"]) for r in fit])
    if FREEZE.get("path") and name == "props":
        json.dump({"model": mC, "split": SPLIT, "delay_s": D, "checkpoints": CHECK, "feats": FEATS, "fams": FAMS}, open(FREEZE["path"], "w"))
    pA, _ = predict(mA, [r["x"] for r in test], [0.0] * len(test))
    pC, contrib = predict(mC, [r["x"] for r in test], [logit(r["fair"]) for r in test])
    for i, r in enumerate(test):
        r["pA"], r["pC"], r["contrib"] = float(pA[i]), float(pC[i]), contrib[i]
    res[name]["logloss"] = {k: statistics.fmean(logloss(f(r), r["y"]) for r in test) for k, f in
                            (("market", lambda r: r["fair"]), ("signals_only", lambda r: r["pA"]), ("market_plus_signals", lambda r: r["pC"]))}
    for tag, fld in (("gain_C_vs_market", "pC"), ("gain_A_vs_market", "pA")):
        res[name][tag] = cluster_ci([dict(r, ev=r["gid"]) for r in test], lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r[fld], r["y"]) for r in rs))
    def ter(field):
        def s(rs):
            sc = sorted(rs, key=lambda r: -max(r[field], 1 - r[field])); n = len(sc) // 3
            hit = lambda x: statistics.fmean((r["y"] if r[field] >= 0.5 else 1 - r["y"]) for r in x)
            return hit(sc[:n]) - hit(sc[-n:])
        return s
    res[name]["tercile_hit_top_minus_bottom"] = {k: cluster_ci([dict(r, ev=r["gid"]) for r in test], ter(k)) for k in ("fair", "pA", "pC")}
    by_e = {}
    for e in CHECK:
        sub = [r for r in test if r["e"] == e]
        if len(sub) >= 300:
            by_e[e] = {"n": len(sub), "gain_C": cluster_ci([dict(r, ev=r["gid"]) for r in sub], lambda rs: statistics.fmean(logloss(r["fair"], r["y"]) - logloss(r["pC"], r["y"]) for r in rs))}
    res[name]["by_checkpoint_minute"] = by_e
    picks = {}
    for r in sorted(test, key=lambda r: r["e"]):
        side = "o" if r["pC"] >= 0.5 else "u"
        p = r["pC"] if side == "o" else 1 - r["pC"]; fs = r["fair"] if side == "o" else 1 - r["fair"]
        if p - fs < 0.02:
            continue
        sign = 1 if side == "o" else -1
        agree = sum(1 for idxs in fams.values() if sum(r["contrib"][i] for i in idxs) * sign > 0)
        px = r["px"]["over" if side == "o" else "under"]
        if agree < 3 or not px:
            continue
        best = max(px, key=dec)
        honest = 100 * ((fs + SHIFT_A + SHIFT_B * fs) * dec(best) - 1)
        if honest < 0:
            continue
        key = (r["gid"], r["pl"], r["mk"])
        if key in picks:
            continue
        win = r["y"] if side == "o" else 1 - r["y"]
        picks[key] = {"ev": r["gid"], "roi": (dec(best) - 1) if win else -1.0}
    pl = list(picks.values())
    res[name]["tier"] = {"picks": len(pl), "games": len({p["ev"] for p in pl})}
    if pl:
        res[name]["tier"]["roi"] = cluster_ci(pl, lambda ps: statistics.fmean(p["roi"] for p in ps))
    res[name]["coef_C"] = dict(zip(["intercept"] + feat_names, mC["b"]))


FREEZE = {}


def tier_picks(test, fams):
    picks = {}
    for r in sorted(test, key=lambda r: r["e"]):
        side = "o" if r["pC"] >= 0.5 else "u"
        p = r["pC"] if side == "o" else 1 - r["pC"]; fs = r["fair"] if side == "o" else 1 - r["fair"]
        if p - fs < 0.02:
            continue
        sign = 1 if side == "o" else -1
        agree = sum(1 for idxs in fams.values() if sum(r["contrib"][i] for i in idxs) * sign > 0)
        px = r["px"]["over" if side == "o" else "under"]
        if agree < 3 or not px:
            continue
        best = max(px, key=dec)
        if 100 * ((fs + SHIFT_A + SHIFT_B * fs) * dec(best) - 1) < 0:
            continue
        key = (r["gid"], r["pl"], r["mk"])
        if key in picks:
            continue
        win = r["y"] if side == "o" else 1 - r["y"]
        picks[key] = {"ev": r["gid"], "date": r["date"], "roi": (dec(best) - 1) if win else -1.0}
    return list(picks.values())


def forward(model_path, start, end, home, out):
    m = json.load(open(model_path)); box, games = load_box_days(home + "/espn_nba_box")
    rows = []
    for f in sorted(glob.glob(home + "/ledgers/nba_q/q_*.jsonl.gz")):
        d = os.path.basename(f)[2:12]
        if d < start or (end and d > end):
            continue
        rows += build_rows(f, box, games, home + "/ledgers/nba_espn", d)[0]
    pC, contrib = predict(m["model"], [r["x"] for r in rows], [logit(r["fair"]) for r in rows]) if rows else ([], [])
    for i, r in enumerate(rows):
        r["pC"], r["contrib"] = float(pC[i]), contrib[i]
    pk = tier_picks(rows, m["fams"] if "fams" in m else FAMS)
    res = {"start": start, "end": end, "rows": len(rows), "picks": len(pk), "games": len({p["ev"] for p in pk})}
    if pk:
        res["roi_ci95_by_game"] = cluster_ci(pk, lambda ps: statistics.fmean(p["roi"] for p in ps))
    json.dump(res, open(out, "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="signal_score_nba_live_result.json")
    ap.add_argument("--freeze", default=""); ap.add_argument("--forward-model", default=""); ap.add_argument("--forward-start", default=""); ap.add_argument("--forward-end", default="")
    ap.add_argument("--max-days", type=int, default=0)
    a = ap.parse_args()
    home = os.path.expanduser("~")
    if a.forward_model:
        return forward(a.forward_model, a.forward_start, a.forward_end, home, a.out)
    FREEZE["path"] = a.freeze
    box, games = load_box_days(home + "/espn_nba_box")
    files = sorted(glob.glob(home + "/ledgers/nba_q/q_*.jsonl.gz"))
    if a.max_days:
        files = files[:a.max_days]
    props, gl = [], []
    for f in files:
        p, g = build_rows(f, box, games, home + "/ledgers/nba_espn", os.path.basename(f)[2:12])
        props += p; gl += g
        print(os.path.basename(f), len(p), len(g), file=sys.stderr, flush=True)
    res = {"rows_props": len(props), "rows_games": len(gl), "tries": {"populations": 2, "predictors": 3, "tier_rules": 1, "checkpoints": len(CHECK)}}
    if a.max_days:
        res["status"] = "DEBUG: counts only"; print(json.dumps(res)); return
    evaluate("props", props, FAMS, FEATS, res)
    evaluate("game_lines", gl, {"state": [0, 4], "fouls": [1], "script": [2], "shooting": [3]}, GFEATS, res)
    json.dump(res, open(a.out, "w"), indent=1, default=str); print(json.dumps(res, indent=1, default=str))


if __name__ == "__main__":
    main()
