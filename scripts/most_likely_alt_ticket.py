"""Read-only. Today's ticket from the scoreboard's lowest-cost band: NBA alternate spread / total legs called 70-80%, different games (from the given tip time on),
chance from the no-vig consensus of DraftKings, Fanatics, FanDuel and BetMGM (both sides at the same line, 2+ books), price at DraftKings or Fanatics, one leg per game,
ranked by called chance (rule of the parlay back-test). Reason = where our sim sits against the line. Shows the whole ticket at each book that quotes every leg,
the fair payout, and the smallest profit boost that makes it worth taking.
Usage: python most_likely_alt_ticket.py <quotes_state.json> <sheet.json> <after_iso> <out.jsonl>"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from most_likely_scoreboard import FAMILY, dec, two_way  # noqa: E402
from syndicate.features.shared import most_likely as m  # noqa: E402

BOOKS = ("draftkings", "fanatics", "fanduel", "betmgm")


def main(state_path: str, sheet_path: str, after: str, out_path: str) -> None:
    now = datetime.now(timezone.utc)
    st = json.loads(Path(state_path).read_text())
    sheet = json.loads(Path(sheet_path).read_text())
    games = {g["event_id"]: g for g in sheet["games"] if g["commence_time"] >= after}
    sim = {}
    for g in sheet.get("game_lines", []):
        if g.get("projected") is None:
            continue
        e = sim.setdefault(g["event_id"], {})
        if g["market"] == "totals":
            e["total"] = float(g["projected"])
        elif g["market"] in ("spreads", "h2h") and g.get("side") in ("home", "away"):
            e["margin"] = float(g["projected"]) if g["side"] == "home" else -float(g["projected"])
    # only prices CONFIRMED by the newest sportsbook pull count (the change log writes changes only, so a closed or moved line can look open)
    conf: dict[tuple, str] = {}
    newest = ""
    hb = Path(state_path).with_name("nba_heartbeat.jsonl")
    if hb.exists():
        for line in hb.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if "draftkings" in r.get("books", []):
                newest = max(newest, r["captured_at"])
            for b in r.get("books", []):
                for e in r.get("events", []):
                    conf[(b, e)] = max(conf.get((b, e), ""), r["captured_at"])
    by: dict[tuple, dict] = {}
    for k, v in st.items():
        p = k.split("|")
        if len(p) < 9 or p[1] != "game" or p[4] != "full" or p[5] not in ("spreads_alt", "totals_alt") or p[2] not in games or p[3] not in BOOKS or v[1] is None:
            continue
        line = v[0] if v[0] is not None and v[0] == v[0] else float(p[8])
        if newest and (conf.get((p[3], p[2])) or "") < newest[:19]:
            continue
        by.setdefault((p[2], p[5], p[3]), {})[(p[6], line)] = (float(v[1]), v[2])
    legs = []
    for ev in games:
        agg: dict[tuple, list] = {}
        quote: dict[tuple, dict] = {}
        for (e, mk, book), sel in by.items():
            if e != ev:
                continue
            for (s, line), (price, ts) in sel.items():
                opp = {"home": "away", "away": "home", "over": "under", "under": "over"}[s]
                other = sel.get((opp, line if mk.startswith("totals") else -line))
                if other is None:
                    continue
                agg.setdefault((mk, s, line), []).append(two_way(price, other[0]))
                if book in ("draftkings", "fanatics"):
                    quote.setdefault((mk, s, line), {})[book] = (price, ts)
        g = games[ev]
        for (mk, s, line), ps in agg.items():
            p = sum(ps) / len(ps)
            if len(ps) < 2 or not (0.70 <= p < 0.80) or (mk, s, line) not in quote:
                continue
            if mk == "totals_alt" and s == "over":
                continue  # overs lose in two independent measurements (side-split findings); unders and underdog spreads only
            sm = sim.get(ev, {})
            if mk == "totals_alt":
                gap = None if "total" not in sm else (sm["total"] - line if s == "over" else line - sm["total"])
                pick = f"{s.title()} {line:g} total points, {g['away_team']} @ {g['home_team']}"
                why = "no sim line" if gap is None else f"our sim projects {sm['total']:.1f} total points, {abs(gap):.1f} points {'inside' if gap > 0 else 'outside'} this leg's side of the {line:g} line"
            else:
                team = g["home_team"] if s == "home" else g["away_team"]
                gap = None if "margin" not in sm else ((sm["margin"] if s == "home" else -sm["margin"]) + line)
                pick = f"{team} {line:+g} (alternate spread), {g['away_team']} @ {g['home_team']}"
                why = "no sim line" if gap is None else f"our sim has {team} {'winning' if (sm['margin'] if s == 'home' else -sm['margin']) >= 0 else 'losing'} by {abs(sm['margin']):.1f}, {abs(gap):.1f} points {'inside' if gap > 0 else 'outside'} this line"
            legs.append({"event_id": ev, "market": mk, "side": s, "line": line, "chance": round(p, 4), "books_for_chance": len(ps), "pick": pick, "reason": why, "sim_gap": gap,
                         "tip": g["commence_time"], "quotes": {b: {"price": q[0], "age_min": round((now - datetime.fromisoformat(q[1].replace("Z", "+00:00"))).total_seconds() / 60)} for b, q in quote[(mk, s, line)].items()}})
    for l in legs:
        l["vig"] = round(1 / max(dec(q["price"]) for q in l["quotes"].values()) - l["chance"], 4)
    out = []
    for rule, keyf in (("highest called chance", lambda x: (-x["chance"], x["tip"])), ("smallest vig (forward test, new rule)", lambda x: (x["vig"], x["tip"]))):
        best: dict[str, dict] = {}
        for l in sorted(legs, key=keyf):
            best.setdefault(l["event_id"], l)
        ordered = sorted(best.values(), key=keyf)
        for n in (2, 3):
            pick = ordered[:n]
            if len(pick) < n:
                continue
            chance = 1.0
            for l in pick:
                chance *= l["chance"]
            tick = {"kind": "alt_ticket", "rule": rule, "n_legs": n, "legs": pick, "ticket_chance": round(chance, 4), "fair_american": m.decimal_to_american_str(1 / chance), "logged_at": now.isoformat(), "unproven": True, "by_book": {}}
            for b in ("draftkings", "fanatics"):
                if all(b in l["quotes"] for l in pick):
                    d = 1.0
                    for l in pick:
                        d *= dec(l["quotes"][b]["price"])
                    tick["by_book"][b] = {"decimal": round(d, 3), "american": m.decimal_to_american_str(d), "min_boost_pct": round(max(0.0, (1 / chance - 1) / (d - 1) - 1) * 100, 1), "pays_less_than_fair": d < 1 / chance,
                                          "return_at_called_chance_pct": {str(bst): round((chance * (1 + (d - 1) * (1 + bst)) - 1) * 100, 1) for bst in (0, 0.25, 0.5)}}
            d = 1.0
            for l in pick:
                d *= max(dec(q["price"]) for q in l["quotes"].values())
            tick["best_of_each"] = {"decimal": round(d, 3), "american": m.decimal_to_american_str(d), "min_boost_pct": round(max(0.0, (1 / chance - 1) / (d - 1) - 1) * 100, 1),
                                    "return_at_called_chance_pct": {str(bst): round((chance * (1 + (d - 1) * (1 + bst)) - 1) * 100, 1) for bst in (0, 0.25, 0.5)}}
            out.append(tick)
    Path(out_path).write_text("".join(json.dumps(t, separators=(",", ":")) + "\n" for t in out))
    for t in out:
        print(f"\n[{t['rule']}] {t['n_legs']}-LEG ticket: chance {t['ticket_chance']:.1%}, fair {t['fair_american']}")
        for l in t["legs"]:
            print(f"  {l['pick']} chance {l['chance']:.0%} vig {l['vig']:.1%} ({l['books_for_chance']} books) tip {l['tip']} quotes {l['quotes']} | {l['reason']}")
        print("  by book:", t["by_book"], "best of each:", t["best_of_each"])


if __name__ == "__main__":
    main(*sys.argv[1:5])
