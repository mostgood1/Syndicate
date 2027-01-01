"""Scenario answer: understand -> read state and price -> similar games -> recommendation, all by code.

Every sentence is a template filled with computed numbers. The recommendation is deliberately weaker than
the evidence behind it: v1 only ever says LEAN or NO BET, and only for totals (the one market the
similar-games distribution has been backtested on). See `docs` string in `RECOMMENDATION_RULES`.
"""
from __future__ import annotations

import math
import os
import time
from pathlib import Path
from typing import Any

from syndicate.features.scenario import market as mk
from syndicate.features.scenario import state as st
from syndicate.features.scenario.parse import PERIOD_LABEL, PERIOD_WINDOW_NFL, Parsed, parse, windows
from syndicate.features.scenario.similar import Index, load_index, similar, window_target
from syndicate.features.scenario.teams import find_teams

SUPPORTED_SIM = {"nfl", "nba"}
FRESH_SECONDS = 120.0
MIN_ESS = 25.0
MIN_EDGE = 0.05
MAX_MODEL_VS_MARKET = 0.12
LEAGUE_PRE_TOTAL = {"nfl": 45.0, "nba": 225.0}
# Pre-registered test (scripts/backtest_scenario_vs_live_market.py, 88 recorded NFL games, 2026-12-25): the lean rule did not
# beat the market's own de-vigged chance (lean subset hit 46% / 50% vs 50% implied), so LEANS ARE OFF. The model's view is
# still shown; it is never called a recommendation. Flip only after the same test passes on more recorded games.
LEANS_ENABLED = False
# the only record any "view" has against live prices (scripts/backtest_scenario_vs_live_market.py, 88 recorded games, 2026-12-25)
VIEW_RECORD = {"nfl": {"text": "Unproven: 44 past views at 5-12 points from the market, 48% won (50% needed)."},
               "nba": {"text": "Unproven: 179 past views at 5-12 points from the market, 50% won (50% needed)."}}
RECOMMENDATION_RULES = (
    "Lean only if: the market is a total; the quote is at most 2 minutes old (or typed by you); at least "
    "25 effective similar games; our chance beats the price's break-even by 5+ points; and we are within 12 "
    "points of the market's own de-vigged chance. Anything else is NO BET. Never a full 'bet': live NFL "
    "totals have only tied the market in our grading.")
SPORT_SEGMENT_TOTAL = {"full": "full", "h1": "h1", "h2": "h2", "q1": "q1", "q2": "q2", "q3": "q3", "q4": "q4"}


def _index(sport: str) -> Index | None:
    here = Path(__file__).parent / "data" / f"{sport}_similar_index.json"
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        alt = Path(data_root()) / "scenario" / f"{sport}_similar_index.json"
        if alt.exists():
            here = alt
    except Exception:  # noqa: BLE001
        pass
    if not here.exists():
        return None
    return load_index(str(here), here.stat().st_mtime)


def _props_index():
    from syndicate.features.scenario import props
    here = Path(__file__).parent / "data"
    npz, tot = here / "nfl_player_index.npz", here / "nfl_similar_index.json"
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        alt = Path(data_root()) / "scenario" / "nfl_player_index.npz"
        if alt.exists():
            npz = alt
    except Exception:  # noqa: BLE001
        pass
    if not npz.exists() or not tot.exists():
        return None
    return props.cached(str(npz), npz.stat().st_mtime, str(tot), tot.stat().st_mtime)


def _load_totals(path: str, mtime: float):
    return load_index(path, mtime)


# the repo's one American-price converter (probability_differential registers it); prices here come from the grid, never |p| < 100
from syndicate.features.shared.prophetx_client import american_to_probability as american_to_prob  # noqa: E402,F401


def us_price_for_chance(p: float) -> int:
    p = min(max(p, 0.01), 0.99)
    return int(round(-100 * p / (1 - p))) if p >= 0.5 else int(round(100 * (1 - p) / p))


