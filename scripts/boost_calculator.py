"""Profit-boost calculator (read-only; display and planning only, places nothing).
Given the boost terms, it searches fresh prices at ONE book for the ticket with the best expected gain at the CALLED chance (the no-vig consensus of
DraftKings, Fanatics, FanDuel and BetMGM, both sides at the same line, 2+ books), and returns the best and the runner-up for each leg count.
A profit boost multiplies the PROFIT on a win: payout profit = (decimal - 1) * (1 + boost). EV per $1 = chance * (1 + (decimal - 1) * (1 + boost)) - 1.
Terms (all optional but book): --book draftkings|fanatics --boost 0.30 --sports nba,nfl --events id1,id2 --after ISO --before ISO --min-leg -250 (american, shortest price
allowed per leg: price must be >= this) --min-total 200 (american, whole ticket before boost) --legs 2-4
--same-game allow|forbid|require --max-bet 25 --markets spreads,totals,h2h,props --max-pool 45
Usage: python boost_calculator.py <quotes_dir> <sheets_dir> <inj_dir> [options]; quotes_dir holds nba_state.json / nfl_state.json (copy of the fleet's
book_quotes/<date>.state.json), sheets_dir holds cheatsheets/<sport>/<date>.json (for game names and tips), inj_dir holds inj_<sport>.json (ESPN)."""
from __future__ import annotations

import argparse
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


def sq(name: str) -> str:
    return re.sub("[^a-z]", "", str(name).lower())


