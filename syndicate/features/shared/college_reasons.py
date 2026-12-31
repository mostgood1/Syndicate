"""Sport reasons for COLLEGE BASKETBALL game lines (men's `ncaab`, women's `wncaab`), pregame and live. DISPLAY DATA ONLY; DEFAULT OFF.

A reason is about the GAME, never the price. It says what supports the side being picked ("for"), what points the other way ("against", shown beside the bet,
never counted as a reason for it), and plain context. It never changes a stage, a stake or a bet: the record does that.

WHAT COUNTS AS A REAL REASON. At least one DIRECTIONAL fact that supports the picked side: tempo, shot-making, team strength, or (live) pace so far, free-throw
trouble, blowout lead. Our ratings projection (`pregame_sim`) is shown as EVIDENCE with what drives it (the same tempo and shooting numbers); it is our own
projection, so it is never the only reason. Rest days are context (no direction is claimed: nothing stored shows it moves a game). A fact must be CLEAR to count: a matchup number at least one standard
deviation from the league's (tempo, shooting) or a strength gap of 1.5 team-sds, each with a floor; slightly above average is context. The page title is "Why we're looking": descriptive facts, not proof. A track record (first-half shape
table) is evidence beside a reason, never a reason, and is not built in yet.

FILES READ (each fact names its file and date). Both leagues: `<league>_source/data/processed/player_game_box_<season>.csv` (team profiles are computed from it with the
same formulas as `scripts/build_ncaab_team_profiles.py`; the women's league has no profile file of its own, so they are computed here), `<league>_source/data/pregame_sim/
pregame_sim_<date>.json`, `scenario/live_box_<league>.json`. NOT stored for either league, and always listed under `missing`: an injury source (an injury would need two
agreeing sources), travel, minutes, referee crew.
"""
from __future__ import annotations

import csv
import json
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

SCHEMA = "college_reasons_v1"
LEAGUES = ("ncaab", "wncaab")
SEASON = "2027"
MIN_GAMES = 3
# "CLEARLY" = a matchup number at least one standard deviation of that number across this league's teams: tempo and shooting are the two teams averaged, so one
# team-sd divided by root 2; strength is the gap between two teams, 1.5 team-sds. Floors keep a thin league (few teams) from making tiny gaps count. About one
# matchup in three clears the tempo bar and about one in three the shooting bar; slightly above or below average is context, not a reason.
TEMPO_EDGE = 1.0            # floor, possessions a game
EFG_EDGE = 0.012            # floor, effective field goal share
NET_EDGE = 2.0              # floor, points per 100 possessions
CLEAR_SD = 1.0
SPREAD_CUSHION = 3.0         # points of room beyond the spread a strength gap must show to count for a spread bet
STRENGTH_SD = 1.5
LIVE_PACE_PCT = 0.025       # a live pace fact needs the projected total at least 2.5% of the line away from it (about 3.7 men's points)
NO_REASON = "No sport reason stored"
MISSING_ALWAYS = (
    {"what": "injuries", "why": "not checked: no injury source is stored for college basketball (an injury needs two agreeing sources)"},
    {"what": "travel and minutes", "why": "not stored for this season"},
    {"what": "referee crew", "why": "not stored"},
)
PERIODS = {"ncaab": 2, "wncaab": 4}
PERIOD_S = {"ncaab": 1200.0, "wncaab": 600.0}


_PHRASES = (("int'l golden panthers", "international panthers"), ("int'l", "international"), ("csu ", "cal state "), ("sam houston st ", "sam houston "), ("app state", "appalachian state"),
            ("n colorado", "northern colorado"), ("se missouri", "southeast missouri"), ("cal baptist", "california baptist"), ("seattle u ", "seattle "))


def norm(name: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(name or "").lower())


def school_key(lg: str, name: Any) -> str:
    """The shared team-name map's canonical club for this league's spelling (team_aliases.canonical_team); an unmapped name keys on its letters and digits so it
    only joins an identical spelling. A name that fails to join belongs in team_aliases, not in a second map here."""
    from syndicate.features.shared.team_aliases import canonical_team

    return canonical_team(lg, str(name or "")) or "?" + norm(name)


def _f(x: Any) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


_COLS = ("pts", "fga", "fgm", "threes_att", "threes", "fta", "ftm", "oreb", "dreb", "tov", "min")


