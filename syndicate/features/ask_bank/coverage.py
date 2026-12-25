"""Run the bank through the CURRENT Ask engines (offline fixtures, no network) and say which phrasings are understood.

Engines: ticket_talk (NFL pregame), live_nba_talk (NBA live), live_nfl_talk (NFL live). A sport/phase pair with no engine is reported as 'no engine'.
'understood' = the engine returned a real intent (not unknown / fallthrough). 'expected' = that intent is one the type lists for the engine
(only for types that declare `expect`). Neither says the ANSWER is right; they say the parser reaches the right handler.
Fixtures mirror tests/test_ticket_talk.py, test_live_nba_talk.py, test_live_nfl_talk.py (offer lines and prices are fixtures, not quotes).
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import datetime

SLOTS = {
    "nfl_pre": {"player": "Odunze", "player2": "Watson", "team": "Bears", "opp": "Packers", "stat": "receptions", "line": "3.5", "price": "+150", "n": "7", "sport": "football"},
    "nba_live": {"player": "Brunson", "player2": "Hart", "team": "Knicks", "opp": "Spurs", "stat": "points", "line": "19.5", "price": "+300", "n": "7", "sport": "basketball"},
    "nfl_live": {"player": "Watson", "player2": "Golden", "team": "Packers", "opp": "Bears", "stat": "receptions", "line": "2.5", "price": "+300", "n": "7", "sport": "football"},
}
SUSPECT = {"placed", "reset"}   # these change the ticket: reaching them from a question is a wrong parse
UNREAD = {"unknown", "fallthrough", None, ""}


def fill(text: str, ctx: str) -> str:
    s = SLOTS[ctx]
    return re.sub(r"\{(\w+)\}", lambda m: s.get(m.group(1), m.group(0)), text)


def fill_all(types: list[dict]) -> None:
    return None


def contexts_for(t: dict) -> list[str]:
    out = []
    if "nfl" in t["sports"] and "pregame" in t["phases"]:
        out.append("nfl_pre")
    if "nba" in t["sports"] and "live" in t["phases"]:
        out.append("nba_live")
    if "nfl" in t["sports"] and "live" in t["phases"]:
        out.append("nfl_live")
    return out


# ----------------------------------------------------------------- fixtures
def _nfl_pre():
    from syndicate.features.scenario import ticket_talk as T
    game = {"event_id": "E1", "home": "Chicago Bears", "away": "Green Bay Packers", "home_abbr": "CHI", "away_abbr": "GB"}

    def P(player, team, pos, stat, line, side="over", mkt=0.5, dk=None, fan=None):
        return {"kind": "player", "player": player, "team": team, "pos": pos, "stat": stat, "line": line, "side": side, "p_market": mkt, "prices": {"draftkings": dk, "fanatics": fan}}
    offers = [P("Josh Jacobs", "GB", "RB", "car", 15.5, dk=-130, fan=-125), P("Christian Watson", "GB", "WR", "rec", 3.5, mkt=0.62, fan=105), P("Rome Odunze", "CHI", "WR", "rec", 3.5, mkt=0.72, dk=-250),
              P("Jordan Love", "GB", "QB", "att", 29.5, mkt=0.45, dk=110), P("Caleb Williams", "CHI", "QB", "att", 30.5, mkt=0.6, dk=-110), P("Kyle Monangai", "CHI", "RB", "rush_yds", 29.5, mkt=0.78, fan=-300),
              {"kind": "total", "side": "under", "line": 57.0, "p_market": 0.73, "prices": {"draftkings": -250}}, {"kind": "side", "side": "win", "team": "CHI", "line": None, "p_market": 0.62, "prices": {"draftkings": -165}},
              {"kind": "spread", "side": "home", "line": -3.2, "p_market": 0.5, "prices": {}}]
    story = {"spread": -3.2, "total": 47.5, "game_total": 47.5, "notes": []}
    seen: dict = {}
    orig = T.intent_of

    def spy(tl, named, pp):
        r = orig(tl, named, pp)
        seen["intent"] = r
        return r
    state0 = T.talk("open packers bears", None, offers, story, [game])["state"]

    def run(text: str):
        seen.clear()
        T.intent_of = spy
        try:
            r = T.talk(text, state0, offers, story, [game])
        finally:
            T.intent_of = orig
        blocks = r.get("blocks") or []
        if blocks and blocks[0].get("type") == "fallthrough":
            return "fallthrough", False
        return seen.get("intent", "answered"), True
    return run


def _nba_live():
    from syndicate.features.scenario import live_nba_sources as NS
    from syndicate.features.scenario import live_nba_talk as T
    ev = {"event_id": "E9", "home": "New York Knicks", "away": "San Antonio Spurs"}

    def p(name, side, mn, pf, pts, reb=3, ast=3):
        return {"name": name, "side": side, "min": mn, "pf": pf, "pts": pts, "reb": reb, "ast": ast, "on": True, "starter": True}
    box = {"games": {"1": {"home": ev["home"], "away": ev["away"], "updated": "2026-12-25T19:00:00Z", "period": 3, "clock_seconds": 62, "home_pts": 61, "away_pts": 68, "final": False,
                           "players": [p("Jalen Brunson", "home", 28, 1, 16), p("Josh Hart", "home", 26, 3, 11), p("Karl-Anthony Towns", "home", 26, 4, 15), p("Mikal Bridges", "home", 26, 2, 4),
                                       p("Victor Wembanyama", "away", 24, 2, 23), p("Devin Vassell", "away", 27, 2, 10), p("Stephon Castle", "away", 21, 3, 3)]}}}
    w = NS.world_for(ev, grid={"cards": []}, state=None, box=box, now=datetime.fromisoformat("2026-12-25T19:00:20+00:00").timestamp())
    st = T.new_state(ev)

    def run(text: str):
        it = T.understand(text, st, w, [ev])
        intent = it.get("intent")
        try:
            T.reply(it, st, w, [ev])
        except Exception as exc:  # noqa: BLE001
            return f"ERROR:{type(exc).__name__}", False
        return intent, intent not in UNREAD
    return run


def _nfl_live():
    from syndicate.features.scenario import live_nfl_talk as N
    game = {"event_id": "G1", "home": "Chicago Bears", "away": "Green Bay Packers", "period": 3, "clock_seconds": 657, "home_pts": 7, "away_pts": 10, "final": False, "state": "in",
            "players": [{"name": "Jordan Love", "side": "away", "team": "GB", "att": 22, "comp": 12, "pass_yds": 150, "pass_td": 1}, {"name": "Matthew Golden", "side": "away", "team": "GB", "rec": 3, "rec_yds": 48, "tgt": 4},
                        {"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4}, {"name": "Jonnu Smith", "side": "away", "team": "GB", "rec": 5, "rec_yds": 35, "tgt": 5},
                        {"name": "Kyle Monangai", "side": "home", "team": "CHI", "car": 8, "rush_yds": 36}]}
    w = N.world_from_box(game)
    st = N.new_state({"home": game["home"], "away": game["away"]})

    def run(text: str):
        it = N.understand(text, st, w)
        intent = it.get("intent")
        try:
            N.reply(it, st, w)
        except Exception as exc:  # noqa: BLE001
            return f"ERROR:{type(exc).__name__}", False
        return intent, intent not in UNREAD
    return run


RUNNERS = {"nfl_pre": _nfl_pre, "nba_live": _nba_live, "nfl_live": _nfl_live}
ENGINE_KEY = {"nfl_pre": "ticket", "nba_live": "nba_live", "nfl_live": "nfl_live"}


def evaluate(types: list[dict], which: str = "dev") -> dict:
    """which: dev (phrasings the parser author may tune on) or blind (held-out fifth, picked by a hash rule). WRONG = understood but sent to a handler the type does not expect."""
    runs = {c: f() for c, f in RUNNERS.items()}
    rows = []
    for t in types:
        ctxs = contexts_for(t)
        res = {}
        for c in ctxs:
            exp = (t.get("expect") or {}).get(ENGINE_KEY[c])
            n = u = e = errs = wrong = 0
            misses = []
            wrongs = []
            for ph in (t["phrasings"] if which == "dev" else t.get("blind", [])):
                text = fill(ph, c)
                try:
                    intent, ok = runs[c](text)
                except Exception as exc:  # noqa: BLE001
                    intent, ok = f"ERROR:{type(exc).__name__}", False
                n += 1
                u += bool(ok)
                errs += str(intent).startswith("ERROR")
                good = (not ok) if t.get("expect_unread") else (bool(ok) and (exp is None or intent in exp))
                e += good
                is_wrong = bool(ok) and not good and not t.get("expect_unread") and exp is not None
                if bool(ok) and exp is None and intent in SUSPECT and t["group"] not in ("legs", "control"):
                    is_wrong = True
                if is_wrong:
                    wrong += 1
                    wrongs.append((text, intent))
                if not good:
                    misses.append((text, intent))
            res[c] = {"n": n, "understood": u, "expected": e, "errors": errs, "wrong": wrong, "wrongs": wrongs, "misses": misses[:6], "has_expect": exp is not None}
        rows.append({"id": t["id"], "group": t["group"], "title": t["title"], "freq": t["freq"], "effort": t["effort"], "data": t["data"], "sports": t["sports"], "phases": t["phases"], "ctx": res})
    return {"rows": rows}


def verdict(row: dict) -> str:
    """engine = no engine reaches this sport/phase; parsed = >=70% of phrasings reach an expected handler; weak = some; none = zero."""
    if not row["ctx"]:
        return "no engine"
    best = max((c["expected"] / c["n"] for c in row["ctx"].values() if c["n"]), default=0)
    if not any(c["n"] for c in row["ctx"].values()):
        return "no engine" if not row["ctx"] else "untested"
    if best >= 0.7:
        return "parsed"
    return "weak" if best > 0 else "none"