def load_legs(a, now: datetime) -> list[dict]:
    legs: list[dict] = []
    qd, sd, idir = Path(a.quotes_dir), Path(a.sheets_dir), Path(a.inj_dir)
    for sport in a.sports.split(","):
        sf = qd / f"{sport}_state.json"
        shf = sorted((sd / "cheatsheets" / sport).glob("*.json"))
        if not sf.exists() or not shf:
            continue
        sheet = json.loads(shf[-1].read_text())
        games = {g["event_id"]: g for g in sheet["games"]}
        inj = {sq(k) for k in inj_names(idir / f"inj_{sport}.json")} if (idir / f"inj_{sport}.json").exists() else set()
        st = json.loads(sf.read_text())
        conf: dict[tuple, str] = {}  # last pull that confirmed each (book, event): the quote log only writes CHANGES, so "last changed" is not "last seen"
        hb = qd / f"{sport}_heartbeat.jsonl"
        if hb.exists():
            for line in hb.read_text().splitlines():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                for b in r.get("books", []):
                    for e in r.get("events", []):
                        conf[(b, e)] = max(conf.get((b, e), ""), r["captured_at"])
        newest_batch = max((c for (b, _e), c in conf.items() if b == a.book), default="")
        by: dict[tuple, dict] = {}
        for k, v in st.items():
            p = k.split("|")
            if len(p) < 9 or p[3] not in BOOKS or p[4] != "full" or v[1] is None or p[2] not in games:
                continue
            g = games[p[2]]
            if g["commence_time"] <= now.isoformat() or (a.after and g["commence_time"] < a.after) or (a.before and g["commence_time"] > a.before) or (a.events and p[2] not in a.events):
                continue
            kind, mk = p[1], p[5]
            if kind == "game":
                if mk not in ("h2h", "spreads", "totals", "spreads_alt", "totals_alt"):
                    continue
                grp = "h2h" if mk == "h2h" else "spreads" if mk.startswith("spreads") else "totals"
                if grp not in a.markets:
                    continue
                line = v[0] if v[0] is not None and v[0] == v[0] else (float(p[8]) if p[8] not in ("", "nan") else None)
                player = ""
            else:
                if "props" not in a.markets or p[6] not in ("over", "under") or not p[7] or sq(p[7]) in inj:
                    continue
                line = v[0] if v[0] is not None and v[0] == v[0] else (float(p[8]) if p[8] not in ("", "nan") else None)
                player = p[7]
                if line is None:
                    continue
            by.setdefault((p[2], kind, mk, player, p[3]), {})[(p[6], line)] = (float(v[1]), v[2])
        agg: dict[tuple, list] = {}
        quote: dict[tuple, tuple] = {}
        for (ev, kind, mk, player, book), sel in by.items():
            for (s, line), (price, ts) in sel.items():
                opp = {"home": "away", "away": "home", "over": "under", "under": "over", "yes": None, "no": None}.get(s)
                if opp is None:
                    continue
                oline = line if (mk.startswith("totals") or mk == "h2h" or kind == "prop") else (-line if line is not None else None)
                other = sel.get((opp, oline))
                if other is None:
                    continue
                key = (ev, kind, mk, player, s, line)
                agg.setdefault(key, []).append(two_way(price, other[0]))
                if book == a.book:
                    quote[key] = (price, ts)
        for key, ps in agg.items():
            if len(ps) < 2 or key not in quote:
                continue
            if a.exclude_overs and key[2].startswith("totals") and key[4] == "over" and key[1] == "game":
                continue
            ev, kind, mk, player, s, line = key
            price, ts = quote[key]
            if dec(price) < dec(a.min_leg):
                continue
            chance = sum(ps) / len(ps)
            if chance < 0.5:
                continue
            g = games[ev]
            team = g["home_team"] if s == "home" else g["away_team"] if s == "away" else None
            if kind == "prop":
                label = f"{player} {s} {line:g} {mk.replace('player_', '').replace('_', ' ')}"
            elif mk.startswith("totals"):
                label = f"{s.title()} {line:g} total"
            elif mk == "h2h":
                label = f"{team} moneyline"
            else:
                label = f"{team} {line:+g}"
            changed = (now - datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 60
            seen = conf.get((a.book, ev))
            if a.confirmed_only and conf and (not seen or seen[:19] < newest_batch[:19]):
                continue
            age = (now - datetime.fromisoformat(seen.replace("Z", "+00:00"))).total_seconds() / 60 if seen else changed
            d = dec(price)
            vig = 1 / d - chance
            stale = bool(vig < -0.005 or age > 100 or changed > 1440)  # better than the consensus, not confirmed by any pull for 100+ minutes, or unchanged for a day (the line may be gone)
            legs.append({"sport": sport, "event_id": ev, "game": g["matchup"], "tip": g["commence_time"], "market": mk, "kind": kind, "player": player, "team": team, "side": s, "line": line,
                         "pick": label, "chance": round(chance, 4), "books_for_chance": len(ps), "price": price, "decimal": d, "vig": round(vig, 4), "age_min": round(age), "changed_min": round(changed), "stale_flag": stale,
                         "market_family": ("prop:" + sq(player) + mk) if kind == "prop" else ("game:" + ("tot" if mk.startswith("totals") else "spr" if mk.startswith("spreads") else "ml"))})
    return legs


def search(legs: list[dict], a) -> list[dict]:
    legs = [l for l in legs if not (a.skip_stale and l["stale_flag"])]
    legs.sort(key=lambda x: x["vig"])
    pool = legs[: a.max_pool]
    lo, hi = a.legs
    out = []
    boost = a.boost
    min_total = dec(a.min_total) if a.min_total is not None else 1.0
    for n in range(lo, hi + 1):
        best = []
        for combo in itertools.combinations(pool, n):
            fam = [(c["event_id"], c["market_family"]) for c in combo]
            if len(set(fam)) < n:
                continue  # same market family in one game repeats itself
            games = [c["event_id"] for c in combo]
            same = len(set(games)) < n
            if a.same_game == "forbid" and same:
                continue
            if a.same_game == "require" and not same:
                continue
            d = 1.0
            ch = 1.0
            for c in combo:
                d *= c["decimal"]
                ch *= c["chance"]
            if d < min_total:
                continue
            ev = ch * (1 + (d - 1) * (1 + boost)) - 1
            best.append((ev, combo, d, ch))
        best.sort(key=lambda x: -x[0])
        for ev, combo, d, ch in best[:2]:
            need_profit = (1 / ch - 1) / (1 + boost)  # profit multiple at which EV = 0
            worst_dec = 1 + need_profit
            out.append({"n_legs": n, "legs": [{k: c[k] for k in ("pick", "game", "tip", "chance", "price", "age_min", "vig", "stale_flag", "books_for_chance", "changed_min")} for c in combo],
                        "hit_chance": round(ch, 4), "decimal_before_boost": round(d, 3), "american_before_boost": m.decimal_to_american_str(d),
                        "boosted_decimal": round(1 + (d - 1) * (1 + boost), 3), "boosted_american": m.decimal_to_american_str(1 + (d - 1) * (1 + boost)),
                        "ev_per_dollar": round(ev, 4), "stake_profit_if_win_per_dollar": round((d - 1) * (1 + boost), 3),
                        "max_bet": a.max_bet, "expected_gain_at_max_bet": round(ev * a.max_bet, 2) if a.max_bet else None,
                        "worst_price_to_accept_before_boost": m.decimal_to_american_str(worst_dec), "same_game": len({c["event_id"] for c in combo}) < n,
                        "any_stale_leg": any(c["stale_flag"] for c in combo),
                        "note": "same-game legs are multiplied as independent (an estimate; a quarterback stack would help more)" if len({c["event_id"] for c in combo}) < n else None})
    out.sort(key=lambda r: -r["ev_per_dollar"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("quotes_dir"); ap.add_argument("sheets_dir"); ap.add_argument("inj_dir")
    ap.add_argument("--book", default="draftkings"); ap.add_argument("--boost", type=float, default=0.25)
    ap.add_argument("--sports", default="nba,nfl"); ap.add_argument("--events", default=""); ap.add_argument("--after", default=""); ap.add_argument("--before", default="")
    ap.add_argument("--min-leg", type=float, default=-1000.0); ap.add_argument("--min-total", type=float, default=None)
    ap.add_argument("--legs", default="2-3"); ap.add_argument("--same-game", default="forbid"); ap.add_argument("--max-bet", type=float, default=0.0)
    ap.add_argument("--markets", default="spreads,totals,h2h"); ap.add_argument("--max-pool", type=int, default=40); ap.add_argument("--skip-stale", action="store_true"); ap.add_argument("--confirmed-only", action="store_true", help="only prices confirmed by the newest pull of this book")
    ap.add_argument("--exclude-overs", action="store_true", help="leave out game-total overs (they lose in two measurements)"); ap.add_argument("--expiry", default=""); ap.add_argument("--out", default="")
    a = ap.parse_args()
    a.events = {e for e in a.events.split(",") if e}
    a.markets = set(a.markets.split(","))
    lo, _, hi = a.legs.partition("-")
    a.legs = (int(lo), int(hi or lo))
    now = datetime.now(timezone.utc)
    legs = load_legs(a, now)
    res = search(legs, a)
    print(f"book {a.book}, boost {a.boost:.0%}, {len(legs)} eligible legs (pool {min(len(legs), a.max_pool)} lowest-vig), expiry {a.expiry or 'n/a'}")
    for r in res:
        print(f"\n{r['n_legs']} legs: hit {r['hit_chance']:.1%}, {r['american_before_boost']} -> boosted {r['boosted_american']}, EV {r['ev_per_dollar']:+.1%} per $1, worst price to accept {r['worst_price_to_accept_before_boost']}{'  [STALE LEG]' if r['any_stale_leg'] else ''}")
        for l in r["legs"]:
            print(f"   {l['pick']} | {l['game']} | called {l['chance']:.0%} ({l['books_for_chance']} books), {a.book} {l['price']:.0f} (confirmed {l['age_min']}m ago, last changed {l['changed_min']}m ago), vig {l['vig']:+.1%}{' STALE?' if l['stale_flag'] else ''}")
    if a.out:
        Path(a.out).write_text(json.dumps({"terms": {k: (sorted(v) if isinstance(v, set) else v) for k, v in vars(a).items()}, "tickets": res, "built_at": now.isoformat()}, default=str))


if __name__ == "__main__":
    main()
