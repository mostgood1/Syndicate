"""Player-prop scenario answers (NFL): stat so far, expectation, script effect, similar spots, price, lean."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from syndicate.features.scenario import market as mk
from syndicate.features.scenario import state as st
from syndicate.features.scenario.props import STAT_LABEL, STATS, similar_spot

STAT_WORDS = [  # (stat, regex, grid market label, projection market key, box field)
    ("pass_yds", r"passing yards|pass yards|pass yds|passing yds", "Passing Yards", "passing_yards", "pass_yards"),
    ("pass_att", r"pass(?:ing)? attempts?", "Passing Attempts", "passing_attempts", "pass_attempts"),
    ("pass_td", r"passing (?:td|touchdown)s?|pass tds?", "Passing TDs", "passing_tds", "pass_td"),
    ("rush_yds", r"rushing yards|rush yards|rush yds", "Rushing Yards", "rushing_yards", "rush_yards"),
    ("rush_att", r"rush(?:ing)? attempts?|carries", "Rushing Attempts", "rushing_attempts", "rush_attempts"),
    ("rec_yds", r"receiving yards|rec yards|rec yds|receiving yds", "Receiving Yards", "receiving_yards", "rec_yards"),
    ("rec", r"receptions?|catches", "Receptions", "receptions", "receptions"),
]
_LOCK = threading.Lock()
_PROJ: dict[str, tuple[float, dict]] = {}
MIN_ESS = 25.0
MIN_EDGE = 0.05
FRESH_SECONDS = 120.0


def _norm(s: str) -> str:
    return re.sub(r"[^a-z ]", "", str(s or "").lower().replace(".", "")).strip()


def calibrate(p: float) -> float:
    """Map the raw similar-spot chance through the held-out reliability curve (raw over-predicts by ~2 points)."""
    try:
        pts = json.loads((Path(__file__).parent / "data" / "props_calibration.json").read_text())["points"]
        xs, ys = [0.0] + [a for a, _ in pts] + [1.0], [0.0] + [b for _, b in pts] + [1.0]
        return float(np.interp(p, xs, ys))
    except Exception:  # noqa: BLE001
        return p


def detect_stat(question: str):
    q = question.lower()
    for row in STAT_WORDS:
        if re.search(row[1], q):
            return row
    if re.search(r"\byards\b|\byds\b", q):
        return None
    return None


def prop_players(grid: dict | None, event_id: str) -> dict[str, str]:
    """normalized name -> display name for players with prop cards in this event."""
    out = {}
    for c in (grid or {}).get("cards") or []:
        if c.get("event_id") == event_id and c.get("kind") == "prop" and c.get("player_name"):
            out[_norm(c["player_name"])] = c["player_name"]
    return out


def find_player(question: str, players: dict[str, str]) -> str | None:
    qn = _norm(question)
    best = None
    for n, disp in players.items():
        parts = n.split()
        if n in qn:
            return disp
        last = parts[-1] if parts else ""
        if len(last) >= 4 and re.search(r"\b" + re.escape(last) + r"\b", qn):
            best = best or disp
    return best


def _projections(data_root: Path, week_hint: int | None) -> dict:
    files = sorted(data_root.glob("nfl_source/nfl_prop_projections_*_wk*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        return {}
    p = files[-1]
    mt = p.stat().st_mtime
    with _LOCK:
        hit = _PROJ.get(str(p))
        if hit and hit[0] == mt:
            return hit[1]
    if p.stat().st_size > 6_000_000:
        return {}
    try:
        d = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return {}
    idx: dict[tuple[str, str], dict] = {}
    for r in d.get("sim_rows") or []:
        parts = str(r.get("market") or "").split("::")
        if len(parts) >= 2:
            key = (parts[0], _norm(r.get("entity")))
            idx.setdefault(key, {"value": r.get("projected_value"), "sd": r.get("projected_sd"), "team": r.get("player_team"),
                                 "games": r.get("sample_games")})
    with _LOCK:
        _PROJ.clear()
        _PROJ[str(p)] = (mt, idx)
    return idx


def market_middle(ladder: list[dict]) -> dict | None:
    """The line where the market's own de-vigged over chance crosses 50%, from fresh-ish quotes."""
    pts = []
    for r in ladder:
        o = r["sides"].get("over") or {}
        a = o.get("age_seconds")
        f = o.get("fair_probability")
        if f is not None and a is not None and a <= 600:
            pts.append((r["line"], float(f)))
        elif f is None and o.get("price") is not None and (r["sides"].get("under") or {}).get("price") is not None and a is not None and a <= 600:
            from syndicate.features.scenario.answer import american_to_prob
            po, pu = american_to_prob(o["price"]), american_to_prob(r["sides"]["under"]["price"])
            pts.append((r["line"], po / (po + pu)))
    if len(pts) < 2:
        return None
    pts.sort()
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    if max(ys) - min(ys) < 0.03:
        # every quote is its own book's even-money main line (no price curve): the middle is the median of those lines
        return {"lo": xs[0], "hi": xs[-1], "middle": float(np.median(xs)), "books_median": True}
    if not (min(ys) <= 0.5 <= max(ys)):
        # the ladder never crosses 50%: use the quoted line nearest to even, and say so
        i = int(np.argmin([abs(y - 0.5) for y in ys]))
        return {"lo": xs[0], "hi": xs[-1], "middle": xs[i], "nearest": True}
    # ys falls as the line rises
    mid = float(np.interp(0.5, ys[::-1], xs[::-1])) if ys[0] > ys[-1] else None
    return {"lo": xs[0], "hi": xs[-1], "middle": round(mid, 1) if mid is not None else None}


