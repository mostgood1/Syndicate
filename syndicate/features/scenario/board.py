"""Whole-game scenario view, built with NOTHING typed: game, score, clock, pregame line, every market's
price and age are read from the app's own sources. A worker builds this per game (scripts/run_scenario_snapshot.py)
and the page only reads the small result.

Sources are injected (`Sources`) so the same code runs live (worker readers) and in replay mode (recorded
fixtures), which is how the test proves nothing has to be typed.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np

from syndicate.features.scenario import answer as A
from syndicate.features.scenario import market as mk
from syndicate.features.scenario import state as st
from syndicate.features.scenario.parse import PERIOD_LABEL, windows
from syndicate.features.scenario.similar import similar, window_target

SEGMENTS = ("full", "h1", "h2", "q1", "q2", "q3", "q4")
FRESH_SECONDS = A.FRESH_SECONDS


@dataclass
class Sources:
    grid: dict | None                              # in-play (or pregame) price grid
    state_for: Callable[[dict], dict | None]       # game -> normalised state summary (state.summarize shape) or None
    pregame_for: Callable[[dict], dict | None]     # game -> {"total","spread","gameday"} or None
    index: Any                                     # similar-games Index
    now: float = 0.0
    box_for: Any = None                            # game -> list of live player box rows, or None
    tonight_for: Any = None                        # game -> tonight.compact() dict (worker-side fetch only), or None


def classify(game: dict, state: dict | None, now_iso: str | None = None) -> str:
    if state and state.get("final"):
        return "final"
    if state and state.get("in_progress"):
        return "live"
    return "soon"


def main_line(ladder: list[dict]) -> dict | None:
    """The market's own middle line: the row whose de-vigged over chance is nearest 50% among the freshest quotes."""
    best = None
    for r in ladder:
        if r["line"] is None:
            continue
        o, u = r["sides"].get("over") or {}, r["sides"].get("under") or {}
        ages = [x for x in (o.get("age_seconds"), u.get("age_seconds")) if x is not None]
        age = min(ages) if ages else 9e9
        if o.get("price") is None or u.get("price") is None:
            continue
        po, pu = A.american_to_prob(o["price"]), A.american_to_prob(u["price"])
        fair = po / (po + pu)
        key = (age > FRESH_SECONDS, abs(fair - 0.5), age)
        if best is None or key < best[0]:
            best = (key, r)
    return best[1] if best else None


def _market_total(period: str, row: dict, ctx: dict) -> dict:
    t, h, a = ctx["t"], ctx["home_pts"], ctx["away_pts"]
    ws, we = windows(ctx["length"])[period]
    out = {"id": f"total_{period}", "kind": "total", "tier": 1, "label": f"{PERIOD_LABEL[period][0].upper()}{PERIOD_LABEL[period][1:]} total", "period": period}
    if t >= we:
        out.update(status="closed", note="over"); return out
    known, why = A._window_known(period, "total", ctx["used"], t, h, a, ctx["by_h"], ctx["by_a"])
    if known is None:
        out.update(status="no_data", note=why); return out
    line = float(row["line"])
    if line < known:
        out.update(status="decided", note=f"already over: {known:g} points are in against a line of {line:g}", line=line); return out
    d = similar(ctx["idx"], t=t, we=we, home_pts=h, away_pts=a, pre_total=ctx["pre_total"], side="total", ws=ws)
    need = line - known
    p_over = d.p_over(need)
    sim = {"n_games": d.n_games, "effective_games": round(d.ess, 1), "p_over": round(p_over, 3), "p_under": round(1 - p_over, 3),
           "mean_more_points": round(d.mean(), 1), "plain_average_more_points": round(d.unconditional_mean, 1),
           "q10": d.quantile(0.1), "median": d.quantile(0.5), "q90": d.quantile(0.9), "points_already_in_window": known,
           "points_needed_to_go_over": max(0.0, math.floor(need) + 1),
           "plain_p_over": round(float((window_target(ctx["idx"], max(t, ws), we, "total") > need).mean()), 3),
           "nearby": [{"line": round(line + k, 1), "p_over": round(d.p_over(line + k - known), 3)} for k in (-3, -2, -1, 0, 1, 2, 3)]}
    from syndicate.features.scenario.parse import Parsed
    pz = Parsed(question="", market="total", period=period, line=line)
    quote = A._quote_for(ctx["ladders"][period], line, pz)
    rec = A._recommend(p_over, quote, sim, pz, period, "total", known, line, ctx["sport"])
    def dist_for(hh, aa, tt):
        return similar(ctx["idx"], t=tt, we=we, home_pts=hh, away_pts=aa, pre_total=ctx["pre_total"], side="total", ws=ws)
    changes = A._what_changes(ctx["idx"], dist_for, ctx["home"], ctx["away"], t, we, h, a, known, line, "total", ctx["period"], ctx["clock_s"], p_over)
    ages = [s.get("age_seconds") for s in (row["sides"] or {}).values() if s and s.get("age_seconds") is not None]
    out.update(status="ok", line=line, similar=sim, recommendation=rec, what_changes=changes, ladder=ctx["ladders"][period],
               price_age_seconds=min(ages) if ages else None, edge_pp=rec.get("edge_pp"),
               headline=_headline(rec, sim, line, period))
    return out


