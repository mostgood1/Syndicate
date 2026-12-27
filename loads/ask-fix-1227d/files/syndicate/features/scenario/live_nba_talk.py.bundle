"""Live NBA ticket conversation (code only, no AI model). Two separate steps so either can be replaced later without touching the other:

    understand(text, state, world) -> an intent dict      (reads the message; makes no numbers)
    reply(intent, state, world)    -> (blocks, new state)  (works the numbers and words the answer; never reads the message text)

State travels in the browser: {sport:'nba', game:{event_id,home,away}, legs[], target, boost, price_seen, price_boosted, placed, unders_ok, out[], n}.
Chances are RATE-BASED and UNTESTED: remaining points are a clumpy (2s, 3s, free throws) count whose mean is minutes left x his rate this game, blended with
the app's own live projection when it has one; every answer is logged so it can be graded after the game. They say so.
"""
from __future__ import annotations

import itertools
import math
import re
from typing import Any

from syndicate.features.scenario.live_nba_sources import nk
from syndicate.features.scenario import ask_log_nfl as ALN
from syndicate.features.scenario import ask_phrases as AP
from syndicate.features.scenario import hedge as HG

STATS = {"pts": ("points", "pts"), "reb": ("rebounds", "reb"), "ast": ("assists", "ast"), "threes": ("threes", "threes"), "pra": ("points + rebounds + assists", "PRA"),
         "pr": ("points + rebounds", "P+R"), "pa": ("points + assists", "P+A"), "ra": ("rebounds + assists", "R+A")}
STAT_WORDS = [("pra", r"pra|p\+r\+a"), ("pr", r"pr|p\+r"), ("pa", r"pa|p\+a"), ("ra", r"ra|r\+a"), ("reb", r"reb|rebs|rebounds?|boards?"), ("ast", r"ast|assists?|dimes?"),
              ("threes", r"threes?|3s|3pm|3 pointers?|three pointers?"), ("pts", r"pts|points?|pt")]
ALIAS = {"kat": "towns", "podz": "podziemski", "sga": "gilgeous alexander", "ad": "davis", "lbj": "james", "bron": "james", "lebron": "james", "kd": "durant", "wemby": "wembanyama", "joker": "jokic",
         "giannis": "antetokounmpo", "greek freak": "antetokounmpo", "ant": "edwards", "luka": "doncic", "steph": "curry", "dame": "lillard", "book": "booker", "brow": "davis",
         "bam": "adebayo", "pg": "george", "pg13": "george", "jt": "tatum", "jb": "brown", "dlo": "russell", "kcp": "caldwell pope", "ja": "morant", "zion": "williamson",
         "trae": "young", "embiid": "embiid", "jimmy": "butler", "kawhi": "leonard", "jokic": "jokic", "melo": "anthony", "cp3": "paul", "tyrese": "maxey", "fox": "fox",
         "spida": "mitchell", "don": "mitchell", "ingram": "ingram", "cade": "cunningham", "paolo": "banchero", "wiggs": "wiggins", "flagg": "flagg"}
NICKS = {"hawks": "atlanta", "celtics": "boston", "nets": "brooklyn", "hornets": "charlotte", "bulls": "chicago", "cavaliers": "cleveland", "cavs": "cleveland", "mavericks": "dallas",
         "mavs": "dallas", "nuggets": "denver", "pistons": "detroit", "warriors": "golden state", "dubs": "golden state", "rockets": "houston", "pacers": "indiana", "clippers": "clippers",
         "lakers": "lakers", "grizzlies": "memphis", "grizz": "memphis", "heat": "miami", "bucks": "milwaukee", "timberwolves": "minnesota", "wolves": "minnesota", "pelicans": "new orleans",
         "pels": "new orleans", "knicks": "new york", "thunder": "oklahoma", "okc": "oklahoma", "magic": "orlando", "76ers": "philadelphia", "sixers": "philadelphia", "suns": "phoenix",
         "blazers": "portland", "trail blazers": "portland", "kings": "sacramento", "spurs": "san antonio", "raptors": "toronto", "jazz": "utah", "wizards": "washington"}
SEC_Q = 720
CLOSE_Q4_BUMP = 1.0        # OFF: a 1.12 bump improved a one-game check (SA-NY, 2026-12-25) but was fitted on that same game; turn it on only if it holds on games it was not fitted on
MULT = ((0.72, 0.25), (1.0, 0.5), (1.28, 0.25))             # minutes uncertainty around the expected minutes left, mean 1.0
INC = {"pts": {1: 0.17, 2: 0.62, 3: 0.21}, "threes": {1: 1.0}, "reb": {1: 1.0}, "ast": {1: 1.0}, "stl": {1: 1.0}, "blk": {1: 1.0}}
INC_COMBO = {1: 0.45, 2: 0.40, 3: 0.15}


def pct(p: float | None) -> str:
    return "n/a" if p is None else f"{round(p * 100)}%"


def dec_of(a: float) -> float:
    return 1 + a / 100 if a > 0 else 1 + 100 / -a


def american_of(d: float) -> int:
    return int(round((d - 1) * 100)) if d >= 2 else int(round(-100 / (d - 1)))


def fmt_price(a: float | int | None) -> str:
    return "n/a" if a is None else (f"+{int(a)}" if a > 0 else f"{int(a)}")


# ---------------------------------------------------------------- the model: how many more does he get
def minutes_left(st: dict) -> float | None:
    p, c = st.get("period"), st.get("clock_seconds")
    if p is None or c is None:
        return None
    p = int(p)
    return (c / 60.0) if p >= 4 and p > 4 else ((4 - p) * 12 + c / 60.0)


def elapsed(st: dict) -> float | None:
    p, c = st.get("period"), st.get("clock_seconds")
    if p is None or c is None:
        return None
    p = int(p)
    return (min(p, 4) - 1) * 12 + (12 - c / 60.0) if p <= 4 else 48 + (p - 5) * 5 + (5 - c / 60.0)


def compound_pmf(mu: float, inc: dict[int, float], top: int) -> list[float]:
    """P(S = k) for a compound Poisson whose events add 1, 2 or 3 (Panjer recursion). Mean of S = mu."""
    mean_inc = sum(k * v for k, v in inc.items())
    lam = max(mu, 1e-9) / mean_inc
    pmf = [0.0] * (top + 1)
    pmf[0] = math.exp(-lam)
    for k in range(1, top + 1):
        pmf[k] = lam / k * sum(j * inc.get(j, 0.0) * pmf[k - j] for j in range(1, min(k, 3) + 1))
    return pmf


def p_at_least(mu: float, need: int, stat: str) -> float:
    if need <= 0:
        return 1.0
    inc = INC.get(stat, INC_COMBO)
    tot = 0.0
    for m, w in MULT:
        pmf = compound_pmf(mu * m, inc, need)
        tot += w * (1.0 - sum(pmf[:need]))
    return min(max(tot, 0.0), 1.0)


def foul_factor(pf: int | None, period: int, mins_left: float) -> float:
    if pf is None:
        return 1.0
    if pf >= 6:
        return 0.0
    if pf == 5:
        return 0.9 if mins_left <= 6 else 0.7
    if pf == 4:
        return 0.93 if period >= 4 else 0.85
    if pf == 3 and period <= 2:
        return 0.92
    return 1.0


def blowout_factor(margin: int, mins_left: float) -> float:
    m = abs(margin)
    if m >= 25 and mins_left <= 12:
        return 0.45
    if m >= 20 and mins_left <= 8:
        return 0.6
    if m >= 15 and mins_left <= 5:
        return 0.75
    return 1.0


