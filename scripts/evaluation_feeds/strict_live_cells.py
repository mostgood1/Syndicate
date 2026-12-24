"""Nightly STRICT live-cell read for the shared cell grade (lane `product-optimization-program`, evaluation owner,
2026-12-08; coordinator 06:10Z from the NHL owner: a live cell reaches PROVEN_BEATS only on a strict read).

STRICT = drop every ledger row whose game state is newer than its quote (`live_state_as_of` > `quote_updated_at`):
the model saw a score the quote had not, which no bettor can take (`scripts/nhl_live_cell_grade.py --strict`, the
NHL owner's method, re-implemented here memory-light for a supervisor job).

Reads `<data root>/<sport>_source/data/live_gameline_ledger/*.jsonl` (full-game live h2h / spreads / totals, quote
<= 120 s, one row per game x market x line x score) and finals from the fleet's `/api/board/game-chips`. Brier gap
= model minus market per row (negative = the sim beat the market); 95% CI from a game bootstrap (1000, seed 7); LODO =
the worst leave-one-date-out mean. PASS = CI upper < 0 AND LODO < 0 AND >= 60 games AND >= 5 dates (the NHL
owner's registered bar).

Spreads: the ledger's `line` is the AWAY-frame line, so home covers when H - A > L (fixed 2026-12-08, findings §22a).

Writes `<data root>/evaluation/cell_grades/strict_live_cells.json`:
    cells       "sport|market|full|live" -> {pass, brier_diff, ci95, lodo, games, dates, rows, as_of, source}
    rail_rules  rule id (intelligence.html LIVE_RAIL_SIM_RULES / PROBATION) -> the same plus cell_key
Read-only; renices itself to 19. Betting change: no.

    python scripts/evaluation_feeds/strict_live_cells.py [--days 28] [--data-root DIR] [--out PATH]
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import os
import random
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SPORTS = ("nba", "ncaab", "wncaab", "ncaaf", "nfl", "nhl")
MARKETS = ("totals", "spreads", "h2h")
MAX_QUOTE_AGE = 120.0
PASS_MIN_GAMES, PASS_MIN_DATES, REPORT_MIN_GAMES = 60, 5, 20
BASE = "http://127.0.0.1:10000"

# The rail's green and probation rules (intelligence.html, 12-04 GREEN LIST v1), as row filters on the strict rows.
RAIL_RULES = {
    "G1_ncaab_totals_first": ("ncaab", "totals", lambda o: o["gap"] >= 10 and o["first"] and o["qa"] <= 30),
    "G1_ncaab_totals_repeat": ("ncaab", "totals",
                               lambda o: o["gap"] >= 10 and not o["first"] and o["per"] >= 2 and o["qa"] <= 30),
    "G5_ncaaf_totals_any": ("ncaaf", "totals", lambda o: o["gap"] >= 10 and o["qa"] <= 30),
    "Y_ncaab_totals_q120": ("ncaab", "totals", lambda o: o["gap"] >= 10 and 30 < o["qa"] <= 120),
    "Y_wncaab_totals": ("wncaab", "totals", lambda o: o["gap"] >= 10 and o["qa"] <= 30),
    "Y_nhl_h2h": ("nhl", "h2h", lambda o: o["gap"] >= 10 and o["qa"] <= 120),
}


def norm(s) -> str:
    return "".join(c for c in str(s or "").lower() if c.isalnum())


def _utc(value):
    """An ISO time as an aware UTC datetime, or None. The ledgers mix "2026-12-08T00:02:56+00:00" (state) with
    "2026-12-08 00:03:16+00:00" (college quotes): compared as STRINGS, 'T' > ' ' made every same-day college row look
    stale (found 2026-12-08, lane product-optimization-program)."""
    import datetime as _dt
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = _dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=_dt.timezone.utc)


def strict_ok(r) -> bool:
    sa, qu = _utc(r.get("live_state_as_of")), _utc(r.get("quote_updated_at"))
    return bool(sa is not None and qu is not None and sa <= qu)


def spread_home_covers(home: float, away: float, line) -> float | None:
    if line is None:
        return None
    margin = float(home) - float(away)
    if margin == float(line):
        return None
    return 1.0 if margin > float(line) else 0.0


def outcome(market: str, home: float, away: float, line) -> float | None:
    if market == "totals":
        if line is None or home + away == float(line):
            return None
        return 1.0 if home + away > float(line) else 0.0
    if market == "spreads":
        return spread_home_covers(home, away, line)
    if home == away:
        return None
    return 1.0 if home > away else 0.0


def _token() -> str:
    tok = str(os.environ.get("ADMIN_TOKEN") or "").strip()
    if tok:
        return tok
    sys.path.insert(0, str(REPO / ".claude" / "skills" / "daily-accuracy"))
    import driver  # noqa: E402
    return driver._admin_token(BASE)


def fetch_finals(sport: str, start: dt.date, end: dt.date, token: str) -> dict:
    import urllib.request
    fin: dict = {}
    d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        req = urllib.request.Request(f"{BASE}/api/board/game-chips?date={d}&sport={sport}",
                                     headers={"X-Admin-Token": token, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                j = json.loads(resp.read())
            chips = j.get("chips") if isinstance(j, dict) else j
        except Exception:  # noqa: BLE001 - a missing day only loses its games
            chips = None
        for c in chips or []:
            try:
                fin.setdefault(str(d), []).append((norm(c["home"].get("name")), norm(c["away"].get("name")),
                                                   float(c["home"]["score"]), float(c["away"]["score"])))
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        d += dt.timedelta(days=1)
    return fin


def name_match(a: str, b: str) -> bool:
    """Same team under different spellings. The ledger carries the odds feed's full name ("Utah Utes"), the board
    chip often the school alone ("Utah"): the old first-7-characters test failed whenever the shorter name was under
    7 characters, so a name like "Utah" never matched "Utah Utes". Found 2026-12-24 (evaluation owner): the NCAAF
    cell held 41 games where ESPN finals cover about 90. Containment needs 4+ characters on the shorter side, and
    `final_for` still requires BOTH teams and refuses an ambiguous result."""
    if not a or not b:
        return False
    if a == b or a[:7] == b[:7]:
        return True
    short, long_ = sorted((a, b), key=len)
    return len(short) >= 4 and long_.startswith(short)


LOOSE_ENV = "SYNDICATE_STRICT_FINALS_LOOSE_MATCH"


def loose_match_on() -> bool:
    """DEFAULT OFF. Loose matching roughly doubles the NCAAF games the cells grade, which flips cells to a strict PASS
    (replayed 2026-12-24: NCAAF G5 and NCAAF totals both pass with the full games). The cells feed the shared grade
    (SHADOW today) that the rail tier and Bet slip read when a surface goes ON, so turning this on is a betting
    change and waits for a window (todo list for 01-05)."""
    return str(os.environ.get(LOOSE_ENV) or "").strip().lower() in {"1", "true", "on", "yes"}


def final_for(fin, d, home, away, loose: bool | None = None):
    loose = loose_match_on() if loose is None else loose
    hn, an = norm(home), norm(away)
    day = dt.date.fromisoformat(d)
    best: dict = {}
    for dd in (d, str(day + dt.timedelta(days=1)), str(day - dt.timedelta(days=1))):
        for h, a, hs, as_ in fin.get(dd, []):
            if (name_match(h, hn) and name_match(a, an)) if loose else (h[:7] == hn[:7] and a[:7] == an[:7]):
                # the longer the shared name, the better the match: "miamioh" beats "miami" for "miamiohredhawks"
                score = min(len(h), len(hn)) + min(len(a), len(an)) + (1000 if (h == hn and a == an) else 0)
                best.setdefault(score, set()).add((hs, as_))
    if not best:
        return None
    top = best[max(best)]
    return next(iter(top)) if len(top) == 1 else None


def strict_rows(ledger_dir: Path, start: str, end: str):
    """Yield compact (recorded_at, date, ev, market, line, hs, as, p, f, qa, period, home, away) for strict rows."""
    if not ledger_dir.is_dir():
        return
    for f in sorted(ledger_dir.iterdir()):
        d = f.name[-16:-6]
        if not f.name.endswith(".jsonl") or d < start or d > end:
            continue
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                if '"live"' not in line or '"full"' not in line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if (r.get("segment") != "full" or r.get("game_state") != "live" or r.get("market") not in MARKETS
                        or r.get("model_home_win_prob") is None or r.get("market_fair_prob") is None
                        or not strict_ok(r)):
                    continue
                qa = r.get("quote_age_seconds")
                if qa is None or float(qa) > MAX_QUOTE_AGE:
                    continue
                yield (str(r.get("recorded_at") or ""), d, r.get("event_id"), r["market"], r.get("line"),
                       r.get("home_score"), r.get("away_score"), float(r["model_home_win_prob"]),
                       float(r["market_fair_prob"]), float(qa), r.get("state_period") or 0, r.get("home_team"),
                       r.get("away_team"))


def observations(rows, fin, stats: dict | None = None) -> list[dict]:
    rows = sorted(rows, key=lambda t: (t[0], t[1], str(t[2]), t[3], str(t[4])))
    cache, out, seen, first = {}, [], set(), set()
    for _t, d, ev, mk, L, hsc, asc, p, f, qa, per, home, away in rows:
        if ev not in cache:
            cache[ev] = final_for(fin, d, home, away)
            if stats is not None:
                stats["events"] = stats.get("events", 0) + 1
                stats["unmatched"] = stats.get("unmatched", 0) + (cache[ev] is None)
                stats["unmatched_if_loose"] = stats.get("unmatched_if_loose", 0) + (
                    final_for(fin, d, home, away, loose=True) is None)
        if cache[ev] is None:
            continue
        y = outcome(mk, cache[ev][0], cache[ev][1], L)
        if y is None:
            continue
        key = (ev, mk, L, hsc, asc)
        if key in seen:
            continue
        seen.add(key)
        gap = (p - f) * 100
        side = "a" if gap > 0 else "b"
        isf = abs(gap) >= 10 and (ev, mk, side) not in first
        if isf:
            first.add((ev, mk, side))
        out.append({"ev": ev, "d": d, "mk": mk, "gap": abs(gap), "qa": qa, "per": per or 0, "first": isf,
                    "p": p, "f": f, "y": y})
    return out


# A cell or rail rule listed here can NOT turn green from this feed until its held-out read is in, whatever the
# matching switch says: `pass` is forced False and the computed verdict is kept beside it. Set 2026-12-24 (coordinator:
# "separate the matching fix from the green status"). Remove an entry only with the read that clears it.
UNCONFIRMED = {
    "ncaaf|totals|full|live": "held-out read owed: passes by 0.0001 on the loose-matched games (2026-12-24 replay)",
    "G5_ncaaf_totals_any": "its green is the replaced prob-scale (k 2.48) record; reads on current-pricing games dated 2026-12-24 on: 2027-01-05, 2027-01-20 "
                           "(.syndicate/findings_2026-12-24_g5_pricing_version.md)",
}


def hold_unconfirmed(key: str, g: dict | None) -> dict | None:
    if g and key in UNCONFIRMED and g.get("pass"):
        return {**g, "pass": False, "pass_computed": True, "held": UNCONFIRMED[key]}
    return g


def grade(v: list[dict]) -> dict | None:
    by = collections.defaultdict(list)
    for x in v:
        by[x["ev"]].append((x["p"] - x["y"]) ** 2 - (x["f"] - x["y"]) ** 2)
    games = list(by.values())
    if len(games) < REPORT_MIN_GAMES:
        return {"games": len(games), "pass": None, "why": f"< {REPORT_MIN_GAMES} games"}
    mean = lambda gs: sum(sum(g) for g in gs) / sum(len(g) for g in gs)
    rng = random.Random(7)
    boots = sorted(mean([rng.choice(games) for _ in games]) for _ in range(1000))
    lo, hi = boots[25], boots[974]
    dates = {x["d"] for x in v}
    lodo = max(
        (sum((x["p"] - x["y"]) ** 2 - (x["f"] - x["y"]) ** 2 for x in v if x["d"] != d)
         / max(1, sum(1 for x in v if x["d"] != d))) for d in dates)
    ok = hi < 0 and lodo < 0 and len(games) >= PASS_MIN_GAMES and len(dates) >= PASS_MIN_DATES
    return {"pass": ok, "brier_diff": round(mean(games), 5), "ci95": [round(lo, 5), round(hi, 5)],
            "lodo": round(lodo, 5), "games": len(games), "dates": len(dates), "rows": len(v)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=28)
    ap.add_argument("--end", default=None, help="last ledger date (default: yesterday UTC)")
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    if a.data_root:
        root = Path(a.data_root).expanduser()
    else:
        sys.path.insert(0, str(REPO))
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    end = dt.date.fromisoformat(a.end) if a.end else dt.datetime.now(dt.timezone.utc).date() - dt.timedelta(days=1)
    start = end - dt.timedelta(days=a.days - 1)
    as_of = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    token = _token()
    cells, rails = {}, {}
    for sport in SPORTS:
        ldir = root / f"{sport}_source" / "data" / "live_gameline_ledger"
        rows = list(strict_rows(ldir, str(start), str(end)))
        if not rows:
            continue
        stats: dict = {}
        obs = observations(rows, fetch_finals(sport, start, end, token), stats)
        del rows
        for mk in MARKETS:
            g = hold_unconfirmed(f"{sport}|{mk}|full|live", grade([o for o in obs if o["mk"] == mk]))
            if g:
                cells[f"{sport}|{mk}|full|live"] = {**g, "as_of": as_of, "source": "strict_live_cells",
                                                    "finals_unmatched": stats.get("unmatched", 0),
                                                    "finals_unmatched_if_loose": stats.get("unmatched_if_loose", 0),
                                                    "events_seen": stats.get("events", 0)}
        for rid, (rs, rm, pred) in RAIL_RULES.items():
            if rs == sport:
                g = hold_unconfirmed(rid, grade([o for o in obs if o["mk"] == rm and pred(o)]))
                if g:
                    rails[rid] = {**g, "cell_key": f"{rs}|{rm}|full|live", "as_of": as_of,
                                  "source": "strict_live_cells"}
        print(f"[strict_live_cells] {sport}: {len(obs)} graded rows; finals unmatched for "
              f"{stats.get('unmatched', 0)} of {stats.get('events', 0)} games "
              f"({stats.get('unmatched_if_loose', 0)} with {LOOSE_ENV}=on)", flush=True)
    doc = {"version": 1, "generated_at": as_of, "window": {"start": str(start), "end": str(end)},
           "rule": {"strict": "live_state_as_of <= quote_updated_at", "max_quote_age_s": MAX_QUOTE_AGE,
                    "pass": f"CI upper < 0, LODO < 0, >= {PASS_MIN_GAMES} games, >= {PASS_MIN_DATES} dates",
                    "spreads": "away-frame line: home covers when H - A > L"},
           "cells": cells, "rail_rules": rails}
    out = Path(a.out).expanduser() if a.out else root / "evaluation" / "cell_grades" / "strict_live_cells.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(out.parent), prefix=out.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1)
    os.replace(tmp, out)
    print(f"[strict_live_cells] {start}..{end} cells={len(cells)} "
          f"pass={sum(1 for c in cells.values() if c.get('pass'))} rail_rules="
          + ",".join(f"{k}:{'PASS' if v.get('pass') else '-'}" for k, v in rails.items()) + f" -> {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
