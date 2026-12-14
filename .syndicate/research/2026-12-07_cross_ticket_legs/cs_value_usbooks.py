"""Replay: Value section with best price restricted to US-regulated books (read-only).
A row qualifies when the v4 Value rule holds at its best ALLOWED book: verdict not one-sided/suspect, sim backs it per
the section's rules (reuse the sheet's own value membership as the board-judged set), EV at best allowed >= 2 and <= 10."""
import json, glob, sys, collections
sys.path.insert(0, '/home/amyn/Syndicate')
from syndicate.features.shared import cheat_sheets as cs
root = sys.argv[1]
US = {"draftkings", "fanduel", "betmgm", "fanatics", "williamhill_us", "espnbet", "betrivers", "hardrockbet", "kalshi",
      "polymarket", "ballybet", "betparx", "fliff", "novig", "prophetx"}
for sport in ("nba", "nhl", "nfl", "ncaab", "ncaaf"):
    agg = collections.defaultdict(lambda: [0, 0.0, set(), 0])
    for f in sorted(glob.glob(f"{root}/cheatsheets/{sport}/2026-*.json")):
        if f.count('.') != 1: continue
        try: rec = json.load(open(f[:-5] + ".reconciled.json"))
        except Exception: continue
        d = json.load(open(f)); rows = d["rows"]; props = rec.get("props") or {}; rules = cs.sheet_rules(d)
        value = set(cs.sections(rows, rules=rules).get("value") or [])
        for i in sorted(cs.primary_lines(rows, rules=rules)):
            r = rows[i]; c = r.get("check") or {}
            if c.get("verdict") in ("one_sided_fair", "suspect_price"): continue
            p = c.get("p_market")
            g = props.get(cs.prop_result_key(r)) or {}
            if not isinstance(p, (int, float)) or g.get("y") is None: continue
            allowed = {b: pr for b, pr in (r.get("book_prices") or {}).items() if b in US}
            arms = {}
            if i in value:
                arms["today (best of all books)"] = c.get("price")
                if c.get("book") in US: arms["today, priced at a US book"] = c.get("price")
            if allowed:
                b = max(allowed, key=lambda k: cs.decimal_odds(allowed[k]) or 0)
                ev = cs.ev_pct(p, allowed[b], cs.taker_fee(r, b, allowed[b]))
                # same board judgement the section uses, applied at the US price
                judged = cs.board_judgement(r)
                if ev is not None and cs.VALUE_EV_PCT <= ev <= cs.SUSPECT_EV_PCT and (rules < 4 or judged is None or judged[0]) \
                        and (rules < 2 or cs.sim_backs(r)):
                    arms["US books only (proposed)"] = allowed[b]
            for arm, price in arms.items():
                res = cs.result_for(price, g)
                if not res or res.get("units") is None: continue
                a = agg[arm]; a[0] += 1; a[1] += res["units"]; a[2].add(d["date"]); a[3] += res["units"] > 0
    print(sport)
    for arm in ("today (best of all books)", "today, priced at a US book", "US books only (proposed)"):
        n, u, days, w = agg[arm]
        if n: print(f"  {arm:28s} n={n:4d} days={len(days):3d} won {100*w/n:5.1f}% ROI {100*u/n:+6.1f}%")