def _headline(rec, sim, line, period) -> str:
    over = f'over {line:g}: {sim["p_over"] * 100:.0f}%'
    if rec["action"].startswith("LEAN"):
        return f'{rec["action"].split(" (")[0].title()} {line:g} at {A._fmt_price(rec["price"])}; {over}'
    ov = rec.get("our_view")
    if ov:
        mk_ = f', market {ov["market_p"] * 100:.0f}%' if ov.get("market_p") is not None else ""
        return f'Our view: {ov["side"]} {line:g}, {ov["p"] * 100:.0f}%{mk_}. Worst price worth taking {A._fmt_price(ov["worst_price"])}. {ov["confidence"]}' + ("" if rec.get("model_view") or not rec.get("reasons") else f' Not a bet: {rec["reasons"][0]}.')
    why = (rec.get("reasons") or [""])[0]
    return f'No bet: {why}. History says {over}.' if why else f'No bet. {over} ({sim["effective_games"]:.0f} similar games)'


def _market_margin(kind: str, row: dict | None, ctx: dict) -> dict | None:
    t, h, a = ctx["t"], ctx["home_pts"], ctx["away_pts"]
    d = similar(ctx["idx"], t=t, we=ctx["length"], home_pts=h, away_pts=a, pre_total=ctx["pre_total"], side="margin")
    cur = h - a
    w = d.weights
    p_win = float((w[(d.values + cur) > 0].sum() + 0.5 * w[(d.values + cur) == 0].sum()) / w.sum())
    base = {"tier": 3, "period": "full", "recommendation": {"action": "NO BET", "reasons": ["read only: not tested against live side prices"], "label": "Read only"}}
    if kind == "moneyline":
        return {**base, "id": "moneyline", "kind": "moneyline", "label": "Moneyline", "status": "ok",
                "headline": f'{ctx["home"]} win chance {p_win * 100:.0f}%', "p_home_win": round(p_win, 3),
                "similar": {"effective_games": round(d.ess, 1), "n_games": d.n_games, "mean_margin_change": round(d.mean(), 1)}}
    if row is None or row.get("line") is None:
        return None
    # spread row: side labelled by team selection; line is for that team
    sel = next((s for s in row["sides"].values() if s), None)
    team = (sel or {}).get("selection") or ctx["home"]
    line = float(row["line"])
    if team == ctx["home"]:
        p = float(w[(d.values + cur + line) > 0].sum() / w.sum())
    else:
        p = float(w[(-(d.values + cur) + line) > 0].sum() / w.sum())
    return {**base, "id": "spread", "kind": "spread", "label": f"Spread {team} {line:+g}", "status": "ok", "line": line,
            "headline": f'{team} {line:+g} covers {p * 100:.0f}%', "p_cover": round(p, 3),
            "similar": {"effective_games": round(d.ess, 1), "n_games": d.n_games, "mean_margin_change": round(d.mean(), 1)}}


