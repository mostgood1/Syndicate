"""Live NFL (in-play) ticket conversation, code only. Same two-step shape as live_nba_talk: understand() reads the message, reply() works the numbers.

Chances come from the scenario engine's similar-spot player model (past games at the same clock, same team margin, same stat so far against his
expectation: syndicate/features/scenario/props.py), then the held-out reliability curve. Legs on one team are linked by the measured pregame
correlations (ticket_talk.corr_of), not treated as independent. Untested live: said in every ticket and logged for grading.
State rides in the browser: {sport:'nfl_live', game, legs[], target, boost, price_seen, price_boosted, placed, n}."""
from __future__ import annotations

import hashlib
import math
import re
import time
from typing import Any

from syndicate.features.scenario import ask_log_nfl as ALN
from syndicate.features.scenario import ticket_talk as TT
from syndicate.features.scenario import ask_phrases as AP
from syndicate.features.scenario import live_totals as LT
from syndicate.features.scenario import hedge as HG
from syndicate.features.scenario.live_nba_talk import american_of, chips, rank_text, dec_of, fmt_price, parse_price, pct

LIVE_STATS = {"rec": "rec", "rec_yds": "rec_yds", "car": "rush_att", "rush_yds": "rush_yds", "att": "pass_att", "pass_yds": "pass_yds", "pass_td": "pass_td"}
LABEL = TT.STAT_LABEL
ELAPSED = 3600


def nk(s: str) -> str:
    return TT.nk(s)


def world_from_box(game: dict, form: dict | None = None, now: float | None = None) -> dict:
    """`game` is one entry of live_box_nfl.json. Players keyed by normalised name, with the stat names ticket_talk uses."""
    st = {"period": game.get("period"), "clock_seconds": game.get("clock_seconds"), "home_pts": game.get("home_pts"), "away_pts": game.get("away_pts"), "final": bool(game.get("final")), "situation": game.get("situation")}
    players = {}
    for p in game.get("players") or []:
        players[nk(p["name"])] = {"name": p["name"], "side": p.get("side"), "team": p.get("team"),
                                  "actual": {k: float(p[k]) for k in ("rec", "rec_yds", "car", "rush_yds", "att", "pass_yds", "pass_td") if p.get(k) is not None},
                                  "tgt": p.get("tgt")}
    team_att = {"home": 0.0, "away": 0.0}
    for p in players.values():
        team_att[p["side"]] = max(team_att.get(p["side"], 0.0), p["actual"].get("att", 0.0))
    return {"event": {"home": game.get("home"), "away": game.get("away"), "event_id": game.get("event_id"), "updated": game.get("updated")}, "state": st, "players": players, "team_att": team_att}


def elapsed(st: dict) -> float:
    p, c = int(st.get("period") or 1), float(st.get("clock_seconds") or 0.0)
    return min(ELAPSED, (min(p, 4) - 1) * 900 + (900 - c)) if p <= 4 else float(ELAPSED)


def expectation(name: str, stat: str) -> float | None:
    pl = TT.form()["players"].get(nk(name))
    v = (pl or {}).get("pre", {}).get(stat)
    return float(v) if v else None


def p_calibrated(d, need_line: float) -> float:
    from syndicate.features.scenario.props_answer import calibrate
    return calibrate(d.p_over(need_line))


def _status_flag(name: str) -> str:
    """'out' (listed Out/Doubtful/reserve/inactive anywhere in the status file), 'questionable', 'ok' (file read, not listed) or 'unknown' (no fresh file). Never raises."""
    try:
        from syndicate.features.scenario import game_status as GS
        doc = GS.load()
        if not doc:
            return "unknown"
        found = "ok"
        for g in (doc.get("games") or {}).values():
            for t in ((g or {}).get("teams") or {}).values():
                for x in (t or {}).get("injuries") or []:
                    if TT.nk(x.get("name")) != TT.nk(name):
                        continue
                    stt = str(x.get("status") or "").lower()
                    if x.get("inactive") or x.get("list") == "reserve" or stt in ("out", "doubtful"):
                        return "out"
                    found = "questionable"
        return found
    except Exception:  # noqa: BLE001
        return "unknown"


def leg_status(leg: dict, w: dict, idx=None) -> dict:
    out: dict[str, Any] = {"state": "unknown", "actual": None, "need": None, "p": None, "why": [], "basis": None}
    pl = w["players"].get(nk(leg["player"]))
    st = w["state"]
    act = (pl or {}).get("actual", {}).get(leg["stat"], 0.0 if pl else None)
    if act is None and st.get("state", "in") != "post" and not st.get("final"):
        # a player with no line in the box yet has done nothing so far (the feed lists a player once he has a stat): count him at 0, unless the status file says he is not playing
        flag = _status_flag(leg["player"])
        if flag == "out":
            out["why"].append("He is listed out or inactive, so he is not playing; this leg can't be tracked")
            return out
        act = 0.0
        out["so_far_zero"] = True
        if flag == "unknown":
            out["why"].append("He has no line in the box score yet, so I count 0 so far; I couldn't confirm he is active")
        elif flag == "questionable":
            out["why"].append("He has no line in the box score yet (0 so far); he is listed questionable, and this assumes he plays")
    if act is None:
        out["why"].append("He isn't in the live box score yet")
        return out
    out["actual"] = act
    need = leg["line"] - act                                   # lines are x.5: over needs `need` more than 0
    out["need"] = int(math.floor(leg["line"])) + 1 - int(round(act)) if leg["stat"] in ("rec", "car", "att", "pass_td") else math.floor(leg["line"] + 1 - act)
    if leg["side"] == "over" and need < 0:
        out.update(state="done", p=1.0); return out
    if leg["side"] == "under" and need < 0:
        out.update(state="dead", p=0.0); return out
    if st.get("final"):
        out.update(state="done" if leg["side"] == "under" else "dead", p=1.0 if leg["side"] == "under" else 0.0); return out
    exp = expectation(leg["player"], leg["stat"])
    if exp is None:
        out["why"].append("No pregame expectation for him")
        return out
    if idx is None:
        try:
            from syndicate.features.scenario.answer import _props_index
            idx = _props_index()
        except Exception:  # noqa: BLE001
            idx = None
    if idx is None:
        out["why"].append("The similar-spots index isn't available")
        return out
    from syndicate.features.scenario.props import similar_spot
    side = pl["side"] if pl else leg.get("side_of_team")
    if side is None:                                       # not in the box yet: his side is the side of the box players who share his team
        ft = ((TT.form()["players"].get(nk(leg["player"])) or {}).get("team"))
        side = next((q.get("side") for q in w["players"].values() if ft and q.get("team") == ft), None)
        if side is None:
            out["why"].append("I can't tell which team's side he is on yet")
            return out
    margin = (st["home_pts"] - st["away_pts"]) if side == "home" else (st["away_pts"] - st["home_pts"])
    d = similar_spot(idx, stat=LIVE_STATS[leg["stat"]], t=elapsed(st), so_far=act, margin=margin, expect=exp)
    if d is None:
        out["why"].append("Nobody in the history looks enough like him in this spot")
        return out
    p_over = min(max(p_calibrated(d, leg["line"] - act), 0.01), 0.99)
    out.update(state="live", p=p_over if leg["side"] == "over" else 1 - p_over, mu=d.mean(), n=d.n, ess=d.ess,
               basis=f"past games at this clock and margin where a player like him had the same share of his usual total ({d.ess:.0f} close matches)")
    return out


SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv", "v"}


def last_name(name: str) -> str:
    parts = name.split()
    while len(parts) > 1 and parts[-1].lower() in SUFFIXES:
        parts.pop()
    return parts[-1]


def leg_text(leg: dict) -> str:
    last = last_name(leg["player"])
    if leg["side"] == "over":
        return f"{last} {int(math.floor(leg['line'])) + 1}+ {LABEL[leg['stat']]}"
    return f"{last} under {leg['line']:g} {LABEL[leg['stat']]}"


def need_text(leg: dict, s: dict) -> str:
    if s["state"] == "done":
        return f"made ({s['actual']:g})"
    if s["state"] == "dead":
        return f"lost ({s['actual']:g})"
    if s["state"] != "live":
        return s["why"][0] if s["why"] else "no live number"
    more = leg["line"] + 0.5 - s["actual"] if leg["side"] == "over" else None
    if leg["side"] == "over":
        return f"has {s['actual']:g}, needs {math.floor(leg['line'] + 1 - s['actual']) if leg['stat'] in ('rec_yds','rush_yds','pass_yds') else int(round(leg['line'] + 0.5 - s['actual']))} more"
    return f"has {s['actual']:g}, can add {math.floor(leg['line'] - s['actual'])} and stay under"


def usage_note(leg: dict, w: dict) -> str | None:
    pl = w["players"].get(nk(leg["player"]))
    if not pl:
        return None
    if leg["stat"] in ("rec", "rec_yds") and pl.get("tgt") is not None:
        tot = w["team_att"].get(pl["side"]) or 0
        return (f"{int(pl['tgt'])} of {pl['team']}'s {int(tot)} pass attempts have gone to him" if tot else f"{int(pl['tgt'])} targets")
    if leg["stat"] in ("car", "rush_yds"):
        c = pl["actual"].get("car")
        return f"{int(c)} carries" if c is not None else None
    return None