def prop_ladder(grid, event_id: str, player: str, label: str) -> list[dict]:
    rows: dict[float, dict] = {}
    for c in (grid or {}).get("cards") or []:
        if c.get("event_id") != event_id or c.get("kind") != "prop" or c.get("player_name") != player:
            continue
        if str(c.get("market")) != label or c.get("line") is None:
            continue
        q = c.get("quote") or {}
        r = rows.setdefault(float(c["line"]), {"line": float(c["line"]), "sides": {}})
        r["sides"][c.get("side")] = {"price": c.get("odds"), "book": q.get("bookmaker"), "age_seconds": q.get("book_age_seconds"),
                                     "fair_probability": q.get("fair_probability")}
    return [rows[k] for k in sorted(rows)]


def answer_prop(res: dict, parsed, *, sport: str, game: dict, grid, used: dict, home: str, away: str, t: int,
                home_pts: int, away_pts: int, live: dict, choice: dict, finish, idx_loader) -> dict:
    from syndicate.features.scenario.answer import american_to_prob, us_price_for_chance, worst_price, _fmt_price
    t0 = res.get("_t0")
    stat_row = detect_stat(parsed.question)
    if choice.get("stat"):
        stat_row = next((r for r in STAT_WORDS if r[0] == choice["stat"]), stat_row)
    players = prop_players(grid, game["event_id"])
    player = choice.get("player") if choice.get("player") in players.values() else find_player(parsed.question, players)
    if not player:
        res["ok"] = False
        res["clarify"].append({"field": "player", "question": "Which player?" if players else "No player prices are on the board for this game yet.",
                               "options": [{"label": v, "value": v} for v in sorted(players.values())[:14]]})
        return finish(res, t0)
    if not stat_row:
        res["ok"] = False
        res["clarify"].append({"field": "stat", "question": f"Which stat for {player}?",
                               "options": [{"label": STAT_LABEL[r[0]].title(), "value": r[0]} for r in STAT_WORDS]})
        return finish(res, t0)
    stat, _rx, label, pkey, boxf = stat_row
    res["prop"] = {"player": player, "stat": stat, "stat_label": STAT_LABEL[stat]}

    from syndicate.features.shared.refresh_state_store import data_root
    proj = _projections(Path(data_root()), None).get((pkey, _norm(player)))
    team_abbr = (proj or {}).get("team")
    from syndicate.features.scenario.teams import nfl_abbr_for
    side = None
    if team_abbr:
        side = "home" if nfl_abbr_for(home) == {"WAS": "WSH", "LA": "LAR"}.get(team_abbr, team_abbr) else \
            ("away" if nfl_abbr_for(away) == {"WAS": "WSH", "LA": "LAR"}.get(team_abbr, team_abbr) else None)
    if side is None:
        res["ok"] = False
        res["clarify"].append({"field": "player_side", "question": f"Which team does {player} play for?",
                               "options": [{"label": home, "value": "home"}, {"label": away, "value": "away"}]})
        if choice.get("player_side") in ("home", "away"):
            res["ok"] = True; res["clarify"] = []; side = choice["player_side"]
        else:
            return finish(res, t0)
    margin = (home_pts - away_pts) if side == "home" else (away_pts - home_pts)

    # stat so far
    so_far, src = None, None
    if choice.get("so_far") is not None:
        so_far, src = float(choice["so_far"]), "typed by you"
    else:
        m = re.search(r"(\d{1,3}(?:\.\d)?)\s*(?:yards|yds|att|attempts|rec|receptions|catches|carries|tds?)?\s*(?:so far|already)", parsed.question.lower())
        if m:
            so_far, src = float(m.group(1)), "typed by you"
    event_espn = (live or {}).get("event_id")
    if so_far is None and event_espn and used.get("source") == "live record":
        try:
            from syndicate.features.nfl.live_player_box import nfl_player_box_index
            rows = (nfl_player_box_index([(event_espn, False)]) or {}).get(event_espn) or []
            row = next((r for r in rows if _norm(r.get("player_name")) == _norm(player)), None)
            if row is not None:
                so_far, src = float(row.get(boxf) or 0), "live box score"
                used["player_box_row"] = {k: row.get(k) for k in ("pass_yards", "pass_attempts", "completions", "pass_td", "rush_yards", "rush_attempts", "rec_yards", "receptions")}
        except Exception:  # noqa: BLE001
            pass
    if so_far is None:
        if t <= 0:
            so_far, src = 0.0, "pregame"
        else:
            res["ok"] = False
            res["warnings"].append(f"I can't read {player}'s live stat line from here. Type his {STAT_LABEL[stat]} so far in 'moment' (Stat so far) and ask again.")
            res["needs_input"] = "so_far"
            return finish(res, t0)

    pidx = idx_loader()
    if pidx is None:
        res["ok"] = False
        res["warnings"].append("The player similar-spots index is not built yet.")
        return finish(res, t0)
    # expectation
    expect = float(choice["expect"]) if choice.get("expect") else (proj or {}).get("value")
    exp_src = "typed by you" if choice.get("expect") else ("season-rate projection" if proj else None)
    if not expect:
        res["ok"] = False
        res["warnings"].append(f"No pregame projection for {player}'s {STAT_LABEL[stat]}. Type one in 'Expected total'.")
        res["needs_input"] = "expect"
        return finish(res, t0)
    expect = float(expect)

    ladder = prop_ladder(grid, game["event_id"], player, label)
    line = parsed.line
    if line is None and choice.get("line") is not None:
        line = float(choice["line"])
    if line is None:
        res["ok"] = False
        res["clarify"].append({"field": "line", "question": "What line?", "options": [{"label": f'{r["line"]:g}', "value": r["line"]} for r in ladder[:12]]})
        return finish(res, t0)
    line = float(line)
    d = similar_spot(pidx, stat=stat, t=t, so_far=so_far, margin=margin, expect=expect, exclude_pid=None)
    if d is None:
        res["ok"] = False
        res["warnings"].append("No comparable history for this stat.")
        return finish(res, t0)
    need = line - so_far
    p_over = calibrate(d.p_over(need))
    plain_p = float((d.values > need).mean())
    # script effect: same player, same clock, team up 10 vs down 10
    script = []
    for lab, mg in (("his team leads by 10", 10), ("the game is tied", 0), ("his team trails by 10", -10)):
        dd = similar_spot(pidx, stat=stat, t=t, so_far=so_far, margin=mg, expect=expect)
        script.append({"scenario": lab, "p_over": round(calibrate(dd.p_over(need)), 3), "mean_more": round(dd.mean(), 1)})
    sim = {"n_games": d.n, "effective_games": round(d.ess, 1), "p_over": round(p_over, 3), "plain_p_over": round(plain_p, 3),
           "mean_more": round(d.mean(), 1), "plain_mean_more": round(d.plain_mean, 1), "q10": round(d.quantile(0.1), 1),
           "median": round(d.quantile(0.5), 1), "q90": round(d.quantile(0.9), 1), "needed": round(max(0.0, need), 1),
           "nearby": [{"line": round(line + k * max(0.5, round(expect * 0.04)), 1), "p_over": round(calibrate(d.p_over(line + k * max(0.5, round(expect * 0.04)) - so_far)), 3)} for k in (-2, -1, 0, 1, 2)]}
    res["similar"] = sim
    res["script_effect"] = script

    # price + recommendation (never beyond LEAN; props are untested vs the market)
    row = next((r for r in ladder if abs(r["line"] - line) < 1e-9), None)
    options = []
    for s_, p in (("over", p_over), ("under", 1 - p_over)):
        price = age = src_p = fair = None
        if parsed.price is not None and parsed.side in (None, s_):
            price, age, src_p = parsed.price, 0.0, "typed by you"
        elif row and row["sides"].get(s_):
            b = row["sides"][s_]
            price, age, src_p, fair = b.get("price"), b.get("age_seconds"), f'board ({b.get("book")})', b.get("fair_probability")
        options.append({"side": s_, "p": round(p, 3), "price": price, "age": age, "src": src_p, "fair": fair,
                        "worst_price": worst_price(p), "break_even_price": us_price_for_chance(p)})
    rec = {"action": "NO BET", "side": None, "reasons": [], "options": options,
           "label": "Untested against the market: no NFL player-prop market has beaten its closing line in our grading, and this similar-spot read has only been tested for calibration on past games, not against prop prices."}
    priced = [o for o in options if o["price"] is not None]
    if not priced:
        rec["reasons"].append("No price for this line on the board. Type the price you see; worst price worth taking is shown for each side.")
    else:
        for o in priced:
            o["edge"] = o["p"] - american_to_prob(o["price"])
        b = max(priced, key=lambda o: o["edge"])
        rec["side"], rec["price"], rec["edge_pp"] = b["side"], b["price"], round(b["edge"] * 100, 1)
        why = []
        if b["edge"] < 0.07:
            why.append(f'edge {b["edge"] * 100:.1f} points is under the 7-point minimum for props')
        if b["age"] is not None and b["age"] > FRESH_SECONDS:
            why.append(f'the price is {b["age"] / 60:.1f} min old')
        if d.ess < MIN_ESS:
            why.append(f"only {d.ess:.0f} effective similar spots")
        if b["fair"] is not None and abs(b["p"] - b["fair"]) > 0.15:
            why.append(f'we are {abs(b["p"] - b["fair"]) * 100:.0f} points from the market\'s de-vigged chance, more than I trust')
        if why:
            rec["reasons"] = why
        else:
            rec["action"] = "LEAN " + b["side"].upper() + " (untested against live prices)"
            rec["reasons"] = [f'{b["p"] * 100:.0f}% vs {american_to_prob(b["price"]) * 100:.0f}% break-even at {_fmt_price(b["price"])}']
    mm = market_middle(ladder)
    our_mid = so_far + d.quantile(0.5)
    res["market_middle"] = {**(mm or {}), "our_middle": round(our_mid, 1)}
    if rec["action"].startswith("LEAN") and mm and mm.get("middle") and abs(our_mid - mm["middle"]) > 0.15 * mm["middle"]:
        rec["action"] = "NO BET"
        rec["reasons"] = [f'our middle number ({our_mid:.0f}) is {abs(our_mid - mm["middle"]) / mm["middle"] * 100:.0f}% away from the market\'s ({mm["middle"]:.0f}), which is more disagreement than I trust'] + rec["reasons"]
    res["recommendation"] = rec
    pace = expect * t / 3600.0
    res["state_used"] = {**used, "player_margin": margin}
    res["prop"].update({"so_far": so_far, "so_far_source": src, "expectation": round(expect, 1), "expectation_source": exp_src,
                        "pace_expected_by_now": round(pace, 1), "line": line, "team_side": side})
    res["ladder"] = ladder
    res["script"] = [
        f'{used["clock"]}: {away} {used["away_pts"]}, {home} {used["home_pts"]}; {player}\'s team is {"+" if margin >= 0 else ""}{margin}.',
        f'{player} has {so_far:g} {STAT_LABEL[stat]} ({src}); his season-rate expectation for the game is {expect:.0f}, so about {pace:.0f} would be on pace by now.',
    ]
    if used.get("player_box_row") and stat == "pass_yds":
        r = used["player_box_row"]
        res["script"].append(f'Passing line so far: {r.get("completions", 0):g}/{r.get("pass_attempts", 0):g}, {r.get("pass_yards", 0):g} yards, {r.get("pass_td", 0):g} TD.')
    res["what_changes"] = [{"event": s["scenario"], "p_over": s["p_over"], "move_pp": round((s["p_over"] - p_over) * 100)} for s in script]
    res["evidence"] = {
        "tested": res.get("_props_backtest") or "Similar-spot distribution tested on past games for calibration (see PR); NOT tested against prop prices.",
        "rules": "Props are a LEAN at most, and only with a fresh price, 25+ effective similar spots, 7+ points of edge and agreement with the market's de-vigged chance.",
        "sample": "NFL player-games 2022-2026 with 3+ prior games, same stat, same clock, weighted by stat-so-far vs his own expectation, team margin and expectation size.",
    }
    rec_txt = rec["action"]
    best = max(options, key=lambda o: o["p"])
    head = (f'Best side: {rec["side"]} {line:g}.' if rec["action"].startswith("LEAN") else f'NO BET at this price. History leans {best["side"]}, worth taking at {_fmt_price(best["worst_price"])} or better.')
    res["text"] = (f'{head} {player} has {so_far:g} {STAT_LABEL[stat]} with {used["clock"]} on the clock and needs {max(0.0, need):g} more for the over {line:g}. '
                   f'Similar spots: {d.ess:.0f} effective of {d.n}; {p_over * 100:.0f}% went over ({plain_p * 100:.0f}% for an average player-game at this clock). '
                   f'Game script matters: with his team up 10 it is {script[0]["p_over"] * 100:.0f}%, trailing by 10 it is {script[2]["p_over"] * 100:.0f}%.')
    res["parsed"] = parsed.to_dict()
    return finish(res, t0)