def _team_games(path: Path) -> dict:
    out: dict = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("dnp") in ("1", "1.0", "True", "true"):
                continue
            k = (r["game_id"], r["team_id"])
            t = out.setdefault(k, {"opp": r["opp_id"], "date": r["date"], **{c: 0.0 for c in _COLS}})
            for c in _COLS:
                t[c] += _f(r.get(c))
    return out


def _poss(t: Mapping[str, float]) -> float:
    return t["fga"] - t["oreb"] + t["tov"] + 0.475 * t["fta"]


def profiles_from_box(path: Path) -> dict[str, Any]:
    tg = _team_games(path)
    by_game: dict = defaultdict(dict)
    for (gid, tid), t in tg.items():
        by_game[gid][tid] = t
    acc: dict = defaultdict(lambda: defaultdict(float))
    games: dict = defaultdict(list)
    dates: dict = defaultdict(set)
    for gid, sides in by_game.items():
        if len(sides) != 2:
            continue
        (a, ta), (b, tb) = sorted(sides.items())
        for tid, me, op, oid in ((a, ta, tb, b), (b, tb, ta, a)):
            pm, po = _poss(me), _poss(op)
            if pm <= 20 or po <= 20:
                continue
            m = acc[tid]
            m["games"] += 1
            m["poss"] += (pm + po) / 2
            m["pts"] += me["pts"]
            m["opp_pts"] += op["pts"]
            for c in ("fga", "fgm", "threes_att", "threes", "fta", "ftm", "oreb", "tov"):
                m[c] += me[c]
            m["opp_fga"] += op["fga"]
            m["opp_fgm"] += op["fgm"]
            m["opp_threes"] += op["threes"]
            games[tid].append(oid)
            dates[tid].add(str(me["date"])[:10])
    teams: dict = {}
    for tid, m in acc.items():
        if m["games"] < MIN_GAMES:
            continue
        pos = m["poss"]
        efg = (m["fgm"] + 0.5 * m["threes"]) / m["fga"] if m["fga"] else None
        opp_efg = (m["opp_fgm"] + 0.5 * m["opp_threes"]) / m["opp_fga"] if m["opp_fga"] else None
        teams[tid] = {"games": int(m["games"]), "pace": round(pos / m["games"], 1), "ortg": round(100 * m["pts"] / pos, 1), "drtg": round(100 * m["opp_pts"] / pos, 1),
                      "efg": None if efg is None else round(efg, 3), "opp_efg": None if opp_efg is None else round(opp_efg, 3),
                      "last_dates": sorted(dates[tid])[-3:]}
    for tid, t in teams.items():
        nets = [teams[o]["ortg"] - teams[o]["drtg"] for o in games[tid] if o in teams]
        t["net"] = round(t["ortg"] - t["drtg"], 1)
        t["opp_net"] = round(sum(nets) / len(nets), 1) if nets else None

    def avg(k):
        v = [t[k] for t in teams.values() if t.get(k) is not None]
        return round(sum(v) / len(v), 3) if v else None
    league = {k: avg(k) for k in ("pace", "ortg", "drtg", "efg", "opp_efg")}

    def sd(vals):
        vals = [v for v in vals if v is not None]
        if len(vals) < 5:
            return None
        m = sum(vals) / len(vals)
        return (sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) ** 0.5
    comp = [(t["efg"] + t["opp_efg"]) / 2 for t in teams.values() if t.get("efg") is not None and t.get("opp_efg") is not None]
    league["pace_sd"] = sd([t["pace"] for t in teams.values()])
    league["shoot_sd"] = sd(comp)
    league["shoot_mean"] = round(sum(comp) / len(comp), 4) if comp else None
    league["adj_net_sd"] = sd([t["net"] + t["opp_net"] for t in teams.values() if t.get("opp_net") is not None])
    all_dates = [d for t in teams.values() for d in t["last_dates"]]
    return {"teams": teams, "league": league, "through": max(all_dates) if all_dates else None}


