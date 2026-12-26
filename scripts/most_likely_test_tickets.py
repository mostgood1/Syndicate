"""Read-only: one unproven test ticket per game from the newest cheat-sheet files (copied from the fleet) and fresh ESPN injury lists.
Rule (written before the run): per game keep legs with a DraftKings/Fanatics price, chance 0.60-0.88, main line, not on either injury list in ANY status
(questionable, doubtful, day-to-day, out, probable all excluded), one leg per player; take the 3 highest-chance legs (NFL: a quarterback + teammate OVER stack
first if one fits); pass on a game with fewer than 3 such legs. Prices are as old as the sheet build and are shown with that age.
Usage: SYNDICATE_DATA_ROOT=<dir with cheatsheets/ and nba_source/data/raw/injuries.csv> python most_likely_test_tickets.py <date> <inj_dir> <out.jsonl>"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.shared import most_likely as m  # noqa: E402


def inj_names(path: Path) -> dict[str, str]:
    out = {}
    for t in json.loads(path.read_text())["injuries"]:
        for i in t["injuries"]:
            st = str(i.get("status") or "")
            if st and st.lower() not in ("active",):
                out[m._player_key(i["athlete"]["displayName"])] = st
    return out


def main(day: str, inj_dir: str, out_path: str) -> None:
    now = datetime.now(timezone.utc)
    res = []
    for sport in ("nba", "nfl"):
        inj = inj_names(Path(inj_dir) / f"inj_{sport}.json")
        r = m.most_likely(sports=[sport], dates=[day], min_prob=0.60, max_prob=0.88, limit=3000)
        picks = [p for p in r["picks"] if p.get("player") and (p.get("dk_fanatics") or {}).get("price") is not None
                 and not p.get("injury") and m._player_key(p["player"]) not in inj and p["commence_time"] > now.isoformat()]
        by: dict[str, list] = {}
        for p in picks:
            by.setdefault(p["event_id"], []).append(p)
        games = {g["event_id"]: g for g in r["games"]}
        for ev, ps in by.items():
            ps.sort(key=lambda x: -x["p"])
            chosen: list = []
            if sport == "nfl":
                for a in ps:
                    for b in ps:
                        if a is b or a["side"] != "over" or b["side"] != "over" or a.get("team") != b.get("team") or a["player"] == b["player"]:
                            continue
                        if m.qb_stacks([a, b]):
                            chosen = [a, b]
                            break
                    if chosen:
                        break
            for p in ps:
                if len(chosen) == 3:
                    break
                if p in chosen or any(m._conflicts(p, x) for x in chosen):
                    continue
                chosen.append(p)
            if len(chosen) < 3:
                res.append({"event_id": ev, "sport": sport, "matchup": games.get(ev, {}).get("matchup"), "pass": True, "why": f"only {len(chosen)} clean priced legs"})
                continue
            c = m.combined(chosen)
            legs = [{"pick": p["pick"], "team": p.get("team"), "our_chance": p["our_p"], "market_chance": p["p_market"], "data_chance": p.get("data_p"),
                     "book": p["dk_fanatics"]["label"], "price": p["dk_fanatics"]["price"], "price_age_min": round(p["dk_fanatics"]["age_seconds"] / 60),
                     "worst_price": m.decimal_to_american_str(1 / p["our_p"]), "market": p["market"], "side": p["side"], "line": p["line"], "player": p["player"],
                     "sport": sport, "event_id": ev, "commence_time": p["commence_time"], "matchup": p["matchup"]} for p in chosen]
            res.append({"event_id": ev, "sport": sport, "matchup": games.get(ev, {}).get("matchup") or chosen[0]["matchup"], "tip": chosen[0]["commence_time"],
                        "legs": legs, "ticket_chance": c["chance"], "market_chance": c["market_chance"], "min_american": c["fair_price"],
                        "stacks": c["stacks"], "unproven": True, "logged_at": now.isoformat(), "same_game": True,
                        "price_note": "prices are from the sheet build; recheck at the book"})
    # Extra, labelled: the best 2-leg quarterback stack per NFL game (both over, chance 0.5-0.88, same clean filters).
    r = m.most_likely(sports=["nfl"], dates=[day], min_prob=0.50, max_prob=0.88, limit=3000)
    inj = inj_names(Path(inj_dir) / "inj_nfl.json")
    ok = [p for p in r["picks"] if p.get("player") and p["side"] == "over" and (p.get("dk_fanatics") or {}).get("price") is not None
          and m._player_key(p["player"]) not in inj and p["commence_time"] > now.isoformat()]
    best: dict[str, tuple] = {}
    for i, a in enumerate(ok):
        for b in ok[i + 1:]:
            if a["event_id"] == b["event_id"] and m.qb_stacks([a, b]):
                c = m.combined([a, b])
                if c["chance"] > best.get(a["event_id"], (0,))[0]:
                    best[a["event_id"]] = (c["chance"], a, b, c)
    for ev, (_, a, b, c) in best.items():
        legs = [{"pick": p["pick"], "team": p.get("team"), "our_chance": p["our_p"], "market_chance": p["p_market"], "book": p["dk_fanatics"]["label"],
                 "price": p["dk_fanatics"]["price"], "price_age_min": round(p["dk_fanatics"]["age_seconds"] / 60),
                 "worst_price": m.decimal_to_american_str(1 / p["our_p"]), "market": p["market"], "side": p["side"], "line": p["line"], "player": p["player"],
                 "sport": "nfl", "event_id": ev, "commence_time": p["commence_time"], "matchup": p["matchup"]} for p in (a, b)]
        res.append({"event_id": ev, "sport": "nfl", "matchup": a["matchup"], "tip": a["commence_time"], "legs": legs, "ticket_chance": c["chance"],
                    "market_chance": c["market_chance"], "min_american": c["fair_price"], "stacks": c["stacks"], "unproven": True, "label": "QB stack (extra)",
                    "logged_at": now.isoformat(), "same_game": True, "price_note": "prices are from the sheet build; recheck at the book"})
    with open(out_path, "w") as fh:
        for t in res:
            fh.write(json.dumps(t, separators=(",", ":")) + "\n")
    for t in res:
        if t.get("pass"):
            print("PASS", t["sport"], t["matchup"], t["why"])
            continue
        print(f"\n{t['sport'].upper()} {t['matchup']} tip {t['tip']}  ticket chance {t['ticket_chance']:.1%} (market {t['market_chance']:.1%}) take no worse than {t['min_american']}")
        for l in t["legs"]:
            print(f"  {l['pick']:<46} ours {l['our_chance']:.0%} mkt {l['market_chance']:.0%} {l['book']} {l['price']} ({l['price_age_min']}m old) worst {l['worst_price']}")
        for s in t["stacks"]:
            print("  STACK:", " + ".join(s["legs"]), "joint", s["joint"], "vs", s["if_independent"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
