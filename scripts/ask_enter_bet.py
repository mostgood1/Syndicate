"""Enter ONE bet the person placed into Ask's own ledger (`<data root>/ask_ledger.json`), once: the same row the chat would write (id `ask:<ref>`, `ask_bets.ticket_ref`), so typing the
same bet later in the chat updates this row instead of adding a second one. Record only, betting change: no.

    SYNDICATE_DATA_ROOT=<root> python scripts/ask_enter_bet.py --home "Dallas Cowboys" --away "Jacksonville Jaguars" --date 2026-12-27 --price 381 --stake 100 --boosted \\
        --leg "Trevor Lawrence|JAX|pass_td|over|1.5" --leg "George Pickens|DAL|rec|under|5.5" --leg "Ryan Flournoy|DAL|rec|over|2.5"

Prints the row it wrote and how many Ask rows the file holds. `--dry-run` prints what it would write and writes nothing.
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--home", required=True)
    ap.add_argument("--away", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--price", required=True, type=int)
    ap.add_argument("--stake", required=True, type=float)
    ap.add_argument("--boosted", action="store_true")
    ap.add_argument("--leg", action="append", required=True, help='"Player|TEAM|stat|side|line"')
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from syndicate.features.scenario import ask_log_nfl as ALN
    from syndicate.features.shared import ask_bets as AB

    game = {"home": a.home, "away": a.away}
    legs = []
    for s in a.leg:
        player, team, stat, side, line = s.split("|")
        legs.append({"kind": "player", "player": player, "team": team, "stat": stat, "side": side, "line": float(line)})
    ref = AB.ticket_ref(game, legs, a.price)
    recs = [ALN.leg_record(l, game, a.date) for l in legs]
    sel = " + ".join(x["label"] for x in recs)
    print(f"ref {ref}: {sel} at {a.price:+d}{' boosted' if a.boosted else ''}, ${a.stake:g} on {a.away} @ {a.home} ({a.date})", flush=True)
    if a.dry_run:
        print("dry run: nothing written", flush=True)
        return 0
    AB.record_placed_ask(sport="nfl", market="parlay" if len(legs) > 1 else "straight", selection=sel, price=a.price, stake=a.stake, book="other", ref=ref, game_date=a.date,
                         boosted=a.boosted, legs=recs if len(legs) > 1 else None, extra=None if len(legs) > 1 else {"leg": recs[0], "home": a.home, "away": a.away})
    from syndicate.features import prediction_ledger as pl
    rows = [r for r in pl.load_all_predictions(ledger_path=AB.ask_ledger_path()) if str(r.get("id", "")).startswith("ask:")]
    mine = next((r for r in rows if r.get("id") == "ask:" + ref), None)
    print(json.dumps({"written": bool(mine), "id": "ask:" + ref, "stake": (mine or {}).get("stake"), "odds": (mine or {}).get("odds"), "ask_rows_in_file": len(rows)}), flush=True)
    return 0 if mine else 1


if __name__ == "__main__":
    sys.exit(main())