# Fourth-quarter minutes by the team's lead after three quarters. Measured on 1,913 recorded games (18,852 starter-games), average fourth-quarter minutes:
# within 3: 7.2, lead/trail 4-8: 7.1, 9-14: 6.5, 15+: 4.3-4.4 (the leading AND the trailing side sit their starters). Ratio to a close game below.
Q4_LEAD_FACTOR = ((8.0, 1.0), (11.5, 0.91), (15.0, 0.62), (22.0, 0.55))


def q4_lead_factor(margin_abs: float) -> float:
    pts = Q4_LEAD_FACTOR
    if margin_abs <= pts[0][0]:
        return 1.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if margin_abs <= x1:
            return y0 + (y1 - y0) * (margin_abs - x0) / (x1 - x0)
    return pts[-1][1]


def q4_minutes_factor(period: int, mins_left: float, margin: int) -> float:
    """Share of his normal remaining minutes he keeps, given the lead and how much of what is left is the fourth quarter. Late in the third the lead counts half."""
    if period < 3 or mins_left <= 0:
        return 1.0
    f = q4_lead_factor(abs(margin))
    portion = min(mins_left, 12.0) / mins_left
    weight = 1.0 if period >= 4 else 0.5
    return 1.0 - portion * weight * (1.0 - f)


# Points calibration, fitted on the earlier 70% of 1,913 recorded games (starters, end of the third quarter) and checked on the later 30% (5,869 starter-games):
# a starter's points per minute so far is pulled toward the starters' average (0.532 a minute) with the weight of 45 minutes, and fourth-quarter scoring runs below the
# first three quarters' pace (x0.825 within 8 points, x0.936 otherwise). Out of sample, Brier for 3+ points 0.245 -> 0.226; 2+ 0.248 -> 0.229; 4+ 0.225 -> 0.211; 5+ 0.200 -> 0.189.
PTS_RATE_STARTER = 0.532
PTS_SHRINK_MIN = 45.0
PTS_Q4_SCALE = (0.825, 0.936)


def leg_status(leg: dict, w: dict, override: dict | None = None) -> dict:
    """Where one leg stands and its chance of landing from here. {state: done|dead|live|unknown, actual, need, p, mu, why[], basis}"""
    st, pl = w["state"], w["players"].get(leg["key"])
    out: dict[str, Any] = {"state": "unknown", "actual": None, "need": None, "p": None, "mu": None, "why": [], "basis": None}
    if not pl:
        out["why"].append("He isn't on the live board for this game right now")
        return out
    stat = leg["stat"]
    act = pl["actual"].get(stat)
    if act is None:
        out["why"].append(f"I don't have his {STATS[stat][0]} total in the feed")
        return out
    out["actual"] = act
    line, side = leg["line"], leg["side"]
    over_need = int(math.floor(line)) + 1 - int(round(act))
    out["need"] = over_need
    final = bool(st.get("final"))
    forced_out = bool(pl.get("out")) or (override or {}).get("out") or (pl.get("pf") is not None and pl["pf"] >= 6)
    if side == "over" and over_need <= 0:
        out.update(state="done", p=1.0)
        out["why"].append(f"He has {int(act)}: the leg is made.")
        return out
    if side == "under" and over_need <= 0:
        out.update(state="dead", p=0.0)
        out["why"].append(f"He has {int(act)}: over the line, the under is lost.")
        return out
    if final or forced_out:
        won = side == "under"
        out.update(state="done" if won else "dead", p=1.0 if won else 0.0)
        out["why"].append("He fouled out, so his total can't move." if forced_out and not final else "The game is over.")
        return out
    R = minutes_left(st)
    if R is None:
        out["why"].append("The feed has no clock for this game")
        return out
    period = int(st.get("period") or 1)
    margin = int((st.get("home_pts") or 0) - (st.get("away_pts") or 0))
    mp, pf = pl.get("min"), pl.get("pf")
    E = elapsed(st) or 0.0
    # minutes he is expected to get from here
    if mp is not None and E >= 6:
        share = min(max(float(mp) / max(E, 1.0), 0.2), 0.95)
        out["why"].append(f"{int(round(float(mp)))} min so far" + (f", {int(pf)} foul{'s' if pf != 1 else ''}" if pf is not None else ""))
    else:
        share = 0.7
    if period >= 4 and abs(margin) <= 8 and mp is not None and float(mp) >= 20:
        share = min(0.97, share * CLOSE_Q4_BUMP)             # in a close fourth quarter the regulars play more than their game average
    M = share * R * foul_factor(pf, period, R) * min(blowout_factor(margin, R), q4_minutes_factor(period, R, margin))
    if period >= 4 and R >= 6 and pl.get("on") is False:
        M *= 0.92                    # measured: a starter on the bench with 6+ minutes left gets 6.6 fourth-quarter minutes against 7.2 for all (1,913 games)
    if (override or {}).get("fouls"):
        M *= 0.8
    # his rate
    mu_rate = None
    if mp is not None and float(mp) >= 6:
        recent = pl["recent"].get(stat)
        prior = (recent / 30.0) if recent else None
        k = 12.0
        if prior is None and stat == "pts" and pl.get("starter"):
            prior, k = PTS_RATE_STARTER, PTS_SHRINK_MIN          # no history on the card: a starter's points rate is pulled toward the starters' average
        rate = (act + (prior * k if prior is not None else 0.0)) / (float(mp) + (k if prior is not None else 0.0))
        mu_rate = rate * M
        if stat == "pts" and period >= 3:
            mu_rate *= PTS_Q4_SCALE[0 if abs(margin) <= 8 else 1]
    mu_card = None
    if pl["proj"].get(stat) is not None:
        mu_card = max(pl["proj"][stat] - act, 0.0)
        if pf is not None:
            mu_card *= min(1.0, foul_factor(pf, period, R) * 1.0) if foul_factor(pf, period, R) < 0.8 else 1.0
    if mu_rate is not None and mu_card is not None:
        mu, basis = 0.5 * mu_rate + 0.5 * mu_card, "his rate this game and the app's live projection"
    elif mu_rate is not None:
        mu, basis = mu_rate, "his rate this game"
    elif mu_card is not None:
        mu, basis = mu_card, "the app's live projection (no box score file: minutes and fouls are not in the feed)"
    else:
        out["why"].append("Not enough in the feed to price this")
        return out
    mu = max(mu, 0.02)
    p_over = min(max(p_at_least(mu, over_need, stat), 0.01), 0.99)
    out.update(p=p_over if side == "over" else 1.0 - p_over, mu=mu, basis=basis, state="live")
    out["minutes_left"] = round(M, 1)
    return out


# ---------------------------------------------------------------- understanding a message
def resolve_player(text: str, w: dict) -> list[str]:
    """Player keys in this game named in `text` (full name, last name, first+initial, nickname)."""
    t = " " + nk(text) + " "
    raw = " " + re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    hits: list[str] = []
    for key, p in w["players"].items():
        parts = key.split()
        last = parts[-1] if parts else key
        if f" {key} " in t or (len(last) >= 4 and f" {last} " in t) or (len(parts) > 1 and f" {parts[0][0]} {last} " in t):
            hits.append(key)
    for al, tgt in ALIAS.items():
        if f" {al} " in raw or f" {al}s " in raw:
            for key in w["players"]:
                if key.endswith(tgt) or f" {tgt}" in f" {key}":
                    if key not in hits:
                        hits.append(key)
    if not hits:                                         # one typo ("brunsen") still finds a player
        import difflib
        lasts = {k.split()[-1]: k for k in w["players"] if len(k.split()[-1]) >= 5}
        for tok in re.findall(r"[a-z]{5,}", raw):
            m = difflib.get_close_matches(tok, list(lasts), n=1, cutoff=0.84)
            if m and lasts[m[0]] not in hits:
                hits.append(lasts[m[0]])
    if len(hits) > 1:                                    # a full name beats a shared last name
        full = [k for k in hits if f" {k} " in t]
        hits = full or hits
    return hits


