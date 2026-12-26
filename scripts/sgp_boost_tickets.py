"""Read-only. Same-game parlay candidates at ONE book for a profit-boost promo (Packers at Bears, Fanatics, 25% boost, 3+ legs, +100 or longer before the boost).
Legs: that book's newest quotes confirmed by the newest pull, chance = no-vig consensus (DraftKings, Fanatics, FanDuel, BetMGM, same line, both sides, 2+ books), nobody on an
injury list in any status, no receptions unders, one leg per player, at most one game-line leg. Joint chance: the quarterback-with-receiver pairs the correlation file held up
on unseen games (passing yards with a teammate's receiving yards, passing attempts with receptions; both over) use it; every other pair is treated as independent.
Prints the LOWEST price the book can show before the boost for the ticket to be worth taking, from the joint chance: d >= 1 + (1/q - 1) / (1 + boost), also at q - 0.02.
Usage: python sgp_boost_tickets.py <quotes_dir> <sheets_dir> <inj_dir> <event_id> [book] [boost] [out.json]"""
from __future__ import annotations

import itertools
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from most_likely_scoreboard import dec, two_way  # noqa: E402
from most_likely_test_tickets import inj_names  # noqa: E402
from syndicate.features.shared import most_likely as m  # noqa: E402

BOOKS = ("draftkings", "fanatics", "fanduel", "betmgm")


def sq(n: str) -> str:
    return re.sub("[^a-z]", "", str(n).lower())


def need_dec(q: float, boost: float) -> float:
    return 1 + (1 / q - 1) / (1 + boost)