def _payout(price: float) -> float:
    return price / 100.0 if price > 0 else 100.0 / -price


def worst_price(p: float, edge: float = 0.03) -> int:
    """Worst American price with EV >= `edge` per unit staked: p*(1+b)-1 >= edge."""
    d = (1 + edge) / max(p, 1e-6)
    b = d - 1
    return int(round(b * 100)) if b >= 1 else int(round(-100 / b))


def _fmt_price(v: int | float | None) -> str:
    return "n/a" if v is None else (f"+{int(v)}" if v > 0 else f"{int(v)}")


def _fmt_clock(period: int, clock_s: int) -> str:
    return f"Q{period} {clock_s // 60}:{clock_s % 60:02d}"


def sample_questions() -> list[dict]:
    return [
        {"label": "Live: team total / game total", "text": "PHI HOU 1st half over 14.5"},
        {"label": "Spread read", "text": "Eagles -10.5 live"},
        {"label": "With my price", "text": "Texans Eagles game under 33.5 at -110"},
        {"label": "Replay a moment", "text": "HOU PHI 1st half over 14.5 Q1 5:00 HOU 0 PHI 0"},
    ]


def _pick_game(parsed: Parsed, evs: list[dict]) -> tuple[dict | None, list[dict]]:
    """-> (game, candidates). Needs both teams, or one team that plays exactly once on the board."""
    if not evs:
        return None, []
    by_name = {}
    for e in evs:
        by_name[e["home"]] = e
        by_name[e["away"]] = e
    cands = []
    for e in evs:
        if any(t in (e["home"], e["away"]) for t in parsed.teams):
            cands.append(e)
    if len(parsed.teams) >= 2:
        both = [e for e in cands if parsed.teams[0] in (e["home"], e["away"]) and parsed.teams[1] in (e["home"], e["away"])]
        if both:
            return both[0], both
    if len(cands) == 1:
        return cands[0], cands
    return None, cands or evs


def _window_known(period: str, side: str, summary: dict, t: int, home_pts: int, away_pts: int,
                  by_h: list, by_a: list) -> tuple[int | None, str | None]:
    """Points `side` already scored inside the window, or (None, why)."""
    length = int(summary.get("length") or 3600)
    ws, we = windows(length)[period]
    if t <= ws:
        return 0, None

    def pts(team_by, total):
        return team_by, total
    sides = {"home": (by_h, home_pts), "away": (by_a, away_pts)}

    def known_for(which: str) -> int | None:
        by, tot = sides[which]
        n = lambda a: sum(x for x in a if x is not None)
        if period == "full":
            return tot
        if period == "h1":
            return tot if t <= length // 2 else n(by[:2]) if len(by) >= 2 else None
        if period == "h2":
            if len(by) >= 2:
                return tot - n(by[:2])
            return None
        qn = int(period[1])
        if len(by) >= qn and (by[qn - 1] is not None):
            return by[qn - 1]
        return None

    if side == "total":
        a, b = known_for("home"), known_for("away")
        return (None, "per-quarter scoring is not available for this game") if a is None or b is None else (a + b, None)
    k = known_for(side)
    return (None, "per-quarter scoring is not available for this game") if k is None else (k, None)


