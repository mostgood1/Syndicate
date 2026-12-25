"""Read-only. "Data-led" test tickets, written as a rule BEFORE the run (2026-12-25, coordinator brief):
 legs  : main-line player props from the fleet's latest quote state (fresh prices, each book's newest quote), 2+ books with both sides, DraftKings or
         Fanatics quoting that side; chance range 0.50-0.88 on the planning chance; not on either ESPN injury list in any status; one leg per player.
 ours  : the cheat sheet's own data chance for that leg (NBA: our_chance_nba_prop = last-10 hit rate, projection, record vs the opponent; NFL: the sheet's
         p_model). A leg with no such number is skipped.
 plan  : planning chance = market + w * (ours - market), w = what the closed tests support: NBA 0.10 (injury model 0.13 [-0.06,0.31], clean 0.06),
         NFL 0.06 [-0.11,0.24]. Both intervals include 0, so the planning chance stays close to the market on purpose.
 pick  : legs where ours > market by >= 0.01 and the planning chance >= 0.50; per game the 3 highest planning chances (NFL: one quarterback + teammate OVER stack
         first where it fits); ticket chance by combined() (the stack uses the measured correlation).
 keep  : only if the leg prices at one book multiplied reach the payout needed at the ticket's planning chance (decimal >= 1/chance). Else DROPPED, and logged as such.
Usage: SYNDICATE_DATA_ROOT=<dir> python most_likely_data_tickets.py <date> <inj_dir> <quotes_dir> <out.jsonl>"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from most_likely_test_tickets import inj_names  # noqa: E402
from syndicate.features.shared import most_likely as m  # noqa: E402

W = {"nba": 0.10, "nfl": 0.06}
DK_FAN = ("draftkings", "fanatics")
GAP = 0.01  # second run for the stack example only: python ... --stack-example (gap off, quarterback stack only)


def dec(price: float) -> float:
    return 1 + price / 100 if price > 0 else 1 + 100 / -price


def over_share(over: float, under: float) -> float:
    a, b = 1 / dec(over), 1 / dec(under)
    return a / (a + b)


def fresh_props(sport: str, qdir: Path, now: datetime) -> dict:
    d = json.loads((qdir / f"{sport}_state.json").read_text())
    by: dict[tuple, dict] = {}
    for k, v in d.items():
        p = k.split("|")
        if len(p) < 9 or p[1] != "prop" or p[6] not in ("over", "under") or not p[7] or v[1] is None:
            continue
        line = v[0] if v[0] is not None else (float(p[8]) if p[8] not in ("", "nan") else None)
        if line is None:
            continue
        by.setdefault((p[2], p[5], m._player_key(p[7]), float(line)), {}).setdefault(p[3], {})[p[6]] = (float(v[1]), v[2])
    return by


def reason(row: dict, side: str, line: float, sport: str) -> str:
    vals = ((row.get("check") or {}).get("form10") or {}).get("values") or []
    bits = []
    if row.get("projected") is not None:
        bits.append(f"we project {float(row['projected']):.1f} against the {line:g} line")
    if len(vals) >= 5:
        k = sum(1 for v in vals if (v > line if side == "over" else v < line))
        bits.append(f"{k} of his last {len(vals)} games went {side}")
    vo = row.get("vs_opponent") or {}
    if (vo.get("games") or 0) >= 2 and vo.get("same_line"):
        h = vo["hits"] if side == "over" else vo["games"] - vo["hits"]
        bits.append(f"{h} of {vo['games']} against this opponent")
    return "; ".join(bits) or "no reason beyond our chance"


def main(day: str, inj_dir: str, qdir: str, out_path: str) -> None:
    now = datetime.now(timezone.utc)
    root = Path(inj_dir).parent
    out = []
    for sport in ("nba", "nfl"):
        inj = inj_names(Path(inj_dir) / f"inj_{sport}.json")
        sheet = json.loads((root / "cheatsheets" / sport / f"{day}.json").read_text())
        games = {g["event_id"]: g for g in sheet["games"]}
        rows = {}
        for r in [x for x in sheet["rows"] if x.get("line") is not None]:
            rows[(r["event_id"], m._player_key(r["player"]), str(r["market"]), float(r["line"]), str(r["side"]).lower())] = r
        props = fresh_props(sport, Path(qdir), now)
        cands = []
        for (ev, market, pk, line), books in props.items():
            if ev not in games or games[ev]["commence_time"] <= now.isoformat() or pk in inj:
                continue
            two = {b: x for b, x in books.items() if "over" in x and "under" in x}
            if len(two) < 2:
                continue
            for side in ("over", "under"):
                pm = sum(over_share(x["over"][0], x["under"][0]) if side == "over" else 1 - over_share(x["over"][0], x["under"][0]) for x in two.values()) / len(two)
                quote = [(b, books[b][side]) for b in DK_FAN if b in books and side in books[b]]
                row = rows.get((ev, pk, market, line, side))
                if not quote or row is None:
                    continue
                ours = m.our_chance_nba_prop(row, side, line) if sport == "nba" else (row.get("check") or {}).get("p_model")
                fallback = ours is None
                if ours is None and sport == "nfl" and row.get("projected") is not None:
                    # fallback (untested number, same small weight): normal chance from our projection and the spread of his last 10
                    vals = ((row.get("check") or {}).get("form10") or {}).get("values") or []
                    if len(vals) >= 5:
                        mu = sum(vals) / len(vals)
                        sd = max(1.0, (sum((v - mu) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5)
                        z = (float(row["projected"]) - line) / sd
                        ours = m._phi(z) if side == "over" else 1 - m._phi(z)
                if ours is None:
                    continue
                # Fallback checked on 9,971 past NFL sheet rows (33 dates): weight -0.06 [-0.21,+0.10], says 80%+ -> hit 53.6% vs market 57%. Weight 0.
                plan = pm if (fallback and sport == "nfl") else pm + W[sport] * (ours - pm)
                b, (price, ts) = max(quote, key=lambda q: dec(q[1][0]))
                age = (now - datetime.fromisoformat(ts)).total_seconds() / 60
                if not (0.50 <= plan <= 0.88) or ours - pm < GAP or age > 90:
                    continue
                label = {"draftkings": "DraftKings", "fanatics": "Fanatics"}[b]
                cands.append({"sport": sport, "event_id": ev, "player": row["player"], "team": row.get("team"), "market": market, "side": side, "line": line,
                              "pick": f"{row['player']} {side} {line:g} {market.replace('player_', '').replace('_', ' ')}", "p": round(pm, 4), "p_market": round(pm, 4),
                              "ours": round(float(ours), 4), "our_p": round(plan, 4), "dk_fanatics": {"book": b, "label": label, "price": price, "break_even": round(1 / dec(price), 4),
                              "age_seconds": age * 60}, "reason": reason(row, side, line, sport), "commence_time": games[ev]["commence_time"],
                              "matchup": games[ev]["matchup"]})
        by: dict[str, list] = {}
        for c in cands:
            by.setdefault(c["event_id"], []).append(c)
        for ev, g in games.items():
            ps = sorted(by.get(ev, []), key=lambda x: -x["our_p"])
            chosen: list = []
            if sport == "nfl":
                for a in ps:
                    for b in ps:
                        if a is not b and a["side"] == b["side"] == "over" and a["player"] != b["player"] and m.qb_stacks([a, b]):
                            chosen = [a, b]
                            break
                    if chosen:
                        break
            for p in ps:
                if len(chosen) == 3:
                    break
                if p not in chosen and not any(m._conflicts(p, x) for x in chosen):
                    chosen.append(p)
            if GAP < 0 and not (chosen and chosen[0].get("sport") == "nfl" and m.qb_stacks(chosen[:2])):
                continue
            if len(chosen) < 2:
                out.append({"sport": sport, "event_id": ev, "matchup": g["matchup"], "pass": True, "why": f"only {len(chosen)} legs where our data leads and the planning chance is 50-88%"})
                continue
            c = m.combined(chosen)
            need = 1 / c["chance"]
            got = 1.0
            for p in chosen:
                got *= dec(p["dk_fanatics"]["price"])
            rec = {"sport": sport, "event_id": ev, "matchup": g["matchup"], "tip": g["commence_time"], "set": "data-led", "unproven": True, "logged_at": now.isoformat(),
                   "ticket_chance": c["chance"], "market_chance": c["market_chance"], "stacks": c["stacks"], "need_american": m.decimal_to_american_str(need),
                   "got_american": m.decimal_to_american_str(got), "payout_ok": got >= need, "legs": [{k: p[k] for k in ("pick", "player", "team", "market", "side", "line", "p_market", "ours", "our_p", "reason", "commence_time", "matchup", "event_id", "sport")} | {"book": p["dk_fanatics"]["label"], "price": p["dk_fanatics"]["price"], "price_age_min": round(p["dk_fanatics"]["age_seconds"] / 60), "worst_price": m.decimal_to_american_str(1 / p["our_p"])} for p in chosen]}
            out.append(rec)
    Path(out_path).write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in out))
    for r in out:
        if r.get("pass"):
            print("NO TICKET", r["sport"], r["matchup"], "-", r["why"])
            continue
        print(f"\n{'KEEP' if r['payout_ok'] else 'DROP (leg prices pay less than needed)'} {r['sport'].upper()} {r['matchup']} tip {r['tip']}: planning chance {r['ticket_chance']:.1%} "
              f"(market {r['market_chance']:.1%}); need {r['need_american']}, legs multiply to {r['got_american']}")
        for l in r["legs"]:
            print(f"  {l['pick']:<44} market {l['p_market']:.0%} ours {l['ours']:.0%} plan {l['our_p']:.0%} {l['book']} {l['price']} ({l['price_age_min']}m) worst {l['worst_price']} | {l['reason']}")
        for s in r["stacks"]:
            print("  STACK joint", s["joint"], "vs", s["if_independent"])


if __name__ == "__main__":
    if len(sys.argv) > 5 and sys.argv[5] == "--stack-example":
        GAP = -1.0
    main(*sys.argv[1:5])
