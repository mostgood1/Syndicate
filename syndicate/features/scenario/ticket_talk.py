"""Ask the Syndicate as a ticket conversation (NFL pregame first). Pure code, no model call, no network; web-safe (small files only).

One turn = (text or tap, state) -> (state, short blocks with detail one tap away). The state travels with the browser:
  {sport, game{event_id,home,away}, legs[{id,kind,player,team,pos,stat,side,line,price,book,source}], boost, book, price_seen}
Chances of player legs come from MATCHED PLAYERS in history (scripts/build_ticket_tables.py: players with a similar pre-game average,
same position; held-out 2025 calibration shown). Game legs (total, side) have no chance of our own that beats the price: they use the
books' de-vigged consensus and say so. The joint chance joins legs with the measured correlations (Gaussian copula, fixed seed).
A price the user says he SEES always wins over ours; a strong disagreement between our chance and the price is said and rechecked.
"""
from __future__ import annotations

from syndicate.features.scenario import ask_log_nfl as ALN
from syndicate.features.scenario import game_status as GS
import json
import os
import math
import re
from functools import lru_cache
from pathlib import Path
from statistics import NormalDist
from typing import Any, Callable

import numpy as np
from syndicate.features.scenario import ask_phrases as AP

DATA = Path(__file__).resolve().parent / "data"
ND = NormalDist()
STAT_LABEL = {"rec": "catches", "rec_yds": "receiving yards", "car": "carries", "rush_yds": "rushing yards", "att": "pass attempts",
              "pass_yds": "passing yards", "pass_td": "passing TDs"}
STAT_WORDS = [("rec_yds", r"receiving yards?|rec(?:eiving)? yds?|rec yards"), ("rush_yds", r"rushing yards?|rush yds?"),
              ("pass_yds", r"passing yards?|pass yds?"), ("pass_td", r"passing (?:td|touchdown)s?|pass tds?"),
              ("car", r"carries|rush(?:ing)? attempts?|rushes"), ("att", r"pass(?:ing)? attempts?|attempts"),
              ("rec", r"catches|receptions?|rec\b")]
MARKET_STAT = {"receptions": "rec", "reception_yds": "rec_yds", "receiving_yds": "rec_yds", "rush_attempts": "car", "rushing_attempts": "car",
               "rush_yds": "rush_yds", "rushing_yds": "rush_yds", "pass_attempts": "att", "pass_yds": "pass_yds", "passing_yds": "pass_yds", "pass_tds": "pass_td"}
CUSHION = 0.02          # our chance must clear break-even by this much before a plain "yes" (the model's own error)
DISAGREE = 0.10         # our chance vs the price's chance: more than this is said out loud and rechecked
BOOKS = ("draftkings", "fanatics")
NO_BETTER = "no better than the price (our tests found nothing beyond the books' consensus for this kind of leg)"