def stat_word(chunk: str) -> str | None:
    c = chunk.lower()
    for k, pat in STAT_WORDS:
        if re.search(r"(?<![a-z])(" + pat + r")(?![a-z])", c):
            return k
    return None


def stat_in(chunk: str) -> str:
    return stat_word(chunk) or "pts"


def plausible_stats(pl: dict, line: float) -> list[str]:
    """Which stats a bare threshold like 'Jokic 11+' could be for this player: any stat the books carry for him (points, rebounds, assists, threes, steals, blocks, combos)
    with a quoted line near it, else a stat of his recent average near it. Closest first."""
    stats = {q.get("stat") for q in pl.get("quotes") or [] if q.get("stat")} | set((pl.get("recent") or {}).keys()) | {"pts", "reb", "ast"}
    scored = []
    for stat in stats:
        if stat not in STATS:
            continue
        lines = [float(q["line"]) for q in pl.get("quotes") or [] if q.get("stat") == stat and q.get("line") is not None]
        r = (pl.get("recent") or {}).get(stat)
        if lines:
            d = min(abs(l - line) for l in lines)
            ok = any(abs(l - line) <= max(1.5, 0.2 * l) for l in lines)
        elif r:
            d = abs(r - line - 0.5)
            ok = 0.45 * r <= line + 0.5 <= 1.6 * r
        else:
            continue
        if ok:
            scored.append((d, stat))
    return [st for _, st in sorted(scored)]


def resolve_stats(legs: list[dict], w: dict, prior: list[dict] | None = None) -> tuple[list[dict], int | None, list[str]]:
    """Fix the stat of a leg that named none: from the conversation first (Ask just suggested 'Murray over 4.5 threes', so 'Murray 5+' is that leg), then when the books'
    lines leave exactly one fit. Return the first leg still unclear and its options."""
    legs = [dict(l) for l in legs]
    for i, l in enumerate(legs):
        if l.get("stat_explicit", True):
            continue
        said = [p for p in (prior or []) if p.get("key") == l["key"] and abs(float(p["line"]) - float(l["line"])) < 0.01 and p.get("side") == l["side"]]
        if said:
            l["stat"], l["stat_explicit"], l["stat_from"] = said[0]["stat"], True, "talk"
            continue
        opts = plausible_stats(w["players"].get(l["key"]) or {}, l["line"]) or (["pts"] if l["line"] >= 11.5 else ["pts", "reb", "ast"])
        if len(opts) == 1:
            l["stat"], l["stat_explicit"], l["stat_from"] = opts[0], True, "books"
        else:
            return legs, i, opts[:4]
    return legs, None, []


def parse_legs(text: str, w: dict) -> tuple[list[dict], list[str]]:
    """Legs like 'Brunson 20+', 'KAT u18.5', 'Hart over 13.5 points', and a list of unclear player mentions."""
    legs, unclear = [], []
    chunks = re.split(r",|;|\band\b|&|(?<=[a-z])\s+\+\s+(?=[A-Za-z])", text, flags=re.I)
    for ch in chunks:
        m = re.search(r"(?:(?<![a-z])(under|over|u|o)\s*)?(\d{1,3}(?:\.\d)?)\s*(\+)?(?![\d])", ch, flags=re.I)
        if not m or re.search(r"[+-]\s?\d{3,4}\b", ch) and not m.group(3) and float(m.group(2)) >= 100:
            continue
        keys = resolve_player(ch[:m.start()] + " " + ch[m.end():], w)
        if not keys:
            if re.search(r"[a-z]{3,}", ch[:m.start()], flags=re.I) and not re.search(r"\b(got|price|boost|at)\b", ch, flags=re.I):
                unclear.append(ch.strip())
            continue
        if len(keys) > 1:
            unclear.append(ch.strip())
            continue
        num = float(m.group(2))
        word = (m.group(1) or "").lower()
        side = "under" if word in ("under", "u") else "over"
        if side == "over" and m.group(3) is not None or (side == "over" and not word and num == int(num)):
            line = num - 0.5 if num == int(num) else num
        else:
            line = num if num != int(num) else num - 0.5 if side == "over" else num + 0.5
        pl = w["players"][keys[0]]
        sw = stat_word(ch)
        legs.append({"key": keys[0], "player": pl["name"], "stat": sw or "pts", "side": side, "line": line, "stat_explicit": sw is not None})
    return legs, unclear


def parse_price(text: str) -> dict:
    t = text.lower()
    out: dict[str, Any] = {}
    m = re.search(r"(?<![\w.])([+-]\s?\d{3,4})(?![\d.])(?!\s?\+)", t)
    if m:
        out["price"] = int(m.group(1).replace(" ", ""))
    if re.search(r"with (the )?boost|boosted|\bboost\b", t) and "without" not in t and "w/o" not in t and "no boost" not in t:
        out["with_boost"] = True
    elif re.search(r"without (the )?boost|w/o|no boost|before (the )?boost|unboosted", t):
        out["with_boost"] = False
    m = re.search(r"(\d+)\s*%\s*boost|boost (?:is |of )?(\d+)\s*%", t)
    if m:
        out["boost"] = int(m.group(1) or m.group(2)) / 100.0
    m = re.search(r"\$\s?(\d+(?:\.\d+)?)|stake(?:d)? (\d+(?:\.\d+)?)|bet(?: of)? (\d+(?:\.\d+)?)", t)
    if m:
        out["stake"] = float(next(g for g in m.groups() if g))
    return out


def find_game(text: str, events: list[dict]) -> list[dict]:
    t = " " + re.sub(r"[^a-z0-9 ]", " ", text.lower()) + " "
    hits = []
    for e in events:
        names = (e["home"] + " " + e["away"]).lower()
        score = 0
        for nick, town in NICKS.items():
            if f" {nick} " in t and (nick in names or town in names):
                score += 1
        for tok in re.findall(r"[a-z]{4,}", names):
            if f" {tok} " in t:
                score += 1
        if score:
            hits.append((score, e))
    hits.sort(key=lambda x: -x[0])
    if hits:
        top = hits[0][0]
        return [e for s, e in hits if s == top]
    return []


def with_ticket_players(w: dict | None, state: dict | None) -> dict | None:
    """Players on the ticket stay nameable even when the live feed has dropped them (so 'KAT fouled out' is still understood)."""
    if w is None:
        return None
    for l in (state or {}).get("legs") or []:
        if l["key"] not in w["players"]:
            w["players"][l["key"]] = {"name": l["player"], "side": None, "actual": {}, "proj": {}, "recent": {}, "quotes": [], "min": None, "pf": None, "on": None, "box": False}
    return w


