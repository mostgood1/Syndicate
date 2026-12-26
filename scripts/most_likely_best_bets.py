"""Read-only. "Most likely to be right" list for a slate (coordinator, Amyn: "at the end of the day we need to be CORRECT").
Rule, written before the run (2026-12-25): rank by planning chance, never by payout. Legs: main-line player props from the fleet's newest quote state, 3+ books
with both sides, DraftKings or Fanatics quoting the side; not on either ESPN injury list in ANY status; one leg per player. Planning chance = market no-vig
consensus + w * (ours - market), w = what the closed tests support (NBA 0.10 with the page's data chance; NFL receptions/yards fallback 0 after the 9,971-row past
check; NFL sheet model chance 0.06). Per game the best 4 legs by planning chance, any price. Each leg says "fair price" if the DK/Fanatics decimal price is at least
1/planning chance, else "pays less than fair". Two tickets: the 3 strongest legs from 3 different games, and the strongest same-game pair (NFL: quarterback stack
where the planning chance allows). All logged.
Usage: SYNDICATE_DATA_ROOT=<dir> python most_likely_best_bets.py <date> <inj_dir> <quotes_dir> <out.jsonl>"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from most_likely_data_tickets import dec, fresh_props, over_share, reason, W, DK_FAN  # noqa: E402
from most_likely_test_tickets import inj_names  # noqa: E402
from syndicate.features.shared import most_likely as m  # noqa: E402
from datetime import timezone  # noqa: E402
import re  # noqa: E402


def sq(name: str) -> str:
    return re.sub("[^a-z]", "", str(name).lower())


def leg_rows(sport: str, day: str, inj_dir: Path, qdir: Path, now: datetime) -> list[dict]:
    inj = {sq(k) for k in inj_names(inj_dir / f"inj_{sport}.json")}
    sheet = json.loads((inj_dir.parent / "cheatsheets" / sport / f"{day}.json").read_text())
    games = {g["event_id"]: g for g in sheet["games"]}
    rows = {(r["event_id"], sq(r["player"]), str(r["market"]), float(r["line"]), str(r["side"]).lower()): r for r in sheet["rows"] if r.get("line") is not None}
    out = []
    for (ev, market, pk, line), books in fresh_props(sport, qdir, now).items():
        pk = sq(pk)
        if ev not in games or games[ev]["commence_time"] <= now.isoformat() or pk in inj:
            continue
        two = {b: x for b, x in books.items() if "over" in x and "under" in x}
        if len(two) < 3:
            continue
        for side in ("over", "under"):
            pm = sum(over_share(x["over"][0], x["under"][0]) if side == "over" else 1 - over_share(x["over"][0], x["under"][0]) for x in two.values()) / len(two)
            quote = [(b, books[b][side]) for b in DK_FAN if b in books and side in books[b]]
            if not quote:
                continue
            row = rows.get((ev, pk, market, line, side))
            ours = None
            if row is not None:
                ours = m.our_chance_nba_prop(row, side, line) if sport == "nba" else (row.get("check") or {}).get("p_model")
            plan = pm + W[sport] * (ours - pm) if ours is not None else pm
            b, (price, ts) = max(quote, key=lambda q: dec(q[1][0]))
            name = row["player"] if row else pk.title()
            out.append({"sport": sport, "event_id": ev, "player": name, "team": (row or {}).get("team"), "market": market, "side": side, "line": line,
                        "pick": f"{name} {side} {line:g} {market.replace('player_', '').replace('_', ' ')}", "p": round(pm, 4), "p_market": round(pm, 4),
                        "ours": None if ours is None else round(float(ours), 4), "our_p": round(plan, 4), "books": len(two),
                        "reason": reason(row, side, line, sport) if row else f"no scouting row today; the chance is the {len(two)}-book consensus",
                        "book": {"draftkings": "DraftKings", "fanatics": "Fanatics"}[b], "price": price,
                        "price_age_min": round((now - datetime.fromisoformat(ts)).total_seconds() / 60), "fair": dec(price) >= 1 / plan,
                        "worst_price": m.decimal_to_american_str(1 / plan) if plan < 0.999 else "n/a", "commence_time": games[ev]["commence_time"], "matchup": games[ev]["matchup"],
                        "dk_fanatics": {"break_even": round(1 / dec(price), 4)}})
    return out


def main(day: str, inj_dir: str, qdir: str, out_path: str) -> None:
    now = datetime.now(timezone.utc)
    legs, tickets = [], []
    top_by_game: dict[str, list] = {}
    for sport in ("nba", "nfl"):
        ls = leg_rows(sport, day, Path(inj_dir), Path(qdir), now)
        by: dict[str, list] = {}
        for l in sorted(ls, key=lambda x: -x["our_p"]):
            if l["price_age_min"] > 90 or l["our_p"] > 0.985:
                continue
            by.setdefault(l["event_id"], [])
            if any(sq(x["player"]) == sq(l["player"]) for x in by[l["event_id"]]):
                continue
            if len(by[l["event_id"]]) < 4:
                by[l["event_id"]].append(l)
        for ev, g in by.items():
            top_by_game[f"{sport}|{ev}"] = g
            legs += g
    flat = sorted(legs, key=lambda x: -x["our_p"])
    cross, seen = [], set()
    for l in flat:
        if (l["sport"], l["event_id"]) in seen:
            continue
        seen.add((l["sport"], l["event_id"]))
        cross.append(l)
        if len(cross) == 3:
            break
    def tk(label, ls):
        c = m.combined(ls)
        got = 1.0
        for l in ls:
            got *= dec(l["price"])
        tickets.append({"kind": "ticket", "label": label, "ticket_chance": c["chance"], "market_chance": c["market_chance"], "stacks": c["stacks"], "fair_american": c["fair_price"],
                        "legs_multiply_to": m.decimal_to_american_str(got), "fair": got >= 1 / c["chance"], "logged_at": now.isoformat(), "unproven": True,
                        "legs": [{k: l[k] for k in ("pick", "sport", "event_id", "player", "market", "side", "line", "our_p", "p_market", "book", "price", "price_age_min", "matchup", "commence_time", "reason")} for l in ls]})
    if len(cross) == 3:
        tk("strongest 3 legs, three different games", cross)
    pairs = []
    for key, g in top_by_game.items():
        for i, a in enumerate(g):
            for b in g[i + 1:]:
                if not m._conflicts(a, b):
                    pairs.append((m.combined([a, b])["chance"], a, b))
    if pairs:
        _, a, b = max(pairs, key=lambda x: x[0])
        tk("strongest same-game pair", [a, b])
    stacks = []
    for key, g in top_by_game.items():
        if key.startswith("nfl"):
            for i, a in enumerate(g):
                for b in g[i + 1:]:
                    if m.qb_stacks([a, b]):
                        stacks.append((m.combined([a, b])["chance"], a, b))
    if stacks:
        _, a, b = max(stacks, key=lambda x: x[0])
        tk("quarterback stack", [a, b])
    with open(out_path, "w") as fh:
        for l in flat:
            fh.write(json.dumps({"kind": "leg", "logged_at": now.isoformat(), "unproven": True, **l}, separators=(",", ":")) + "\n")
        for t in tickets:
            fh.write(json.dumps(t, separators=(",", ":")) + "\n")
    cur = None
    for l in sorted(legs, key=lambda x: (x["commence_time"], x["matchup"], -x["our_p"])):
        if l["matchup"] != cur:
            cur = l["matchup"]
            print(f"\n{l['sport'].upper()} {cur} tip {l['commence_time']}")
        print(f"  {l['pick']:<46} chance {l['our_p']:.0%} (mkt {l['p_market']:.0%}) {l['book']} {l['price']} ({l['price_age_min']}m) {'FAIR' if l['fair'] else 'pays less than fair'} | {l['reason']}")
    for t in tickets:
        print(f"\nTICKET {t['label']}: chance {t['ticket_chance']:.1%}, legs multiply to {t['legs_multiply_to']} vs fair {t['fair_american']} -> {'fair' if t['fair'] else 'pays less than fair'}")
        for l in t["legs"]:
            print(f"   {l['pick']} ({l['our_p']:.0%}) {l['book']} {l['price']}")


if __name__ == "__main__":
    main(*sys.argv[1:5])