class Context:
    """Every file read once. `date` is the game day (UTC date of the board day)."""

    def __init__(self, root: Path | str, date: str, now: float | None = None):
        self.root = Path(root)
        self.date = str(date)
        self.now = time.time() if now is None else now
        self.profiles: dict[str, dict] = {}
        self.sims: dict[str, dict[tuple[str, str], dict]] = {}
        self.sim_files: dict[str, str] = {}
        self.live: dict[str, dict[tuple[str, str], dict]] = {}
        self.live_files: dict[str, str] = {}
        self.box_files: dict[str, str] = {}
        self.live_asof: str | None = None
        for lg in LEAGUES:
            self._load(lg)

    @staticmethod
    def _read(path: Path) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _load(self, lg: str) -> None:
        box = self.root / f"{lg}_source" / "data" / "processed" / f"player_game_box_{SEASON}.csv"
        self.box_files[lg] = f"{lg}_source/data/processed/player_game_box_{SEASON}.csv"
        try:
            self.profiles[lg] = profiles_from_box(box) if box.exists() else {}
        except Exception:
            self.profiles[lg] = {}
        self.sim_files[lg] = f"{lg}_source/data/pregame_sim/pregame_sim_{self.date}.json"
        sim = self._read(self.root / self.sim_files[lg]) or {}
        idx: dict[tuple[str, str], dict] = {}
        for rec in (sim.get("games") or {}).values():
            h, a = rec.get("home") or {}, rec.get("away") or {}
            idx[(school_key(lg, h.get("name")), school_key(lg, a.get("name")))] = rec
        self.sims[lg] = idx
        self.live_files[lg] = f"scenario/live_box_{lg}.json"
        lb = self._read(self.root / self.live_files[lg]) or {}
        self.live_asof = lb.get("updated") or self.live_asof
        self.live[lg] = {(school_key(lg, g.get("home")), school_key(lg, g.get("away"))): g for g in (lb.get("games") or {}).values() if isinstance(g, dict)}