def understand(text: str, state: dict, w: dict | None, events: list[dict]) -> dict:
    """Message -> intent. Order matters: the most specific reading first. Never makes a number."""
    w = with_ticket_players(w, state)
    t = text.strip()
    tl = t.lower()
    price = parse_price(t)
    if not tl:
        return {"intent": "open"}
    games = find_game(t, events)
    if w is None:
        if games:
            return {"intent": "open", "games": games, "text": t, "price": price}
        if re.search(r"\b(live|sgp|parlay|ticket|bet|legs?)\b", tl) and len(events) == 1:
            return {"intent": "open", "games": events, "text": t, "price": price}
        if re.search(r"\b(live|sgp|parlay|ticket|bet|legs?|games?)\b", tl):
            return {"intent": "which_game", "text": t}
        return {"intent": "unknown", "text": t}
    legs, unclear = parse_legs(t, w)
    if state.get("ask_stat") and not legs and stat_word(tl):
        return {"intent": "stat_answer", "stat": stat_word(tl), "text": t}
    m = re.search(r"\b(?:cashed ?out|cashed it out|took (?:a |the )?cash ?out)\b(?:\s+(?:for|at))?\s*\$?\s?(\d+(?:\.\d+)?)", tl)
    if m:
        return {"intent": "cashed_out", "amount": float(m.group(1)), "text": t}
    if re.search(r"\b(?:hedged|took the (?:under|over)|bought the (?:under|over)|hedged with)\b", tl) and re.search(r"\b(under|over)\b", tl):
        hm = re.search(r"\b(under|over)\s*(\d+(?:\.\d+)?)?", tl)
        return {"intent": "hedged", "side": hm.group(1), "line": float(hm.group(2)) if hm.group(2) else None, "price": price, "keys": resolve_player(t, w), "text": t}
    if AP.unpriced(tl):
        return {"intent": "no_price", "market": AP.unpriced(tl), "text": t}
    special = AP.first(tl) if not legs else None
    if special in ("cashout", "watch", "needs", "rank"):
        return {"intent": "status", "text": t, "cashout": special == "cashout", "watch": special == "watch", "rank": special == "rank", "ask": tl}
    if special == "replace":
        return {"intent": "swap", "keys": resolve_player(t, w), "text": t}
    if special == "build" and not legs:
        asks = AP.asks_of(tl)
        return {"intent": "build", "n": asks.get("n_legs"), "target": asks.get("target"), "text": t}
    placed_words = re.search(r"\b(i played|i placed|i bet|i took|i have|i got|played|placed|i'm on|im on)\b", tl)
    if re.search(r"\b(not seeing|don'?t see|can'?t find|not offered|isn'?t offered|no under|not available|doesn'?t show|only shows?)\b", tl):
        return {"intent": "not_offered", "text": t, "keys": resolve_player(t, w), "under": bool(re.search(r"under|\bu\d", tl)), "legs": legs}
    if re.search(r"\b(fouled out|foul(?:s|ed)? out|fouling out|foul trouble|fouls?|benched?|sitting|injured|hurt|ejected|left the game)\b", tl) and resolve_player(t, w) and not (legs and placed_words):
        return {"intent": "player_news", "text": t, "keys": resolve_player(t, w), "fouled_out": bool(re.search(r"foul(?:ed|s)? out|fouling out|ejected", tl))}
    if legs and re.search(r"^(what|how|will|can|does|is|chance|odds|any chance)\b|\?\s*$", tl) and not placed_words:
        return {"intent": "ask_legs", "legs": legs, "text": t}
    if legs and (placed_words or price.get("price") and not re.search(r"\blegs?\b", tl)):
        return {"intent": "placed", "legs": legs, "price": price, "text": t}
    if legs and not re.search(r"\b(swap|instead|replace|change)\b", tl):
        return {"intent": "set_legs", "legs": legs, "unclear": unclear, "price": price, "text": t}
    wants_legs = bool(re.search(r"\blegs?\b|\bsgp\b|\bparlay\b|\bbuild\b|\bfind me\b|\bgive me\b", tl)) and not re.search(r"\b(got|paid|shows?|showing|seeing|boost|stake)\b", tl)
    if not wants_legs and (price.get("price") is not None or price.get("with_boost") is not None or price.get("stake")):
        return {"intent": "price", "price": price, "text": t}
    m = re.search(r"(\d)\s*legs?|(\d)[- ]leg|(one|two|three|four|five)\s+legs?", tl)
    tg = re.search(r"[+]\s?(\d{3,4})\b", t)
    if m or re.search(r"\b(sgp|same game parlay|build|ticket|parlay|give me|find me|need)\b", tl):
        n = None
        if m:
            n = int(m.group(1) or m.group(2)) if (m.group(1) or m.group(2)) else {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}[m.group(3)]
        return {"intent": "build", "n": n, "target": int(tg.group(1)) if tg else None, "text": t}
    if re.search(r"\b(swap|instead|replace|different|another|something else|other leg|worse|change)\b", tl):
        return {"intent": "swap", "keys": resolve_player(t, w), "text": t}
    if re.search(r"\b(why|how come|explain)\b", tl):
        return {"intent": "why", "text": t}
    if re.search(r"\b(status|where (are|do) we|where does|how (is|are|'?s)|how we|looking|update|refresh|latest|just scored|now|use this|cash ?out|follow|track|check)\b", tl) or re.search(r"^(and|so)\??$", tl):
        return {"intent": "status", "text": t, "cashout": bool(re.search(r"cash ?out", tl))}
    if re.search(r"\b(start over|reset|new ticket|clear)\b", tl):
        return {"intent": "reset"}
    if re.search(r"\b(thanks|thank you|ok|okay|cool|got it|great|nice)\b", tl):
        return {"intent": "ack"}
    return {"intent": "unknown", "text": t, "unclear": unclear}


# ---------------------------------------------------------------- building tickets
def candidates(w: dict, unders_ok: bool, exclude: list[dict], stats=("pts", "reb", "ast")) -> list[dict]:
    out = []
    for key, pl in w["players"].items():
        if not pl["actual"]:
            continue
        mp = pl.get("min")
        if pl.get("box") and (mp or 0) < 10:
            continue
        for stat in stats:
            if stat not in pl["actual"]:
                continue
            act = int(round(pl["actual"][stat]))
            for k in range(1, 16):
                for side, line in (("over", act + k - 0.5), ("under", act + k - 0.5 + 0.0)):
                    if side == "under" and (not unders_ok or k > 6):
                        continue
                    leg = {"key": key, "player": pl["name"], "stat": stat, "side": side, "line": line if side == "over" else act + k - 0.5}
                    if any(e["key"] == key and e["stat"] == stat and e["side"] == side and abs(e["line"] - leg["line"]) < 0.01 for e in exclude):
                        continue
                    s = leg_status(leg, w)
                    if s["state"] != "live" or s["p"] is None or s["p"] < 0.25 or s["p"] > 0.97:
                        continue
                    out.append({**leg, "p": s["p"]})
    return out


