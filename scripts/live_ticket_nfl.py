"""Live NFL player-prop ticket reader (read-only, display only). Inputs: the in-play book grid copy (cards with live prop quotes + ages), ESPN's public live
box score, and the scenario engine's similar-spot player index (PR 431: past games at the same clock, score margin and stat-so-far-vs-expectation).
For each fresh live prop it gives: stat so far, what is still needed, our similar-spot chance of that side, the book-implied chance, price and age.
Then 2-6 legs from different players that do not fight each other, the joint chance (product; same-team pass/receive legs are flagged), the fair payout,
and what the book prices would pay -- and says "doesn't pay enough" when that is true.
NO claim that this beats the live price: the pregame versions did not, and live has not been tested yet. Usage:
python live_ticket_nfl.py INPLAY.json ESPN_SUMMARY.json PR431_DIR NF.pkl [--legs 3] [--max-age 180]"""
import argparse, json, math, sys
import numpy as np, pandas as pd

COUNTS = {"rec", "rush_att", "pass_att", "pass_td"}
MK = {"Passing Yards": ("pass_yds", "passing_yards_6"), "Passing Attempts": ("pass_att", "attempts_6"), "Passing TDs": ("pass_td", "passing_tds_6"),
      "Rushing Yards": ("rush_yds", "rushing_yards_6"), "Rushing Attempts": ("rush_att", "carries_6"), "Receiving Yards": ("rec_yds", "receiving_yards_6"),
      "Receptions": ("rec", "receptions_6")}


def nk(s):
    import re, unicodedata
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def dec(a): a = float(a); return 1 + a / 100 if a > 0 else 1 + 100 / -a
def am(d): return f"+{round((d - 1) * 100)}" if d >= 2 else f"{round(-100 / (d - 1))}"


def box_so_far(summ):
    out, teams = {}, {}
    comp = summ["header"]["competitions"][0]
    for c in comp["competitors"]:
        teams[c["team"]["abbreviation"]] = (c["homeAway"], int(c.get("score") or 0))
    for t in summ["boxscore"]["players"]:
        ab = t["team"]["abbreviation"]
        for grp in t["statistics"]:
            for a in grp["athletes"]:
                k, st = nk(a["athlete"]["displayName"]), a["stats"]; d = out.setdefault(k, {"team": ab})
                if grp["name"] == "passing":
                    d.update(pass_att=float(st[0].split("/")[1]), pass_yds=float(st[1]), pass_td=float(st[3]))
                elif grp["name"] == "rushing":
                    d.update(rush_att=float(st[0]), rush_yds=float(st[1]))
                elif grp["name"] == "receiving":
                    d.update(rec=float(st[0]), rec_yds=float(st[1]))
    st = comp["status"]; per = st["period"]; mm, ss = st["displayClock"].split(":")[:2]
    t = min(3600, (per - 1) * 900 + 900 - (int(mm) * 60 + int(float(ss))))
    return out, teams, t, per, st["displayClock"]