def _projected_script(ctx: dict) -> list[str]:
    t, h, a = ctx["t"], ctx["home_pts"], ctx["away_pts"]
    idx, pre = ctx["idx"], ctx["pre_total"]
    out = []
    period = ctx["period"]
    L = ctx["length"]
    nxt = [("the rest of this quarter", period * (L // 4)), ("the rest of the half", L // 2 if t < L // 2 else L), ("the rest of the game", L)]
    seen = set()
    for lab, we in nxt:
        if we <= t or we in seen:
            continue
        seen.add(we)
        d = similar(idx, t=t, we=we, home_pts=h, away_pts=a, pre_total=pre, side="total")
        out.append(f"{lab[0].upper() + lab[1:]}: about {d.mean():.0f} more points (middle 80%: {d.quantile(0.1):.0f} to {d.quantile(0.9):.0f}) from {d.ess:.0f} similar games.")
    dm = similar(idx, t=t, we=L, home_pts=h, away_pts=a, pre_total=pre, side="margin")
    dt = similar(idx, t=t, we=L, home_pts=h, away_pts=a, pre_total=pre, side="total")
    fin_total = h + a + dt.mean()
    fin_margin = (h - a) + dm.mean()
    lead = ctx["home"] if fin_margin > 0 else ctx["away"]
    out.append(f"Projected final: about {fin_total:.0f} total points, {lead} by about {abs(fin_margin):.0f}.")
    return out


def build_game(game: dict, src: Sources, sport: str = "nfl") -> dict:
    t0 = time.time()
    home, away, eid = game["home"], game["away"], game["event_id"]
    live = src.state_for(game) or {}
    status = classify(game, live)
    pg = src.pregame_for(game) or {}
    view: dict[str, Any] = {"event_id": eid, "home": home, "away": away, "commence": game.get("commence"), "status": status,
                            "sport": sport, "warnings": [], "markets": []}
    if status == "final":
        view["final"] = {"home_pts": live.get("home_pts"), "away_pts": live.get("away_pts")}
        return view
    period = live.get("period") if status == "live" else 1
    L = 3600 if sport == "nfl" else 2880
    PL = L // 4
    clock_s = live.get("clock_seconds") if status == "live" else PL
    h, a = (live.get("home_pts"), live.get("away_pts")) if status == "live" else (0, 0)
    if status == "live" and (period is None or clock_s is None or h is None or a is None):
        view["missing"] = ["The live feed has this game in progress but did not give a score or clock, so I can't price it."]
        return view
    if period and period > 4:
        view["missing"] = ["Overtime: the similar-games index covers regulation only, so I won't price this."]
        return view
    t = min(L, (int(period) - 1) * PL + (PL - int(clock_s)))
    used = {"source": "live record" if status == "live" else "pregame (kickoff)", "period": period, "clock_seconds": clock_s,
            "clock": A._fmt_clock(period, clock_s) if status == "live" else "kickoff", "home_pts": h, "away_pts": a, "elapsed": t, "length": L,
            "down_distance": live.get("down_distance"), "possession": live.get("possession_text")}
    pre_total = pg.get("total")
    pre_src = f'nflverse schedule line ({pg.get("gameday")})' if pre_total else None
    ladders = {p: mk.ladder(src.grid, eid, "totals", p) for p in SEGMENTS}
    if not pre_total:
        mid = [r["line"] for r in ladders["full"] if r["line"] is not None]
        if mid and 0 < t < L - 300:
            ll_ = sorted(mid)[len(mid) // 2]
            lo_hi = (30.0, 60.0) if sport == "nfl" else (180.0, 270.0)
            pre_total, pre_src = round(max(lo_hi[0], min(lo_hi[1], (ll_ - h - a) * float(L) / (L - t))), 1), "inferred from the live full-game total"
        elif mid and t == 0:
            pre_total, pre_src = float(sorted(mid)[len(mid) // 2]), "the market's full-game total before the game"
        else:
            pre_total, pre_src = A.LEAGUE_PRE_TOTAL[sport], "league average (no schedule line found)"
            view["warnings"].append("No pregame total found for this game; used the league average.")
    used.update(pregame_total=pre_total, pregame_total_source=pre_src)
    view["state_used"] = used
    ctx = {"t": t, "home_pts": h, "away_pts": a, "period": period, "clock_s": clock_s, "used": used, "home": home, "away": away,
           "by_h": live.get("home_by_period") or [], "by_a": live.get("away_by_period") or [], "idx": src.index,
           "pre_total": pre_total, "ladders": ladders, "length": L, "sport": sport}
    view["script"] = A._script(used, home, away, ctx["by_h"], ctx["by_a"], pre_total, t, h, a, live)
    view["projected_script"] = _projected_script(ctx)
    if pg.get("spread") is not None:
        s_ = pg["spread"]
        view["pregame"] = {"total": pre_total, "spread_home": s_, "text": f'Pregame: {home if s_ > 0 else away} favoured by {abs(s_):g}, total {pre_total:g}.'}
    markets = []
    for p in SEGMENTS:
        row = main_line(ladders[p])
        if row is None:
            continue
        m = _market_total(p, row, ctx)
        if m.get("status") == "ok":
            fresh = m.get("price_age_seconds")
            if fresh is not None and fresh > FRESH_SECONDS:
                m["stale"] = True
        markets.append(m)
    spreads = mk.ladder(src.grid, eid, "spreads", "full")
    srow = None
    for r in spreads:
        if r["line"] is not None:
            srow = srow or r
    if srow:
        mm = _market_margin("spread", srow, ctx)
        if mm:
            markets.append(mm)
    if mk.ladder(src.grid, eid, "h2h", "full"):
        markets.append(_market_margin("moneyline", None, ctx))
    markets = [m for m in markets if m]
    if sport == "nfl" and status == "live" and getattr(src, "box_for", None) is not None:
        try:
            from syndicate.features.scenario.props_answer import prop_markets
            pm, why = prop_markets(game, src.grid, t=t, home_pts=h, away_pts=a, home=home, away=away, box_rows=src.box_for(game),
                                   pidx=A._props_index())
            markets.extend(pm)
            if why:
                view["props_note"] = why[0]
            else:
                view["props_note"] = "Rushing yards props are held off the page: our history does not beat the market on them."
        except Exception as exc:  # noqa: BLE001
            view["props_note"] = f"Props unavailable ({type(exc).__name__})."
    view["decided"] = [{"label": m["label"], "note": m["note"]} for m in markets if m.get("status") == "decided"]
    markets = [m for m in markets if m.get("status") != "decided"]

    def rank(m):
        rec = m.get("recommendation") or {}
        lean = str(rec.get("action", "")).startswith("LEAN")
        return (0 if lean else 1, -(rec.get("edge_pp") or 0) if lean else 0, m.get("tier", 9), -(m.get("similar") or {}).get("effective_games", 0))
    markets.sort(key=rank)
    view["markets"] = markets
    if status == "live" and getattr(src, "tonight_for", None) is not None:
        try:
            from syndicate.features.scenario import tonight as _tn
            from syndicate.features.scenario.teams import nfl_abbr_for as _ab
            c = src.tonight_for(game)
            if c:
                view["tonight"] = {"lines": _tn.lines(c, _ab(home), _ab(away), home, away), "raw": c}
        except Exception:  # noqa: BLE001
            view["tonight"] = None
    try:
        from syndicate.features.scenario import angles as _ang
        from syndicate.features.scenario.teams import nfl_abbr_for
        view["angles"] = _ang.for_game(nfl_abbr_for(home), nfl_abbr_for(away), pg.get("gameday"), home, away) if sport == "nfl" else None
    except Exception:  # noqa: BLE001
        view["angles"] = None
    try:
        from syndicate.features.scenario import scouting as _sc
        view["scouting"] = _sc.build(view)
    except Exception:  # noqa: BLE001
        view["scouting"] = None
    if not any(m.get("status") == "ok" for m in markets):
        view["missing"] = ["No live prices for this game's markets in the price grid right now."]
    view["built_ms"] = round((time.time() - t0) * 1000, 1)
    return view


def build_board(src: Sources, sport: str = "nfl") -> dict:
    evs = mk.events(src.grid)
    games = []
    for g in evs:
        v = build_game(g, src, sport)
        games.append(v)
    order = {"live": 0, "soon": 1, "final": 2}
    games.sort(key=lambda v: (order.get(v["status"], 3), v.get("commence") or ""))
    return {"sport": sport, "built_at": src.now or time.time(), "games": games}


LOG_EVERY_SECONDS = 300


def view_rows(board: dict, last_logged: dict) -> list[dict]:
    """One row per (game, market, line) at most every LOG_EVERY_SECONDS: what the page showed, to be graded after the game.
    Mutates last_logged (the caller's memory). Rows carry everything a grader needs: the state, the view and the line."""
    now = board.get("built_at") or time.time()
    rows = []
    for g in board.get("games", []):
        if g.get("status") != "live":
            continue
        su = g.get("state_used") or {}
        for m in g.get("markets", []):
            ov = (m.get("recommendation") or {}).get("our_view")
            if not ov or m.get("status") != "ok":
                continue
            key = (g["event_id"], m["id"], m.get("line"))
            if now - last_logged.get(key, 0) < LOG_EVERY_SECONDS:
                continue
            last_logged[key] = now
            rows.append({"ts": now, "event_id": g["event_id"], "home": g["home"], "away": g["away"], "market": m["id"], "label": m["label"],
                         "kind": m.get("kind"), "period": m.get("period"), "line": m.get("line"), "side": ov["side"], "p": ov["p"],
                         "market_p": ov.get("market_p"), "price": ov.get("price"), "price_age_seconds": m.get("price_age_seconds"),
                         "state": {"period": su.get("period"), "clock_seconds": su.get("clock_seconds"), "home_pts": su.get("home_pts"),
                                   "away_pts": su.get("away_pts"), "pregame_total": su.get("pregame_total")}})
    return rows