def build_ticket(w: dict, n: int, target: int | None, unders_ok: bool, exclude: list[dict], keep: list[dict] | None = None) -> list[dict] | None:
    keep = keep or []
    cands = candidates(w, unders_ok, exclude)
    taken = {k["key"] for k in keep}
    cands = [c for c in cands if c["key"] not in taken and 0.30 <= c["p"] <= 0.95]
    by: dict[str, list[dict]] = {}
    for c in cands:
        by.setdefault(c["key"], []).append(c)
    ranked = sorted(by, key=lambda k: -(w["players"][k].get("min") or 0))[:9]       # the players on the floor the most
    pool = []
    for k in ranked:                                  # a spread of chances for each player, so a price can be reached from either side
        cs = sorted(by[k], key=lambda c: -c["p"])
        step = max(1, len(cs) // 4)
        pool += cs[::step][:5]
    need = n - len(keep)
    if need <= 0 or len(pool) < need:
        return None
    D = dec_of(target if target else 300)
    best, best_score = None, None
    base = 1.0
    for k in keep:
        base *= leg_status(k, w)["p"] or 0.0
    for combo in itertools.combinations(pool, need):
        if len({c["key"] for c in combo}) < need:
            continue
        j = base * math.prod(c["p"] for c in combo)
        floor = 1.0 / D                                # break-even chance at that payout
        # want a chance a bit above break-even (so the payout is worth taking), then the sturdiest legs
        edge = j / floor
        if edge < 1.0:
            continue
        score = (abs(edge - 1.15), -min(c["p"] for c in combo))
        if best_score is None or score < best_score:
            best, best_score = combo, score
    if best is None:                                    # nothing clears: the closest chance to break-even from below
        close = min(itertools.combinations(pool, need), key=lambda cb: abs(base * math.prod(c["p"] for c in cb) - 1.0 / D) if len({c["key"] for c in cb}) == need else 9)
        return list(keep) + list(close) if len({c["key"] for c in close}) == need else None
    return list(keep) + list(best)


def leg_text(leg: dict) -> str:
    stat = STATS[leg["stat"]][1]
    last = (" ".join(p for p in leg["player"].split() if p.lower() not in {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}).split() or [leg["player"]])[-1]
    if leg["side"] == "over":
        n = int(math.floor(leg["line"])) + 1
        return f"{last} {n}+ {stat}"
    return f"{last} under {leg['line']:g} {stat}"


def need_text(leg: dict, s: dict) -> str:
    if s["state"] == "done":
        return f"made ({int(s['actual'])})"
    if s["state"] == "dead":
        return f"lost ({int(s['actual'])})"
    if s["state"] != "live":
        return s["why"][0] if s["why"] else "no live number"
    act = int(round(s["actual"]))
    if leg["side"] == "over":
        return f"has {act}, needs {s['need']} more"
    room = int(math.floor(leg["line"])) - act
    return f"has {act}, can add {room} more and stay under"


RHO_TEAMMATES = -0.02      # measured on 2,807 games (37,768 player-games with 20+ minutes): residual points, same team
RHO_OPPONENTS = 0.03       # same, opposite teams. Both are tiny: the full-game points of two players are close to unrelated


def link_joint(legs: list[dict], ps: list[float], w: dict) -> float:
    """Joint chance with the measured teammate/opponent link (Gaussian copula, fixed seed). Done legs (1.0) and dead legs (0.0) drop out."""
    import numpy as np
    from statistics import NormalDist
    live = [(l, p) for l, p in zip(legs, ps) if 0.0 < p < 1.0]
    sure = math.prod(p for p in ps if p in (0.0, 1.0)) if any(p in (0.0, 1.0) for p in ps) else 1.0
    if len(live) < 2:
        return sure * (live[0][1] if live else 1.0)
    n = len(live)
    C = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = w["players"].get(live[i][0]["key"], {}).get("side"), w["players"].get(live[j][0]["key"], {}).get("side")
            if a and b:
                C[i, j] = C[j, i] = RHO_TEAMMATES if a == b else RHO_OPPONENTS
    z = np.random.default_rng(7).multivariate_normal(np.zeros(n), C, size=40000)
    hit = np.ones(40000, dtype=bool)
    for i, (l, p) in enumerate(live):
        cut = NormalDist().inv_cdf(1 - min(max(p, 1e-4), 1 - 1e-4))
        hit &= ((1.0 if l["side"] == "over" else -1.0) * z[:, i] >= cut)       # the latent is his own scoring: an under leg is its mirror
    return sure * float(hit.mean())


def ticket_numbers(legs: list[dict], w: dict, state: dict) -> dict:
    ss = [leg_status(l, w, (state.get("over") or {}).get(l["key"])) for l in legs]
    ps = [s["p"] for s in ss]
    indep = None if any(p is None for p in ps) else math.prod(ps)
    joint = None if indep is None else link_joint(legs, ps, w)
    return {"statuses": ss, "joint": joint, "indep": indep, "fair": (american_of(1 / joint) if joint and 0 < joint < 1 else None)}


def game_line(w: dict) -> str:
    st, e = w["state"], w["event"]
    if not st or st.get("home_pts") is None:
        return f"{e['away']} at {e['home']}: no live score in the feed yet."
    nick = lambda n: n.split()[-1]
    if st.get("final"):
        return f"Final: {nick(e['away'])} {st['away_pts']}, {nick(e['home'])} {st['home_pts']}."
    p, c = st.get("period"), st.get("clock_seconds")
    q = f"Q{p}" if p and int(p) <= 4 else f"OT{int(p) - 4}" if p else "?"
    clk = f"{int(c // 60)}:{int(c % 60):02d}" if c is not None else ""
    return f"{nick(e['away'])} {st['away_pts']}, {nick(e['home'])} {st['home_pts']}, {q} {clk}."


def feed_note(w: dict) -> str | None:
    if w["has_box"]:
        return None
    return "The app's feed has no minutes or fouls yet, so I can't see who is in foul trouble or on the bench."


def _rotation_facts(legs: list[dict]) -> list[dict]:
    """Usual minutes, rest pattern and with/without-teammate splits for the players on a ticket, from past games (facts, not a forecast)."""
    try:
        from syndicate.features.scenario import nba_rotation_facts as RF
        blk = RF.block_for([str(l.get("player") or "") for l in legs if l.get("player")])
        return [blk] if blk else []
    except Exception:  # noqa: BLE001
        return []


def legs_blocks(legs: list[dict], w: dict, state: dict, why: bool = True) -> list[dict]:
    tn = ticket_numbers(legs, w, state)
    lines = []
    for l, s in zip(legs, tn["statuses"]):
        if s["state"] == "live":
            extra = f"{need_text(l, s)}; about {s.get('minutes_left', '?')} minutes left for him. {pct(s['p'])}."
        else:
            extra = need_text(l, s) + "."
        lines.append(f"{leg_text(l)}: {extra}".replace("..", "."))
    return [{"type": "text", "text": "\n".join(lines)}], tn


def new_state(event: dict | None = None) -> dict:
    return {"sport": "nba", "game": event, "legs": [], "target": None, "boost": 0.25, "price_seen": None, "price_boosted": None, "placed": None, "unders_ok": True, "over": {}, "n": 0}


def chips(*items: tuple[str, str]) -> dict:
    return {"type": "buttons", "items": [{"label": a, "turn": b} for a, b in items]}


MISS = ("I didn't follow that. You can tell me a game, ask for legs at a price (for example 3 legs, +300), say what you played (Brunson 20+, KAT under 18.5), "
        "or tell me the price you got.")


def reply(intent: dict, state: dict, w: dict | None, events: list[dict]) -> tuple[list[dict], dict, bool]:
    """-> (blocks, new state, understood). `understood` False means the message is logged word for word as one we could not read."""
    w = with_ticket_players(w, state)
    st = dict(state or new_state())
    st["n"] = int(st.get("n") or 0) + 1
    it = intent["intent"]
    B: list[dict] = []
    if it == "reset":
        return [{"type": "text", "text": "Starting over. Which game?"}, chips(*[(f"{e['away'].split()[-1]} at {e['home'].split()[-1]}", f"{e['away']} {e['home']}") for e in events[:4]])], new_state(), True
    if it == "ack":
        return [{"type": "text", "text": "Anytime. Tell me what changes and I'll re-price it."}], st, True
    if it in ("which_game", "unknown") and w is None:
        if not events:
            return [{"type": "text", "text": "No NBA game is on the live board right now."}], st, it != "unknown"
        return [{"type": "text", "text": "Which game?"}, chips(*[(f"{e['away'].split()[-1]} at {e['home'].split()[-1]}", f"{e['away']} {e['home']}") for e in events[:4]])], st, it == "which_game"
    if it == "open" and w is None:
        games = intent.get("games") or events
        if not games:
            return [{"type": "text", "text": "No NBA game is on the live board right now."}], st, True
        if len(games) > 1:
            return [{"type": "text", "text": "Which game?"}, chips(*[(f"{e['away'].split()[-1]} at {e['home'].split()[-1]}", f"{e['away']} {e['home']}") for e in games[:4]])], st, True
        return [{"type": "text", "text": "Found it. Pulling the live numbers."}], {**st, "game": games[0], "pending": intent.get("text")}, True
    if w is None:
        return [{"type": "text", "text": "Which game?"}], st, True
    head = game_line(w)
    note = feed_note(w)
    ov = st.setdefault("over", {})

    def ticket_reply(legs, intro: str, extra_lines: list[str] | None = None):
        bl, tn = legs_blocks(legs, w, st)
        out = [{"type": "text", "text": head + (" " + note if note else "")}, {"type": "text", "text": intro}] + bl + _rotation_facts(legs)
        tail = []
        if tn["joint"] is not None:
            tail.append(f"All {len(legs)} together: about {pct(tn['joint'])} (players' points are almost unrelated: measured about 0 between teammates and opponents). That breaks even at {fmt_price(tn['fair'])}" + (f"; you want {fmt_price(st['target'])} or better." if st.get("target") else "."))
        tail.append("These are rate-based and untested; I log each one so it can be graded afterwards.")
        out.append({"type": "text", "text": " ".join(tail + (extra_lines or []))})
        out.append(chips(("Swap a leg", "swap a leg"), ("Why these", "why these legs"), ("Status", "status")))
        return out, tn

    if it in ("open", "build"):
        n = intent.get("n") or (len(st["legs"]) or 3)
        target = intent.get("target") or st.get("target") or 300
        if intent.get("target"):
            st["target"] = intent["target"]
        else:
            st.setdefault("target", None)
        excl = st.get("excluded") or []
        legs = build_ticket(w, n, target, st.get("unders_ok", True), excl)
        if not legs:
            return [{"type": "text", "text": head + " I can't build a ticket that clears the price from what is live right now."}], st, True
        st["legs"] = legs
        intro = f"{n} legs aimed at about {fmt_price(target)}" + ("" if intent.get("target") or st.get("target") else " (tell me another price and I'll move it)") + ":"
        out, _ = ticket_reply(legs, intro)
        return out, st, True
    if it == "stat_answer":
        pend = st.pop("ask_stat", None)
        if not pend:
            return [{"type": "text", "text": "OK."}], st, True
        legs = pend["legs"]
        was = pend.get("orig") or []
        legs[pend["i"]]["stat"], legs[pend["i"]]["stat_explicit"] = intent["stat"], True
        q = ask_stat(st, w, legs, pend["price"], pend["from"])
        if q:
            return q, st, True
        st["legs"] = legs
        if pend["from"] == "placed":
            said = [f"{l['player']} {int(math.floor(l['line'])) + 1}+ as {STATS[l['stat']][0]}" + (" (what we were just talking about)" if l.get("stat_from") == "talk" else " (the only prop the books carry near that line)") for k, l in enumerate(legs) if l.get("stat_from") and k != pend["i"]]
            if said:
                note = (note + " " if note else "") + "I read " + "; ".join(said) + "."
            return placed_reply(st, w, pend["price"], head, note, ticket_reply, legs, new=True)
        out, _ = ticket_reply(legs, "Using these legs:")
        return out, st, True
    if it == "cashed_out":
        return cashed_out_reply(st, w, intent)
    if it == "hedged":
        return hedged_reply(st, w, intent)
    if it == "set_legs":
        legs = intent["legs"]
        if intent.get("unclear"):
            return [{"type": "text", "text": f"Which player did you mean by \"{intent['unclear'][0]}\"?"}], st, True
        q = ask_stat(st, w, legs, intent.get("price") or {}, "set_legs")
        if q:
            return q, st, True
        legs = resolve_stats(legs, w, st.get("legs"))[0]
        st["legs"] = legs
        out, _ = ticket_reply(legs, "Using these legs:")
        return out, st, True
    if it == "not_offered":
        keys = intent.get("keys") or []
        legs = st.get("legs") or []
        hit = [l for l in legs if l["key"] in keys] or [l for l in legs if intent.get("under") and l["side"] == "under"]
        if intent.get("under"):
            st["unders_ok"] = False
            note2 = "Noted: I won't use unders on this ticket."
        else:
            note2 = ""
        if not hit:
            return [{"type": "text", "text": "Which leg isn't offered?"}], st, True
        gone = hit[0]
        st["excluded"] = (st.get("excluded") or []) + [gone]
        keep = [l for l in legs if l is not gone and not (l["key"] == gone["key"] and l["stat"] == gone["stat"]) and not (intent.get("under") and l["side"] == "under")]
        new = build_ticket(w, len(legs), st.get("target") or 300, st.get("unders_ok", True), st["excluded"], keep=keep)
        if not new:
            return [{"type": "text", "text": f"{leg_text(gone)} is out, and nothing else fits the price. {note2}"}], st, True
        st["legs"] = new
        added = [l for l in new if l not in keep]
        out, _ = ticket_reply(new, f"{note2} Swapped {leg_text(gone)} for {', '.join(leg_text(a) for a in added)}:".strip())
        return out, st, True
    if it == "swap":
        legs = st.get("legs") or []
        if not legs:
            return [{"type": "text", "text": "There's no ticket yet. Ask for legs first, for example 3 legs at +300."}], st, True
        keys = intent.get("keys") or []
        gone = next((l for l in legs if l["key"] in keys), None)
        if gone is None:
            tn = ticket_numbers(legs, w, st)
            gone = min(zip(legs, tn["statuses"]), key=lambda x: x[1]["p"] if x[1]["p"] is not None else 2)[0]
        st["excluded"] = (st.get("excluded") or []) + [gone]
        keep = [l for l in legs if l is not gone]
        new = build_ticket(w, len(legs), st.get("target") or 300, st.get("unders_ok", True), st["excluded"], keep=keep)
        if not new:
            return [{"type": "text", "text": "Nothing else fits that price right now."}], st, True
        st["legs"] = new
        added = [l for l in new if l not in keep]
        out, _ = ticket_reply(new, f"Swapped {leg_text(gone)} for {', '.join(leg_text(a) for a in added)}:")
        return out, st, True
    if it == "player_news":
        out_lines = []
        for k in intent["keys"][:2]:
            pl = w["players"].get(k)
            if not pl:
                continue
            if intent["fouled_out"]:
                if pl.get("pf") is not None:
                    if pl["pf"] >= 6 or pl.get("out"):
                        out_lines.append(f"Yes: {pl['name']} has {int(pl['pf'])} fouls and is out.")
                    else:
                        out_lines.append(f"The box score shows {pl['name']} with {int(pl['pf'])} fouls, not 6, so not out yet in my feed (it can lag by a minute).")
                else:
                    ov[k] = {"out": True}
                    out_lines.append(f"I can't see fouls in the app's feed. Going on what you say: {pl['name']} is out, so his total stays where it is.")
            else:
                if pl.get("pf") is not None:
                    out_lines.append(f"{pl['name']} has {int(pl['pf'])} fouls and {int(round(float(pl.get('min') or 0)))} minutes.")
                else:
                    ov[k] = {"fouls": True}
                    out_lines.append(f"I can't see fouls in the app's feed. I'll trim {pl['name']}'s minutes about 20% because you said so.")
        if not out_lines:
            return [{"type": "text", "text": "Which player?"}], st, True
        legs = st.get("legs") or []
        out = [{"type": "text", "text": " ".join(out_lines)}]
        if legs:
            bl, tn = legs_blocks(legs, w, st)
            out += [{"type": "text", "text": head}] + bl
            if tn["joint"] is not None:
                if all(x["state"] == "done" for x in tn["statuses"]):
                    out.append({"type": "text", "text": "Every leg is in on the live box score. It wins unless the game goes final with a stat correction."})
                else:
                    out.append({"type": "text", "text": f"Ticket now: about {pct(tn['joint'])}."})
        return out, st, True
    if it == "placed":
        legs = intent["legs"]
        pr = intent["price"]
        q = ask_stat(st, w, legs, pr, "placed")
        if q:
            return q, st, True
        legs = resolve_stats(legs, w, st.get("legs"))[0]
        said = [f"{l['player']} {int(math.floor(l['line'])) + 1}+ as {STATS[l['stat']][0]}" + (" (what we were just talking about)" if l.get("stat_from") == "talk" else " (the only prop the books carry near that line)") for l in legs if l.get("stat_from")]
        st["legs"] = legs
        if said:
            note = (note + " " if note else "") + "I read " + "; ".join(said) + "."
        return placed_reply(st, w, pr, head, note, ticket_reply, legs, new=True)
    if it == "price":
        if not st.get("legs"):
            return [{"type": "text", "text": "Which legs is that price for?"}], st, True
        return placed_reply(st, w, intent["price"], head, note, ticket_reply, st["legs"], new=False)
    if it == "ask_legs":
        bl, tn = legs_blocks(intent["legs"], w, st)
        return [{"type": "text", "text": head}] + bl + [{"type": "text", "text": "That's a look only; your ticket is unchanged. Say \"use these\" to build on them."}], st, True
    if it == "why":
        legs = st.get("legs") or []
        if not legs:
            return [{"type": "text", "text": "There's no ticket yet."}], st, True
        tn = ticket_numbers(legs, w, st)
        lines = []
        for l, s in zip(legs, tn["statuses"]):
            lines.append(f"{leg_text(l)}: {'; '.join(s['why']) if s['why'] else ''} Based on {s.get('basis') or 'the live feed'}.".replace(" .", "."))
        return [{"type": "text", "text": "\n".join(lines)}, {"type": "text", "text": "Rate-based, untested. A run, foul trouble or a blowout changes them."}], st, True
    if it == "status":
        legs = st.get("legs") or []
        if not legs:
            return [{"type": "text", "text": head + " No ticket yet. Ask for legs, for example 3 legs at +300."}], st, True
        bl, tn = legs_blocks(legs, w, st)
        opp = parse_price(intent.get("text") or "").get("price") if re.search(r"hedg|under|over|other side|opposite", (intent.get("text") or "").lower()) else None
        lock = lock_in_blocks(st, tn, w, legs, opp)
        out = [{"type": "text", "text": head + (" " + note if note else "")}] + lock + bl
        if tn["joint"] is not None:
            msg = f"Ticket: about {pct(tn['joint'])}."
            pl = st.get("placed")
            if pl and pl.get("dec") is not None:
                fair = tn["joint"] * pl["dec"]
                msg += f" Fair cash-out about ${fair:.2f} per $1 staked" + (f" (${fair * pl['stake']:.2f} on ${pl['stake']:g})" if pl.get("stake") else "") + "."
            out.append({"type": "text", "text": msg})
        if intent.get("cashout") and not (st.get("placed") or {}).get("dec"):
            out.append({"type": "text", "text": "Tell me the price you played and the stake (for example 'I got +675, $20') and I'll put a fair cash-out next to the offer. A cash-out offer below that is a bad sell."})
        if intent.get("rank"):
            rt = rank_text(legs, tn["statuses"], intent.get("ask") or "")
            if rt:
                out.append({"type": "text", "text": rt})
        if intent.get("watch"):
            out.append({"type": "text", "text": WATCH_NOTE})
        return out, st, True
    if it == "no_price":
        return [{"type": "text", "text": AP.NO_PRICE_TEXT.format(m=intent["market"])}], st, True
    if it == "ack":
        return [{"type": "text", "text": "OK."}], st, True
    return [{"type": "text", "text": MISS}], st, False


WATCH_NOTE = "I follow it on this page while it is open: I say when a leg is made or lost, and when a player on it picks up fouls or leaves. I can't send a message when the page is closed."


def rank_text(legs: list[dict], statuses: list[dict], ask: str) -> str | None:
    """Which leg is strongest and which weakest, by the chance each shows now; a leg already made counts as done, not as strong."""
    live = [(l, s["p"]) for l, s in zip(legs, statuses) if s.get("state") == "live" and s.get("p") is not None]
    if len(live) < 2:
        return None
    lo, hi = min(live, key=lambda x: x[1]), max(live, key=lambda x: x[1])
    worst = bool(re.search(r"weak|worst|risk|drop|cut|ditch|worry", ask))
    a, b = (lo, hi) if worst else (hi, lo)
    return f"{'Weakest' if worst else 'Strongest'} still open: {leg_text(a[0])} at {pct(a[1])}; {'strongest' if worst else 'weakest'} is {leg_text(b[0])} at {pct(b[1])}. Dropping a leg raises the ticket's chance but lowers the payout, and I haven't tested that trade."


def ask_stat(st: dict, w: dict, legs: list[dict], pr: dict, origin: str) -> list[dict] | None:
    """One short question when a leg names no stat and more than one fits (Jokic 11+: rebounds or assists?). The answer carries on where the message left off."""
    legs2, i, opts = resolve_stats(legs, w, st.get("legs"))
    if i is None:
        return None
    st["ask_stat"] = {"i": i, "legs": legs2, "price": pr, "from": origin, "orig": [bool(l.get("stat_explicit", True)) for l in legs]}
    l = legs2[i]
    names = {k: v[0] for k, v in STATS.items()}
    return [{"type": "text", "text": f"{l['player']} {int(math.floor(l['line'])) + 1}+: {' or '.join(names[o] for o in opts)}?"}, chips(*[(names[o].capitalize(), names[o]) for o in opts])]


def _stake_dec(st: dict) -> tuple[dict | None, float | None, float | None]:
    pl = st.get("placed")
    if not pl or not pl.get("stake") or not pl.get("dec"):
        return None, None, None
    return pl, float(pl["stake"]), float(pl["dec"])


def cashed_out_reply(st: dict, w: dict | None, intent: dict):
    pl, stake, dec = _stake_dec(st)
    if pl is None:
        return [{"type": "text", "text": "I have no priced and staked ticket to close. Tell me what you played, the price and the stake first."}], st, True
    amt = float(intent["amount"])
    pl["exit"] = {"kind": "cashout", "amount": round(amt, 2)}
    pl["closed"] = True
    pnl = amt - stake
    fair = ""
    if w is not None and pl.get("legs"):
        j = ticket_numbers(pl["legs"], w, st)["joint"]
        if j is not None:
            fair = f" My fair number was about ${j * stake * dec:,.0f}."
    return [{"type": "text", "text": f"Recorded: cashed out for ${amt:,.0f} on your ${stake:g} ticket, {HG.money(pnl)}.{fair} I've stopped following it."}], st, True


def hedged_reply(st: dict, w: dict | None, intent: dict):
    pl, stake, dec = _stake_dec(st)
    if pl is None or w is None:
        return [{"type": "text", "text": "I have no priced and staked ticket to hedge. Tell me what you played, the price and the stake first."}], st, True
    pr = intent.get("price") or {}
    if pr.get("price") is None or not pr.get("stake"):
        return [{"type": "text", "text": "Give me the hedge stake and price, like: hedged under 18.5, $200 at -120."}], st, True
    legs = pl["legs"]
    tn = ticket_numbers(legs, w, st)
    keys = intent.get("keys") or []
    hit = [l for l in legs if l["key"] in keys] or [l for l, s in zip(legs, tn["statuses"]) if s["state"] == "live"]
    if len(hit) != 1:
        return [{"type": "text", "text": "Which player was the hedge on?"}], st, True
    leg = hit[0]
    side = intent["side"]
    line = intent.get("line") if intent.get("line") is not None else leg["line"]
    h = {"n": len(pl.get("hedges") or []) + 1, "side": side, "line": line, "player": leg["player"], "stake": float(pr["stake"]), "price": int(pr["price"])}
    pl.setdefault("hedges", []).append(h)
    num = HG.hedge_numbers(stake, american_of(dec), h["price"])
    hs = h["stake"]
    both = f"If the ticket lands: {HG.money(stake * (dec - 1) - hs)}. If the hedge lands: {HG.money(hs * (HG.dec_of(h['price']) - 1) - stake)}."
    gap = HG.line_gap(leg["side"], leg["line"], line) if side != leg["side"] else 0
    warn = f" Careful: {leg['side']} {leg['line']:g} with {side} {line:g} leaves {gap} result{'s' if gap != 1 else ''} where both lose." if gap else ""
    return [{"type": "text", "text": f"Recorded the hedge: {leg['player']} {side} {line:g}, ${hs:,.0f} at {fmt_price(h['price'])}, against your ${stake:g} ticket. {both}{warn}"}], st, True


def lock_in_blocks(st: dict, tn: dict, w: dict, legs: list[dict], opp_price: int | None = None) -> list[dict]:
    """One leg left on a ticket the person has priced and staked: lead with locking in profit (fair cash-out, exact hedge stake) before riding. Same line only."""
    pl = st.get("placed") or {}
    if not pl.get("dec") or not pl.get("stake") or tn.get("joint") is None:
        return []
    live = [(l, s) for l, s in zip(legs, tn["statuses"]) if s["state"] == "live"]
    others = [s for s in tn["statuses"] if s["state"] != "live"]
    if len(live) != 1 or any(s["state"] != "done" for s in others) or not others:
        return []
    l, s = live[0]
    stake, dec = float(pl["stake"]), float(pl["dec"])
    chance = HG.usable_chance(tn["joint"], None)
    prices = (opp_price,) if opp_price else (-110, -130, -150)
    t = HG.lock_in_table(stake, dec, chance, prices)
    hl = HG.same_line_hedge(l["side"], l["line"])
    out = [f"One leg left ({leg_text(l)}), so lock in profit first: the ticket pays ${t['payout']:,.0f} on ${stake:g}, and my fair cash-out is about ${t['fair']:,.0f} ({pct(chance)} to land). A cash-out offer below that is a bad sell."]
    rows = "; ".join(f"{HG.money_price(r['opp'])}: ${r['hedge']:,.0f} locks {HG.money(r['locks'])}" for r in t["rows"])
    out.append(f"Exact hedge, the {hl['side']} {l['line']:g} on {l['player']} (same line, so there is no result where both bets lose): {rows}." + ("" if opp_price else " Tell me the price you see and I'll use it."))
    out.append("Taking at least half the hedge is worth it when it locks a profit; riding the last leg is the choice that keeps the whole payout.")
    return [{"type": "text", "text": x} for x in out]


def placed_reply(st, w, pr, head, note, ticket_reply, legs, new: bool):
    boost = pr.get("boost") or st.get("boost") or 0.25
    out: list[dict] = []
    tn = ticket_numbers(legs, w, st)
    j = tn["joint"]
    price = pr.get("price")
    if price is None:
        bl, _ = legs_blocks(legs, w, st)
        return [{"type": "text", "text": "Noted these legs."}, {"type": "text", "text": head}] + bl + [{"type": "text", "text": "What price did you get, and was it with the boost?"}], st, True
    boosted = bool(pr.get("with_boost")) or st.get("price_boosted") is True and pr.get("with_boost") is None
    seen_dec = dec_of(price)
    plain_dec = 1 + (seen_dec - 1) / (1 + boost) if boosted else seen_dec
    st.update(price_seen=price, price_boosted=boosted, boost=boost)
    stake = pr.get("stake") or (st.get("placed") or {}).get("stake")
    st["placed"] = {"legs": legs, "price": price, "boosted": boosted, "dec": seen_dec, "stake": stake, "last": [s["state"] for s in tn["statuses"]],
                    "pf": {l["key"]: int(w["players"][l["key"]]["pf"]) for l in legs if (w["players"].get(l["key"]) or {}).get("pf") is not None}}
    prior = (st.get("placed") or {})
    import hashlib
    sig = "|".join(f"{l['key']}:{l['stat']}:{l['side']}:{l['line']}" for l in legs)
    st["placed"]["ref"] = prior.get("ref") if prior.get("sig") == sig and prior.get("ref") else hashlib.sha1((sig + "|" + str((st.get("game") or {}).get("event_id")) + "|" + str(st.get("n"))).encode()).hexdigest()[:16]
    st["placed"]["sig"] = sig
    st["placed"]["joint"] = j
    for k in ("logged_key", "exit", "closed", "hedges", "exit_logged"):
        if k in prior:
            st["placed"][k] = prior[k]
    be = 1.0 / seen_dec
    lines = [f"Noted: {', '.join(leg_text(l) for l in legs)} at {fmt_price(price)}{' with the ' + str(int(boost * 100)) + '% boost' if boosted else ''}."]
    if j is not None:
        edge = j * seen_dec - 1.0
        verdict = "slightly ahead" if 0.0 <= edge < 0.08 else "ahead" if edge >= 0.08 else "behind" if edge < -0.05 else "about fair"
        lines.append(f"By my numbers it is about {pct(j)}; that price needs {pct(be)} to break even, so it is {verdict} of the price" + (f" (it is {fmt_price(american_of(plain_dec))} before the boost)." if boosted else "."))
    bl, _ = legs_blocks(legs, w, st)
    plan = []
    if stake and j is not None:
        live = sorted([(s["p"], l) for l, s in zip(legs, tn["statuses"]) if s["state"] == "live" and s["p"] is not None], key=lambda x: x[0])
        fair = j * stake * seen_dec
        plan.append(f"Exit plan on ${stake:g} at {fmt_price(price)}: I'll say when a leg is made or lost" + (f"; the leg to watch is {leg_text(live[0][1])} ({pct(live[0][0])})" if live else "")
                    + f"; with one leg left I lead with the fair cash-out (about ${fair:,.0f} now) and the exact hedge on the same line; an offer under the fair number is a bad sell.")
    out = [{"type": "text", "text": head + (" " + note if note else "")}] + bl + (_rotation_facts(legs) if new else []) + [{"type": "text", "text": " ".join(lines)}] + [{"type": "text", "text": x} for x in plan] + [
           {"type": "text", "text": "I'll keep following it here. Rate-based and untested. " + ALN.saved_line()}, chips(("Status", "status"), ("Cash out?", "what is the cash out"))]
    return out, st, True


def follow(state: dict, w: dict | None) -> tuple[list[dict], dict]:
    """The page asks every ~30 seconds once a bet is placed. Speak only when something changed: a leg made or lost, foul trouble, benched, final."""
    st = dict(state or {})
    pl = st.get("placed")
    if not pl or w is None or pl.get("closed"):
        return [], st
    legs = pl["legs"]
    tn = ticket_numbers(legs, w, st)
    news: list[str] = []
    prev = pl.get("last") or []
    for i, (l, s) in enumerate(zip(legs, tn["statuses"])):
        if i < len(prev) and prev[i] != s["state"] and s["state"] in ("done", "dead"):
            news.append(f"{leg_text(l)} is {'made' if s['state'] == 'done' else 'lost'} ({int(s['actual']) if s['actual'] is not None else '?'}).")
        pf = (w["players"].get(l["key"]) or {}).get("pf")
        seen = pl.setdefault("pf", {})
        if pf is not None and int(pf) != seen.get(l["key"]) and int(pf) >= 4 and s["state"] == "live":
            news.append(f"{l['player']} now has {int(pf)} fouls.")
        if pf is not None:
            seen[l["key"]] = int(pf)
    final = bool(w["state"].get("final"))
    if final and not pl.get("final_said"):
        won = all(s["state"] == "done" for s in tn["statuses"])
        news.append(f"Final. {'All legs landed: the ticket won.' if won else 'The ticket lost.'}")
        pl["final_said"] = True
    pl["last"] = [s["state"] for s in tn["statuses"]]
    st["placed"] = pl
    if not news:
        return [], st
    live = [s for s in tn["statuses"] if s["state"] == "live"]
    extra = f" Ticket now about {pct(tn['joint'])}." if tn["joint"] is not None and live else ""
    return [{"type": "text", "text": " ".join(news) + extra}] + lock_in_blocks(st, tn, w, legs), st