def main():
    ap = argparse.ArgumentParser(); [ap.add_argument(x) for x in ("grid", "espn", "pr431", "nf")]
    ap.add_argument("--legs", type=int, default=3); ap.add_argument("--max-age", type=float, default=180); ap.add_argument("--top", type=int, default=25)
    a = ap.parse_args(); sys.path.insert(0, a.pr431)
    from syndicate.features.scenario import props as P
    from syndicate.features.scenario import answer as A
    from syndicate.features.scenario.props_answer import calibrate
    grid = json.load(open(a.grid)); summ = json.load(open(a.espn)); box, teams, t, per, clock = box_so_far(summ)
    home = next(k for k, v in teams.items() if v[0] == "home"); away = next(k for k, v in teams.items() if v[0] == "away")
    idx = P.cached(a.pr431 + "/syndicate/features/scenario/data/nfl_player_index.npz", 0.0, a.pr431 + "/syndicate/features/scenario/data/nfl_similar_index.json", 0.0)
    NF = pd.read_pickle(a.nf); NF = NF[NF.date < "2026-12-25"].sort_values("date").groupby("key").tail(1).set_index("key")
    rows = []
    for c in grid["cards"]:
        if c.get("kind") != "prop" or c.get("market") not in MK or "Philadelphia" not in str(c.get("home_team")) or "Houston" not in str(c.get("away_team")):
            continue
        stat, expcol = MK[c["market"]]; k = nk(c["player_name"]); q = c.get("quote") or {}
        age = q.get("book_age_seconds")
        if age is None or age > a.max_age or k not in box or k not in NF.index or not np.isfinite(NF.loc[k].get(expcol, np.nan)):
            continue
        b = box[k]; so_far = b.get(stat, 0.0); expect = float(NF.loc[k][expcol])
        if expect <= 0:
            continue
        team = b["team"]; margin = (teams[team][1] - teams[away if team == home else home][1])
        dist = P.similar_spot(idx, stat=stat, t=t, so_far=so_far, margin=margin, expect=expect)
        if dist is None or dist.ess < 15:
            continue
        need = float(c["line"]) - so_far; side = c["side"]
        if stat in COUNTS:   # small counts: the similar-spot rescaling turns 0/1/2 into a continuum and overstates (Moore over 0.5 rec read 99%); use Poisson on the time left
            e = max(t / 3600.0, 1e-6); rate = (2.0 * expect + so_far) / (2.0 + e)   # prior worth 2 games of exposure, plus what he has done this game
            lam = rate * max(0.0, 1 - e)
            kmin = math.floor(need) + 1
            po = 1 - sum(math.exp(-lam) * lam ** i / math.factorial(i) for i in range(max(kmin, 0))) if kmin > 0 else 1.0
            p_side = po if side == "over" else 1 - po; method = "Poisson on time left"
        else:
            po = dist.p_over(need); p_side = calibrate(po) if side == "over" else 1 - calibrate(po); method = "similar spots"
        rows.append(dict(player=c["player_name"], team=team, market=c["market"], stat=stat, side=side, line=c["line"], so_far=so_far, need=round(need, 1), expect=round(expect, 1),
                         ours=round(p_side, 3), how=method, books=round(float(q.get("fair_probability") or np.nan), 3), price=c["odds"], book=q.get("bookmaker"), age=round(age), ess=round(dist.ess)))
    R = pd.DataFrame(rows); R["gap"] = (R.ours - R.books).round(3); R["flag"] = np.where(R.gap.abs() > 0.15, "DISAGREE", ""); R = R.sort_values("ours", ascending=False)
    print(f"{summ['header']['competitions'][0]['status']['type']['detail']}  elapsed {t}s  score {teams}\n{len(R)} fresh live prop legs (quote <= {a.max_age}s, >=15 similar spots)\n")
    print(R.head(a.top).to_string(index=False))
    chosen = []
    # SELECTION IS BY THE BOOKS' FAIR CHANCE (the number that has tested as honest), skipping legs where our own read is far BELOW the books (>15 pts):
    # there the books may know something (usage, injury, script). Our chance is a cross-check, not the pick.
    for r in R.sort_values("books", ascending=False).itertuples():
        if r.books < 0.55 or r.gap < -0.15 or any(x.player == r.player for x in chosen):
            continue
        # same-team pass volume vs receiving under (or the reverse) fight each other
        bad = any(x.team == r.team and {x.stat.split("_")[0], r.stat.split("_")[0]} == {"pass", "rec"} and x.side != r.side for x in chosen)
        if bad:
            continue
        chosen.append(r)
        if len(chosen) == a.legs:
            break
    if len(chosen) >= 2:
        p = float(np.prod([x.books for x in chosen])); pm = p; d = float(np.prod([dec(x.price) for x in chosen]))
        books = {x.book for x in chosen}
        print(f"\nTICKET ({len(chosen)} legs): " + "; ".join(f"{x.player} {x.side} {x.line} {x.market} (have {x.so_far:g}, ours {x.ours:.0%}, books {x.books:.0%}, {x.price} {x.book}, {x.age}s)" for x in chosen))
        print(f"joint (books' fair chances multiplied) {p:.1%}; our cross-check multiplied {float(np.prod([x.ours for x in chosen])):.1%}; fair payout {am(1 / p)}; the best prices multiplied pay about {am(d)}"
              f"{'' if len(books) == 1 else ' (legs at different books: a real same-game parlay would pay less, check the book)'}")
        print("VERDICT:", "pays at or above the books' own fair payout (a price-shopping gain)" if d > 1 / p else "DOES NOT PAY ENOUGH: it pays less than the fair payout (the book margin)", "| same team legs share a game script, so the product is an estimate")


if __name__ == "__main__":
    main()