def answer(question: str, *, sport: str = "nfl", choice: dict | None = None, now: float | None = None) -> dict:
    """Main entry. `choice` carries tapped clarifications: event_id, period, side, line, price, state{...}, pre_total."""
    t0 = time.time()
    choice = dict(choice or {})
    res: dict[str, Any] = {"ok": True, "question": question, "sport": sport, "clarify": [], "notes": [], "warnings": []}
    grid, gmeta = mk.latest_inplay_grid(sport)
    res["price_source"] = gmeta
    evs = mk.events(grid)
    names = sorted({n for e in evs for n in (e["home"], e["away"]) if n})
    parsed = parse(question, names, find_teams, sport)
    for k in ("period", "side", "market"):
        if choice.get(k):
            setattr(parsed, k, choice[k])
    if choice.get("line") is not None:
        parsed.line = float(choice["line"])
    if choice.get("price") is not None:
        parsed.price = int(choice["price"])
    if choice.get("state"):
        parsed.stated = {**parsed.stated, **choice["state"]}
    res["parsed"] = parsed.to_dict()

    game, cands = _pick_game(parsed, evs)
    if choice.get("event_id"):
        game = next((e for e in evs if e["event_id"] == choice["event_id"]), game)
    if not game:
        res["ok"] = False
        res["clarify"].append({"field": "event_id", "question": "Which game?" if cands else "I can't see any games on the live price board right now.",
                               "options": [{"label": f'{e["away"]} @ {e["home"]}', "value": e["event_id"]} for e in cands[:12]]})
        return _finish(res, t0)
    home, away = game["home"], game["away"]
    res["game"] = {"event_id": game["event_id"], "home": home, "away": away, "commence": game.get("commence")}

    # ---- state
    live = st.summarize(st.nfl_game_state(home, away)) if sport == "nfl" else {}
    stated = parsed.stated or {}
    used = {"source": "live record" if live.get("in_progress") else "none"}
    period = clock_s = None
    home_pts = away_pts = None
    by_h = by_a = []
    if live.get("in_progress") or live.get("final"):
        period, clock_s = live.get("period"), live.get("clock_seconds")
        home_pts, away_pts = live.get("home_pts"), live.get("away_pts")
        by_h, by_a = live.get("home_by_period") or [], live.get("away_by_period") or []
        used["source"] = "live record"
    if stated.get("period") is not None:
        period, clock_s = int(stated["period"]), int(stated.get("clock", 0))
        used["source"] = "typed by you"
        by_h, by_a = [], []
    if stated.get("score_pair"):
        away_pts, home_pts = int(stated["score_pair"][0]), int(stated["score_pair"][1])
        used["source"] = "typed by you"
        by_h, by_a = [], []
    if stated.get("scores"):
        sc = stated["scores"]
        home_pts, away_pts = int(sc.get(home, 0)), int(sc.get(away, 0))
        used["source"] = "typed by you"
        by_h, by_a = [], []
    if live.get("final") and used["source"] != "typed by you":
        res["warnings"].append("This game is final.")
    if period is None or home_pts is None:
        if live.get("in_progress") is False and not stated:
            # pregame
            period, clock_s, home_pts, away_pts = 1, 900, 0, 0
            used["source"] = "pregame (kickoff)"
        else:
            res["notes"].append("No live game state available; treating this as a pregame question.")
            period, clock_s, home_pts, away_pts = 1, 900, 0, 0
            used["source"] = "pregame (kickoff)"
    if clock_s is None:
        clock_s = 0
    if period > 4:
        res["ok"] = False
        res["warnings"].append("Overtime: the similar-games index covers regulation only, so I won't price this.")
        return _finish(res, t0)
    t = st.nfl_elapsed(period, clock_s) if sport == "nfl" else 0
    used.update(period=period, clock_seconds=clock_s, clock=_fmt_clock(period, clock_s), home_pts=home_pts, away_pts=away_pts,
                elapsed=t, down_distance=live.get("down_distance"), possession=live.get("possession_text"))
    res["state_used"] = used

    # ---- what market
    if parsed.market in (None, "prop"):
        if parsed.market == "prop":
            if sport != "nfl":
                res["ok"] = False
                res["notes"].append("Player props are NFL-only in this version.")
                return _finish(res, t0)
            from syndicate.features.scenario.props_answer import answer_prop
            res["_t0"] = t0
            out = answer_prop(res, parsed, sport=sport, game=game, grid=grid, used=used, home=home, away=away, t=t,
                              home_pts=home_pts, away_pts=away_pts, live=live, choice=choice, finish=_finish, idx_loader=_props_index)
            out.pop("_t0", None)
            return out
        parsed.market = "total" if parsed.line is not None and parsed.line > 3 else parsed.market
    if parsed.market == "total" and parsed.period is None and parsed.line is not None:
        segs = [s for s in mk.segments_with_line(grid, game["event_id"], "totals", parsed.line) if s in PERIOD_WINDOW_NFL]
        plausible = [s for s in ("full", "h1", "h2", "q1", "q2", "q3", "q4") if s in PERIOD_WINDOW_NFL and _plausible(s, parsed.line, t, home_pts + away_pts)]
        order = [x for x in ("full", "h1", "h2", "q1", "q2", "q3", "q4")]
        cand = [x for x in order if x in (segs or plausible)] or ["full"]
        pick = cand[0]
        parsed.period = pick
        res["alternatives"] = [{"label": PERIOD_LABEL[x].title() + " total", "value": x, "field": "period"} for x in cand[1:]]
        res["notes"].append(f"I read {parsed.line:g} as the {PERIOD_LABEL[pick]} total" + (
            " because it is the only total on the board at that number." if len(segs) == 1 else
            ", the likeliest match. Tap another reading below if that's wrong."))
    if parsed.market == "team_total" and parsed.period is None:
        parsed.period = "full"
    if parsed.market in ("spread", "moneyline"):
        return _margin_answer(res, parsed, home, away, t, home_pts, away_pts, sport, grid, game, t0)
    if parsed.market in ("total", "team_total") and parsed.line is None:
        from syndicate.features.scenario.board import main_line
        row = main_line(mk.ladder(grid, game["event_id"], "totals", parsed.period or "full"))
        if row:
            parsed.line = float(row["line"])
            parsed.period = parsed.period or "full"
            res["notes"].append(f"No line given, so I used the board's middle {PERIOD_LABEL[parsed.period]} total, {parsed.line:g}.")
    if parsed.market not in ("total", "team_total") or parsed.line is None:
        res["ok"] = False
        res["clarify"].append({"field": "market", "question": "I couldn't find a market for that on the board. Pick one:",
                               "options": [{"label": "Game total", "value": "total"}, {"label": "A spread", "value": "spread"}, {"label": "Who wins", "value": "moneyline"}]})
        return _finish(res, t0)
    period_key = parsed.period or "full"
    ws, we = PERIOD_WINDOW_NFL[period_key]
    if t >= we:
        res["ok"] = False
        res["warnings"].append(f"The {PERIOD_LABEL[period_key]} is already over at {used['clock']}; nothing left to bet.")
        return _finish(res, t0)
    side_scope = "total"
    if parsed.market == "team_total":
        if not parsed.teams:
            res["ok"] = False
            res["clarify"].append({"field": "team", "question": "Whose team total?", "options": [{"label": home, "value": "home"}, {"label": away, "value": "away"}]})
            return _finish(res, t0)
        side_scope = "home" if parsed.teams[0] == home else "away"
        if choice.get("team") in ("home", "away"):
            side_scope = choice["team"]
    known, why = _window_known(period_key, side_scope, used, t, home_pts, away_pts, by_h, by_a)
    if known is None:
        res["ok"] = False
        res["warnings"].append(f"I can't tell how many of the {PERIOD_LABEL[period_key]} points are already in: {why}. Type the score at the start of that period, or ask about the full game or 1st half.")
        return _finish(res, t0)

    # ---- pregame total + index
    idx = _index(sport)
    if idx is None:
        res["ok"] = False
        res["warnings"].append(f"No similar-games index is built for {sport} yet; showing prices only.")
        res["ladder"] = mk.ladder(grid, game["event_id"], "totals", period_key)
        return _finish(res, t0)
    pre_total, pre_src = _pregame_total(choice, parsed, grid, game, sport, t, home_pts + away_pts, res)
    used["pregame_total"], used["pregame_total_source"] = pre_total, pre_src

    def dist_for(h, a, tt):
        return similar(idx, t=tt, we=we, home_pts=h, away_pts=a, pre_total=pre_total, side=side_scope, ws=ws)
    line = float(parsed.line)
    need = line - known
    dist = dist_for(home_pts, away_pts, t)
    p_over = dist.p_over(need)
    sim = {
        "n_games": dist.n_games, "effective_games": round(dist.ess, 1), "p_over": round(p_over, 3), "p_under": round(1 - p_over, 3),
        "mean_more_points": round(dist.mean(), 1), "plain_average_more_points": round(dist.unconditional_mean, 1),
        "q10": dist.quantile(0.1), "median": dist.quantile(0.5), "q90": dist.quantile(0.9),
        "points_already_in_window": known, "points_needed_to_go_over": max(0.0, math.floor(need) + 1),
        "nearby": [{"line": round(line + d, 1), "p_over": round(dist.p_over(line + d - known), 3)} for d in (-3, -2, -1, 0, 1, 2, 3)],
    }
    # the sample that matches tightest, for a plain "N games like this" line
    sim["plain_p_over"] = round(float((window_target(idx, max(t, ws), we, side_scope) > need).mean()), 3)
    res["similar"] = sim

    # ---- price
    ladder = mk.ladder(grid, game["event_id"], "totals", period_key) if side_scope == "total" else []
    res["ladder"] = ladder
    quote = _quote_for(ladder, line, parsed)
    # typed price beats the board; the board's age is kept as a warning when the line is older than the score
    res["quote"] = quote
    _stale_line_warning(res, ladder, line, period_key, used)

    # ---- recommendation + what changes it
    res["recommendation"] = _recommend(p_over, quote, sim, parsed, period_key, side_scope, known, line, sport)
    res["what_changes"] = _what_changes(idx, dist_for, home, away, t, we, home_pts, away_pts, known, line, side_scope, period, clock_s, p_over)
    res["script"] = _script(used, home, away, by_h, by_a, pre_total, t, home_pts, away_pts, live)
    res["evidence"] = {
        "tested": "Past games (leave-one-season-out 2022-2026, 91,770 line checks): the similar-games chance beats the plain average (log loss 0.596 vs 0.611) and is calibrated. Against 88 recorded live full-game quotes, one decision per game, the model alone scored 0.688 vs the market's 0.678 at about 20 minutes in and 0.632 vs 0.684 at about 40 minutes; its disagreements with the market did not win more than the market implied, so leans are off.",
        "rules": RECOMMENDATION_RULES, "sample": "NFL regular-season games 2022-2026 (1,311), read at the same clock, weighted by pace vs pregame total, margin and pregame total.",
    }
    res["parsed"] = parsed.to_dict()
    res["text"] = compose(res, home, away)
    return _finish(res, t0)