# ---------------------------------------------------------------- data
@lru_cache(maxsize=1)
def tables() -> dict:
    return json.loads((DATA / "ticket_tables_nfl.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def form() -> dict:
    return json.loads((DATA / "nfl_player_form.json").read_text(encoding="utf-8"))


def _json(name: str) -> dict:
    try:
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def role_matches() -> dict:
    return _json("nfl_role_matches.json").get("players") or {}


@lru_cache(maxsize=1)
def method_test() -> dict:
    return _json("nfl_method_test.json").get("results") or {}


SHARED_KEY = {"rec": "WR:receptions>=", "att": "QB:attempts>=", "car": "RB:carries>=", "rush_yds": "RB:rushing_yards>="}
SHAVE_AT = 0.70


def test_record(stat: str, line: float) -> str | None:
    """The shared table's test record for this stat, at the tested line nearest the leg (2025 and 2026 weeks 1-15, never fitted on)."""
    pre = SHARED_KEY.get(stat)
    rows = [(abs(float(k[len(pre):]) - math.ceil(line)), v) for k, v in method_test().items() if pre and k.startswith(pre)]
    if not rows:
        return None
    _, r = min(rows, key=lambda x: x[0])
    use = "mine" if stat in ("att", "car") else "theirs"
    n, called, hit = r.get(f"{use}_pred>=70_n"), r.get(f"{use}_pred>=70_called"), r.get(f"{use}_pred>=70_hit")
    if not n:
        return None
    return f"tested on {r['test_rows']:,} games of 2025-26 weeks 1-15 it never saw: when it called 70% or more it said {round(called * 100)}% and hit {round(hit * 100)}% ({n} calls)"


@lru_cache(maxsize=1)
def team_form() -> dict:
    try:
        return json.loads((DATA / "nfl_team_form.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def rank_phrase(r: int) -> str:
    """A league rank of 32 as plain words: 1 is the best, 32 the worst, and the far end is said as 'worst', not as '32nd best'."""
    r = int(r)
    if r <= 1:
        return "best in the league"
    if r >= 32:
        return "worst in the league"
    return f"{ordinal(r)} best of 32" if r <= 16 else f"{ordinal(33 - r)} worst of 32"


def team_nick(game: dict, abbr: str) -> str:
    return (game["home"] if abbr == game["home_abbr"] else game["away"]).split()[-1]


def injury_note(tf: dict) -> str:
    """'No key players on the injury report' is only true when the injury data is loaded and covers the league. The 12-27 file (built 12-25) listed injuries for 2 of 32
    teams, so an empty list meant 'not loaded', not 'healthy'. Say which."""
    teams = tf.get("teams") or {}
    listed = sum(1 for v in teams.values() if v.get("injuries"))
    built = str(tf.get("built") or "")[:10]
    age_days = None
    try:
        from datetime import datetime, timezone
        age_days = (datetime.now(timezone.utc) - datetime.fromisoformat(str(tf.get("built")).replace("Z", "+00:00"))).total_seconds() / 86400
    except (TypeError, ValueError):
        pass
    if listed < 8 or (age_days is not None and age_days > 3):
        return f"Injuries: I have no usable injury data for this game (the file was built {built or 'on an unknown date'} and lists key injuries for only {listed} of {len(teams) or 32} teams), so check the injury report yourself."
    return "No key players on the injury report."


def _regular(name, pos, team) -> bool:
    """The usage filter for the injury line: a quarterback, back or pass catcher who has been getting the ball in our form file (a lineman or a bench player is not listed)."""
    p = form()["players"].get(nk(name))
    if not p or pos not in ("QB", "RB", "WR", "TE"):
        return False
    last = p.get("last") or {}
    avg = lambda k: (sum(last.get(k, [])[-6:]) / max(len(last.get(k, [])[-6:]), 1)) if last.get(k) else 0.0
    return (avg("att") >= 15) if pos == "QB" else (avg("car") >= 5 or avg("rec") >= 2)


def story_text(game: dict, story: dict) -> list[str]:
    """Two or three sentences on the game we expect: market, the two run games and pass games against each other's defenses, how a trailing team
    plays, weather and the key injuries. Every number comes from team_form (last 6 games) or the market."""
    tf = team_form(); teams = tf.get("teams") or {}
    h, a = game["home_abbr"], game["away_abbr"]
    out: list[str] = []
    sp, tot = story.get("spread"), story.get("total")
    if sp is not None and tot:
        fav, dog = (game["home_abbr"], game["away_abbr"]) if sp < 0 else (game["away_abbr"], game["home_abbr"])
        s1 = f"The market has the {team_nick(game, fav)} by {abs(sp):g} with a total of {tot:g}"
        if h in teams and a in teams:
            ph = (teams[h]["off"]["pts"] + teams[a]["def_allowed"]["pts"]) / 2; pa = (teams[a]["off"]["pts"] + teams[h]["def_allowed"]["pts"]) / 2
            s1 += f"; by their recent scoring and what each defense allows we would expect about {ph + pa:.0f} points ({team_nick(game, h)} {ph:.0f}, {team_nick(game, a)} {pa:.0f})"
        out.append(s1 + ".")
    if h in teams and a in teams:
        bits = []
        for off, dfn in ((a, h), (h, a)):
            o, d, rk = teams[off], teams[dfn], teams[dfn]["rank_def_allowed"]
            bits.append(f"the {team_nick(game, off)} run {o['off']['rush_att']:.0f} times at {o['off']['rush_ypc']:.1f} a carry into a {team_nick(game, dfn)} defense allowing {d['def_allowed']['rush_ypc']:.1f} ({rank_phrase(rk['rush_ypc'])})")
            bits.append(f"throw {o['off']['pass_att']:.0f} at {o['off']['pass_ypa']:.1f} a pass against {d['def_allowed']['pass_ypa']:.1f} allowed ({rank_phrase(rk['pass_ypa'])})")
        out.append("Run game: " + "; ".join(bits[0::2]) + ". Pass game: the " + "; the ".join(f"{team_nick(game, x)} {y}" for x, y in ((a, bits[1].replace('throw ', 'throw ')), (h, bits[3]))) + ".")
        sc = tf.get("script") or {}
        tr, le = (sc.get("trailing_8_plus") or {}).get("pass_rate"), (sc.get("leading_8_plus") or {}).get("pass_rate")
        wx = (tf.get("games") or {}).get(f"{a}@{h}") or {}
        roof = wx.get("roof") if isinstance(wx.get("roof"), str) else None
        wind = wx.get("wind") if isinstance(wx.get("wind"), (int, float)) and not math.isnan(wx["wind"]) else None
        wxs = ((roof or "roof not listed") + (f", {wind:g} mph wind" if wind is not None else ", no forecast loaded")) if wx and (roof or wind is not None) else "weather not loaded"
        gs = GS.load(); ge = GS.entry(gs, game)
        if ge is not None:                       # the 20-minute status file (two sources, kickoff forecast): it replaces the old weather and injury words
            wxs = GS.weather_text(ge)
            inj_line = GS.injuries_text(ge, gs, game, _regular)
            tail = f"League passing climbs from {pct(le)} when leading by a score or more to {pct(tr)} when trailing by 8+, so a team behind throws more. Weather: {wxs}. {inj_line}"
            out.append(tail)
            return out
        inj = [f"{x['name']} ({x['status'].lower()}, {x['usage']})" for t in (a, h) for x in teams[t].get("injuries", [])][:4]
        tail = f"League passing climbs from {pct(le)} when leading by a score or more to {pct(tr)} when trailing by 8+, so a team behind throws more. Weather: {wxs}. " + ("Key injuries on the report: " + ", ".join(inj) + "." if inj else injury_note(tf))
        out.append(tail)
    return out


def follows(leg: dict, game: dict, story: dict) -> str | None:
    """How a leg follows from the story, in the matchup's own numbers."""
    tf = team_form(); teams = tf.get("teams") or {}
    if not teams or not game:
        return None
    if leg["kind"] == "player":
        mine = leg["team"]; opp = game["home_abbr"] if mine == game["away_abbr"] else game["away_abbr"]
        if mine not in teams or opp not in teams:
            return None
        o, d, rk = teams[mine], teams[opp], teams[opp]["rank_def_allowed"]
        def cut(r: int) -> str:
            """Which way the opposing defense's rank cuts for THIS leg: rank 1 allows the least, 32 the most."""
            side = "the under" if leg.get("side") == "under" else "the over"
            if r <= 10:
                return "a tough defense, which works against the over (against the leg)" if side == "the over" else "a tough defense, which helps the under (for the leg)"
            if r >= 23:
                return "a weak defense, which helps the over (for the leg)" if side == "the over" else "a weak defense, which works against the under (against the leg)"
            return "an average defense, so no help either way"
        if leg["stat"] in ("rec", "rec_yds", "att", "pass_yds", "pass_td"):
            return f"The {team_nick(game, mine)} throw {o['off']['pass_att']:.0f} a game at {o['off']['pass_ypa']:.1f} a pass; the {team_nick(game, opp)} allow {d['def_allowed']['pass_ypa']:.1f} ({rank_phrase(rk['pass_ypa'])}), {cut(int(rk['pass_ypa']))}"
        return f"The {team_nick(game, mine)} run {o['off']['rush_att']:.0f} times at {o['off']['rush_ypc']:.1f}; the {team_nick(game, opp)} allow {d['def_allowed']['rush_ypc']:.1f} a carry ({rank_phrase(rk['rush_ypc'])}), {cut(int(rk['rush_ypc']))}"
    if leg["kind"] == "total":
        h, a = game["home_abbr"], game["away_abbr"]
        if h in teams and a in teams:
            e = (teams[h]["off"]["pts"] + teams[a]["def_allowed"]["pts"]) / 2 + (teams[a]["off"]["pts"] + teams[h]["def_allowed"]["pts"]) / 2
            t = story.get("total")
            return f"Recent scoring and points allowed point to about {e:.0f} points" + (f"; the market is {t:g}" if t else "") + f", so {leg['side']} {leg['line']:g} has {abs(leg['line'] - e):.1f} points of room" + ("" if (e < leg["line"]) == (leg["side"] == "under") else " the wrong way")
    if leg["kind"] == "side" and story.get("spread") is not None:
        return f"The market spread is {story['spread']:+g} for the home side"
    return None


def nk(name: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()


def find_player(text: str, team_hint: set[str] | None = None) -> dict | None:
    """The one active player whose full name or distinctive surname is in the text (restricted to the game's teams when given)."""
    t = " " + re.sub(r"[^a-z ]", " ", text.lower()) + " "
    hits = []
    for key, p in form()["players"].items():
        if team_hint and p["team"] not in team_hint:
            continue
        last = key.split()[-1]
        if f" {key} " in t or (len(last) >= 4 and f" {last} " in t):
            hits.append(p)
    if len(hits) > 1:
        full = [p for p in hits if f" {nk(p['name'])} " in t]
        hits = full or sorted(hits, key=lambda p: -p["games"])[:1]
    return hits[0] if hits else None


# ---------------------------------------------------------------- prices
def dec_of(american: float) -> float:
    return 1 + american / 100 if american > 0 else 1 + 100 / -american


def american_of(dec: float) -> int:
    return int(round((dec - 1) * 100)) if dec >= 2 else int(round(-100 / (dec - 1)))


def fmt_price(a: float | int | None) -> str:
    return "n/a" if a is None else (f"+{int(a)}" if a > 0 else f"{int(a)}")


def boosted(dec: float, boost: float) -> float:
    return 1 + (dec - 1) * (1 + boost)


def unboosted(dec_seen_with_boost: float, boost: float) -> float:
    return 1 + (dec_seen_with_boost - 1) / (1 + boost)


# ---------------------------------------------------------------- chances of legs
CAL_B = 0.23          # 2026-12-28: fitted on 2026 weeks 4-9 (10,837 DraftKings lines), checked on weeks 10-15 (11,741): see .syndicate/findings_2026-12-28_unders_vs_book.md


def calibrate_enabled() -> bool:
    """OFF by default. The matched-player number is over-confident on real DraftKings lines (said 67% on legs we rated 58%+, hit 53%); this pulls it toward 50%."""
    if str(os.environ.get("SYNDICATE_ASK_CALIBRATE") or "").strip().lower() in {"1", "on", "true", "yes"}:
        return True
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        return bool(json.loads((Path(data_root()) / "scenario" / "ask_calibrate.json").read_text(encoding="utf-8")).get("on"))
    except Exception:  # noqa: BLE001
        return False


def calibrated(p: float, b: float = CAL_B) -> float:
    """sigmoid(b * logit(p)): the same pull for an over and its under (the under is the mirror image)."""
    q = min(max(float(p), 1e-4), 1 - 1e-4)
    return 1 / (1 + math.exp(-b * math.log(q / (1 - q))))


def matched_chance(player: dict, stat: str, side: str, line: float, window: str = "last6") -> dict | None:
    """P(over/under) for a player's stat at a line from matched players; `window` rechecks with a different pre-game average."""
    tab = tables()["tables"].get(stat, {}).get(player["pos"])
    if not tab or not tab["bins"]:
        return None
    pre = player["pre"].get(stat)
    if window == "last3":
        v = player["last"].get(stat, [])[-3:]
        pre = float(np.mean(v)) if v else pre
    if pre is None:
        return None
    lo0, hi0 = min(x["lo"] for x in tab["bins"]), max(x["hi"] for x in tab["bins"])
    if pre < lo0 - 0.05 or pre > hi0 * 1.1 + 0.5:
        return None          # outside the table: the nearest bin would be an extrapolation. Measured 2026-12-28 on 2025-26 weeks: WR with a 0.5-0.8 catch average caught 1+ in 46% of games, the lowest bin (0.8+) said 63%
    b = min(tab["bins"], key=lambda b: 0 if b["lo"] <= pre <= b["hi"] else min(abs(pre - b["lo"]), abs(pre - b["hi"])))
    s = np.array(b["sample"])
    p_over = float((s >= line).mean())
    method = "bins"
    rm = role_matches().get(nk(player["name"]), {}).get(stat) if window == "last6" else None
    if rm:
        p2 = float((np.array(rm["v"]) >= line).mean())
        if stat in ("att", "car"):                      # the parlay thread's method won on volume stats (matches recent role)
            p_over, method = p2, "role"
        else:                                           # catches and rushing yards: the average of the two methods
            p_over, method = (p_over + p2) / 2, "blend"
            if stat == "rec" and p_over >= SHAVE_AT:    # both over-called catches at 70%+ on the unseen weeks
                p_over -= 0.05 if line >= 3 else 0.03
    ho = tables()["held_out_2025"].get(stat) or {}
    last = player["last"].get(stat, [])
    hit = sum(1 for x in last if x >= line)
    p_side = p_over if side == "over" else 1 - p_over
    p_raw = None
    if calibrate_enabled():
        p_raw, p_side = p_side, calibrated(p_side)
    return {"p": p_side, "p_raw": p_raw, "pre": pre, "matched_n": b["n"], "recent_hit": hit, "recent_side_hit": hit if side == "over" else len(last) - hit, "recent_n": len(last),
            "held_out_n": ho.get("n"), "held_out_gap": ho.get("max_gap"), "method": method,
            "record": test_record(stat, line) if method != "bins" else None}


@lru_cache(maxsize=1)
def margin_resid() -> list:
    return _json("nfl_margin_resid.json").get("q") or []


def spread_chance(leg: dict, offers: list[dict], out: dict) -> dict:
    """A team at an alternate spread: the market's expected margin (the home spread nearest 50%) plus how far real margins landed from it, 2018-2026."""
    q = margin_resid()
    sp = [o for o in offers if o["kind"] == "spread" and o["side"] == "home" and o.get("line") is not None and o.get("p_market") is not None]
    if not sp or not q:
        out["strength"] = "judgment: no spread price on the board for this game"
        return out
    exact = [o for o in sp if abs(o["line"] - (leg["line"] if leg["home"] else -leg["line"])) < 0.01]
    if exact:                                          # the book's own price at this exact line: use it, no better than the price
        out["p_market"] = out["p_ours"] = exact[0]["p_market"] if leg["home"] else 1 - exact[0]["p_market"]
        out["strength"] = NO_BETTER
        return out
    home_line = min(sp, key=lambda o: abs(o["p_market"] - 0.5))["line"]
    exp_margin = (-home_line) if leg["home"] else home_line
    res = np.array(q) if leg["home"] else -np.array(q)
    out["p_ours"] = float((res + exp_margin + leg["line"] > 0).mean())
    out["strength"] = f"history: {margin_n()} NFL games since 2018, how far the final margin landed from the market's expected margin; no better than the book's own price at this line"
    return out


def margin_n() -> str:
    return f"{_json('nfl_margin_resid.json').get('n', 0):,}"


def leg_chance(leg: dict, offers: list[dict]) -> dict:
    """Our chance for one leg, the price's consensus chance when there is one, and the strength label."""
    out = {"p_ours": None, "p_market": None, "strength": None, "why": None}
    if leg["kind"] == "spread":
        return spread_chance(leg, offers, out)
    mk = market_for(leg, offers)
    if leg["kind"] == "td":
        # anytime touchdown: the book's price is the only number. Tested 2026-12-27 on 12 Sundays of saved DraftKings/Fanatics quotes (3,900 player-games): a model of his last
        # 8 games' touchdowns and touches beat a league-average baseline but lost to the book's price (log loss 0.5415 vs 0.5254 DraftKings) and added nothing to it.
        price = leg.get("price")
        if price is None and mk:
            price = next((v for v in (mk.get("prices") or {}).values() if v is not None), None)
        out["p_market"] = implied(price) if price is not None else None      # the raw price chance: DraftKings' average was 25.7% against 26.1% scored
        out["strength"] = "no tested number: the book's price did better than our model on past games" if price is not None else "no price saved for this leg"
        return out
    if mk:
        out["p_market"] = offer_p(mk, leg.get("book"))
    if leg["kind"] == "player":
        pl = form()["players"].get(nk(leg["player"]))
        if pl and leg["line"] is not None:
            m = matched_chance(pl, leg["stat"], leg["side"], leg["line"])
            if m:
                out.update(p_ours=m["p"], detail=m)
                out["strength"] = (f"tested: {m['record']}" if m.get("record") else f"tested: players with a similar average, 2025 check on {m['held_out_n']:,} lines, off by at most {round((m['held_out_gap'] or 0) * 100)} points")
                return out
    out["p_ours"] = out["p_market"]
    out["strength"] = NO_BETTER if out["p_market"] is not None else "judgment: no price and no history for this leg"
    return out


ONE_SIDED_ALLOWANCE = 0.05      # when only one side of a line is shown, take 5% of the book's cut out of its implied chance (typical prop hold)


def implied(american: float) -> float:
    return 1 / dec_of(american)


def fair_from(price: float, other_price: float | None = None) -> float:
    """The chance with the book's cut removed: both sides when shown, otherwise a stated allowance. -1100 alone is 91.7% with its cut, about 87% without."""
    if other_price is not None:
        a, b = implied(price), implied(other_price)
        return a / (a + b)
    return implied(price) / (1 + ONE_SIDED_ALLOWANCE)


def offer_p(o: dict, book: str | None = None) -> float | None:
    """p_market when the consensus de-vig is given; else from the quoted price(s), with the cut removed."""
    if o.get("p_market") is not None:
        return o["p_market"]
    pr = o.get("prices") or {}
    price = pr.get(book) if book and pr.get(book) is not None else next((v for v in pr.values() if v is not None), None)
    if price is None:
        return None
    other = (o.get("other_prices") or {}).get(book) if book else None
    return fair_from(price, other)


def market_for(leg: dict, offers: list[dict]) -> dict | None:
    for o in offers:
        if o["kind"] != leg["kind"] or o.get("side") != leg.get("side"):
            continue
        if leg["kind"] == "player" and (nk(o.get("player")) != nk(leg["player"]) or o.get("stat") != leg["stat"]):
            continue
        if leg["kind"] == "side" and o.get("team") != leg.get("team"):
            continue
        if leg["kind"] == "td" and nk(o.get("player")) != nk(leg["player"]):
            continue
        if leg.get("line") is not None and o.get("line") is not None and abs(o["line"] - leg["line"]) > 0.01 and leg["kind"] != "side":
            continue
        return o
    return None


# ---------------------------------------------------------------- joint chance
def corr_of(a: dict, b: dict) -> float:
    c = tables()["correlations"]
    kinds = {a["kind"] + ":" + str(a.get("stat")), b["kind"] + ":" + str(b.get("stat"))}
    same_team = a.get("team") and a.get("team") == b.get("team")
    def pair(x, y):
        return {x, y} == kinds
    if a["kind"] == b["kind"] == "player" and same_team:
        if pair("player:att", "player:rec"):
            return c.get("qb_att__rec") or 0
        if pair("player:pass_yds", "player:rec_yds"):
            return c.get("qb_yds__rec_yds") or 0
        if pair("player:att", "player:car"):
            return c.get("qb_att__car") or 0
        if pair("player:car", "player:rec"):
            return c.get("car__rec") or 0
        if a["stat"] == b["stat"] == "rec":
            return c.get("rec__rec_same_team") or 0
    for x, y in ((a, b), (b, a)):
        if x["kind"] == "total" and y["kind"] == "player":
            return {"rec": c.get("game_total__rec"), "att": c.get("game_total__att"), "car": c.get("game_total__car")}.get(y["stat"]) or 0
    return 0.0


def joint(legs: list[dict], ps: list[float], draws: int = 40000) -> float | None:
    if not legs or any(p is None for p in ps):
        return None
    n = len(legs)
    if n == 1:
        return ps[0]
    C = np.eye(n)
    for i in range(n):
        for j in range(i + 1, n):
            C[i, j] = C[j, i] = corr_of(legs[i], legs[j])
    w, v = np.linalg.eigh(C)
    C = (v * np.clip(w, 1e-3, None)) @ v.T
    d = np.sqrt(np.diag(C)); C = C / np.outer(d, d)
    z = np.random.default_rng(7).multivariate_normal(np.zeros(n), C, size=draws)
    # leg i occurs when sign_i * z_i >= cut_i with P = ps[i]; the latent z is the STAT's own residual, so an under leg flips the sign
    hit = np.ones(draws, dtype=bool)
    for i, leg in enumerate(legs):
        sgn = 1.0 if leg.get("side") in ("over", "win", "cover") else -1.0
        cut = ND.inv_cdf(1 - min(max(ps[i], 1e-4), 1 - 1e-4))
        hit &= (sgn * z[:, i] >= cut)
    return float(hit.mean())


# ---------------------------------------------------------------- parsing a turn
NUM = r"(\d{1,3}(?:\.\d)?)"


def parse_price(text: str) -> dict:
    t = text.lower()
    out: dict[str, Any] = {}
    prices = [int(x.replace(" ", "")) for x in re.findall(r"(?<![\w.])([+-]\s?\d{3,4})(?![\d.])", t)]
    if prices:
        out["price"] = prices[0]
    if len(prices) >= 2:
        # two prices in one message are the same ticket before and after the boost: the larger payout is the boosted one
        lo, hi = sorted(prices[:2], key=dec_of)
        ratio = (dec_of(hi) - 1) / max(dec_of(lo) - 1, 1e-9) - 1
        out["price"], out["with_boost"], out["price_pair"] = lo, False, (lo, hi)
        for b in (0.25, 0.5, 0.3, 0.2, 0.1):
            if abs(ratio - b) < 0.03:
                out["boost"] = b
                break
    elif re.search(r"w/?o\b.*boost|without (?:the )?boost|no boost|before (?:the )?boost|unboosted", t):
        out["with_boost"] = False
    elif re.search(r"with (?:the )?boost|\bboosted\b|w/ ?(?:the )?boost|after (?:the )?boost", t):
        out["with_boost"] = True
    b = re.search(r"(\d{2})\s?%\s*boost|boost\s*(?:of\s*)?(\d{2})\s?%?", t)
    if b:
        out["boost"] = int(b.group(1) or b.group(2)) / 100
    for bk in BOOKS:
        if bk in t or (bk == "fanatics" and "fanatic" in t) or (bk == "draftkings" and re.search(r"\bdk\b", t)):
            out["book"] = bk
    return out


def parse_legs(text: str, game_teams: set[str], game: dict | None = None) -> list[dict]:
    """Legs named in a message: 'Jacobs 16+ carries', 'Odunze 3+', 'Love 28+ attempts', 'under 57', 'Bears win'."""
    t = alias_text(text, game)
    legs: list[dict] = []
    for m in re.finditer(r"([A-Za-z.'-]+(?:\s[A-Za-z.'-]+)?)\s+" + NUM + r"\s?\+\s*(" + "|".join(w for _, w in STAT_WORDS) + r")?", t, flags=re.I):
        name, num, word = m.group(1), float(m.group(2)), (m.group(3) or "").lower()
        pl = find_player(name, game_teams)
        if not pl:
            pl = find_player(name.split()[-1], game_teams)
        if not pl:
            continue
        stat = None
        for k, pat in STAT_WORDS:
            if word and re.fullmatch(pat, word):
                stat = k
        if stat is None:
            stat = default_stat(pl["pos"], num)
        legs.append({"kind": "player", "player": pl["name"], "team": pl["team"], "pos": pl["pos"], "stat": stat, "side": "over", "line": num - 0.5 if num == int(num) else num,
                     "plus": num, "price": None, "book": None, "source": "named"})
    for m in re.finditer(r"([A-Za-z.'-]+(?:\s[A-Za-z.'-]+)?)\s+(over|under)\s+" + NUM + r"\s+(" + "|".join(w for _, w in STAT_WORDS) + r")", t, flags=re.I):
        name, side, num, word = m.group(1), m.group(2).lower(), float(m.group(3)), m.group(4).lower()
        pl = find_player(name, game_teams) or find_player(name.split()[-1], game_teams)
        stat = next((k for k, pat in STAT_WORDS if re.fullmatch(pat, word)), None)
        if pl and stat and not any(l.get("player") == pl["name"] and l["stat"] == stat for l in legs):
            legs.append({"kind": "player", "player": pl["name"], "team": pl["team"], "pos": pl["pos"], "stat": stat, "side": side, "line": num, "plus": None,
                         "price": None, "book": None, "source": "named"})
    if re.search(r"\banytime\b|\bany time\b|\bto score\b|\b(?:td|touchdown)\s+scorer\b", t, flags=re.I):
        for frag in re.split(r",|;|\band\b|\bplus\b|&", t, flags=re.I):
            if not re.search(r"\banytime\b|\bany time\b|\bto score\b|\b(?:td|touchdown)\s+scorer\b", frag, flags=re.I) or re.search(r"\d\s?\+|\b(?:over|under)\s+\d|passing|\bteam\b", frag, flags=re.I):
                continue
            pl = find_player(re.sub(r"\banytime\b|\bany time\b|\bto score\b|\b(?:td|touchdowns?|scorer|a)\b", " ", frag, flags=re.I), game_teams)
            if pl and not any(l["kind"] == "td" and l["player"] == pl["name"] for l in legs):
                legs.append({"kind": "td", "player": pl["name"], "team": pl["team"], "pos": pl["pos"], "stat": "td", "side": "yes", "line": None, "price": None, "book": None, "source": "named"})
    # an "over 32.5 pass attempts" already read as a player leg above must not ALSO read as a game total (it did: a stray unpriced "total over 32.5" leg); the first
    # over/under that is not part of a player leg and is not followed by a stat word is the game total.
    taken = [mm.span() for mm in re.finditer(r"\b(?:over|under)\s+" + NUM + r"\s+(?:" + "|".join(w for _, w in STAT_WORDS) + r")", t, flags=re.I)]
    for m in re.finditer(r"\b(under|over)\s+" + NUM + r"\b", t, flags=re.I):
        if any(a <= m.start() < b for a, b in taken):
            continue
        if float(m.group(2)) >= 30 and not re.search(r"yards|yds|attempts|carries|catches|receptions|passing|rushing|receiving|pass\b|rush\b|\bTDs?\b|touchdown", t[m.end():m.end() + 24], flags=re.I):
            legs.append({"kind": "total", "player": None, "team": None, "stat": "total", "side": m.group(1).lower(), "line": float(m.group(2)), "price": None, "book": None, "source": "named"})
            break
    if game:
        for abbr, name in ((game["home_abbr"], game["home"]), (game["away_abbr"], game["away"])):
            nick = name.split()[-1]
            sm = re.search(r"\b" + re.escape(nick) + r"s?\s+([+-])\s?(\d{1,2}(?:\.\d)?)\b", t, flags=re.I)
            if sm and not re.search(r"\d{3}", sm.group(2)):
                legs.append({"kind": "spread", "player": None, "team": abbr, "stat": "spread", "side": "cover", "line": float(sm.group(1) + sm.group(2)), "home": abbr == game["home_abbr"],
                             "price": None, "book": None, "source": "named", "team_name": name})
            if re.search(r"\b" + re.escape(nick) + r"s?\s+(?:to\s+)?(?:win|wins|ml|moneyline)\b", t, flags=re.I) or re.search(r"\b(?:win|wins) (?:for )?(?:the )?" + re.escape(nick), t, flags=re.I):
                legs.append({"kind": "side", "player": None, "team": abbr, "stat": "win", "side": "win", "line": None, "price": None, "book": None, "source": "named", "team_name": name})
    return legs


# ---------------------------------------------------------------- what people actually type
PLAYER_ALIASES = {"cmc": "Christian McCaffrey", "deebo": "Deebo Samuel"}
TEAM_ALIASES = {"niners": "49ers", "9ers": "49ers", "forty niners": "49ers"}


def alias_text(text: str, game: dict | None) -> str:
    """Nicknames and one-letter slips turned into the names the parser knows: 'Niners' -> 49ers, 'Chefs' -> Chiefs, 'CMC' -> Christian McCaffrey. Only words close to one of this game's two nicknames change."""
    t = text or ""
    for k, v in PLAYER_ALIASES.items():
        t = re.sub(r"\b" + k + r"\b", v, t, flags=re.I)
    if not game:
        return t
    import difflib
    nicks = [game["home"].split()[-1], game["away"].split()[-1]]
    low = [n.lower() for n in nicks]
    for k, v in TEAM_ALIASES.items():
        if v.lower() in low:
            t = re.sub(r"\b" + k + r"\b", v, t, flags=re.I)

    def fix(m):
        w = m.group(0)
        if w.lower() in low or w.lower().rstrip("s") in [n.rstrip("s") for n in low]:
            return w
        near = difflib.get_close_matches(w.lower(), low, n=1, cutoff=0.8)
        return nicks[low.index(near[0])] if near else w
    return re.sub(r"\b[A-Za-z]{5,}\b", fix, t)


LEGLIKE = re.compile(r"\d\s?\+|\b(?:over|under)\s+\d|\banytime\b|\bto score\b|\btouchdown|\bteam total|\w\s[+-]\s?\d{1,2}(?:\.\d)?\b|\bmoneyline\b|\bml\b|\bto win\b", re.I)
PRICEBIT = re.compile(r"\$|\bat [+-]?\d{3}\b|\bboost|\bstake|\bwager|\bunits?\b|^\W*[+-]\d{3}\b", re.I)


def skipped_parts(text: str, game: dict | None) -> list[str]:
    """Pieces of a message that read like a bet leg but that no parser took: each is named back to the person with the reason, so nothing is dropped in silence."""
    if not text or not game:
        return []
    teams = {game["home_abbr"], game["away_abbr"]}
    out = []
    for f in re.split(r",|;|\band\b|\bplus\b|&", text, flags=re.I):
        f = f.strip(" .?!")
        if not f or not LEGLIKE.search(f) or PRICEBIT.search(f) or PLACED_WORDS.search(f.lower()):
            continue
        if parse_legs(f, teams, game):
            continue
        fl = f.lower()
        pl = find_player(alias_text(f, game))
        if re.search(r"team total", fl) or re.search(r"\b(?:over|under)\s+\d{1,2}(?:\.\d)?\s*$", fl) and re.search(r"\b(?:" + "|".join(re.escape(n.split()[-1].lower()) for n in (game["home"], game["away"])) + r")s?\b", fl):
            why = "I can't price a team total yet; I only have the whole game's total."
        elif re.search(r"anytime|to score|touchdown", fl):
            why = "I can't price anytime touchdowns yet."
        elif re.search(r"intercept", fl):
            why = "I don't have a model for interceptions."
        elif pl and pl["team"] not in teams:
            why = f"{pl['name']} plays for {pl['team']}, not in this game."
        elif pl:
            why = f"I have no price or history for {pl['name']} on that."
        else:
            why = "I don't have a price or history for that in this game (I don't know the player, or he is not listed for it)."
        out.append(f'I left out "{f}": {why}')
    return out



def default_stat(pos: str, n: float) -> str:
    if pos == "QB":
        return "att" if n >= 15 and n < 70 else "pass_yds"
    if pos == "RB":
        return "car" if n <= 35 else "rush_yds"
    return "rec" if n <= 12 else "rec_yds"


def leg_text(leg: dict) -> str:
    if leg["kind"] == "player":
        n = leg.get("plus")
        line = f"{int(n)}+" if leg["side"] == "over" and n else f"{'over' if leg['side']=='over' else 'under'} {leg['line']:g}"
        return f"{leg['player']} {line} {STAT_LABEL[leg['stat']]}"
    if leg["kind"] == "td":
        return f"{leg['player']} anytime TD"
    if leg["kind"] == "total":
        return f"game total {leg['side']} {leg['line']:g}"
    if leg["kind"] == "spread":
        return f"{leg.get('team_name') or leg.get('team')} {leg['line']:+g}"
    return f"{leg.get('team_name') or leg.get('team')} to win"


# ---------------------------------------------------------------- the conversation
def new_state(game: dict | None = None) -> dict:
    return {"sport": "nfl", "game": game, "legs": [], "boost": 0.25, "book": "fanatics", "price_seen": None, "price_boosted": None, "last_leg": None, "n": 0}


def pct(p: float | None) -> str:
    return "n/a" if p is None else f"{round(p * 100)}%"


def best_price(offer: dict, book: str) -> tuple[int | None, str | None]:
    pr = offer.get("prices") or {}
    if pr.get(book) is not None:
        return pr[book], book
    other = [b for b in BOOKS if pr.get(b) is not None]
    return (pr[other[0]], other[0]) if other else (None, None)


def with_offer(leg: dict, offers: list[dict], book: str) -> dict:
    leg = dict(leg)
    if "id" not in leg:
        leg["id"] = f"{leg['kind']}:{nk(leg.get('player') or leg.get('team') or '')}:{leg.get('stat')}:{leg['side']}".replace(" ", "_")
    o = market_for(leg, offers)
    if o is None and leg.get("kind") == "spread" and leg.get("line") is not None:
        want = "home" if leg.get("home") else "away"       # a spread offer is keyed home/away at its own line; the leg says "cover"
        o = next((x for x in offers if x["kind"] == "spread" and x.get("side") == want and x.get("line") is not None and abs(x["line"] - leg["line"]) < 0.01), None)
    if o and leg.get("price") is None:
        leg["price"], leg["book"] = best_price(o, book)
        if leg["book"] != book:                      # the asked book does not offer this leg at this line: say so, show the other book for comparison
            leg["not_at"] = book
            fo = o.get("fanatics_other_line")
            if book == "fanatics" and isinstance(fo, dict) and fo.get("line") is not None:
                leg["fanatics_other_line"] = fo
        stamp = (o.get("asof") or {}).get(leg["book"])
        if stamp:
            leg["asof"] = stamp                      # the price is from a saved pull: its capture time travels with it
    return leg


def leg_line(leg: dict, offers: list[dict]) -> dict:
    c = leg_chance(leg, offers)
    return {"leg": leg, **c}


def side_hit_text(leg: dict, d: dict, short: bool = False) -> str:
    """The recent record counted on the leg's OWN side: an under counts the games that stayed under, an over the games that cleared it."""
    n, hit = d["recent_n"], d["recent_side_hit"]
    if leg["side"] == "under":
        return f"stayed under {leg['line']:g} {STAT_LABEL[leg['stat']]} {hit} of {n}" if short else f"stayed under {leg['line']:g} in {hit} of {n}"
    k = leg.get("plus") or leg["line"]
    return f"{k:g}+ {STAT_LABEL[leg['stat']]} {hit} of {n}" if short else f"cleared {k:g} in {hit} of {n}"


def reason_for(leg: dict, c: dict, story: dict) -> list[str]:
    """Short football reason with its number, sample size and what would beat it."""
    if leg["kind"] == "player" and c.get("detail"):
        d = c["detail"]
        lines = [f"{leg['player']} averages {d['pre']:.1f} {STAT_LABEL[leg['stat']]} over his last {d['recent_n']} games and {side_hit_text(leg, d)}.",
                 (f"The book gives it {pct(c['p_market'])}, and that is the number the ticket counts. Players with a similar average and position hit this {pct(c['p_ours'])} of the time (n={d['matched_n']:,}), which tested no better than the book."
                  if (book_first() and c.get("p_market") is not None) else f"Players with a similar average and position hit this {pct(c['p_ours'])} of the time (n={d['matched_n']:,}).")]
        if story.get("game_total") and leg["stat"] in ("rec", "att", "rec_yds", "pass_yds"):
            lines.append(f"Game total {story['game_total']:g}: " + ("a lower-scoring game trims passing volume a little." if leg["side"] == "over" else "a higher total would work against this."))
        lines.append("What would beat it: he is limited or out (the chance assumes he plays), or the game script shifts volume away from him.")
        return lines
    if leg["kind"] == "total":
        return [f"The books' consensus puts {leg['side']} {leg['line']:g} at {pct(c['p_market'])}. We have no test showing our own number beats it, so we use theirs.",
                "What would beat it: weather, pace or an injury the books have not priced yet."]
    return [f"The books' consensus chance is {pct(c['p_market'])}; our tests found nothing that beats it for a side/spread leg."]


def story_lines(game: dict, story: dict) -> list[str]:
    out = []
    if story.get("spread") is not None and story.get("total") is not None:
        fav = game["home"] if story["spread"] < 0 else game["away"]
        out.append(f"The market has {fav} by {abs(story['spread']):g} with a total of {story['total']:g}.")
    for note in story.get("notes", [])[:3]:
        out.append(note)
    return out


def opening_legs(game: dict, offers: list[dict], book: str, n: int = 3, story: dict | None = None) -> list[dict]:
    """Legs that follow from the game's usage story: players on the two teams whose matched-player chance is strong and agrees with the price."""
    teams = {game["home_abbr"], game["away_abbr"]}
    cands = []
    bf = book_first()
    for o in offers:
        if o["kind"] != "player" or o.get("side") != "over" or o.get("team") not in teams:
            continue
        leg = with_offer({"kind": "player", "player": o["player"], "team": o["team"], "pos": o.get("pos"), "stat": o["stat"], "side": "over", "line": o["line"], "plus": math.ceil(o["line"]),
                          "price": None, "book": None, "source": "ours"}, offers, book)
        c = leg_chance(leg, offers)
        if bf:                                          # option A: picked on role, matchup and script; the book's chance is only a last check
            sc, _, _ = pick_gap(leg, c, game, story or {})
            if sc is not None:
                cands.append((sc, leg))
            continue
        used = used_p(c)
        if used is None or used < 0.58 or not c.get("detail"):
            continue                                    # a leg opens on OUR tested number only, never on the book's price
        if c["p_market"] is not None and abs(c["p_ours"] - c["p_market"]) > DISAGREE:
            continue                                    # we and the price are far apart (either way): not a leg to lead with
        cands.append((used, leg))
    # football reason first; among legs whose reason is as good (scores within 0.1), the leg the asked book offers goes first, then the better score
    cands.sort(key=lambda x: (-round(x[0], 1), bool(x[1].get("not_at")), -x[0]))
    chosen: list[dict] = []
    for p, leg in cands:
        if any(l["player"] == leg["player"] for l in chosen):
            continue
        chosen.append(leg)
        if len(chosen) == n:
            break
    # No fallback to the game's main total/spread (2026-12-28, Amyn: the price is never the reason for a pick): when no prop passes OUR tested number, nothing opens and the
    # chat says so. `game_line_legs` stays for legs the person asks for.
    return chosen


UNDER_PAST = {
    "same": "unders do not open a ticket yet: in 12 weeks of past DraftKings lines (2026 weeks 4-15, tables fitted before the season), unders we rated 58%+ with the book within 10 points hit 54% when we said 60% (1,789 lines), no better than the price",
    "far": "we and the book are too far apart to lead with, and in those same 12 weeks unders we rated 58%+ that sat 10+ points above the book hit 53% when we said 69% (8,350 lines): the book was closer",
}


def near_misses(game: dict, offers: list[dict], book: str, k: int = 3, story: dict | None = None, k_under: int = 2) -> list[dict]:
    """When nothing opens: the props closest to opening, each with OUR number, the book's number, one line on why it falls short and the football reason, so the answer is never a dead end.
    Overs are ranked by our own tested number; a prop with no tested number of ours is listed last and says so. Unders are listed too (up to `k_under`), but they never open a ticket:
    past weeks at real DraftKings lines gave unders no edge over the price (see UNDER_PAST)."""
    teams = {game["home_abbr"], game["away_abbr"]}
    rows, seen = [], set()
    urows, useen = [], set()
    for o in offers:
        if o["kind"] != "player" or o.get("side") not in ("over", "under") or o.get("team") not in teams:
            continue
        under = o["side"] == "under"
        if (o["player"] in (useen if under else seen)):
            continue
        leg = with_offer({"kind": "player", "player": o["player"], "team": o["team"], "pos": o.get("pos"), "stat": o["stat"], "side": o["side"], "line": o["line"],
                          **({} if under else {"plus": math.ceil(o["line"])}), "price": None, "book": None, "source": "ours"}, offers, book)
        c = leg_chance(leg, offers)
        if c["p_market"] is None:
            continue
        if book_first() and not under:
            sc, why_b, change_b = pick_gap(leg, c, game, story or {})
            if sc is not None:
                continue                                # it would open: not a near miss
            try:
                fb = follows(leg, game, story or {}) if story is not None else None
            except Exception:  # noqa: BLE001
                fb = None
            seen.add(o["player"]); rows.append({"leg": leg, "p_ours": c["p_ours"] if c.get("detail") else None, "p_market": c["p_market"], "why": why_b, "change": change_b,
                                                "rank": c["p_market"], "football": fb})
            continue
        if not c.get("detail"):
            if under:
                continue
            why = "we have no tested number for him at this line (his recent average is outside what our past-games table covers), only the book's"
            change = "a few more games of history or a bigger role"
            rank = -1.0
        elif c["p_ours"] < 0.58:
            why = f"our number {pct(c['p_ours'])} is under the 58% we need to lead with"
            change = "a lower line (our number rises as the line drops) or a bigger role than his last games show" if not under else "a bigger drop in his role than his last games show"
            rank = c["p_ours"]
        elif abs(c["p_ours"] - c["p_market"]) > DISAGREE:
            why = f"we say {pct(c['p_ours'])} and the book says {pct(c['p_market'])}, " + (UNDER_PAST["far"] if under else "too far apart to lead with")
            change = "injury or role news that explains the gap"
            rank = c["p_ours"] - 0.3
        elif under:
            why = UNDER_PAST["same"]
            change = "a tested record for unders that beats the price"
            rank = c["p_ours"]
        else:
            continue
        try:
            fb = follows(leg, game, story or {}) if story is not None else None
        except Exception:  # noqa: BLE001
            fb = None
        row = {"leg": leg, "p_ours": c["p_ours"] if c.get("detail") else None, "p_market": c["p_market"], "why": why, "change": change, "rank": rank, "football": fb}
        if under:
            useen.add(o["player"]); urows.append(row)
        else:
            seen.add(o["player"]); rows.append(row)
    rows.sort(key=lambda r: -r["rank"])
    urows.sort(key=lambda r: -r["rank"])
    return rows[:k] + urows[:k_under]


def game_line_legs(game: dict, offers: list[dict], book: str, k: int) -> list[dict]:
    """The game's main total and spread as legs, each with a DraftKings/Fanatics price. Only offers that carry a price; the side with the higher consensus chance.
    These legs are the books' number, no better (the verdict says so); they exist so a game with no priced props still opens a real ticket."""
    out: list[dict] = []
    tot = [o for o in offers if o["kind"] == "total" and o.get("line") is not None and o.get("p_market") is not None and o.get("prices")]
    if tot and k > 0:
        lines: dict[float, list[dict]] = {}
        for o in tot:
            lines.setdefault(o["line"], []).append(o)
        # the candidate file also lists half and team totals as "totals" (7.5, 22.5): a game total is 30 or more, and its main line is the one most books quote (then closest to even)
        main = min((v for k, v in lines.items() if len(v) >= 2 and k >= 30), key=lambda v: (-max(x.get("books", 0) for x in v), abs(v[0]["p_market"] - 0.5)), default=None)
        if main:
            o = max(main, key=lambda x: x["p_market"])
            price, bk = best_price(o, book)
            if price is not None:
                out.append({"kind": "total", "player": None, "team": None, "stat": "total", "side": o["side"], "line": o["line"], "price": price, "book": bk, "source": "market",
                            "id": f"total::total:{o['side']}"})
    sp = [o for o in offers if o["kind"] == "spread" and o.get("line") is not None and o.get("p_market") is not None and o.get("prices")]
    if sp and len(out) < k:
        o = min(sp, key=lambda x: (-x.get("books", 0), abs(x["p_market"] - 0.5)))
        price, bk = best_price(o, book)
        home = o["side"] == "home"
        abbr, name = (game["home_abbr"], game["home"]) if home else (game["away_abbr"], game["away"])
        if price is not None:
            out.append({"kind": "spread", "player": None, "team": abbr, "stat": "spread", "side": "cover", "line": o["line"], "home": home, "price": price, "book": bk,
                        "source": "market", "team_name": name, "id": f"spread:{abbr.lower()}::cover"})
    return out[:k]


def replacements(state: dict, keep: list[dict], offers: list[dict], story: dict, k: int = 3) -> list[dict]:
    """Rank legs that fit the story with the kept ones: not the same player/stat, with their joint chance together with the kept legs."""
    game = state["game"]
    teams = {game["home_abbr"], game["away_abbr"]}
    rows = []
    for o in offers:
        if o["kind"] != "player" or o.get("team") not in teams:
            continue
        leg = with_offer({"kind": "player", "player": o["player"], "team": o["team"], "pos": o.get("pos"), "stat": o["stat"], "side": o["side"], "line": o["line"],
                          "plus": math.ceil(o["line"]) if o["side"] == "over" else None, "price": None, "book": None, "source": "ours"}, offers, state["book"])
        if any(l["kind"] == "player" and l["player"] == leg["player"] for l in keep):
            continue
        c = leg_chance(leg, offers)
        used = used_p(c)
        if book_first():
            if leg["side"] != "over" or pick_gap(leg, c, game, story or {})[0] is None:
                continue
        elif used is None or used < 0.55 or not c.get("detail"):
            continue
        elif c["p_market"] is not None and abs(c["p_ours"] - c["p_market"]) > DISAGREE:
            continue
        if used is None or (leg["price"] is not None and dec_of(leg["price"]) < 1.3):
            continue
        legs = keep + [leg]
        ps = [used_p(leg_chance(l, offers)) for l in legs]
        j = joint(legs, ps, draws=15000)
        rows.append({"leg": leg, "p_leg": used, "p_joint": j, "strength": c["strength"], "corr_with_kept": [round(corr_of(l, leg), 2) for l in keep]})
    rows.sort(key=lambda r: -(r["p_joint"] or 0))
    return rows[:k]


def book_first() -> bool:
    """2026-12-28, Amyn chose option A ("football reasons, the book's chance"): NFL player legs are picked on role, matchup and game script, and the number a leg and the ticket carry
    is the BOOK's chance. Our own number is shown beside it and said to have tested no better. On unless `SYNDICATE_ASK_BOOK_FIRST=0` or `scenario/ask_book_first.json {"on": false}`."""
    env = os.environ.get("SYNDICATE_ASK_BOOK_FIRST")
    if env is not None:
        return env.strip().lower() not in ("0", "false", "off", "no", "")
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        return bool(json.loads((Path(data_root()) / "scenario" / "ask_book_first.json").read_text(encoding="utf-8")).get("on", True))
    except Exception:  # noqa: BLE001 -- no file, or an unreadable one: the chosen default
        return True


NO_EDGE = "This is a football read with no proven edge: our own number tested no better than the book's, so the book's chance is the one counted."
MATCHUP_MODE = "not_tough"     # default chosen by the coordinator 2026-12-28 (easy to change later); "helps": the defense must be weak (rank 23+, or 17-22 with a role 15% above the line); "not_tough": only rank 11+ is needed; "risk": a tough defense is stated on the leg, not a block
MIN_BOOK_P = 0.45          # a leg opens only when the book itself gives it at least this chance (the price is the last check, never the reason)


def pick_gap(leg: dict, c: dict, game: dict, story: dict) -> tuple[float | None, str, str]:
    """(score, why-not, what would change it) for an OVER player leg judged on football alone: a regular role (his average at or above the line), a matchup that is not a tough
    defense, a game script that is not against him, and a real price. score is None when it fails; why-not says which test."""
    d = c.get("detail")
    if not d:
        return None, "we have no history for him at this line to judge his role", "a few more games or a bigger role"
    if leg.get("price") is None and c.get("p_market") is None:
        return None, "no book prices this leg", "the book listing it"
    tf = team_form(); teams = tf.get("teams") or {}
    mine = leg.get("team"); opp = game["home_abbr"] if mine == game["away_abbr"] else game["away_abbr"]
    if mine not in teams or opp not in teams:
        return None, "I have no team form for this matchup", "team form loading"
    avg, line = d["pre"], leg["line"]
    if avg < line:
        return None, f"his role does not carry it: he averages {avg:.1f} {STAT_LABEL[leg['stat']]} over his last {d['recent_n']} games, under the {line:g} line", "a bigger role than his last games show"
    passing = leg["stat"] in ("rec", "rec_yds", "att", "pass_yds", "pass_td")
    rk = int(teams[opp]["rank_def_allowed"]["pass_ypa" if passing else "rush_ypc"])
    if rk <= 10 and MATCHUP_MODE != "risk":
        return None, f"the matchup is tough: the {team_nick(game, opp)} defense is {rank_phrase(rk)} against the {'pass' if passing else 'run'}", "a different matchup"
    if MATCHUP_MODE == "helps" and rk < 23 and not (rk >= 17 and avg >= line * 1.15):
        return None, f"the matchup does not help: the {team_nick(game, opp)} defense is {rank_phrase(rk)} against the {'pass' if passing else 'run'} (an average one), and his average {avg:.1f} is not clearly above the {line:g} line", "a weaker defense or a bigger role"
    sp, tot = story.get("spread"), story.get("total")
    if passing and tot is not None and tot < 41:
        return None, f"the game script is against it: the market total is only {tot:g}", "a higher total"
    if not passing and sp is not None:
        margin = -sp if mine == game["home_abbr"] else sp           # positive: his team is the favorite
        if margin < -6.5:
            return None, f"the game script is against it: his team is a {abs(margin):g}-point underdog, so it throws more than it runs", "a closer game"
    pm = c.get("p_market")
    if pm is not None and pm < MIN_BOOK_P:
        return None, f"the book gives it only {pct(pm)}", "a lower line"
    return min(avg / max(line, 0.5), 1.6) + (rk - 16) / 32, "", ""


def used_p(x: dict) -> float | None:
    """The chance a leg carries into the ticket, on the card and in the combined number alike: OURS. Where we have no number of our own (a side, a total, a spread) `p_ours`
    is the book's consensus and `leg_chance` says so in `strength`. A price that disagrees with us is said out loud (the Check line), never swapped in (2026-12-28, Amyn:
    the price is never the reason for a pick)."""
    if book_first() and x.get("p_market") is not None:
        return x["p_market"]
    return x["p_ours"]


def ticket_summary(state: dict, offers: list[dict]) -> dict:
    lines = [leg_line(l, offers) for l in state["legs"]]
    keep = [(x["leg"], used_p(x)) for x in lines if x["leg"]["kind"] != "td"]     # an anytime TD leg has no tested number: it is left out of the ticket's joint chance
    j = joint([a for a, _ in keep], [b for _, b in keep]) if keep else None
    book_n = sum(1 for x in lines if x["leg"]["kind"] != "td" and not str(x.get("strength") or "").startswith("tested"))
    out = {"lines": lines, "p_joint": j, "td_n": len(lines) - len(keep), "book_n": book_n, "p_joint_ours": None, "p_joint_book": None, "main": "book" if book_first() else "ours"}
    if keep:                                     # both are kept for the record: the main one is `p_joint`, the other is recorded beside it
        ours = [(x["leg"], x["p_ours"]) for x in lines if x["leg"]["kind"] != "td" and x["p_ours"] is not None]
        book = [(x["leg"], x["p_market"]) for x in lines if x["leg"]["kind"] != "td" and x["p_market"] is not None]
        bf = book_first()
        if len(ours) == len(keep):
            out["p_joint_ours"] = joint([a for a, _ in ours], [b for _, b in ours]) if bf else j
        if len(book) == len(keep):
            out["p_joint_book"] = j if bf else joint([a for a, _ in book], [b for _, b in book])
    return out


def together_text(summ: dict, n: int) -> str:
    """The ticket line. With an anytime TD leg it never claims a number for all N legs."""
    td = summ.get("td_n") or 0
    if not td and summ.get("main") == "book":
        return f"All {n} together: {pct(summ['p_joint'])} by the book's chances, joined with the measured links between legs (the combination is judgment, not a tested number)."
    if not td:
        bn = summ.get("book_n") or 0
        if bn:
            return (f"All {n} together: {pct(summ['p_joint'])}. {bn} of the {n} legs use the book's own chance (we have no number of ours that beats it), so this is not purely our count; "
                    f"the others are our tested numbers and the combination is judgment.")
        return f"All {n} together: {pct(summ['p_joint'])} by our count (single legs tested; the combination is judgment)."
    rest = n - td
    if rest <= 0:
        return "I can't give a ticket number yet: an anytime touchdown has no tested chance, only the book's price."
    who = "The other leg" if rest == 1 else f"The other {rest} legs together"
    return f"{who}: {pct(summ['p_joint'])}. I can't give a number for all {n} yet (an anytime touchdown has no tested chance, only the book's price)."


def edge_note(state: dict) -> list[dict]:
    """The no-proven-edge sentence, once per ticket (the state remembers which ticket it was said for)."""
    if not book_first():
        return []
    ids = sorted(l["id"] for l in state.get("legs") or [])
    if not ids or state.get("edge_said") == ids:
        return []
    state["edge_said"] = ids
    return [{"type": "text", "text": NO_EDGE}]


def price_verdict(state: dict, j: float | None) -> dict | None:
    """Plain yes/no for the price Amyn sees. The boosted price is what pays; the unboosted one is shown beside it."""
    seen = state.get("price_seen")
    if seen is None or j is None:
        return None
    dec = dec_of(seen)
    boost = state["boost"] if state.get("price_boosted") else 0.0
    dec_boosted = dec if state.get("price_boosted") else boosted(dec, state["boost"])
    dec_plain = unboosted(dec, boost) if state.get("price_boosted") else dec
    out = {"seen": seen, "boosted": bool(state.get("price_boosted")), "dec_boosted": dec_boosted, "dec_plain": dec_plain,
           "break_even_boosted": 1 / dec_boosted, "break_even_plain": 1 / dec_plain, "p": j}
    out["yes"] = j >= out["break_even_boosted"] + CUSHION
    out["need_dec"] = 1 / max(j - CUSHION, 0.01)
    out["need_american_boosted"] = american_of(out["need_dec"])
    out["need_american_plain"] = american_of(1 + (out["need_dec"] - 1) / (1 + state["boost"]))
    return out


def talk(text: str, state: dict | None, offers: list[dict], story: dict, games: list[dict] | None = None, tap: str | None = None, leg: dict | None = None) -> dict:
    """One turn, then, when the message says what the person placed, a note of it on the state (the answer itself is unchanged)."""
    res = _talk(text, state, offers, story, games, tap, leg)
    try:
        st0, t0 = res["state"], (text or "").strip()
        sk = skipped_parts(t0, st0.get("game")) if t0 and not tap and not leg else []
        if sk:
            bl = list(res["blocks"])
            note = [{"type": "text", "text": "\n".join(sk)}]
            if all(b.get("type") == "fallthrough" for b in bl):
                res["blocks"] = note
            else:
                res["blocks"] = bl[:-1] + note + bl[-1:] if bl and bl[-1].get("type") == "buttons" else bl + note
    except Exception:  # noqa: BLE001 -- a note about what was skipped must never break an answer
        pass
    try:
        st, t = res["state"], (text or "").strip()
        if t and not tap and st.get("game") and PLACED_WORDS.search(t.lower()):
            g = st["game"]
            named = parse_legs(t, {g["home_abbr"], g["away_abbr"]}, g)
            note = placed_ticket(st, t, t.lower(), named, offers)
            if note:
                bl = list(res["blocks"])
                res["blocks"] = bl[:-1] + note + bl[-1:] if bl and bl[-1].get("type") == "buttons" else bl + note
    except Exception:  # noqa: BLE001 -- a record note must never break an answer
        pass
    return res


def _talk(text: str, state: dict | None, offers: list[dict], story: dict, games: list[dict] | None = None, tap: str | None = None, leg: dict | None = None) -> dict:
    """One turn. Returns {state, blocks}. `games` = [{event_id, home, away, home_abbr, away_abbr}] on the board."""
    st = json.loads(json.dumps(state)) if state else new_state()
    st["n"] = st.get("n", 0) + 1
    t = (text or "").strip()
    tl = t.lower()
    blocks: list[dict] = []
    if not st.get("game") and t and games:
        g0 = pick_game(t, games, None) if len(games) > 1 or re.search(r"[A-Za-z]+\s+" + NUM + r"\s?\+|\b(over|under)\b", t) else None
        named_game = next((g for g in games if g["home"].split()[-1].lower() in t.lower() or g["away"].split()[-1].lower() in t.lower()), None) or game_from_players(t, games)
        if named_game is not None or (g0 is not None and len(games) == 1 and re.search(NUM + r"\s?\+|\b(over|under)\b", t)):
            st["game"] = named_game or g0
    teams = {st["game"]["home_abbr"], st["game"]["away_abbr"]} if st.get("game") else set()
    pp = parse_price(t) if t else {}
    if "boost" in pp:
        st["boost"] = pp["boost"]
        st["boost_given"] = True                         # the person gave the boost size (a percent, or the price before and after it)
    if "book" in pp:
        st["book"] = pp["book"]
    seen_this_turn = False
    asks = build_asks(tl) if t and is_build_request(tl, parse_legs(t, teams, st.get("game")) if st.get("game") else []) else {}
    if asks:
        st["asks"] = asks
        pp.pop("price", None); pp.pop("price_pair", None); pp.pop("with_boost", None)
    if "price" in pp:
        st["price_seen"] = pp["price"]
        st["price_boosted"] = bool(pp.get("with_boost", st.get("price_boosted", False)))
        seen_this_turn = True
    named = parse_legs(t, teams, st.get("game")) if t and st.get("game") else []
    intent = tap or intent_of(tl, named, pp)

    ids_on = {l["id"] for l in st["legs"]}
    if seen_this_turn and len(named) == 1 and len(st["legs"]) >= 2 and with_offer(named[0], offers, st["book"])["id"] not in ids_on and intent in ("strength", "price", "legs", "why", "fallthrough"):
        new = with_offer(named[0], offers, st["book"]); st["pending"] = [new]
        import itertools
        combos = list(itertools.combinations(st["legs"], 2))[:3]
        items = [{"label": " + ".join(leg_text(l) for l in (new, *c)), "turn": "ticket " + " ".join(l["id"] for l in (new, *c))} for c in combos]
        items.append({"label": f"All {len(st['legs']) + 1} legs", "turn": "ticket " + " ".join([l["id"] for l in st["legs"]] + [new["id"]])})
        return {"state": st, "blocks": [{"type": "text", "text": f"That price came with {leg_text(new)}, which is not on the ticket. Which ticket is it? (Or type the legs.)"}, {"type": "buttons", "items": items}]}
    if intent == "market":
        g = st.get("game") or pick_game(t, games or [], None)
        if not g or not story:
            return {"state": st, "blocks": [{"type": "text", "text": "Which game?"}] + [{"type": "buttons", "items": [{"label": f"{x['away']} @ {x['home']}", "turn": f"open {x['event_id']}"} for x in (games or [])[:6]]}]}
        lines = story_text(g, story)
        return {"state": st, "blocks": [{"type": "text", "text": lines[0] if lines else "I have no total or spread on the board for this game yet."}, buttons(st)]}
    if intent in ("hedge_help", "pre_status") and st.get("placed") and st.get("game"):
        pl = st["placed"]
        summ = ticket_summary({**st, "legs": pl["legs"]}, offers)
        j = summ["p_joint"]
        need = 1 / pl["dec"] if pl.get("dec") else None
        what = " + ".join(leg_text(l) for l in pl["legs"])
        t1 = (f"Not started yet, so there is nothing to track. Your ticket: {what} at {fmt_price(pl['price'])}{' boosted' if pl.get('boosted') else ''}, ${pl['stake']:g}."
              + (f" {'The book' + chr(39) + 's chances give' if book_first() else 'We have'} {pct(j)} for it; that price needs {pct(need)}." if j is not None and need else ""))
        return {"state": st, "blocks": [{"type": "text", "text": t1 + " Once the game is live, Where are we, Cash out and Should I hedge use the live score and the books' live price, and this ticket carries over."}, buttons(st)]}
    if intent == "hedge_help":
        return {"state": st, "blocks": [{"type": "text", "text": "Tell me the bet, its price and your stake, for example \"I have $125 on the under 47 at -110\", and I'll give hold, hedge and cash-out in dollars. Once the game is live I also use the live score and the books' live price."}]}
    if len(named) == 1 and st["legs"] and one_bet_question(tl) and intent in ("legs", "price", "fallthrough", "strength", "why"):
        one = with_offer(named[0], offers, st["book"])
        tmp = json.loads(json.dumps(st))
        tmp["legs"] = [one]
        tmp["price_seen"] = pp.get("price")
        tmp["price_boosted"] = bool(pp.get("with_boost", False))
        tmp.pop("price_ticket", None)
        summ = ticket_summary(tmp, offers)
        out = [{"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]}] + verdict_blocks(tmp, summ["p_joint"], offers, story=story, fresh=True)
        out.append({"type": "text", "text": "That was a look at one bet; your ticket is unchanged."})
        out.append({"type": "pick", "text": f"Add {leg_text(one)} to the ticket", "add": one, "detail": []})
        return {"state": st, "blocks": out}
    if intent == "no_price":
        return {"state": st, "blocks": [{"type": "text", "text": AP.NO_PRICE_TEXT.format(m=AP.unpriced(tl))}]}
    if intent == "ticket":
        pool = {l["id"]: l for l in st["legs"] + st.get("pending", [])}
        st["legs"] = [pool[i] for i in tl.split()[1:] if i in pool]; st["pending"] = []
        summ = ticket_summary(st, offers)
        return {"state": st, "blocks": [{"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]}] + verdict_blocks(st, summ["p_joint"], offers, story=story, fresh=True) + [buttons(st)]}
    if named and intent not in ("open", "better", "legs"):
        merge_named(st, [with_offer(l, offers, st["book"]) for l in named])
    if tap == "add" and leg:
        merge_named(st, [with_offer(leg, offers, st["book"])])
        summ = ticket_summary(st, offers)
        return {"state": st, "blocks": [{"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]}] + verdict_blocks(st, summ["p_joint"], offers, story=story, fresh=seen_this_turn) + [buttons(st)]}
    if intent == "open":
        other = unlisted_team(t, games or [])
        if other and not (st.get("game") and other in (st["game"]["home"], st["game"]["away"])):
            have = "; ".join(f"{g['away']} at {g['home']}" for g in (games or [])) or "no games"
            return {"state": st, "blocks": [{"type": "text", "text": f"I don't have {other}'s game on the board yet (on it now: {have}). A game shows up once it is live; ask again then, or name a game that is listed."}]}
        game = pick_game(t, games or [], st.get("game"))
        if game is None:
            return {"state": st, "blocks": [{"type": "text", "text": "Which game? Tap one."}] + [{"type": "buttons", "items": [{"label": f"{g['away']} @ {g['home']}", "turn": f"open {g['event_id']}"} for g in (games or [])]}]}
        st["game"] = game; st["legs"] = opening_legs(game, offers, st["book"], int((st.get("asks") or {}).get("n_legs") or 3), story)
        sl = story_lines(game, story)
        summ = ticket_summary(st, offers)
        if not st["legs"]:
            blocks.append({"type": "text", "text": " ".join(story_text(game, story)) or f"{game['away']} at {game['home']}."})
            blocks.append({"type": "text", "text": ("No leg in this game has a real football reason: a regular role, a matchup that is not a tough defense and a game script that is not against him. I won't fill one in on the price. Name the legs you want (for example 'Watson 3+') and I'll show the book's chance for them."
                                                    if book_first() else "I have no priced legs for this game that our own numbers back, so I won't open a ticket on the price alone. Name the legs you want (for example 'Watson 3+, under 47') and I'll price them against our numbers.")})
            nm = near_misses(game, offers, st["book"], story=story)
            if nm:
                blocks.append({"type": "text", "text": "The closest props, and why each falls short:"})
                for r in nm:
                    pr = f", {fmt_price(r['leg']['price'])} at {r['leg']['book']}" if r["leg"]["price"] is not None else ""
                    blocks.append({"type": "pick", "text": (f"{leg_text(r['leg'])}{pr}: book {pct(r['p_market'])}" + (f" (ours {pct(r['p_ours'])}, tested no better)" if r['p_ours'] is not None else "") if book_first() else f"{leg_text(r['leg'])}{pr}: ours {pct(r['p_ours']) if r['p_ours'] is not None else 'no tested number'}, book {pct(r['p_market'])}") + f". Falls short because {r['why']}." + (f" Football: {r['football']}." if r.get("football") else "") + f" What would change it: {r['change']}.",
                                   "add": r["leg"], "detail": []})
            blocks.append(buttons(st))
            return {"state": st, "blocks": blocks}
        blocks += [{"type": "text", "text": " ".join(story_text(game, story)) or " ".join(sl[:2]) or f"{game['away']} at {game['home']}."},
                   {"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]},
                   {"type": "text", "text": together_text(summ, len(st['legs']))}] + edge_note(st)
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent in ("legs", "set_line"):
        newl = [with_offer(l, offers, st["book"]) for l in named]
        if intent == "set_line":
            m = re.search(r"(?:lowest|minimum|min|only)\D{0,12}" + NUM + r"\s?\+?", tl) or re.search(NUM + r"\s?\+", tl)
            target = st["legs"][-1] if st["legs"] else None
            for p in st["legs"]:
                if p["kind"] == "player" and nk(p["player"]).split()[-1] in tl:
                    target = p
            if m and target is not None:
                num = float(m.group(1)); i = st["legs"].index(target)
                nl = dict(target, line=num - 0.5 if num == int(num) else num, plus=num, price=None, book=None, source="named")
                st["legs"][i] = with_offer(nl, offers, st["book"])
                newl = []
        merge_named(st, newl)
        summ = ticket_summary(st, offers)
        blocks += [{"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]}]
        blocks += verdict_blocks(st, summ["p_joint"], offers, story=story, fresh=seen_this_turn)
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent == "show" and not st["legs"]:
        return {"state": st, "blocks": [{"type": "text", "text": "There is no ticket yet. Tell me the legs (for example \"Burrow 3+ passing TDs\") or ask me to build one, and I will price it."}]}
    if intent in ("price", "show"):
        summ = ticket_summary(st, offers)
        blocks += [{"type": "legs", "items": [leg_row(x, story, st.get("game")) for x in summ["lines"]]}] if intent == "show" else []
        blocks += verdict_blocks(st, summ["p_joint"], offers, story=story, force=True, fresh=seen_this_turn)
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent == "why":
        summ = ticket_summary(st, offers)
        if st.get("game"):
            blocks.append({"type": "detail", "title": "The game we expect", "lines": story_text(st["game"], story)})
        blocks.append({"type": "text", "text": "Why each leg:"})
        for x in summ["lines"]:
            blocks.append({"type": "detail", "title": leg_text(x["leg"]) + f" ({pct(used_p(x))})", "lines": reason_for(x["leg"], x, story)})
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent == "better":
        keep = keep_from(tl, st["legs"], named)
        if not keep:
            return {"state": st, "blocks": [{"type": "text", "text": "Which legs do you want to keep? Tick one or more, then press Done."},
                                            {"type": "buttons", "multi": {"prefix": "keep ", "done": "Done"}, "items": [{"label": leg_text(l), "turn": str(l["id"])} for l in st["legs"]]}]}
        st["legs"] = keep
        rows = replacements(st, keep, offers, story)
        if not rows:
            blocks.append({"type": "text", "text": "Nothing else on this game fits those legs with a chance we can stand behind."})
        else:
            blocks.append({"type": "text", "text": f"Keeping {', '.join(leg_text(l) for l in keep)}. Best fits for a third leg:"})
            for r in rows:
                price = f", {fmt_price(r['leg']['price'])} at {r['leg']['book']}" if r["leg"]["price"] is not None else ""
                blocks.append({"type": "pick", "text": f"{leg_text(r['leg'])}{price}: {pct(r['p_leg'])} alone, {pct(r['p_joint'])} with your {len(keep)}", "add": r["leg"],
                               "detail": [f"Correlation with your legs: {r['corr_with_kept']}.", r["strength"]]})
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent == "strength":
        summ = ticket_summary(st, offers)
        tested = [x for x in summ["lines"] if str(x["strength"]).startswith("tested")]
        blocks.append({"type": "text", "text": ("Every leg and the ticket count the book's chance. Our own number is shown beside it and tested no better than the book's; the combination is judgment (we have not tested whole tickets)."
                                                if book_first() else f"{len(tested)} of {len(summ['lines'])} legs are tested single legs; the combination is judgment (we have not tested whole tickets).")})
        for x in summ["lines"]:
            blocks.append({"type": "detail", "title": leg_text(x["leg"]), "lines": [x["strength"]]})
        if seen_this_turn:
            blocks = verdict_blocks(st, summ["p_joint"], offers, story=story, fresh=seen_this_turn) + blocks
        blocks.append(buttons(st))
        return {"state": st, "blocks": blocks}

    if intent == "add":
        add = next((l for l in st.get("pending", []) if l["id"] == tap), None)
    return {"state": st, "blocks": [{"type": "fallthrough"}]}


PLACED_WORDS = re.compile(r"\b(i (?:placed|bet|took|played|got|have|put)|placed|just bet|just placed)\b")
STAKE = re.compile(r"\$\s?(\d{1,5}(?:\.\d{1,2})?)|\b(\d{1,5}(?:\.\d{1,2})?)\s?(?:dollars|bucks)\b")


def placed_ticket(st: dict, t: str, tl: str, named: list[dict], offers: list[dict]) -> list[dict] | None:
    """'I bet the Burrow 2.5+ and Chase 60+ at +180, $20': the person says what they placed. Noted on the state (`placed`) so the page can keep it as a record
    that is graded after the final; nothing here prices, places or sizes a bet. Needs placed words, a price and a dollar stake; anything less is today's answer."""
    if not t or not PLACED_WORDS.search(tl) or not st.get("game"):
        return None
    sm = STAKE.search(tl)
    price = st.get("price_seen")
    if sm is None or price is None or not (named or st.get("legs")):
        return None
    stake = float(sm.group(1) or sm.group(2))
    if stake <= 0 or stake > 10000:
        return None
    legs = [with_offer(l, offers, st["book"]) for l in named] if named else st["legs"]
    if not legs:
        return None
    import hashlib
    sig = "|".join(f"{l.get('player') or l.get('team')}:{l['stat']}:{l['side']}:{l['line']}" for l in legs)
    prior = st.get("placed") or {}
    boosted_ = bool(st.get("price_boosted"))
    from syndicate.features.shared import ask_bets as AB
    ref = AB.ticket_ref(st["game"], legs, price)
    pre = None
    try:                                         # the pregame chances the ticket showed, kept so the live answers can say what the ticket was before kickoff
        sm_ = ticket_summary({**st, "legs": legs}, offers)
        pre = {"book": sm_.get("p_joint_book"), "ours": sm_.get("p_joint_ours"), "main": sm_.get("main")}
    except Exception:  # noqa: BLE001
        pre = None
    st["placed"] = {"legs": [dict(l) for l in legs], "price": price, "boosted": boosted_, "dec": dec_of(price), "stake": stake, "sig": sig, "ref": ref, **({"pre": pre} if pre else {}),
                    **({"logged_key": prior["logged_key"]} if prior.get("ref") == ref and prior.get("logged_key") else {})}
    what = " + ".join(leg_text(l) for l in legs)
    return [{"type": "text", "text": f"Noted: {what} at {fmt_price(price)}{' with the boost' if boosted_ else ''}, ${stake:g}. It is a record, not a recommendation. " + ALN.saved_line() + " Nothing here places a bet."}]


def merge_named(st: dict, newl: list[dict]) -> None:
    """A message that names two or more legs states the whole ticket (it replaces the current one); one leg is added or replaces the same player/stat."""
    if len(newl) >= 2:
        st["legs"] = list(newl)
        return
    for l in newl:
        st["legs"] = [x for x in st["legs"] if x["id"] != l["id"] and not (x["kind"] == "player" and l["kind"] == "player" and x.get("player") == l.get("player") and x["stat"] == l["stat"])] + [l]


def is_build_request(tl: str, named: list[dict]) -> bool:
    """'build me a parlay for Bears Packers', 'need a Bears Packers SGP', 'need something pregame that uses the boost'."""
    if named or tl.startswith(("ticket ", "keep ")) or re.search(r"\b(better|3rd|third|replace|swap|instead|keep|lock in|why|not offered|lowest|minimum)\b", tl):
        return False
    return AP.wants_ticket(tl)


def build_asks(tl: str) -> dict:
    """What a build request asks for: number of legs and a target price. A price in a build request is the payout wanted, not one seen on a book."""
    return AP.asks_of(tl)


def one_bet_question(tl: str) -> bool:
    """'Colts -9.5 at -110 good?', 'is Burrow over 2.5 a good bet at +120': a question about ONE bet, not an instruction to change the ticket."""
    if re.search(r"\b(i have|i bet|i took|i placed|i got|i played|add|also|plus|put|swap|replace|instead|keep)\b", tl):
        return False
    return bool(re.search(r"\b(good|worth|fair|value|decent|ok|okay)\b", tl) or tl.rstrip().endswith("?") or re.match(r"^(is|are|would|should|do|does|can)\b", tl))


def intent_of(tl: str, named: list[dict], pp: dict) -> str:
    if AP.unpriced(tl) and not named:
        return "no_price"
    if not named and re.search(r"\b(what'?s|whats|what is|how'?s|how is|give me|show me)\s+the\s+(total|spread|line|over.?under|o/u|market)\b|\b(total|spread) looking\b", tl):
        return "market"
    if not named and re.search(r"\b(hedge|hedging|cash ?out|cash it out)\b", tl):
        return "hedge_help"
    if not named and re.search(r"\bwhere are we\b|\bhow are we\b|\bhow(?:'s| is) (?:it|my ticket|the ticket|my bet)\b", tl):
        return "pre_status"
    if tl.startswith("ticket ") and re.fullmatch(r"ticket(?: [a-z]+:[^ ]*)+", tl):
        return "ticket"
    if re.search(r"\b(lock in|keep|leave)\b.*\b(find|another|redo|change)\b|\bonly change\b", tl):
        return "better"
    if re.match(r"^(tell me about|talk about|about)\b", tl) and not named:
        return "open"                     # a game tapped in the list: open the conversation on it
    if is_build_request(tl, named):
        return "open"
    if tl.startswith("keep "):
        return "better"
    if tl in ("why", "strength"):
        return tl
    if "book" in pp and not named and "price" not in pp and len(tl) < 40:
        return "show"
    if re.search(r"^open\b|^game\b|\bpick(?:ed)? (?:a )?game\b", tl) and not named:
        return "open"
    if re.search(r"\b(better|other|replace|swap|instead)\b.*\b(3rd|third|leg)|\b(3rd|third) leg|find (?:me )?a better", tl):
        return "better"
    if re.search(r"\b(not offered|isn.t offered|no(?:t)? offered|lowest|minimum|only goes|don.t (?:see|have))\b", tl) and not named:
        return "set_line"
    if re.search(r"\b(why|reason|case for|explain)\b", tl):
        return "why"
    if re.search(r"strong|how sure|confiden|feel (?:this|about)|tested|judgment", tl):
        return "strength"
    if named or re.search(r"\b(not offered|isn.t offered|lowest|minimum)\b", tl):
        return "legs" if named else "set_line"
    if "price" in pp or re.search(r"\b(shows|i see|it.s)\b", tl):
        return "price"
    if not named and re.search(r"\b(odds|prices?|pays?|payout)\b", tl):
        return "show"                                  # "what are the odds", "what does it pay", "prices": the legs and the ticket's price
    return "fallthrough"


def unlisted_team(text: str, games: list[dict]) -> str | None:
    """An NFL team the message names that is in none of the listed games ('Rams Seahawks' when only Bills-Broncos is on the board)."""
    from syndicate.features.scenario.ticket_sources import ABBR
    tl = text.lower()
    listed = {g["home"] for g in games} | {g["away"] for g in games}
    for full in ABBR:
        nick = full.split()[-1].lower()
        if full not in listed and re.search(r"\b" + re.escape(nick) + r"\b", tl):
            return full
    return None


def game_from_players(text: str, games: list[dict]) -> dict | None:
    """The one game whose players the message names ('Burrow over 2.5 passing TDs, Perine 7+ rushing attempts' is Bengals at Colts). None when no game or two tie."""
    best, tie = (0, None), False
    for g in games or []:
        try:
            n = len(parse_legs(text, {g["home_abbr"], g["away_abbr"]}, g))
        except Exception:  # noqa: BLE001
            n = 0
        if n > best[0]:
            best, tie = (n, g), False
        elif n and n == best[0]:
            tie = True
    return None if tie else best[1]


def pick_game(text: str, games: list[dict], current: dict | None) -> dict | None:
    tl = text.lower()
    for g in games:
        if g["event_id"] in tl or g["home"].split()[-1].lower() in tl or g["away"].split()[-1].lower() in tl:
            return g
    by_players = game_from_players(text, games)
    if by_players is not None:
        return by_players
    return current or (games[0] if len(games) == 1 else None)


def keep_from(tl: str, legs: list[dict], named: list[dict]) -> list[dict]:
    keep = []
    for l in legs:
        key = nk(l.get("player") or "").split()[-1] if l["kind"] == "player" else ("under" if l.get("side") == "under" else "over")
        if (key and re.search(r"\b" + re.escape(key) + r"\b", tl)) or (l["kind"] == "total" and re.search(r"\b(under|over|total)\b", tl)):
            keep.append(l)
    for l in named:
        if not any(k["id"] == l["id"] for k in keep):
            keep.append(l)
    m = re.search(r"\bkeep ((?:\S+ ?)+)", tl)
    if m:
        ids = set(m.group(1).split())
        keep += [l for l in legs if str(l["id"]).lower() in ids and l not in keep]
    return keep


def script_text(leg: dict, game: dict | None, story: dict) -> str | None:
    """The game-script half of a reason, from the market only."""
    tot, sp = story.get("total"), story.get("spread")
    if not game:
        return None
    if leg.get("stat") in ("rec", "rec_yds", "att", "pass_yds", "pass_td"):
        return f"the market total is {tot:g}" if tot is not None else None
    if sp is None:
        return None
    margin = -sp if leg.get("team") == game["home_abbr"] else sp
    return f"his team is {'favored' if margin > 0 else 'an underdog'} by {abs(margin):g}, so " + ("it can lean on the run" if margin > 0 else "it may throw more than it runs")


def lead_of(x: dict, story: dict | None = None, game: dict | None = None) -> str:
    """How a leg follows from the game story, then the recent hit count as support (never the reason)."""
    l = x["leg"]; d = x.get("detail")
    f = follows(l, game or {}, story or {}) if game else None
    if l["kind"] == "player" and d:
        n = l.get("plus") or l["line"]
        sup = f"{l['player']}: {side_hit_text(l, d, short=True)} in his last {d['recent_n']} games (avg {d['pre']:.1f})"
        against = (used_p(x) is not None and used_p(x) < (0.4 if book_first() else 0.5)) or bool(d["recent_n"] and d["recent_side_hit"] / d["recent_n"] < 0.34)
        tag = "Against" if against else "Support"
        if f and book_first() and "an average defense" in f and l.get("side") == "over":
            # an average matchup is never presented as support: the role and the game script lead, and the matchup is said to add nothing
            sc = script_text(l, game, story or {})
            return f"{tag}: {sup}." + (f" Game script: {sc}." if sc else "") + " The matchup is average, so it neither helps nor hurts."
        return (f + f". {tag}: " + sup) if f else (f"Against: {sup}" if against else sup)
    if l["kind"] == "td":
        return f"{l['player']} to score a rushing or receiving touchdown. I don't have a tested number for this: a model from his last 8 games did worse than the book's price on past games."
    if l["kind"] == "total":
        t = (story or {}).get("total")
        base = f"Market total is {t:g}; {l['side']} {l['line']:g}" if t else f"Game total {l['side']} {l['line']:g}"
        return f if f else base
    if l["kind"] == "side":
        return (f"{l.get('team_name') or l.get('team')} to win. " + f + ".") if f else f"{l.get('team_name') or l.get('team')} to win"
    return leg_text(l)


def pulled_minutes(stamp: str | None) -> int | None:
    """Minutes since a saved pull was captured, or None when the price is not from one."""
    from datetime import datetime, timezone

    if not stamp:
        return None
    try:
        d = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
    except ValueError:
        return None
    return max(0, round((datetime.now(timezone.utc) - (d if d.tzinfo else d.replace(tzinfo=timezone.utc))).total_seconds() / 60))


def not_at_note(l: dict) -> str:
    """One sentence when the ticket's book does not offer this leg: name it, and show the other book as the comparison."""
    nb = l.get("not_at")
    if not nb:
        return ""
    name = {"fanatics": "Fanatics", "draftkings": "DraftKings"}.get(nb, nb)
    other = {"fanatics": "Fanatics", "draftkings": "DraftKings"}.get(l.get("book"), l.get("book") or "")
    fo = l.get("fanatics_other_line")
    extra = f" Fanatics has {fo['line']:g} ({fo['price']:+d}) instead, which is a different bet." if fo and fo.get("line") is not None else ""
    if l.get("price") is None:
        return f" {name} does not offer this and no other book price is saved.{extra}"
    return f" {name} does not offer this at this line; {other} {l['price']:+d} is shown for comparison.{extra}"


def leg_row(x: dict, story: dict | None = None, game: dict | None = None) -> dict:
    l = x["leg"]
    alert = None
    try:
        gs = GS.load()
        if gs and game and l.get("player"):
            alert = GS.caution_for(GS.entry(gs, game), gs, l.get("team"), l["player"])
    except Exception:  # noqa: BLE001 -- a caution must never break an answer
        alert = None
    return {"alert": alert, "id": l["id"], "lead": (lead_of(x, story, game) + not_at_note(l)), "text": leg_text(l), "p_ours": x["p_ours"], "p_market": x["p_market"], "p_main": used_p(x), "main": "book" if (book_first() and x["p_market"] is not None) else "ours", "price": l.get("price"), "book": l.get("book"),
            "pulled_min": pulled_minutes(l.get("asof")), "strength": x["strength"], "disagree": (x["p_market"] is not None and x["p_ours"] is not None and abs(x["p_ours"] - x["p_market"]) > DISAGREE)}


def verdict_blocks(state: dict, j: float | None, offers: list[dict], force: bool = False, story: dict | None = None, fresh: bool = False) -> list[dict]:
    out = []
    ids = sorted(l["id"] for l in state["legs"])
    out += edge_note(state)
    if fresh:
        state["price_ticket"] = ids                  # a price belongs to the ticket it was given for
    stale = state.get("price_seen") is not None and state.get("price_ticket") != ids
    if any(l["kind"] == "td" for l in state["legs"]):
        out.append({"type": "text", "text": together_text(ticket_summary(state, offers), len(state["legs"]))})
        if state.get("price_seen") is not None or force:
            out.append({"type": "text", "text": "I can't say whether that price clears it: an anytime touchdown leg has no tested chance (only the book's price), so the ticket has no number for all " + f"{len(state['legs'])} legs."})
        return out
    v = None if stale else price_verdict(state, j)
    if stale:
        out.append({"type": "text", "text": f"The {fmt_price(state['price_seen'])} you gave was for a different ticket. What do you see for this one?"})
    n = len(state["legs"])
    unreal = None
    if v:
        carried = [l.get("price") for l in state["legs"]]
        if carried and all(p is not None for p in carried):
            best_dec = math.prod(dec_of(p) for p in carried)
            books = sorted({l.get("book") for l in state["legs"] if l.get("book")})
            if v["dec_plain"] > best_dec * 1.08:
                unreal = (american_of(best_dec), books)
    if v and unreal:
        lead = football_lead(state, offers, story)
        out.append({"type": "verdict", "yes": False, "text": lead + f"I can't back {fmt_price(v['seen'])}: the best price I have for this {'bet' if n == 1 else 'ticket'} is about {fmt_price(unreal[0])}" + (f" ({', '.join(unreal[1])})" if unreal[1] else "") + ". No book I have carries your price" + ("" if v["boosted"] else ". If it is a boosted price, say \"boosted\" (for example \"I bet $100 at " + fmt_price(v["seen"]) + " boosted\") and I'll check it as one") + ", so check the line and the side before betting it. "
                    f"At the price I have you need {pct(1 / dec_of(unreal[0]))}; {'the book' + chr(39) + 's chances give' if book_first() else 'we have'} {pct(j)}."})
    elif v:
        before = f" ({fmt_price(american_of(v['dec_plain']))} before the boost)" if v["boosted"] and state.get("boost_given") else ""     # no boost size is assumed unless the person gave it
        head = f"At {fmt_price(v['seen'])}{' boosted' if v['boosted'] else ''}{before} you need {pct(v['break_even_boosted'])}" + ("" if v["boosted"] else f" if it is boosted (the usual {round(state['boost']*100)}% boost; {pct(v['break_even_plain'])} without a boost)")
        who = "The book's chances give" if book_first() else "We have"
        tail = (f"{who} {pct(j)} for all {n}: that clears it by {round((j - v['break_even_boosted']) * 100)} points." if v["yes"]
                else f"{who} {pct(j)} for all {n}. Lowest price worth taking: {fmt_price(v['need_american_boosted'])} if boosted ({fmt_price(v['need_american_plain'])} without a boost).")
        lead = football_lead(state, offers, story)
        out.append({"type": "verdict", "yes": v["yes"], "text": lead + ("Yes. " if v["yes"] else "No. ") + head + ". " + tail})
    elif force:
        out.append({"type": "text", "text": "Tell me the price you see (for example +150) and whether it includes the boost."})
    for x in ticket_summary(state, offers)["lines"]:
        if x["p_market"] is not None and x["p_ours"] is not None and abs(x["p_ours"] - x["p_market"]) > DISAGREE:
            l = x["leg"]; extra = ""
            pl = form()["players"].get(nk(l.get("player") or "")) if l["kind"] == "player" else None
            if pl:
                m3 = matched_chance(pl, l["stat"], l["side"], l["line"], "last3")
                if m3:
                    extra = f" Rechecked on his last 3 games: {pct(m3['p'])}."
            hi_book = x["p_market"] > x["p_ours"]
            if book_first():
                out.append({"type": "text", "text": f"Check: {leg_text(l)}: the book says {pct(x['p_market'])}, our history says {pct(x['p_ours'])}.{extra} The card and the ticket number use the book's {pct(x['p_market'])}; ours tested no better, and a gap this size usually means news or a price we do not see."})
                continue
            out.append({"type": "text", "text": (f"Check: {leg_text(l)}: the book is more confident ({pct(x['p_market'])}) than our history ({pct(x['p_ours'])}).{extra} The book may know something we cannot see (injury, role, weather). The card and the ticket number use OUR number ({pct(x['p_ours'])}); the book's is shown beside it."
                         if hi_book else f"Check: {leg_text(l)}: our history says {pct(x['p_ours'])} but the book says {pct(x['p_market'])}.{extra} The card and the ticket number use OUR number; a gap this size usually means news we do not have.")})
    return out


def football_lead(state: dict, offers: list[dict], story: dict | None) -> str:
    """The game we expect and why, in two or three sentences, before any price or percentage."""
    game = state.get("game")
    if game:
        lines = story_text(game, story or {})
        if lines:
            return "Football first: " + lines[0] + " "           # the first sentence; the whole story is under Why?
    return ""


def buttons(st: dict) -> dict:
    other = "fanatics" if st.get("book") == "draftkings" else "draftkings"
    items = [{"label": "Why?", "turn": "why"}, {"label": "How sure?", "turn": "strength"}, {"label": ("Fanatics" if other == "fanatics" else "DraftKings") + " prices", "turn": "use " + other}]
    if len(st["legs"]) == 2:
        items.append({"label": "Add a third leg", "turn": "better third leg"})
    elif len(st["legs"]) >= 3:
        items.append({"label": "Change a leg", "turn": "better third leg"})
    if st.get("placed"):
        items = [{"label": "Where are we", "turn": "where are we"}, {"label": "Cash out", "turn": "cash out"}, {"label": "Should I hedge", "turn": "should I hedge"}] + items
    elif st["legs"]:
        items.insert(0, {"label": "I placed this", "turn": "", "placed_form": True})
    return {"type": "buttons", "items": items}