# History rebuilt 2026-12-25 with zero games and a gate that uses only information from before kickoff (the old one kept only games
# where the player reached the role minimum, so "over 0.5 receptions" read ~100%; parlay thread: 99% vs 47% at the books).
# Rushing yards stay held: against 318 recorded 2025 lines the model's log loss is 0.82 vs the market's 0.69.
HELD_PROP_STATS = ("rush_yds",)
LIVE_PROP_STATS = ("pass_yds", "rec_yds", "rec")


def prop_markets(game: dict, grid, *, t: int, home_pts: int, away_pts: int, home: str, away: str, box_rows: list[dict] | None,
                 pidx, limit: int = 12) -> tuple[list[dict], list[str]]:
    """Prop rows for the board: numbers only, never a lean (props lose to the market before kickoff, 2025 test).
    Needs the live box score; without it returns ([], [why])."""
    from syndicate.features.scenario.answer import american_to_prob, worst_price
    from syndicate.features.scenario.teams import nfl_abbr_for
    if not box_rows:
        return [], ["Player props need the live box score, which isn't in the snapshot for this game yet."]
    if pidx is None:
        return [], ["The player similar-spots index is not available."]
    from syndicate.features.shared.refresh_state_store import data_root
    out = []
    eid = game["event_id"]
    wanted = [r for r in STAT_WORDS if r[0] in LIVE_PROP_STATS]
    boxn = {_norm(r.get("player_name")): r for r in box_rows}
    for player in sorted(prop_players(grid, eid).values()):
        row = boxn.get(_norm(player))
        if row is None:
            continue
        for stat, _rx, label, pkey, boxf in wanted:
            ladder = prop_ladder(grid, eid, player, label)
            mm = market_middle(ladder)
            if not ladder or not mm or not mm.get("middle"):
                continue
            proj = _projections(Path(data_root()), None).get((pkey, _norm(player)))
            if not proj or not proj.get("value"):
                continue
            expect = float(proj["value"])
            tm = proj.get("team")
            home_abbr = {"WSH": "WAS", "LAR": "LA"}.get(nfl_abbr_for(home) or "", nfl_abbr_for(home))
            side = "home" if tm == home_abbr else "away"
            margin = (home_pts - away_pts) if side == "home" else (away_pts - home_pts)
            so_far = float(row.get(boxf) or 0)
            line = mm["middle"]
            line = np.floor(line) + 0.5
            d = similar_spot(pidx, stat=stat, t=t, so_far=so_far, margin=margin, expect=expect)
            if d is None:
                continue
            p = calibrate(d.p_over(line - so_far))
            our_mid = so_far + d.quantile(0.5)
            out.append({"id": f"prop_{_norm(player).replace(' ', '_')}_{stat}", "kind": "prop", "tier": 2, "status": "ok", "period": "full",
                        "label": f"{player} {STAT_LABEL[stat]}", "line": float(line), "so_far": so_far,
                        "headline": f"{so_far:g} so far; market {'line nearest to even' if mm.get('nearest') else 'middle'} {mm['middle']:g}, ours {our_mid:.0f}. Over {line:g}: {p * 100:.0f}% (numbers only, props never lean).",
                        "price_age_seconds": None,
                        "similar": {"effective_games": round(d.ess, 1), "n_games": d.n, "p_over": round(p, 3), "plain_p_over": round(float((d.values > line - so_far).mean()), 3),
                                    "mean_more_points": round(d.mean(), 1), "q10": round(d.quantile(0.1), 1), "q90": round(d.quantile(0.9), 1),
                                    "points_needed_to_go_over": round(max(0.0, line - so_far), 1), "nearby": [], "plain_average_more_points": round(d.plain_mean, 1)},
                        "recommendation": {"action": "NO BET", "reasons": ["props never lean: our pregame model lost to the market on 2,022 recorded 2025 lines"],
                                           "label": "Numbers only", "options": [
                                               {"side": "over", "p": round(p, 3), "price": None, "worst_price": worst_price(p)},
                                               {"side": "under", "p": round(1 - p, 3), "price": None, "worst_price": worst_price(1 - p)}]},
                        "what_changes": [{"event": lab, "p_over": round(calibrate(similar_spot(pidx, stat=stat, t=t, so_far=so_far, margin=mg, expect=expect).p_over(line - so_far)), 3), "move_pp": 0}
                                         for lab, mg in (("his team leads by 10", 10), ("his team trails by 10", -10))]})
    out.sort(key=lambda m: -m["similar"]["effective_games"])
    return out[:limit], []