def _plausible(period: str, line: float, t: int, pts: int) -> bool:
    ws, we = PERIOD_WINDOW_NFL[period]
    if t >= we:
        return False
    full_pts = 45.0 * (we - ws) / 3600.0
    lo = pts if (period in ("full", "h1") and ws == 0) else 0
    return lo < line < lo + full_pts + 14 and line > 0.25 * full_pts


def _ladder_options(grid, eid, period):
    return [{"label": f'{r["line"]:g}', "value": r["line"]} for r in mk.ladder(grid, eid, "totals", period) if r["line"] is not None][:10]


def _pregame_total(choice, parsed, grid, game, sport, t, pts, res):
    if choice.get("pre_total"):
        return float(choice["pre_total"]), "typed by you"
    if sport == "nfl":
        try:
            from syndicate.features.scenario.pregame import lookup
            pg = lookup(game["home"], game["away"], game.get("commence"))
        except Exception:  # noqa: BLE001
            pg = None
        if pg:
            return pg["total"], f'nflverse schedule line ({pg["gameday"]})'
    full = mk.ladder(grid, game["event_id"], "totals", "full")
    mid = [r["line"] for r in full if r["line"] is not None]
    if mid and 0 < t < 3300:
        live_line = sorted(mid)[len(mid) // 2]
        implied = max(30.0, min(60.0, (live_line - pts) * 3600.0 / (3600 - t) if t > 0 else live_line))
        res["notes"].append("No stored pregame total for this game, so I inferred the pace from the market's current full-game total. That makes the similar-games read lean toward the market. Type 'pregame total 44' to override.")
        return round(implied, 1), "inferred from the live full-game total"
    if mid and t == 0:
        return float(sorted(mid)[len(mid) // 2]), "board full-game total"
    return LEAGUE_PRE_TOTAL.get(sport, 45.0), "league average (nothing better available)"


def _quote_for(ladder, line, parsed):
    row = next((r for r in ladder if r["line"] is not None and abs(r["line"] - line) < 1e-9), None)
    out = {"line": line, "board": None, "typed_price": parsed.price}
    if row:
        out["board"] = {"over": row["sides"].get("over"), "under": row["sides"].get("under")}
    return out


def _stale_line_warning(res, ladder, line, period, used):
    """Warn when the typed line looks older than the score being used."""
    rows = [r for r in ladder if r["line"] is not None]
    if not rows:
        return

    def age(r):
        a = [s.get("age_seconds") for s in r["sides"].values() if s and s.get("age_seconds") is not None]
        return min(a) if a else None
    fresh = [r["line"] for r in rows if age(r) is not None and age(r) <= FRESH_SECONDS]
    use = fresh or [r["line"] for r in rows]
    lo, hi = min(use), max(use)
    if line < lo - 0.75 or line > hi + 0.75:
        res["warnings"].append(
            f"The {PERIOD_LABEL[period]} total on the board right now ({'fresh quotes' if fresh else 'newest we have'}) runs {lo:g} to {hi:g}; your {line:g} is outside it. "
            f"That usually means your line was quoted at an earlier score than the {used['away_pts']}-{used['home_pts']} (away-home) I'm using at {used['clock']}. "
            "Use 'moment the line was quoted' to replay it.")
    row = next((r for r in rows if abs(r["line"] - line) < 1e-9), None)
    if row and age(row) is not None and age(row) > FRESH_SECONDS:
        res["warnings"].append(f"The board's quote at {line:g} is {age(row) / 60:.1f} min old; it may predate the current score. Check your book.")


def _recommend(p_over, quote, sim, parsed, period, scope, known, line, sport):
    sides = {"over": p_over, "under": 1 - p_over}
    out: dict[str, Any] = {"action": "NO BET", "side": None, "reasons": [], "label": "Not a recommendation: the similar-games read beats an average game on past games, but on 88 recorded live games its disagreements with the market did not beat the market."}
    if sport not in SUPPORTED_SIM:
        out["reasons"].append("simulation not supported for this sport yet")
        return out
    cands = []
    for s, p in sides.items():
        price, age, src, fair = None, None, None, None
        if parsed.price is not None and (parsed.side in (None, s)):
            price, age, src = parsed.price, 0.0, "typed by you"
        elif quote.get("board") and quote["board"].get(s):
            b = quote["board"][s]
            price, age, src, fair = b.get("price"), b.get("age_seconds"), f'board ({b.get("book")})', b.get("fair_probability")
        cands.append({"side": s, "p": p, "price": price, "age": age, "src": src, "fair": fair,
                      "worst_price": worst_price(p), "break_even_price": us_price_for_chance(p)})
    out["options"] = [{**c, "p": round(c["p"], 3)} for c in cands]
    priced = [c for c in cands if c["price"] is not None]
    if not priced:
        best = max(cands, key=lambda c: c["p"])
        out["reasons"].append("I have no price for this line. Type the price you see; the worst price worth taking is shown for each side.")
        out["preferred_side"] = best["side"]
        return out
    for c in priced:
        c["edge"] = c["p"] - american_to_prob(c["price"])
    best = max(priced, key=lambda c: c["edge"])
    out["side"] = best["side"]
    out["our_view"] = {"side": best["side"], "p": round(best["p"], 3), "market_p": None if best["fair"] is None else round(best["fair"], 3),
                       "price": best["price"], "worst_price": worst_price(best["p"]), "confidence": VIEW_RECORD.get(sport, VIEW_RECORD["nfl"])["text"]}
    out["edge_pp"] = round(best["edge"] * 100, 1)
    out["price"] = best["price"]
    reasons = []
    if best["edge"] < MIN_EDGE:
        reasons.append(f'edge {best["edge"] * 100:.1f} points is under the {MIN_EDGE * 100:.0f}-point minimum')
    if best["age"] is not None and best["age"] > FRESH_SECONDS:
        reasons.append(f'the price is {best["age"] / 60:.1f} min old')
    if sim["effective_games"] < MIN_ESS:
        reasons.append(f'only {sim["effective_games"]:.0f} effective similar games')
    if best["fair"] is not None and abs(best["p"] - best["fair"]) > MAX_MODEL_VS_MARKET:
        reasons.append(f'we are {abs(best["p"] - best["fair"]) * 100:.0f} points from the market\'s de-vigged chance, which is more disagreement than I trust')
    if reasons:
        out["reasons"] = reasons
        return out
    if not LEANS_ENABLED:
        out["model_view"] = {"side": best["side"], "p": round(best["p"], 3), "price": best["price"], "edge_pp": round(best["edge"] * 100, 1)}
        out["reasons"] = [f'the model favours {best["side"]} ({best["p"] * 100:.0f}% vs {american_to_prob(best["price"]) * 100:.0f}% break-even at {_fmt_price(best["price"])}), '
                          "but leans are switched off: " + VIEW_RECORD.get(sport, VIEW_RECORD["nfl"])["text"].replace("Unproven: ", "its record against recorded live prices is ")]
        return out
    out["action"] = "LEAN " + best["side"].upper() + " (untested against live prices)"
    out["reasons"] = [f'{best["p"] * 100:.0f}% vs {american_to_prob(best["price"]) * 100:.0f}% break-even at {_fmt_price(best["price"])}']
    return out


def _what_changes(idx, dist_for, home, away, t, we, h, a, known, line, scope, period, clock_s, p_now):
    out = []
    swing, swing_name = (7, "a touchdown") if idx.length == 3600 else (8, "an 8-0 run")

    def p_for(hh, aa, tt, extra_known=0):
        d = dist_for(hh, aa, tt)
        return d.p_over(line - known - extra_known)
    # next score swings (touchdown ~7)
    if scope in ("total", "home"):
        out.append({"event": f"{home} score {swing_name} next", "p_over": round(p_for(h + swing, a, t, swing if scope in ("total", "home") else 0), 3)})
    if scope in ("total", "away"):
        out.append({"event": f"{away} score {swing_name} next", "p_over": round(p_for(h, a + swing, t, swing), 3)})
    dt = min(600, max(60, we - t - 60))
    if t + dt < we:
        tt = t + dt
        out.append({"event": f"nobody scores for the next {dt // 60} minutes of game clock", "p_over": round(p_for(h, a, tt), 3)})
    for o in out:
        o["move_pp"] = round((o["p_over"] - p_now) * 100)
    return out


def _script(used, home, away, by_h, by_a, pre_total, t, h, a, live):
    lines = [f'{used["clock"]}: {away} {a}, {home} {h} (source: {used["source"]}).']
    if by_h and by_a and any(x is not None for x in by_h):
        qs = " ".join(f'Q{i + 1} {(by_a[i] if i < len(by_a) else "-")}-{(by_h[i] if i < len(by_h) else "-")}' for i in range(max(len(by_h), len(by_a))))
        lines.append(f"By quarter ({away}-{home}): {qs}.")
    if t > 0:
        exp = pre_total * t / float(used.get("length") or 3600)
        diff = h + a - exp
        lines.append(f"Scoring pace: {h + a} points vs about {exp:.1f} expected by now from a {pre_total:g} pregame total ({'ahead of pace by ' + format(abs(diff), '.1f') if diff > 1 else 'behind pace by ' + format(abs(diff), '.1f') if diff < -1 else 'right on pace'}).")
    if used.get("down_distance"):
        lines.append(f'Current situation: {used["down_distance"]}' + (f' ({used["possession"]})' if used.get("possession") else "") + ".")
    return lines


def _margin_answer(res, parsed, home, away, t, h, a, sport, grid, game, t0):
    idx = _index(sport)
    if idx is None:
        res["ok"] = False
        return _finish(res, t0)
    pre = res.get("state_used", {}).get("pregame_total") or 45.0
    d = similar(idx, t=t, we=3600, home_pts=h, away_pts=a, pre_total=pre, side="margin")
    cur = h - a
    # P(home wins) and P(home covers `line` as a home spread line)
    p_win = float((d.weights[(d.values + cur) > 0].sum() + 0.5 * d.weights[(d.values + cur) == 0].sum()) / d.weights.sum())
    out = {"p_home_win": round(p_win, 3), "p_away_win": round(1 - p_win, 3), "effective_games": round(d.ess, 1),
           "mean_margin_change": round(d.mean(), 1)}
    if parsed.line is not None and parsed.market == "spread":
        team = parsed.teams[0] if parsed.teams else home
        line = parsed.line
        if team == home:
            p_cover = float(d.weights[(d.values + cur + line) > 0].sum() / d.weights.sum())
        else:
            p_cover = float(d.weights[(-(d.values + cur) + line) > 0].sum() / d.weights.sum())
        out["spread"] = {"team": team, "line": line, "p_cover": round(p_cover, 3)}
    res["margin"] = out
    res["recommendation"] = {"action": "NO BET", "reasons": ["spreads and moneylines are shown as a read only: the similar-games distribution has not been tested against live spread/ML prices, and our grading says live NFL sides only tie the market"], "label": "read only"}
    res["state_used"] = res.get("state_used", {})
    res["text"] = f'{away} {a}, {home} {h}. Similar games give {home} a {out["p_home_win"] * 100:.0f}% chance to win ({out["effective_games"]:.0f} effective games).' + (
        f' {out["spread"]["team"]} {out["spread"]["line"]:+g} covers {out["spread"]["p_cover"] * 100:.0f}% of the time.' if "spread" in out else "") + " Read only: not tested against the market."
    return _finish(res, t0)


def compose(res, home, away) -> str:
    s, u, rec = res["similar"], res["state_used"], res["recommendation"]
    p = res["parsed"]
    side = (rec.get("side") or rec.get("preferred_side") or (p.get("side") or "over"))
    bits = []
    head = rec["action"]
    if rec["action"] == "NO BET" and rec.get("options"):
        best = max(rec["options"], key=lambda c: c["p"])
        head = f'NO BET at this price. Leaning {best["side"]} on history, worth taking at {_fmt_price(best["worst_price"])} or better.'
    elif rec["action"].startswith("LEAN"):
        head = f'Best side: {rec["side"]} {res["parsed"]["line"]:g} at {_fmt_price(rec["price"])}; the worst price worth taking is {_fmt_price(next(o for o in rec["options"] if o["side"] == rec["side"])["worst_price"])}.'
    bits.append(head)
    bits.append(f'So far: {away} {u["away_pts"]}, {home} {u["home_pts"]} at {u["clock"]}. Over {p["line"]:g} needs {int(s["points_needed_to_go_over"])} more point{"s" if s["points_needed_to_go_over"] != 1 else ""} ({PERIOD_LABEL[p["period"] or "full"]}).')
    bits.append(f'Similar games: {s["effective_games"]:.0f} effective of {s["n_games"]}; {s["p_over"] * 100:.0f}% went over, vs {s["plain_p_over"] * 100:.0f}% for an average game at this clock. They averaged {s["mean_more_points"]} more points.')
    return " ".join(bits)


def _finish(res, t0):
    res["elapsed_ms"] = round((time.time() - t0) * 1000, 1)
    return res