def _fact(text: str, direction: str, kind: str, file: str | None, as_of: str | None, *, about: str = "game", detail: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """`about`: "game" = true of the matchup whatever the number (tempo, scoring, who is stronger); "line" = compares our read with THIS number by a stated margin
    (a spread cushion, live pace against the total). `detail` carries the figures behind the words (standard deviations, ranks) for a detail view."""
    out = {"text": text, "direction": direction, "kind": kind, "file": file, "as_of": as_of, "about": about}
    if detail:
        out["detail"] = dict(detail)
    return out


def books_note(market: str, line: Any) -> str:
    if market == "totals":
        at = f"{line:g}" if isinstance(line, (int, float)) else "the number"
        return f"The books know this too, so we cannot tell whether {at} already covers it."
    if market == "h2h":
        return "The books know this too: being the stronger side says nothing about whether this price is worth taking."
    return "The books know this too, so we cannot tell whether the number already covers it."


def compose(facts: list[dict], missing: list[dict], meta: Mapping[str, Any], phase: str, *, no_reason: str, title: str, note: str, schema: str) -> dict[str, Any]:
    """The shared reason object. `about` is "line" only when a FOR fact compares our read with this number by a stated margin; otherwise "game": the reason is about
    the matchup, is the same for every line of the game in that direction (`scope_key`, show it once) and carries `books_note` instead of pretending to cover the price.
    Only a "line" reason may lead a plays strip."""
    for_ = [f for f in facts if f["direction"] == "for"]
    against = [f for f in facts if f["direction"] == "against"]
    context = [f for f in facts if f["direction"] == "neutral"]
    real = bool(for_)
    about = "line" if any(f.get("about") == "line" for f in for_) else "game"
    market, side, line = str(meta.get("market")), str(meta.get("side")), meta.get("line")
    note_books = books_note(market, line) if real and about == "game" else None
    if real:
        text = " ".join(f["text"] for f in for_) + (" " + note_books if note_books else "")
        if against:
            text += " Against it: " + " ".join(f["text"] for f in against)
    else:
        text = no_reason + (". Against it: " + " ".join(f["text"] for f in against) if against else "")
    scope = f"{phase}|{market}|{side}" + (f"|{line}" if about == "line" or not real else "")
    return {"schema": schema, "real": real, "about": about if real else None, "scope_key": scope, "books_note": note_books, "text": text, "for": for_,
            "against": against, "context": context, "missing": missing, "general": False, "phase": phase, "title": title, "note": note}


def _days_since(last_dates: list[str], day: str) -> int | None:
    prior = [d for d in last_dates if d < day]
    if not prior:
        return None
    try:
        return (datetime.fromisoformat(day) - datetime.fromisoformat(max(prior))).days
    except ValueError:
        return None


def _dir(favours: str, side: str) -> str:
    """`favours` is what a fact points to (over, under, home, away); for / against the picked side."""
    return "for" if favours == side else "against"


def pregame_facts(ctx: Context, lg: str, meta: Mapping[str, Any]) -> tuple[list[dict], list[dict]]:
    facts: list[dict] = []
    missing: list[dict] = []
    sim = ctx.sims[lg].get((school_key(lg, meta["ht"]), school_key(lg, meta["at"])))
    prof = ctx.profiles.get(lg) or {}
    if not sim:
        missing.append({"what": "game", "why": f"no pregame ratings record for this game in {ctx.sim_files[lg]}"})
        return facts, missing
    hid, aid = str((sim.get("home") or {}).get("espn_id") or ""), str((sim.get("away") or {}).get("espn_id") or "")
    th, ta = (prof.get("teams") or {}).get(hid), (prof.get("teams") or {}).get(aid)
    lgavg, through, bf = prof.get("league") or {}, prof.get("through"), ctx.box_files.get(lg)
    side, market = meta["side"], meta["market"]
    if not th or not ta:
        missing.append({"what": "team profiles", "why": f"fewer than {MIN_GAMES} saved games for a team in {bf}"})
    else:
        line = meta.get("line")
        at_line = ""
        if market == "totals" and side in ("over", "under") and lgavg.get("pace"):
            comb = (th["pace"] + ta["pace"]) / 2
            diff = comb - lgavg["pace"]
            tempo_bar = max(TEMPO_EDGE, CLEAR_SD * (lgavg.get("pace_sd") or 0) / 2 ** 0.5)
            if abs(diff) >= tempo_bar:
                fav = "over" if diff > 0 else "under"
                up = diff > 0
                both = all((t["pace"] - lgavg["pace"]) * diff > 0 for t in (th, ta))
                who = "Both teams play" if both else "Together the two teams play"
                facts.append(_fact(f"{who} {'fast' if up else 'slow'}: about {comb:.0f} possessions a game between them, against {lgavg['pace']:.0f} for a typical team. Points to a {'high' if up else 'low'}-scoring game.", _dir(fav, side), "tempo", bf, through,
                                   detail={"matchup_pace": round(comb, 1), "league_pace": round(lgavg["pace"], 1), "bar": round(tempo_bar, 2)}))
            else:
                facts.append(_fact(f"Tempo is about average: {comb:.0f} possessions a game between the two teams, against {lgavg['pace']:.0f} for a typical team.", "neutral", "tempo", bf, through))
            if None not in (th.get("efg"), ta.get("efg"), th.get("opp_efg"), ta.get("opp_efg")) and lgavg.get("efg"):
                mean = lgavg.get("shoot_mean") or lgavg["efg"]
                own = (th["efg"] + ta["efg"]) / 2
                allowed = (th["opp_efg"] + ta["opp_efg"]) / 2
                shoot = (own + allowed) / 2 - mean
                bar = max(EFG_EDGE, CLEAR_SD * (lgavg.get("shoot_sd") or 0) / 2 ** 0.5)
                if abs(shoot) >= bar:
                    up = shoot > 0
                    fav = "over" if up else "under"
                    # name a part only when it is really on that side of average (by at least the full bar)
                    parts = []
                    if (own - mean) * shoot > 0 and abs(own - mean) >= bar:
                        parts.append(f"the two teams shoot {'well' if up else 'poorly'} ({own * 100:.0f}% effective between them, against {mean * 100:.0f}% for a typical team)")
                    if (allowed - mean) * shoot > 0 and abs(allowed - mean) >= bar:
                        parts.append(f"{'they let opponents shoot well' if up else 'they hold opponents down'} ({allowed * 100:.0f}% allowed, against {mean * 100:.0f}% typical)")
                    if parts:
                        facts.append(_fact("Shooting: " + "; ".join(parts) + f". Points to a {'high' if up else 'low'}-scoring game.", _dir(fav, side), "shooting", bf, through,
                                       detail={"own": round(own, 4), "allowed": round(allowed, 4), "league": round(mean, 4), "bar": round(bar, 4)}))
        elif market in ("spreads", "h2h") and side in ("home", "away") and th.get("opp_net") is not None and ta.get("opp_net") is not None:
            sh, sa = th["net"] + th["opp_net"], ta["net"] + ta["opp_net"]
            gap = sh - sa
            stronger = "home" if gap > 0 else "away"
            name = meta["ht"] if stronger == "home" else meta["at"]
            if abs(gap) >= max(NET_EDGE, STRENGTH_SD * (lgavg.get("adj_net_sd") or 0)):
                pace = (th["pace"] + ta["pace"]) / 2
                implied = abs(gap) * pace / 100          # points a game this strength gap implies for the stronger team
                phrase = f"{name} is far stronger (net rating plus opponents', per 100 possessions: {meta['ht']} {sh:+.1f}, {meta['at']} {sa:+.1f}; about {implied:.0f} points a game)"
                if market == "h2h":
                    facts.append(_fact(phrase + ".", _dir(stronger, side), "strength", bf, through))
                elif isinstance(line, (int, float)):
                    cover = (implied if side == stronger else -implied) + line      # points of room beyond the number
                    if cover >= SPREAD_CUSHION:
                        facts.append(_fact(phrase + f", which clears the {line:+g} on this side by about {cover:.0f} points.", "for", "strength", bf, through, about="line", detail={"implied_points": round(implied, 1), "cover": round(cover, 1)}))
                    elif cover <= -SPREAD_CUSHION:
                        facts.append(_fact(phrase + f", which falls short of the {line:+g} on this side by about {-cover:.0f} points.", "against", "strength", bf, through, about="line", detail={"implied_points": round(implied, 1), "cover": round(cover, 1)}))
                    else:
                        facts.append(_fact(phrase + f", but that is within {SPREAD_CUSHION:g} points of the number ({line:+g} on this side), so it is context for the spread.", "neutral", "strength", bf, through))
            else:
                facts.append(_fact(f"The teams are close in strength ({meta['ht']} {sh:+.1f}, {meta['at']} {sa:+.1f}).", "neutral", "strength", bf, through))
        for who, t in (("home", th), ("away", ta)):
            d = _days_since(t.get("last_dates") or [], ctx.date)
            if d is not None:
                facts.append(_fact(f"Rest: the {who} team last played {d} day{'s' if d != 1 else ''} before this game.", "neutral", "rest", bf, through))
    try:
        proj_t, proj_m = float(sim.get("total_mean")), float(sim.get("home_margin_mean"))
        drivers = [f["kind"] for f in facts if f["kind"] in ("tempo", "shooting", "strength") and f["direction"] != "neutral"]
        txt = f"Our ratings project {proj_t:.1f} total points and the home team by {proj_m:+.1f}"
        txt += (f"; what drives it is {', '.join(drivers)} (above)." if drivers else "; no tempo, shooting or strength fact is stored for it, so this is our projection alone and not a reason.")
        facts.append(_fact(txt, "neutral", "projection", ctx.sim_files[lg], str(sim.get("computed_at") or "")[:10]))
    except (TypeError, ValueError):
        pass
    return facts, missing


def live_facts(ctx: Context, lg: str, meta: Mapping[str, Any]) -> tuple[list[dict], list[dict]]:
    facts: list[dict] = []
    missing: list[dict] = []
    g = ctx.live[lg].get((school_key(lg, meta["ht"]), school_key(lg, meta["at"])))
    f = ctx.live_files[lg]
    if not g:
        missing.append({"what": "live game", "why": f"no live box record for this game in {f}"})
        return facts, missing
    hp, ap = int(g.get("home_pts") or 0), int(g.get("away_pts") or 0)
    left = float(g.get("clock_seconds") or 0)
    periods, plen = PERIODS[lg], PERIOD_S[lg]
    elapsed = periods * plen - left
    lead = abs(hp - ap)
    leader = "home" if hp > ap else "away"
    side, market, line = meta["side"], meta["market"], meta.get("line")
    asof = ctx.live_asof
    if market == "totals" and side in ("over", "under") and line is not None and elapsed >= 360 and left > 0:
        proj = (hp + ap) + (hp + ap) / elapsed * left
        if abs(proj - float(line)) >= max(3.0, LIVE_PACE_PCT * float(line)):
            fav = "over" if proj > float(line) else "under"
            facts.append(_fact(f"Pace so far: {hp + ap} points in {elapsed / 60:.0f} minutes runs to about {proj:.0f} at the same rate.", _dir(fav, side), "pace", f, asof, about="line", detail={"projection": round(proj, 1), "line": float(line)}))
        else:
            facts.append(_fact(f"Pace so far runs to about {proj:.0f}, close to the line.", "neutral", "pace", f, asof))
        bonus = g.get("bonus_teams")
        if bonus:
            facts.append(_fact(f"Free throws: {int(bonus)} team{'s are' if int(bonus) != 1 else ' is'} in the bonus ({g.get('home_fouls_half')} and {g.get('away_fouls_half')} fouls this half), which adds free throws and usually points.", _dir("over", side), "fouls", f, asof))
        if lead >= 20 and left <= 360:
            facts.append(_fact(f"Blowout: one team leads by {lead} with {left / 60:.0f} minutes left; leaders ease off the pace.", _dir("under", side), "blowout", f, asof))
    elif market in ("spreads", "h2h") and side in ("home", "away") and lead >= 8 and left <= 600:
        facts.append(_fact(f"Game state: the {leader} team leads by {lead} with {left / 60:.0f} minutes left.", _dir(leader, side), "lead", f, asof))
    return facts, missing


def reason_for(ctx: Context, meta: Mapping[str, Any]) -> dict[str, Any] | None:
    """`meta`: sport (ncaab|wncaab), ht, at, market, side, line, phase (pregame|live). None for any other sport."""
    lg = str(meta.get("sport") or "")
    if lg not in LEAGUES:
        return None
    phase = "live" if str(meta.get("phase") or "") == "live" else "pregame"
    facts, missing = (live_facts if phase == "live" else pregame_facts)(ctx, lg, meta)
    return compose(facts, [*missing, *MISSING_ALWAYS], meta, phase, no_reason=NO_REASON, title="Why we're looking",
                   note="Facts about the game, not proof: they have not been tested as predictors of the result.", schema=SCHEMA)


def lookup(ctx: Context):
    """f(rec) -> reason dict | None for a population record (cached per game, market, side, line and phase)."""
    from syndicate.features.shared import signal_score_counts as ssc
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key

    cache: dict[tuple, dict | None] = {}

    def find(rec: Mapping[str, Any]) -> dict | None:
        if rec.get("sport") not in LEAGUES or ssc._kind(rec) != "game":
            return None
        kp = parse_population_key(str(rec.get("k") or ""))
        if not kp or kp["market"] not in ("totals", "spreads", "h2h"):
            return None
        phase = ssc._phase(rec)
        key = (rec.get("sport"), rec.get("ht"), rec.get("at"), kp["market"], kp["side"], kp["line"], phase)
        if key not in cache:
            cache[key] = reason_for(ctx, {"sport": rec.get("sport"), "ht": rec.get("ht"), "at": rec.get("at"), "market": kp["market"], "side": kp["side"],
                                          "line": kp["line"], "phase": phase})
        return cache[key]
    return find


def count_day(ctx: Context, records: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """College GAMES (not lines) with at least one line that has a real reason, by league and phase."""
    find = lookup(ctx)
    games: dict[tuple, dict[str, set]] = defaultdict(lambda: {"all": set(), "real": set()})
    for rec in records:
        r = find(rec)
        if r is None:
            continue
        gk = (rec["sport"], str(rec.get("ct"))[:10], rec.get("ht"), rec.get("at"))
        b = games[(rec["sport"], r["phase"])]
        b["all"].add(gk)
        if r["real"]:
            b["real"].add(gk)
    return {f"{lg}|{ph}": {"games": len(v["all"]), "with_real_reason": len(v["real"])} for (lg, ph), v in sorted(games.items())}


def main(argv=None) -> int:
    import argparse

    from syndicate.features.shared import signal_score_counts as ssc

    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--reports-root", default=None)
    ap.add_argument("--date", default=None)
    a = ap.parse_args(argv)
    date = a.date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    root = Path(a.data_root).expanduser()
    ctx = Context(root, date)
    out = count_day(ctx, ssc.iter_day_records(date, reports_root=a.reports_root or root / "reports"))
    print(json.dumps({"date": date, "profiles_through": {lg: (ctx.profiles.get(lg) or {}).get("through") for lg in LEAGUES}, "counts": out}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