def game_line(w: dict) -> str:
    st, e = w["state"], w["event"]
    nick = lambda n: (n or "").split()[-1]
    if st.get("final"):
        return f"Final: {nick(e['away'])} {st['away_pts']}, {nick(e['home'])} {st['home_pts']}."
    p, c = int(st.get("period") or 1), float(st.get("clock_seconds") or 0)
    return f"{nick(e['away'])} {st['away_pts']}, {nick(e['home'])} {st['home_pts']}, Q{p} {int(c // 60)}:{int(c % 60):02d}." + feed_age(e)


def feed_age(e: dict, now: float | None = None) -> str:
    """' Feed 12 s old.' from the box file's own write time, so the age of what the answer rests on is always on screen."""
    from datetime import datetime
    try:
        age = (now if now is not None else time.time()) - datetime.fromisoformat(str(e["updated"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, TypeError, ValueError):
        return ""
    if age < 0:
        return ""
    return f" Feed {int(age)} s old." if age < 90 else f" Feed {age / 60:.0f} min old: the game may have moved since, so check it is still updating."


def pre_line(pl: dict) -> str | None:
    """What the ticket was before kickoff, in the same numbers the pregame ticket showed (the book's chance first; ours beside it, tested no better)."""
    pre = (pl or {}).get("pre") or {}
    if pre.get("main") != "book" or pre.get("book") is None:
        return None
    return f"Before kickoff the book gave this ticket {pct(pre['book'])}" + (f" (ours was {pct(pre['ours'])}, tested no better)" if pre.get("ours") is not None else "") + ". The number above is the live read of the game so far."


def numbers(legs: list[dict], w: dict, idx=None) -> dict:
    ss = [leg_status(l, w, idx) for l in legs]
    ps = [s["p"] for s in ss]
    joint = None if any(p is None for p in ps) else TT.joint(legs, ps)
    indep = None if any(p is None for p in ps) else math.prod(ps)
    return {"statuses": ss, "joint": joint, "indep": indep, "fair": american_of(1 / joint) if joint and 0 < joint < 1 else None}


def ladder(player: dict, stat: str) -> list[dict]:
    act = player["actual"].get(stat, 0.0)
    out = []
    step = {"rec": 1, "car": 1, "att": 1, "pass_td": 1, "rec_yds": 5, "rush_yds": 5, "pass_yds": 10}[stat]
    top = {"rec": 12, "car": 25, "att": 20, "pass_td": 4, "rec_yds": 120, "rush_yds": 120, "pass_yds": 250}[stat]
    n = step
    while n <= top:
        total = act + n
        base = {"rec": 1, "car": 1, "att": 1, "pass_td": 1}.get(stat)
        line = (total - 0.5) if base else (math.floor(total / step) * step - 0.5 + (0 if True else 0))
        out.append({"line": line if base else total - 0.5, "more": n})
        n += step
    return out


def make_leg(pl: dict, stat: str, line: float) -> dict:
    return {"kind": "player", "player": pl["name"], "team": pl["team"], "pos": "", "stat": stat, "side": "over", "line": line, "plus": math.floor(line) + 1, "source": "live"}


def _leg_options(w: dict, keys: list[str], stat_by_key: dict | None, idx=None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for k in keys:
        pl = w["players"].get(k)
        if not pl:
            continue
        stat = (stat_by_key or {}).get(k) or ("rec" if "rec" in pl["actual"] or pl.get("tgt") else "car" if "car" in pl["actual"] else "att")
        opts = []
        for step in ladder(pl, stat):
            leg = make_leg(pl, stat, step["line"])
            s = leg_status(leg, w, idx)
            if s["state"] == "live" and 0.2 <= s["p"] <= 0.95:
                opts.append({**leg, "_p": s["p"]})
        if opts:
            out[k] = opts
    return out


def _clean(combo) -> list[dict]:
    return [{k: v for k, v in c.items() if k != "_p"} for c in combo]


def choose_ticket(w: dict, keys: list[str], stat_by_key: dict | None, target: int | None, idx=None, pool: bool = False) -> tuple[list[dict] | None, str]:
    """Legs for a live ticket and a plain note when it is not what was asked.
    Named players: one leg each, the lines picked so the ticket clears the wanted payout with the sturdiest legs.
    A pool (nobody named): the sturdiest two or three legs from it; with a target, the combination that reaches it, else fewer legs, else a plain 'no such ticket'."""
    import itertools
    options = _leg_options(w, keys, stat_by_key, idx)
    if not options:
        return None, ""
    names = list(options)
    D = dec_of(target) if target else None
    sizes = ([len(names)] if not pool else [n for n in (3, 2) if n <= len(names)] or [len(names)])
    if not pool and len(names) > 1:
        sizes = [len(names)] + [n for n in range(len(names) - 1, 1, -1)]

    def scan(size: int):
        reach, closest = None, None
        for sub in itertools.combinations(names, size):
            for combo in itertools.product(*(options[k] for k in sub)):
                j = TT.joint(_clean(combo), [c["_p"] for c in combo])
                if j is None:
                    continue
                sides = {w["players"][k]["side"] for k in sub}
                minp = min(c["_p"] for c in combo)
                if D is not None:
                    edge = j * D
                    if edge >= 1.0:
                        sc = (abs(edge - 1.12), -minp, len(sides))
                        if reach is None or sc < reach[0]:
                            reach = (sc, combo, j)
                    cl = (abs(edge - 1.0), -minp)
                    if closest is None or cl < closest[0]:
                        closest = (cl, combo, j)
                else:
                    sc = (-round(minp, 2), len(sides), -j)
                    if reach is None or sc < reach[0]:
                        reach = (sc, combo, j)
        return reach, closest
    first_closest = None
    for i, size in enumerate(sizes):
        reach, closest = scan(size)
        if reach:
            note = ""
            if D is None:
                note = "You gave no payout to aim for, so these are the most likely legs I could find, not the biggest payout."
            elif i > 0:
                note = f"{sizes[0]} legs cannot reach {fmt_price(target)} at a fair price right now, so this is {size} legs that can."
            return _clean(reach[1]), note
        if first_closest is None:
            first_closest = closest
    combo = first_closest[1]
    return _clean(combo), f"No ticket from these players reaches {fmt_price(target)} at a fair price right now. This is the closest one."


def build_for_players(w: dict, keys: list[str], stat_by_key: dict | None, target: int | None, idx=None) -> list[dict] | None:
    return choose_ticket(w, keys, stat_by_key, target or 300, idx)[0]


def resolve_players(text: str, w: dict) -> list[str]:
    t = " " + nk(text) + " "
    hits = []
    for key in w["players"]:
        last = key.split()[-1]
        if f" {key} " in t or (len(last) >= 4 and f" {last} " in t):
            hits.append(key)
    return hits


def understand(text: str, state: dict, w: dict | None) -> dict:
    t = text.strip()
    tl = t.lower()
    price = parse_price(t)
    if w is None:
        return {"intent": "open", "text": t, "price": price}
    teams = {w["event"]["home"], w["event"]["away"]}
    keys = resolve_players(t, w)
    from syndicate.features.scenario.teams import nfl_abbr_for
    team_abbrs = {a for a in (nfl_abbr_for(w["event"]["home"]), nfl_abbr_for(w["event"]["away"])) if a}
    game = {"home": w["event"]["home"], "away": w["event"]["away"], "home_abbr": nfl_abbr_for(w["event"]["home"]), "away_abbr": nfl_abbr_for(w["event"]["away"])}
    legs = [l for l in TT.parse_legs(t, team_abbrs, game) if l["kind"] == "player"]
    placed = re.search(r"\b(i played|i placed|i bet|i took|i got|played|placed)\b", tl)
    if (state or {}).get("tbet") and (not (state or {}).get("legs") or re.search(r"\b(over|under|total|other side|opposite)\b", tl)) and not legs and re.search(r"\b(hedge|hedging|hedged|cash ?out|cashout|middle|get out|exit)\b", tl):
        om = re.search(r"\b(over|under|o|u)\s?(\d{2}(?:\.\d)?)\b", tl)
        return {"intent": "hedge", "price": price, "opp_line": float(om.group(2)) if om else None, "text": t}
    if not (state or {}).get("tbet") and not (state or {}).get("legs") and not legs and re.search(r"\b(hedge|hedging|cash ?out|cashout|get out of|middle)\b", tl) and not re.search(r"\b(under|over|o|u)\s?\d", tl):
        return {"intent": "hedge_help", "text": t}
    if not legs and not re.search(r"\\b(under|over|u|o)\\s?\\d", tl) and re.search(r"\b(what'?s|whats|what is|how'?s|how is|give me|show me|where'?s)\s+the\s+(total|line|over.?under|o/u|market|number)\b|\b(total|over.?under) (right )?now\b|^\s*(the )?total\??\s*$", tl):
        return {"intent": "totals_view", "text": t}
    tot = parse_total(tl, state)
    if tot and not legs:
        return {"intent": "total", "text": t, "price": price, **tot}
    sides = [l for l in TT.parse_legs(t, team_abbrs, game) if l["kind"] in ("spread", "side")]
    if sides and not legs:
        return {"intent": "game_side", "legs": sides, "price": price, "text": t}
    if AP.unpriced(tl):
        return {"intent": "no_price", "market": AP.unpriced(tl), "text": t}
    if re.match(r"^(tell me about|talk about|about)\b", tl) and not legs:
        return {"intent": "about", "keys": keys, "text": t}
    if re.search(r"\b(rebuild|redo (?:the|my|it)|build (?:it )?again|pick (?:the )?legs again)\b", tl) and not legs:
        return {"intent": "build", "keys": keys, "target": None, "rebuild": True, "text": t}
    special = AP.first(tl) if not legs else None
    if special in ("cashout", "watch", "needs", "rank"):
        return {"intent": "status", "text": t, "cashout": special == "cashout", "watch": special == "watch", "rank": special == "rank", "ask": tl}
    if not legs and re.search(r"\b(?:live )?props?\b", tl) and not re.search(r"\b(parlay|sgp|ticket|legs?)\b", tl):
        return {"intent": "props", "keys": keys, "text": t}
    if special == "replace":
        return {"intent": "swap", "keys": keys, "text": t}
    if special == "build":
        asks = AP.asks_of(tl)
        return {"intent": "build", "keys": keys, "target": asks.get("target"), "n": asks.get("n_legs"), "text": t}
    if legs and placed:
        return {"intent": "placed", "legs": legs, "price": price, "text": t}
    if legs and re.search(r"^(what|how|will|can|does|is|chance|odds)\b|\?\s*$", tl):
        return {"intent": "ask_legs", "legs": legs, "price": price, "text": t}
    if legs:
        return {"intent": "set_legs", "legs": legs, "price": price, "text": t}
    wants = bool(re.search(r"\blegs?\b|\bsgp\b|\bticket\b|\bparlay\b|\bbuild\b|\bcatchers?\b|\bwhat does\b|\bneeds?\b", tl)) and not re.search(r"\b(got|paid|shows?|boost)\b", tl)
    if not wants and (price.get("price") is not None or price.get("with_boost") is not None):
        return {"intent": "price", "price": price, "text": t}
    tg = re.search(r"[+]\s?(\d{3,4})\b", t)
    if wants or re.search(r"\b(live|in.?play|right now)\b", tl):
        return {"intent": "build", "keys": keys, "target": int(tg.group(1)) if tg else None, "text": t}
    if re.search(r"\b(driving|drive|touchdown|score[sd]?|scoring|lead|leading|trail|trailing|behind|help|hurt|run.?heavy|blow ?out|garbage)\b", tl):
        return {"intent": "flow", "text": t}
    if re.search(r"\b(swap|instead|replace|different|another|worse)\b", tl):
        return {"intent": "swap", "keys": keys, "text": t}
    if re.search(r"\b(status|where|how (is|are|'?s)|looking|update|refresh|latest|now|cash ?out)\b", tl):
        return {"intent": "status", "text": t}
    if re.search(r"\b(why)\b", tl):
        return {"intent": "why", "text": t}
    return {"intent": "unknown", "text": t}


# ---------------------------------------------------------------- game flow: how a score changes who throws (measured, see the findings note)
def _flow_table() -> dict:
    return TT._json("nfl_flow_pass_rate.json").get("rates") or {}


def margin_bucket(m: int) -> str:
    return "behind 9+" if m <= -9 else "behind 1-8" if m < 0 else "tied" if m == 0 else "ahead 1-8" if m <= 8 else "ahead 9+"


def pass_rate_at(period: int, margin: int) -> float | None:
    row = _flow_table().get(str(min(max(int(period), 1), 4)), {}).get(margin_bucket(margin))
    return row[0] if row else None


def team_margin(st: dict, side: str) -> int:
    return (st["home_pts"] - st["away_pts"]) if side == "home" else (st["away_pts"] - st["home_pts"])


def margin_words(m: int) -> str:
    return "tied" if m == 0 else f"{'ahead' if m > 0 else 'behind'} by {abs(m)}"


def flow_lines(w: dict, legs: list[dict], what_if: bool = True) -> list[str]:
    """For each team with a leg on the ticket: where the game stands, how often teams in that spot pass the rest of the game, and what an opponent score would do to it."""
    st, out, seen = w["state"], [], set()
    per = int(st.get("period") or 1)
    for l in legs:
        pl = w["players"].get(nk(l["player"]))
        if not pl or pl["side"] in seen or l["stat"] not in ("rec", "rec_yds", "att", "pass_yds", "car", "rush_yds"):
            continue
        seen.add(pl["side"])
        m = team_margin(st, pl["side"])
        r = pass_rate_at(per, m)
        if r is None:
            continue
        name = (w["event"]["home"] if pl["side"] == "home" else w["event"]["away"]).split()[-1]
        line = f"{name} {margin_words(m)}: teams in that spot pass about {round(r * 100)}% of the time the rest of the game."
        if what_if:
            td, fg = pass_rate_at(per, m - 7), pass_rate_at(per, m - 3)
            if td is not None and fg is not None and (round(td * 100) != round(r * 100) or round(fg * 100) != round(r * 100)):
                line += f" If the other side scores a touchdown that goes to about {round(td * 100)}%, a field goal about {round(fg * 100)}%."
        out.append(line)
    return out


def score_change_note(prev: dict | None, w: dict, legs: list[dict]) -> str | None:
    """Said once when the score moves: who scored and what it does to the passing of the teams on the ticket."""
    st = w["state"]
    if not prev or (prev.get("home_pts"), prev.get("away_pts")) == (st["home_pts"], st["away_pts"]):
        return None
    per = int(st.get("period") or 1)
    scorer = "home" if st["home_pts"] > prev["home_pts"] else "away" if st["away_pts"] > prev["away_pts"] else None
    if scorer is None:
        return None
    name = (w["event"]["home"] if scorer == "home" else w["event"]["away"]).split()[-1]
    gained = (st["home_pts"] - prev["home_pts"]) if scorer == "home" else (st["away_pts"] - prev["away_pts"])
    bits = [f"{name} scored {gained} ({game_line(w).rstrip('.')})."]
    seen = set()
    for l in legs:
        pl = w["players"].get(nk(l["player"]))
        if not pl or pl["side"] in seen:
            continue
        seen.add(pl["side"])
        m1, m0 = team_margin(st, pl["side"]), team_margin(prev, pl["side"])
        r1, r0 = pass_rate_at(per, m1), pass_rate_at(per, m0)
        if r1 is None or r0 is None:
            continue
        tname = (w["event"]["home"] if pl["side"] == "home" else w["event"]["away"]).split()[-1]
        if abs(r1 - r0) >= 0.01:
            bits.append(f"{tname} now {margin_words(m1)} (was {margin_words(m0)}): teams in that spot pass {round(r1 * 100)}% of the time, from {round(r0 * 100)}%, so {'more' if r1 > r0 else 'fewer'} attempts for his catches.")
    return " ".join(bits)


MISS = ("I didn't follow that. You can ask for a live ticket (for example three pass catchers, Watson, Golden and Smith, at +300), "
        "say what you played (Watson 3+ catches), or tell me the price you got.")


def new_state(game: dict | None = None) -> dict:
    return {"sport": "nfl_live", "game": game, "legs": [], "target": None, "boost": 0.25, "price_seen": None, "price_boosted": None, "placed": None, "n": 0}


def _prop_key(name: str) -> str:
    parts = [x for x in nk(name).split() if x not in SUFFIXES]
    return " ".join(parts)


def book_price_text(leg: dict, w: dict) -> str | None:
    """The best price across the books we record for this leg, with the age of the book's own quote. The exact line, else none (a different line is a different bet)."""
    props = (w.get("event") or {}).get("live_props") or {}
    want = _prop_key(leg["player"])
    for key, rows in props.items():
        name, _, stat = key.rpartition("|")
        if stat != leg["stat"] or _prop_key(name) != want:
            continue
        row = next((r for r in rows if abs(float(r["line"]) - float(leg["line"])) < 1e-6), None)
        quotes = [b for b in (row or {}).get(leg["side"]) or [] if b.get("age_s") is not None and b["age_s"] <= 1800]
        if not quotes:
            return None
        best = max(quotes, key=lambda b: dec_of(b["price"]))
        mins = best["age_s"] / 60
        age = f"{int(best['age_s'])} seconds old" if best["age_s"] < 90 else f"{mins:.0f} minutes old"
        old = " Check it is still up." if best["age_s"] > 120 else ""
        return f"Best price: {fmt_price(best['price'])} at {best['book']} ({age}).{old}"
    return None


def ticket_outcome(legs: list[dict], statuses: list[dict]) -> str | None:
    """A ticket whose result is already settled by its legs: say so in words, never as '0%' or a $0.00 cash-out."""
    dead = [(l, s) for l, s in zip(legs, statuses) if s["state"] == "dead"]
    if dead:
        l, s = dead[0]
        return f"This ticket is already lost: {leg_text(l)} is lost ({s['actual']:g})."
    if statuses and all(s["state"] == "done" for s in statuses):
        return "Every leg has landed: this ticket has won."
    return None


def no_chance_text(legs: list[dict], statuses: list[dict]) -> str:
    """Why there is no ticket number: name the leg(s) with no history match instead of printing a bare dash."""
    miss = [leg_text(l) for l, s in zip(legs, statuses) if s["state"] not in ("done", "dead", "live")]
    return ("No ticket chance yet: " + ", ".join(miss) + " has no close match in past games at this point, so I won't guess a number.") if miss else "No ticket chance yet."


def early_basis(s: dict, w: dict) -> str:
    """In the first 20 minutes the chance rests on fewer close past spots; say how many. (Tested 2026-12-27 on 18,800 held-out player-game checkpoints, 2024-26: the live chance
    beat the pregame chance from minute 5 on, and no blend toward the pregame chance helped, so the number is not blended; only its basis is stated.)"""
    try:
        if s.get("ess") and elapsed(w["state"]) < 1200:
            return f", from about {round(s['ess'])} close past spots"
    except Exception:  # noqa: BLE001
        pass
    return ""


def legs_blocks(legs: list[dict], w: dict, idx=None):
    tn = numbers(legs, w, idx)
    lines = []
    for l, s in zip(legs, tn["statuses"]):
        u = usage_note(l, w)
        bp = book_price_text(l, w) if s["state"] == "live" else None
        lines.append(f"{leg_text(l)}: {need_text(l, s)}" + (f"; {u}" if u else "") + (f". About {pct(s['p'])}" + early_basis(s, w) + "." if s["state"] == "live" else ".") + (f" {bp}" if bp else ""))
    return [{"type": "text", "text": "\n".join(lines)}], tn


# ---------------------------------------------------------------- live totals: first half / full game, one possession ahead
H1_WORDS = r"\b(?:1h|1st half|first half|first-half|1st-half|half total|the half)\b"
G_WORDS = r"\b(?:game total|full game|whole game|total points|the total|full-game)\b"
AFTER_WORDS = r"\b(?:punt(?:ed)?|field goal|fg|touchdown|td|turnover|empty|three and out|3 and out|scored|sacked|fumble|interception|they|drive ended|after the drive)\b"


def parse_total(tl: str, state: dict | None) -> dict | None:
    """A message about a first-half or game total: '1H under 18.5', 'u18.5 is now -105', 'thoughts on 1H total', 'check now they punted' (with a total already logged)."""
    had = (state or {}).get("tbet") or {}
    kind = "h1" if re.search(H1_WORDS, tl) else "g" if re.search(G_WORDS, tl) else None
    m = re.search(r"\b(under|over|u|o)\s?(\d{1,2}(?:\.\d)?)\b", tl) or re.search(r"\b(\d{1,2}(?:\.\d)?)\s?(under|over)\b", tl)
    side = line = None
    if m:
        a, b = m.groups()
        side, line = (a, b) if a in ("under", "over", "u", "o") else (b, a)
        side = "under" if side in ("under", "u") else "over"
        line = float(line)
        if line < 5 and kind is None:
            line = None
    sm = re.search(r"\$\s?(\d+(?:\.\d+)?)", tl)
    if had and sm and line is None and kind is None and re.search(r"\b(bet|on the|have|put|staked?|riding)\b", tl):
        return {"kind": had.get("kind"), "side": had.get("side"), "line": had.get("line"), "stake": float(sm.group(1))}
    if line is None and kind is None and re.search(r"\b(?:total|line) (?:is|at|now)\s*(?:2[89]|[3-6]\d)(?:\.\d)?\b", tl):
        kind = had.get("kind") or "g"   # 'total is 37.5': the live game line stated, no side given
    if line is None and kind is None and not (had and re.search(AFTER_WORDS, tl) and re.search(r"\b(check|now|again|update|recheck|thoughts|what about)\b", tl)):
        return None
    if line is not None and kind is None and not had and re.search(r"\b(yards?|yds|attempts?|catches|receptions?|carries|touchdowns?)\b", tl):
        return None
    if line is not None and kind is None and not had and line >= 28:
        kind = "g"
    if line is not None and kind is None and not had:
        kind = "h1" if line <= 27 else "g"
    lm = re.search(r"\b(?:live|current|book|books?|now)\s+(?:line|total)?\s*(?:is|at|:)?\s*(\d{1,2}(?:\.\d)?)\b(.{0,40})", tl) or re.search(r"\b(?:line|total) (?:is|at|now)\s*(\d{1,2}(?:\.\d)?)\b(.{0,40})", tl)
    gt = re.search(r"\btotal (?:is |of |was )?(\d{2}(?:\.\d)?)\b(?!\s?(?:under|over))", tl) if not (lm and kind == "g") else None
    if kind and had.get("kind") and kind != had["kind"] and line is None:
        had = {}                    # a different total than the one logged: nothing of the old bet carries over
    out = {"kind": kind or had.get("kind"), "side": side or had.get("side"), "line": line if line is not None else had.get("line")}
    if gt and 35 <= float(gt.group(1)) <= 65 and not (m and m.group(0) in gt.group(0)) and kind != "h1":
        out["game_total"] = float(gt.group(1))
    if lm:
        pv = [int(x.replace(" ", "")) for x in re.findall(r"([+-]\s?\d{3})", lm.group(2))]
        mk = {"line": float(lm.group(1)), "source": "typed"}
        if len(pv) >= 2:
            a, b = implied_of(pv[0]), implied_of(pv[1])      # over price first, under second
            mk["p_under"] = b / (a + b)
        else:
            mk["p_under"] = 0.5
            mk["assumed_even"] = True
        out["mkt"] = mk
        if line is None and kind is not None and out.get("line") is None:
            out["line"] = mk["line"]
    return out


def implied_of(american: float) -> float:
    return 100 / (american + 100) if american > 0 else -american / (-american + 100)


def half_time_left(st: dict, kind: str) -> float | None:
    if st.get("final"):
        return None
    p, c = int(st.get("period") or 1), float(st.get("clock_seconds") or 0.0)
    if kind == "h1":
        return None if p > 2 else (900.0 if p == 1 else 0.0) + c
    return None if p > 4 else (4 - p) * 900.0 + c


def best_price_text(lt: dict | None, side: str, line: float) -> str | None:
    """The best price across the books we record for this side at this line, with how old each quote is. Said before the opinion."""
    rows = [b for b in (lt or {}).get("books") or [] if b.get("line") == line and b.get(side) is not None and (b.get("age_s") is None or b["age_s"] <= 300)]
    if not rows:
        return None
    rows.sort(key=lambda b: -dec_of(b[side]))
    top = rows[0]
    age = f"{int(top['age_s'])} seconds old" if top.get("age_s") is not None else "age unknown"
    rest = ", ".join(f"{r['book']} {fmt_price(r[side])}" for r in rows[1:4])
    return f"Best price for the {side} {line:g} across the books we record: {fmt_price(top[side])} at {top['book']} ({age})." + (f" Others: {rest}." if rest else "") + " Quotes reach us up to about a minute after the book posts them."


def hedge_blocks(bet: dict, intent: dict, st: dict, w: dict, now: float | None, mkt: dict | None, lt: dict | None, newly: bool, label: str, line: float, side: str) -> list[dict]:
    """Dollars for hold, hedge and cash-out on a logged live total, and the exit plan the first time it is logged. Arithmetic plus the live line."""
    asked = intent.get("intent") == "hedge"
    if not (asked or newly) or bet.get("price") is None:
        return []
    if not bet.get("stake"):
        return [{"type": "text", "text": "How much did you stake? Say it like 'I have $125 on it' and I'll put hold, hedge and cash-out in dollars."}]
    stake, bp = float(bet["stake"]), bet["price"]
    out = []
    if newly and not asked:
        be = HG.even_out_price(bp)
        other = "over" if side == "under" else "under"
        mid = f"the {other} at a line 2 or more points {'below' if side == 'under' else 'above'} yours ({line:g}), so both bets can win" if True else ""
        out.append({"type": "text", "text": (f"Exit plan for {label} at {fmt_price(bp)}, ${stake:g}: act when the ball is past midfield, not in the red zone, because this feed runs a few minutes behind. "
                                              f"The {other} at {fmt_price(be)} or better gets you out even. For a both-win middle, look for {mid}. Ask 'hedge' or 'cash out' any time for the dollars.")})
    p_book = None if not mkt else (mkt["p_under"] if side == "under" else 1 - mkt["p_under"])
    ch = HG.usable_chance(now, p_book)
    if ch is None:
        return out
    capped = p_book is not None and now is not None and now > p_book + 0.005
    opp_price = intent.get("price", {}).get("price") if asked else None
    opp_line = intent.get("opp_line") if asked else None
    if opp_price is None and lt and lt.get("line") is not None:
        opp_price = lt.get("over" if side == "under" else "under")
        opp_line = opp_line or lt.get("line")
    opp_line = opp_line or line
    fair = HG.cash_out_fair(stake, bp, ch)
    msg = f"Your ${stake:g} on {label} at {fmt_price(bp)}: " + (f"I use the books' number, {pct(ch)}, not ours ({pct(now)}). " if capped else f"chance {pct(ch)}. ") + f"Fair cash-out about ${fair:,.0f}; an offer well under that is a bad sell."
    out.append({"type": "text", "text": msg})
    if opp_price is None:
        out.append({"type": "text", "text": f"Tell me the other side's price ('{'over' if side == 'under' else 'under'} {opp_line:g} +130') and I'll work out the hedge. At {fmt_price(HG.even_out_price(bp))} or better you are out even."})
        return out
    key = ((w["state"].get("home_pts"), w["state"].get("away_pts")), opp_price, opp_line)
    bad_gap = (side == "under" and opp_line > line) or (side == "over" and opp_line < line)
    if bad_gap:
        out.append({"type": "text", "text": f"The other side at {opp_line:g} is a worse line than yours ({line:g}): a total between them loses both bets, so that is not a hedge. Look for the other side at {line:g} or a lower/higher line the other way."})
        return out
    full, half = HG.hedge_numbers(stake, bp, opp_price), HG.hedge_numbers(stake, bp, opp_price, 0.5)
    rows = [f"Hold: {HG.money(stake * (HG.dec_of(bp) - 1))} if it lands, {HG.money(-stake)} if not.",
            f"Full hedge, ${full['hedge_stake']:,.0f} on the other side at {HG.money_price(opp_price)} ({opp_line:g}): {HG.money(full['if_bet_wins'])} if yours wins, {HG.money(full['if_hedge_wins'])} if theirs does.",
            f"Half hedge, ${half['hedge_stake']:,.0f}: {HG.money(half['if_bet_wins'])} or {HG.money(half['if_hedge_wins'])}."]
    if opp_line != line:
        m = HG.middle_numbers(stake, bp, opp_price)
        rows.append(f"Middle: if the total lands between {min(line, opp_line):g} and {max(line, opp_line):g}, both bets win: {HG.money(m['both_win'])}.")
    out.append({"type": "text", "text": "\n".join(rows)})
    adv = HG.advise(stake, bp, ch, opp_price, bet.get("rec"), key)
    bet["rec"] = adv
    out.append({"type": "text", "text": adv["text"]})
    return out


def total_reply(intent: dict, st: dict, w: dict) -> list[dict]:
    head = game_line(w)
    s = w["state"]
    bet = dict(st.get("tbet") or {})
    if intent.get("kind") and bet.get("kind") and intent["kind"] != bet["kind"] and intent.get("line") is None:
        bet = {}                    # 'thoughts on 1H total' while holding a game total: a different bet, so its line, price and stake do not carry over
    for k in ("kind", "side", "line"):
        if intent.get(k) is not None:
            bet[k] = intent[k]
    pr = intent.get("price") or {}
    newly = False
    if pr.get("price") is not None and intent.get("intent") != "hedge":
        newly = newly or bet.get("price") is None or bet.get("stake") is None
        bet["price"] = pr["price"]
    if intent.get("stake") or pr.get("stake"):
        newly = newly or bet.get("stake") is None
        bet["stake"] = intent.get("stake") or pr.get("stake")
    if intent.get("intent") != "hedge" and (intent.get("stake") or pr.get("stake") or pr.get("price") is not None):
        bet.pop("rec", None) if newly else None
    if intent.get("game_total"):
        bet["game_total"] = intent["game_total"]
    if intent.get("mkt"):
        bet["mkt"] = intent["mkt"]
    lt = ((w.get("event") or {}).get("live_totals") or {}).get(bet.get("kind") or "")
    mkt = bet.get("mkt") if (bet.get("mkt") or {}).get("source") == "typed" else None
    if mkt and mkt.get("assumed_even") and lt and lt.get("line") == mkt.get("line") and lt.get("over") is not None and lt.get("under") is not None:
        mkt = None                  # a line typed without prices, and the feed has that same line with prices: use the feed
    if lt and lt.get("line") is not None and not mkt:
        a, b = lt.get("over"), lt.get("under")
        mkt = {"line": lt["line"], "p_under": (implied_of(b) / (implied_of(a) + implied_of(b))) if a is not None and b is not None else 0.5, "source": "feed", "age_s": lt.get("age_s"), "book": lt.get("book")}
    if bet.get("price") is not None and bet.get("stake") and bet.get("kind") and bet.get("line") is not None:
        sig = f"{bet['kind']}:{bet.get('side') or 'under'}:{bet['line']}"
        if bet.get("sig") != sig or not bet.get("ref"):
            bet["ref"] = hashlib.sha1((sig + "|" + str((st.get("game") or {}).get("event_id")) + "|" + str(bet.get("price"))).encode()).hexdigest()[:16]
            bet["sig"] = sig
            bet.pop("logged_key", None)
    st["tbet"] = bet
    if not LT.available():
        return [{"type": "text", "text": "The totals tables are not loaded here, so I can't price a total."}]
    if bet.get("line") is None or not bet.get("kind"):
        return [{"type": "text", "text": head + " Which total? For example: 1H under 18.5, or game over 47.5."}]
    kind, side, line = bet["kind"], bet.get("side") or "under", float(bet["line"])
    label = ("first-half" if kind == "h1" else "full-game") + f" {side} {line:g}"
    T = half_time_left(s, kind)
    score = float((s.get("home_pts") or 0) + (s.get("away_pts") or 0))
    if T is None:
        return [{"type": "text", "text": head + (" The first half is over." if kind == "h1" else " The game is over.") + f" It finished {score:g} in that span, so {label} " + ("won." if (score < line) == (side == "under") else "lost.")}]
    from_odds = (w.get("event") or {}).get("game_total")
    from_live = (((w.get("event") or {}).get("live_totals") or {}).get("g") or {}).get("line")      # the books' live full-game line: better than a made-up 47.5
    total = float(bet.get("game_total") or from_odds or from_live or LT.DEFAULT_TOTAL)
    source = "stated" if bet.get("game_total") else "odds" if from_odds else "live" if from_live else "assumed"
    sit = s.get("situation") or {}
    y2g = sit.get("yards_to_goal") if sit.get("poss") else None
    if T < LT.MIN_SECONDS:
        return [{"type": "text", "text": head + f" Inside the last {int(LT.MIN_SECONDS // 60)}:{int(LT.MIN_SECONDS % 60):02d} of a {'half' if kind == 'h1' else 'game'} the points still to come depend on who has the ball, where, and the clock, and the average over all past games at this clock is too blunt to price (about a quarter of games add a field goal or more in the last 5 seconds of a half, mostly from kicks snapped as time runs out). I give no number here; ask me again before it, or use the live line."}]
    nd = LT.next_drive(kind, line, score, T, total, y2g, mkt)
    if nd is None:
        return [{"type": "text", "text": head + " I don't have enough past games at this clock to price that."}]
    flip = (lambda p: p) if side == "under" else (lambda p: None if p is None else 1 - p)
    mins = f"{int(T // 60)}:{int(T % 60):02d}"
    out = [{"type": "text", "text": head}]
    best = best_price_text(lt, side, line)
    if best:
        out.append({"type": "text", "text": best})
    if sit.get("poss"):
        team = (w["event"]["home"] if sit["poss"] == "home" else w["event"]["away"]).split()[-1]
        extra = f" Their last drive ended in a {str(sit['last_drive']).lower()}." if sit.get("last_drive") else ""
        out.append({"type": "text", "text": f"On the field: {team} have the ball, {sit.get('text') or ''} ({int(y2g)} yards from the goal).{extra} A drive from there uses about {round(nd['drive_seconds'] / 60, 1)} minutes. The feed runs about 40 seconds behind the play, so the TV may be ahead of this."})
    else:
        out.append({"type": "text", "text": "The feed doesn't show who has the ball, so I use an average drive start."})
    need = line - score - 0.5
    now = flip(nd["now"])
    msg = f"{label[0].upper() + label[1:]}: {score:g} points so far, {mins} left in the {'half' if kind == 'h1' else 'game'}. "
    msg += (f"The {side} needs {int(need) if need >= 0 else 0} or fewer more points." if side == "under" else f"The over needs {int(need) + 1} or more points.") if need >= -0.5 else "It has already been decided."
    msg += f" Chance now: {pct(now)} (fair line {LT.fair_line(now)})."
    if bet.get("price") is not None:
        dec = dec_of(bet["price"])
        edge = now * dec - 1
        msg += f" At {fmt_price(bet['price'])} you need {pct(1 / dec)}, so it is {'worth betting' if edge >= 0.03 else 'about fair' if edge > -0.03 else 'a bad price'} ({edge * 100:+.0f}% edge)."
    out.append({"type": "text", "text": msg})
    if mkt:
        age = (f", {mkt['book']}" if mkt.get("book") else "") + (f", updated {int(mkt['age_s'])} seconds ago" if mkt.get("age_s") is not None else "")
        out.append({"type": "text", "text": f"Centred on the live line: {mkt['line']:g} at about {pct(mkt['p_under'])} under{' (no prices given, so I took it as even)' if mkt.get('assumed_even') else ''}{age}. The past games only say how each next drive moves it."})
    else:
        out.append({"type": "text", "text": "No live line for this total in our quotes and none typed, so this is a rough count from past games at the same clock. Counts like this were less accurate than the live line and run high on overs. Tell me the live line ('live line 17.5 over -115 under -105') and I will centre on it."})
    names = {"empty": "nothing", "fg": "a field goal", "td": "a touchdown"}
    lines = []
    for k in ("empty", "fg", "td"):
        b = nd["branches"][k]
        pb = flip(b["p"])
        lines.append(f"{names[k]} ({round(b['prob'] * 100)}%): {pct(pb)}, fair {LT.fair_line(pb)}")
    out.append({"type": "text", "text": "Next drive ends in " + "; ".join(lines) + "."})
    b_empty, b_td = flip(nd["branches"]["empty"]["p"]), flip(nd["branches"]["td"]["p"])
    other = 'over' if side == 'under' else 'under'
    out.append({"type": "text", "text": f"After it: if nothing happens, keep it ({pct(b_empty)}). If it scores a touchdown it falls to {pct(b_td)}: that is when a cash-out above about {pct(b_td)} of the payout is worth taking, or you add the {other} at the new line."})
    out += hedge_blocks(bet, intent, st, w, now, mkt, lt, newly, label, line, side)
    out.append({"type": "text", "text": "The number uses past games at this clock and total only (field position changes how the drive ends, not the overall chance, which I measured and found adds almost nothing). " + LT.check_text() + (f" The game total is {total:g}" + (" (from our odds data)." if source == "odds" else " as you said." if source == "stated" else " (the books' live line, since we have no pregame total for this game)." if source == "live" else f": our odds data has no total for this game and no live line, so I assumed {total:g}. Tell me the real one ('total 44.5').") if True else "")})
    return out


def totals_view(w: dict) -> list[dict]:
    """The live total lines the books have right now, per book with ages, and the pregame total. No bet needed: the line is the first thing to know."""
    out = [{"type": "text", "text": game_line(w)}]
    lts = (w.get("event") or {}).get("live_totals") or {}
    pre = (w.get("event") or {}).get("game_total")
    for kind, name in (("g", "Full game"), ("h1", "First half")):
        lt = lts.get(kind)
        if not lt:
            out.append({"type": "text", "text": f"{name}: no fresh live line in our quotes right now." + (" The game is past that point." if kind == "h1" and int(w["state"].get("period") or 1) >= 3 else "")})
            continue
        rows = [b for b in lt.get("books") or [] if b.get("line") is not None and (b.get("age_s") is None or b["age_s"] <= 300)]
        per = "; ".join(f"{b['book']} {b['line']:g} (o {fmt_price(b['over']) if b.get('over') is not None else '?'}, u {fmt_price(b['under']) if b.get('under') is not None else '?'}, {int(b['age_s'])} s old)" if b.get("age_s") is not None else f"{b['book']} {b['line']:g}" for b in rows[:5])
        age = f", {int(lt['age_s'])} seconds old" if lt.get("age_s") is not None else ""
        out.append({"type": "text", "text": f"{name}: live line {lt['line']:g} ({lt.get('book') or 'books'}{age})." + (f" By book: {per}." if per else "")})
    if pre:
        out.append({"type": "text", "text": f"Before the game the total was {pre:g}."})
    out.append({"type": "text", "text": "Quotes reach us up to about a minute after a book posts them. Say 'under 55.5 at -110, $100' (or the over) and I'll price it and give the hedge and cash-out plan."})
    return out


def _reply(intent: dict, state: dict, w: dict | None, idx=None) -> tuple[list[dict], dict, bool]:
    st = dict(state or new_state())
    st["n"] = int(st.get("n") or 0) + 1
    it = intent["intent"]
    if w is None:
        return [{"type": "text", "text": "I don't have that game live right now."}], st, True
    head = game_line(w)
    if w["state"].get("final") and it in ("open", "build", "about", "props", "set_legs", "swap", "rebuild"):
        return [{"type": "text", "text": game_line(w) + " That game is over, so there is nothing to build on. Ask about a game that is on, or say 'status' to see how a ticket you logged finished."}], st, True
    if it in ("total", "hedge"):
        return total_reply(intent, st, w), st, True
    if it == "no_price":
        return [{"type": "text", "text": AP.NO_PRICE_TEXT.format(m=intent["market"])}], st, True
    if it == "totals_view":
        return totals_view(w), st, True
    if it == "hedge_help":
        return [{"type": "text", "text": head + " Tell me the bet, its price and your stake, for example \"I have $125 on the under 47.5 at -110\", and I'll give hold, hedge and cash-out in dollars from the live score and the books' live line."}], st, True
    if it == "game_side":
        names = ", ".join(l.get("team_name") or l.get("team") or "that side" for l in intent["legs"][:2])
        return ([{"type": "text", "text": head + f" I can't price a live spread or moneyline ({names}) yet: I have no live model for the side of a game, and no live spread quotes. What I can price now is the live game total, the first-half total and player props, and I can give the hedge and cash-out plan for a total you hold."}]
                + totals_view(w)[1:3] + [chips(("Best live props", "best live props right now"), ("Game total", "what is the total"))]), st, True

    def built_stamp():
        return {"home_pts": w["state"]["home_pts"], "away_pts": w["state"]["away_pts"], "period": w["state"].get("period"),
                "clock_seconds": w["state"].get("clock_seconds"), "line": head, "at": time.time()}

    def ticket(legs, intro, note=""):
        bl, tn = legs_blocks(legs, w, idx)
        st["built"] = built_stamp()
        out = [{"type": "text", "text": head}]
        fl = flow_lines(w, legs)
        if fl:
            out.append({"type": "text", "text": "Game script: " + " ".join(fl)})
        out.append({"type": "text", "text": intro})
        if note:
            out.append({"type": "text", "text": note})
        out += bl
        if tn["joint"] is not None:
            sides = {(w["players"].get(nk(l["player"])) or {}).get("side") for l in legs} - {None}
            linked = tn["indep"] and abs(tn["joint"] - tn["indep"]) > 0.003
            if linked:
                same = "legs on the same team move together, so I used past games for how often they hit together"
            elif len(sides) > 1:
                same = "I multiplied the chances; these are on both teams, so a run-heavy game helps one side's legs and hurts the other's, and they can pull against each other"
            else:
                same = "I multiplied the chances because I have no measured link between these players"
            out.append({"type": "text", "text": f"All {len(legs)} together: about {pct(tn['joint'])}, our estimate ({same}). That breaks even at {fmt_price(tn['fair'])}" + (f"; you want {fmt_price(st['target'])} or better." if st.get("target") else ".")})
        out.append({"type": "text", "text": "These chances are from past games in the same spot and are not proven live yet. " + ALN.graded_clause()})
        if st.get("placed"):
            out.append(chips(("Where are we", "where are we"), ("Cash out", "cash out"), ("Should I hedge", "should I hedge"), ("Why these", "why these legs")))
        else:
            ch = chips(("Swap a leg", "swap a leg"), ("Why these", "why these legs"), ("Status", "status"))
            ch["items"].insert(0, {"label": "I placed this", "turn": "", "placed_form": True})
            out.append(ch)
        return out

    if it in ("open", "build"):
        keys = intent.get("keys") or []
        pool = not keys
        if intent.get("rebuild") and not keys:
            keys = [nk(l["player"]) for l in st.get("legs") or []]
            pool = not keys
        if pool:
            # nobody named: the pass catchers and runners with the most usage so far
            cand = sorted(w["players"].items(), key=lambda kv: -((kv[1].get("tgt") or 0) + (kv[1]["actual"].get("car") or 0)))
            keys = [k for k, p in cand if (p.get("tgt") or 0) >= 3 or (p["actual"].get("car") or 0) >= 5][:6]
            if len(keys) < 2:
                return ([{"type": "text", "text": head + " I can't price a live ticket of player legs yet: nobody has enough catches or carries in this game to price. I also can't price a side (spread or moneyline) with a total live, because I have no live model for the side of a game."}]
                        + totals_view(w)[1:3] + [{"type": "text", "text": "What I can do now: price the live game total or first-half total (say 'under 55.5 at -110'), or list props once a few drives are in. Before the game I can build the full ticket."}]), st, True
        if intent.get("target"):
            st["target"] = intent["target"]
        legs, note = choose_ticket(w, keys, None, st.get("target"), idx, pool=pool)
        if not legs:
            who = ", ".join(k.title() for k in keys) if intent.get("keys") else "those players"
            return [{"type": "text", "text": head + f" I can't price {who}: no stats for them in this game yet."}], st, True
        st["legs"] = legs
        aim = (f"{len(legs)} legs aimed at about {fmt_price(st['target'])}:" if st.get("target") and not note.startswith("No ticket") else
               f"The closest I can do, {len(legs)} legs:" if st.get("target") else f"{len(legs)} legs:")
        return ticket(legs, aim, note), st, True
    if it == "set_legs":
        st["legs"] = intent["legs"]
        return ticket(st["legs"], "Using these legs:"), st, True
    if it == "about":
        fl = flow_lines(w, [{"player": p["name"], "stat": "rec"} for p in list(w["players"].values())[:0]])
        out = [{"type": "text", "text": head}]
        sit = w["state"].get("situation") or {}
        if sit.get("text"):
            out.append({"type": "text", "text": f"On the field: {sit['text']}."})
        out.append({"type": "text", "text": "What do you want on this game? I can build a live ticket, list the best live props, or check a first-half or game total."})
        out.append(chips(("Build a live ticket", f"build me a live parlay for {w['event']['away'].split()[-1]} {w['event']['home'].split()[-1]}"), ("Best live props", "best live props right now"), ("Game total", "total is ")))
        return out, st, True
    if it == "props":
        return props_reply(intent.get("keys") or [], w, idx), st, True
    if it == "ask_legs":
        legs = intent["legs"]
        bl, tn = legs_blocks(legs, w, idx)
        out = [{"type": "text", "text": head}]
        fl = flow_lines(w, legs)
        if fl:
            out.append({"type": "text", "text": "Game script: " + " ".join(fl)})
        out += bl
        pr = (intent.get("price") or {}).get("price")
        if len(legs) == 1 and tn["statuses"][0]["p"] is not None:
            p1 = tn["statuses"][0]["p"]
            out.append({"type": "text", "text": f"Price to beat: {fmt_price(american_of(1 / p1))} (our chance {pct(p1)})." + (
                f" At {fmt_price(pr)} you need {pct(1 / dec_of(pr))}, so it is {'a good price' if p1 * dec_of(pr) - 1 >= 0.05 else 'about fair' if p1 * dec_of(pr) - 1 > -0.05 else 'too expensive'} ({(p1 * dec_of(pr) - 1) * 100:+.0f}% edge)." if pr is not None else " Tell me the price you see and I'll say if it beats that.")})
        out.append({"type": "text", "text": "A look only; your ticket is unchanged."})
        return out, st, True
    if it in ("placed", "price"):
        legs = intent.get("legs") or st.get("legs")
        if not legs:
            return [{"type": "text", "text": "Which legs is that price for?"}], st, True
        st["legs"] = legs
        pr = intent["price"]
        tn = numbers(legs, w, idx)
        if pr.get("price") is None:
            bl, _ = legs_blocks(legs, w, idx)
            return [{"type": "text", "text": head}] + bl + [{"type": "text", "text": "What price did you get, and was it with the boost?"}], st, True
        boost = pr.get("boost") or st.get("boost") or 0.25
        boosted = bool(pr.get("with_boost"))
        dec = dec_of(pr["price"])
        plain = 1 + (dec - 1) / (1 + boost) if boosted else dec
        st.update(price_seen=pr["price"], price_boosted=boosted, boost=boost)
        prior = st.get("placed") or {}
        st["placed"] = {**({"pre": prior["pre"]} if prior.get("pre") else {}), "legs": legs, "price": pr["price"], "boosted": boosted, "dec": dec, "last": [s["state"] for s in tn["statuses"]], "stake": pr.get("stake") or prior.get("stake"),
                        "score": {"home_pts": w["state"]["home_pts"], "away_pts": w["state"]["away_pts"]}, "joint": tn["joint"]}
        sig = "|".join(f"{nk(l['player'])}:{l['stat']}:{l['side']}:{l['line']}" for l in legs)
        st["placed"]["sig"] = sig
        from syndicate.features.shared import ask_bets as AB
        st["placed"]["ref"] = AB.ticket_ref(st.get("game") or {}, legs, pr["price"])
        if prior.get("ref") == st["placed"]["ref"] and prior.get("logged_key"):
            st["placed"]["logged_key"] = prior["logged_key"]
        j = tn["joint"]
        bl, _ = legs_blocks(legs, w, idx)
        msg = f"Noted at {fmt_price(pr['price'])}{' boosted' if boosted else ''}."
        done = ticket_outcome(legs, tn["statuses"])
        if done and "lost" in done:
            msg += " " + done                      # a lost ticket has no chance to compare with the price
        elif j is not None:
            edge = j * dec - 1
            msg += f" About {pct(j)} by my numbers; that price needs {pct(1 / dec)}, so it is {'ahead' if edge >= 0.08 else 'slightly ahead' if edge >= 0 else 'behind' if edge < -0.05 else 'about fair'}" + (f" ({fmt_price(american_of(plain))} before the boost)." if boosted else ".")
        if done and "lost" not in done:
            msg += " " + done
        return [{"type": "text", "text": head}] + bl + [{"type": "text", "text": msg}, {"type": "text", "text": "I'll keep following it here. Untested. " + ALN.saved_line()},
                                                                      chips(("Where are we", "where are we"), ("Cash out", "cash out"), ("Should I hedge", "should I hedge"))], st, True
    if it == "status":
        if not st.get("legs"):
            return [{"type": "text", "text": head + " No ticket yet."}], st, True
        bl, tn = legs_blocks(st["legs"], w, idx)
        done = ticket_outcome(st["legs"], tn["statuses"])
        extra = done or (f"Ticket: about {pct(tn['joint'])} (our estimate)." if tn["joint"] is not None else no_chance_text(st["legs"], tn["statuses"]))
        out = [{"type": "text", "text": head}] + bl + [{"type": "text", "text": extra.strip()}]
        pl = st.get("placed") or {}
        pre_t = pre_line(pl)
        if pre_t:
            out.append({"type": "text", "text": pre_t})
        tb = st.get("tbet") or {}
        if intent.get("cashout"):
            if done:
                out.append({"type": "text", "text": "There is nothing left to cash out or hedge on a settled ticket." if "lost" in done else "It has won: nothing to hedge."})
            elif pl.get("dec") and tn["joint"] is not None:
                fair = tn["joint"] * pl["dec"]
                out.append({"type": "text", "text": f"Fair cash-out about ${fair:.2f} per $1 staked (from our estimate of the ticket)" + (f" (${fair * pl['stake']:.2f} on ${pl['stake']:g})" if pl.get("stake") else "") + ". An offer below that is a bad sell."})
            elif pl.get("dec") and tn["joint"] is None:
                out.append({"type": "text", "text": "I can't put a cash-out on this ticket yet: one leg has no close match in past games, so the ticket has no number. Your price and stake are noted."})
            else:
                out.append({"type": "text", "text": "Tell me the price you played and the stake (for example 'I got +150, $20') and I'll put a fair cash-out next to the offer."})
        if intent.get("cashout") and tb.get("price") is not None and tb.get("line") is not None:
            out.append({"type": "text", "text": f"That is your ticket. For your {'first-half' if tb.get('kind') == 'h1' else 'full-game'} {tb.get('side') or 'under'} {float(tb['line']):g} bet at {fmt_price(tb['price'])}, say 'hedge my total'."})
        if intent.get("rank"):
            rt = rank_text(st["legs"], tn["statuses"], intent.get("ask") or "")
            if rt:
                out.append({"type": "text", "text": rt})
        if intent.get("watch"):
            out.append({"type": "text", "text": "I follow it on this page while it is open: I say when a leg is made or lost, and when the score moves what the passing looks like. I can't send a message when the page is closed, and this feed has no injury news."})
        return out, st, True
    if it == "flow":
        legs = st.get("legs") or []
        fl = flow_lines(w, legs) if legs else []
        if not fl:
            return [{"type": "text", "text": head + " Put a ticket together first and I'll tell you how the game flow affects it."}], st, True
        return [{"type": "text", "text": head}, {"type": "text", "text": " ".join(fl)},
                {"type": "text", "text": "That is the measured effect of the score and quarter on passing, across 32,000 drives. The score matters, not the touchdown itself. A long drive also burns snaps, which this does not separate out."}], st, True
    if it == "swap":
        legs = st.get("legs") or []
        if not legs:
            return [{"type": "text", "text": "There's no ticket yet."}], st, True
        tn = numbers(legs, w, idx)
        gone = next((l for l in legs if nk(l["player"]) in (intent.get("keys") or [])), None) or min(zip(legs, tn["statuses"]), key=lambda x: x[1]["p"] if x[1]["p"] is not None else 2)[0]
        taken = {nk(l["player"]) for l in legs}
        pool = [k for k, p in sorted(w["players"].items(), key=lambda kv: -(kv[1].get("tgt") or 0)) if k not in taken and (p.get("tgt") or 0) >= 2][:3]
        keep = [l for l in legs if l is not gone]
        new = build_for_players(w, [nk(l["player"]) for l in keep] + pool[:1], None, st.get("target") or 300, idx) if pool else None
        if not new:
            return [{"type": "text", "text": "Nothing else fits."}], st, True
        st["legs"] = new
        return ticket(new, f"Swapped {leg_text(gone)}:"), st, True
    if it == "why":
        legs = st.get("legs") or []
        tn = numbers(legs, w, idx)
        return [{"type": "text", "text": "\n".join(f"{leg_text(l)}: {s.get('basis') or '; '.join(s['why'])}" for l, s in zip(legs, tn["statuses"]))}], st, True
    return [{"type": "text", "text": MISS}], st, False


def props_reply(keys: list[str], w: dict, idx=None, n: int = 5) -> list[dict]:
    """Single live props: for the players with the most usage (or the ones named), the line nearest a 60% chance, with has/needs, why, and the price to beat."""
    head = game_line(w)
    pool = keys or [k for k, p in sorted(w["players"].items(), key=lambda kv: -((kv[1].get("tgt") or 0) + (kv[1]["actual"].get("car") or 0))) if (p.get("tgt") or 0) >= 3 or (p["actual"].get("car") or 0) >= 5][:n]
    if not pool:
        return [{"type": "text", "text": head + " It is too early for live props: nobody has enough catches or carries yet to price. Ask again after a few drives."}]
    out = [{"type": "text", "text": head}]
    fl = flow_lines(w, [{"player": w["players"][k]["name"], "stat": "rec"} for k in pool if k in w["players"]][:2], what_if=True)
    if fl:
        out.append({"type": "text", "text": "Game script: " + " ".join(fl)})
    rows = []
    for k, opts in _leg_options(w, pool, None, idx).items():
        best = min(opts, key=lambda o: abs(o["_p"] - 0.6))
        leg = {k2: v for k2, v in best.items() if k2 != "_p"}
        s = leg_status(leg, w, idx)
        u = usage_note(leg, w)
        rows.append(f"{leg_text(leg)}: {need_text(leg, s)}" + (f"; {u}" if u else "") + f". About {pct(best['_p'])}; price to beat {fmt_price(american_of(1 / best['_p']))}." + (" " + (book_price_text(leg, w) or "")).rstrip())
    if not rows:
        return [{"type": "text", "text": head + " I can't price those players: no stats for them in this game yet."}]
    out.append({"type": "text", "text": "\n".join(rows)})
    out.append({"type": "text", "text": ("Where a book price is shown it is the best across the books we record, by the book's own update time; " if (w.get("event") or {}).get("live_props") else "I have no live book prices for this game, so ") + "'price to beat' is our fair price: take a prop only at that price or better. Tell me the price you see ('Kincaid 7+ at +120') and I'll say if it clears it. Chances are from past games in the same spot and are not proven live yet."})
    return out


def stale_note(st: dict, w: dict, now: float | None = None) -> str | None:
    """Said when the game has moved since a ticket was built: what it was built on, how long ago, and what changed."""
    b = (st or {}).get("built")
    if not b or not st.get("legs"):
        return None
    s = w["state"]
    if (b.get("home_pts"), b.get("away_pts")) == (s["home_pts"], s["away_pts"]) and b.get("period") == s.get("period"):
        return None
    mins = max(0, int(((now if now is not None else time.time()) - float(b.get("at") or 0)) // 60))
    age = "just now" if mins < 1 else f"{mins} minute{'s' if mins != 1 else ''} ago"
    return f"This ticket was built on {b.get('line', '').rstrip('.')} ({age}). The game has moved: it is now {game_line(w).rstrip('.')}. The chances below use the game now; say 'rebuild' to pick the legs again on it."


def reply(intent: dict, state: dict, w: dict | None, idx=None) -> tuple[list[dict], dict, bool]:
    note = stale_note(state, w) if w is not None and intent.get("intent") in ("status", "ask_legs", "placed", "price", "why", "flow") else None
    blocks, st, ok = _reply(intent, state, w, idx)
    if note:
        blocks = [{"type": "text", "text": note}] + blocks
    return blocks, st, ok


def total_chance(bet: dict, w: dict) -> dict | None:
    """The chance of a logged total bet now, from the same tables and the live line total_reply uses (None when it cannot be priced: over, inside the last 2:30, no tables)."""
    if not LT.available() or bet.get("line") is None or not bet.get("kind"):
        return None
    s = w["state"]
    kind, side, line = bet["kind"], bet.get("side") or "under", float(bet["line"])
    T = half_time_left(s, kind)
    if T is None or T < LT.MIN_SECONDS:
        return None
    lt = ((w.get("event") or {}).get("live_totals") or {}).get(kind)
    mkt = bet.get("mkt") if (bet.get("mkt") or {}).get("source") == "typed" else None
    if mkt and mkt.get("assumed_even") and lt and lt.get("line") == mkt.get("line") and lt.get("over") is not None and lt.get("under") is not None:
        mkt = None
    if lt and lt.get("line") is not None and not mkt:
        a, b = lt.get("over"), lt.get("under")
        mkt = {"line": lt["line"], "p_under": (implied_of(b) / (implied_of(a) + implied_of(b))) if a is not None and b is not None else 0.5, "source": "feed"}
    score = float((s.get("home_pts") or 0) + (s.get("away_pts") or 0))
    total = float(bet.get("game_total") or (w.get("event") or {}).get("game_total") or LT.DEFAULT_TOTAL)
    sit = s.get("situation") or {}
    nd = LT.next_drive(kind, line, score, T, total, sit.get("yards_to_goal") if sit.get("poss") else None, mkt)
    if nd is None:
        return None
    now = nd["now"] if side == "under" else 1 - nd["now"]
    p_book = None if not mkt else (mkt["p_under"] if side == "under" else 1 - mkt["p_under"])
    return {"p": now, "p_book": p_book, "use": HG.usable_chance(now, p_book), "label": ("first-half" if kind == "h1" else "full-game") + f" {side} {line:g}"}


ALERT_MAX_AGE_S = 120.0


def alert_blocks(st: dict, w: dict, alerts: list[dict], now: float | None = None) -> list[dict]:
    """Banner bubbles for alerts (from <data root>/scenario/live_alerts.json) on THIS game that the chat has not shown yet: the time, what probably happened, and what it
    means for the logged total bet (chance now, hedge or cash-out in dollars). Each alert id is shown once."""
    seen = int(st.get("alert_seen") or 0)
    ev = w.get("event") or {}
    from datetime import datetime, timezone
    t_now = now if now is not None else time.time()

    def fresh(a):
        try:
            return 0 <= t_now - datetime.fromisoformat(str(a["at"]).replace("Z", "+00:00")).timestamp() <= ALERT_MAX_AGE_S
        except (KeyError, ValueError):
            return False
    # an alert older than about two minutes is not news: a reopened page must not show it as new
    mine = [a for a in alerts or [] if int(a.get("id") or 0) > seen and _alert_is_here(a, ev) and fresh(a)]
    out = []
    for a in sorted(mine, key=lambda x: int(x["id"])):
        st["alert_seen"] = max(int(st.get("alert_seen") or 0), int(a["id"]))
        lines = [f"Heads up ({{{{t:{a.get('at')}}}}}): {a.get('text') or 'the odds just moved sharply'}"]
        bet = st.get("tbet") or {}
        tc = total_chance(bet, w) if bet.get("price") is not None else None
        if tc:
            line = f"Your {tc['label']} at {fmt_price(bet['price'])}: chance now {pct(tc['use'])}" + (f" (books {pct(tc['p_book'])})" if tc.get("p_book") is not None and abs(tc["p_book"] - tc["p"]) > 0.005 else "") + "."
            if bet.get("stake"):
                fair = HG.cash_out_fair(float(bet["stake"]), bet["price"], tc["use"])
                line += f" Fair cash-out about ${fair:,.0f}; ask 'hedge' with the other side's price for the dollars."
            lines.append(line)
        elif bet.get("price") is not None:
            lines.append("I can't price your total bet right now (too close to the end of the half or game).")
        legs = (st.get("placed") or {}).get("legs") or st.get("legs") or []
        if legs:
            tn = numbers(legs, w)
            if tn["joint"] is not None:
                lines.append(f"Your ticket: about {pct(tn['joint'])} now (our estimate). The feed may be behind the play, so check the field before acting.")
        out.append({"type": "text", "text": "\n".join(lines)})
    return out


def _alert_is_here(a: dict, ev: dict) -> bool:
    if str(a.get("event_id") or "") == str(ev.get("event_id") or ""):
        return True
    nick = lambda n: str(n or "").split()[-1].lower() if n else ""
    return bool(a.get("home") and a.get("away") and nick(a["home"]) == nick(ev.get("home")) and nick(a["away"]) == nick(ev.get("away")))


def follow(state: dict, w: dict | None, idx=None, alerts: list[dict] | None = None, now: float | None = None) -> tuple[list[dict], dict]:
    st = dict(state or {})
    if w is None:
        return [], st
    blocks: list[dict] = []
    bet = dict(st.get("tbet") or {})
    if bet.get("price") is not None:
        sc = [w["state"]["home_pts"], w["state"]["away_pts"]]
        if bet.get("seen_score") is not None and bet["seen_score"] != sc:
            tc = total_chance(bet, w)
            if tc:
                msg = f"Score now {game_line(w).rstrip('.')}. Your {tc['label']} at {fmt_price(bet['price'])}: chance {pct(tc['use'])} (it was {pct(bet['seen_chance'])})." if bet.get("seen_chance") is not None else f"Score now {game_line(w).rstrip('.')}. Your {tc['label']}: chance {pct(tc['use'])}."
                if bet.get("stake"):
                    msg += f" Fair cash-out about ${HG.cash_out_fair(float(bet['stake']), bet['price'], tc['use']):,.0f}."
                blocks.append({"type": "text", "text": msg})
                bet["seen_chance"] = tc["use"]
        elif bet.get("seen_score") is None:
            tc = total_chance(bet, w)
            bet["seen_chance"] = tc["use"] if tc else None
        bet["seen_score"] = sc
        if w["state"].get("final") and not bet.get("final_said"):
            T = w["state"]["home_pts"] + w["state"]["away_pts"]
            blocks.append({"type": "text", "text": f"Final {game_line(w).rstrip('.')}. Your {'first-half' if bet.get('kind') == 'h1' else 'full-game'} {bet.get('side') or 'under'} {bet.get('line'):g}: " + ("see the half score" if bet.get("kind") == "h1" else ("won." if (T < bet["line"]) == ((bet.get("side") or "under") == "under") else "lost."))})
            bet["final_said"] = True
        st["tbet"] = bet
    blocks += alert_blocks(st, w, alerts or [], now)
    pl = st.get("placed")
    if not pl:
        return blocks, st
    tn = numbers(pl["legs"], w, idx)
    news = []
    note = score_change_note(pl.get("score"), w, pl["legs"])
    if note:
        news.append(note)
    pl["score"] = {"home_pts": w["state"]["home_pts"], "away_pts": w["state"]["away_pts"]}
    prev = pl.get("last") or []
    for i, (l, s) in enumerate(zip(pl["legs"], tn["statuses"])):
        if i < len(prev) and prev[i] != s["state"] and s["state"] in ("done", "dead"):
            news.append(f"{leg_text(l)} is {'made' if s['state'] == 'done' else 'lost'} ({s['actual']:g}).")
    if w["state"].get("final") and not pl.get("final_said"):
        news.append("Final. " + ("All legs landed: the ticket won." if all(s["state"] == "done" for s in tn["statuses"]) else "The ticket lost."))
        pl["final_said"] = True
    pl["last"] = [s["state"] for s in tn["statuses"]]
    st["placed"] = pl
    if not news:
        return blocks, st
    extra = f" Ticket now about {pct(tn['joint'])} (our estimate)." if tn["joint"] is not None and any(s["state"] == "live" for s in tn["statuses"]) else ""
    return blocks + [{"type": "text", "text": " ".join(news) + extra}], st