def main(qdir, sdir, idir, event, book="fanatics", boost="0.25", out=None) -> None:
    boost = float(boost)
    now = datetime.now(timezone.utc)
    sheet = json.loads(sorted((Path(sdir) / "cheatsheets" / "nfl").glob("*.json"))[-1].read_text())
    g = {x["event_id"]: x for x in sheet["games"]}[event]
    team_of = {sq(r["player"]): r.get("team") for r in sheet["rows"]}
    inj = {sq(k) for k in inj_names(Path(idir) / "inj_nfl.json")}
    st = json.loads((Path(qdir) / "nfl_state.json").read_text())
    conf = {}
    newest = ""
    for line in (Path(qdir) / "nfl_heartbeat.jsonl").read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if event in r.get("events", []) and book in r.get("books", []):
            newest = max(newest, r["captured_at"])
    by: dict[tuple, dict] = {}
    for k, v in st.items():
        p = k.split("|")
        if len(p) < 9 or p[2] != event or p[3] not in BOOKS or p[4] != "full" or v[1] is None:
            continue
        line = v[0] if v[0] is not None and v[0] == v[0] else (float(p[8]) if p[8] not in ("", "nan") else None)
        if p[1] == "game" and p[5] in ("h2h", "spreads", "totals"):
            by.setdefault((p[1], p[5], "", p[3]), {})[(p[6], line)] = (float(v[1]), v[2])
        elif p[1] == "prop" and p[6] in ("over", "under") and p[7] and line is not None:
            by.setdefault((p[1], p[5], p[7], p[3]), {})[(p[6], line)] = (float(v[1]), v[2])
    cand = []
    seen_keys = {}
    for (kind, mk, player, bk), sel in by.items():
        for (s, line), (price, ts) in sel.items():
            opp = {"home": "away", "away": "home", "over": "under", "under": "over"}.get(s)
            if opp is None:
                continue
            oline = line if (mk == "totals" or mk == "h2h" or kind == "prop") else (-line if line is not None else None)
            other = sel.get((opp, oline))
            if other is None:
                continue
            seen_keys.setdefault((kind, mk, player, s, line), {})[bk] = (two_way(price, other[0]), price, ts)
    for (kind, mk, player, s, line), per in seen_keys.items():
        if book not in per or len(per) < 2:
            continue
        if kind == "prop" and (sq(player) in inj or (mk.lower() == "receptions" and s == "under")):
            continue
        chance = sum(x[0] for x in per.values()) / len(per)
        price, ts = per[book][1], per[book][2]
        d = dec(price)
        conf_ok = bool(newest) and ts is not None
        label = (f"{player} {s} {line:g} {mk}" if kind == "prop" else f"{s.title()} {line:g} total" if mk == "totals" else
                 f"{g['home_team'] if s == 'home' else g['away_team']} moneyline" if mk == "h2h" else f"{g['home_team'] if s == 'home' else g['away_team']} {line:+g}")
        cand.append({"sport": "nfl", "event_id": event, "market": mk, "kind": kind, "player": player, "team": team_of.get(sq(player)), "side": s, "line": line, "pick": label, "p": round(chance, 4),
                     "our_p": round(chance, 4), "price": price, "decimal": d, "dk_fanatics": {"book": book, "break_even": round(1 / d, 4), "price": price}, "books": len(per),
                     "changed_min": round((now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 60), "vig": round(1 / d - chance, 4)})
    cand = [c for c in cand if 0.40 <= c["p"] <= 0.90 and c["changed_min"] <= int(__import__("os").environ.get("MAXCHG", "1440"))]  # a quote unchanged for a day may be a line the book has taken down
    if "--list" in sys.argv:
        for c in sorted(cand, key=lambda x: -x["p"]):
            print(f"{c['p']:.0%} {c['pick']} {c['price']:.0f} books {c['books']} changed {c['changed_min']}m")
    hand = __import__("os").environ.get("HAND")
    if hand:
        by_pick = {c["pick"]: c for c in cand}
        for tk in json.loads(hand):
            legs = [by_pick[x] for x in tk]
            cb = m.combined(legs)
            q_, d_ = cb["chance"], 1.0
            for c in legs:
                d_ *= c["decimal"]
            print(f"\nHAND ticket: joint {q_:.1%} (independent {cb['stacks'] and 'see stack' or 'same'}), legs multiply to {m.decimal_to_american_str(d_)}; fair before boost {m.decimal_to_american_str(1/q_)}; LOWEST price worth taking {m.decimal_to_american_str(need_dec(q_, boost))}, with 2-pt margin {m.decimal_to_american_str(need_dec(q_-0.02, boost))}; EV if app price equals the multiplication {q_*(1+(d_-1)*(1+boost))-1:+.1%}")
            for c in legs:
                print(f"     {c['pick']} | {c['p']:.1%} ({c['books']} books) fanatics {c['price']:.0f} last changed {c['changed_min']}m ago team {c['team']}")
            for s_ in cb["stacks"]:
                print("     STACK", s_["legs"], "joint", s_["joint"], "vs independent", s_["if_independent"])
        return
    print(f"{g['matchup']} tip {g['commence_time']}; {book} pull confirmed at {newest}; {len(cand)} eligible legs")
    res = []
    for combo in itertools.combinations(cand, 3):
        if len({sq(c["player"]) or c["market"] for c in combo}) < 3:
            continue
        if sum(1 for c in combo if c["kind"] == "game") > 1:
            continue
        pm = [(c["market"], c["side"], c["line"]) for c in combo]
        if len(set((c["kind"], c["market"], c["line"]) for c in combo if c["kind"] == "game")) < sum(1 for c in combo if c["kind"] == "game"):
            continue
        d = 1.0
        for c in combo:
            d *= c["decimal"]
        if d < 2.0:
            continue
        cb = m.combined(list(combo))
        q = cb["chance"]
        res.append({"q": q, "d": d, "legs": combo, "stacks": cb["stacks"], "q_indep": 1.0})
    for r in res:
        qi = 1.0
        for c in r["legs"]:
            qi *= c["p"]
        r["q_indep"] = qi
    groups = {"near +100 (+100 to +170)": (2.0, 2.7), "around +200 (+171 to +280)": (2.71, 3.8), "around +300 to +400 (+281 and longer)": (3.81, 9.0)}
    out_json = []
    for name, (lo, hi) in groups.items():
        sub = [r for r in res if lo <= r["d"] < hi]
        sub.sort(key=lambda r: -(r["q"] * (1 + (r["d"] - 1) * (1 + boost)) - 1))
        print(f"\n=== {name}: {len(sub)} combos")
        for r in sub[:3]:
            q, d = r["q"], r["d"]
            need, need2 = need_dec(q, boost), need_dec(max(q - 0.02, 0.01), boost)
            print(f"  joint {q:.1%} (independent {r['q_indep']:.1%}), legs multiply to {m.decimal_to_american_str(d)}; fair before boost {m.decimal_to_american_str(1/q)}; "
                  f"LOWEST price worth taking {m.decimal_to_american_str(need)}, with 2-pt margin {m.decimal_to_american_str(need2)}; if the app price equals the multiplication EV {q*(1+(d-1)*(1+boost))-1:+.1%}")
            for c in r["legs"]:
                print(f"     {c['pick']} | {c['p']:.0%} ({c['books']} books) {book} {c['price']:.0f} (last changed {c['changed_min']}m ago) vig {c['vig']:+.1%}{' team '+str(c['team']) if c['team'] else ''}")
            for s in r["stacks"]:
                print("     STACK:", s["legs"], "joint", s["joint"], "vs", s["if_independent"])
            out_json.append({"group": name, "joint": q, "independent": r["q_indep"], "multiply": m.decimal_to_american_str(d), "fair": m.decimal_to_american_str(1 / q), "lowest_worth_taking": m.decimal_to_american_str(need),
                             "lowest_with_margin": m.decimal_to_american_str(need2), "legs": [{k: c[k] for k in ("pick", "p", "price", "books", "changed_min", "team")} for c in r["legs"]], "stacks": r["stacks"]})
    if out:
        Path(out).write_text(json.dumps({"event": event, "book": book, "boost": boost, "built_at": now.isoformat(), "tickets": out_json}))


if __name__ == "__main__":
    main(*sys.argv[1:8])
