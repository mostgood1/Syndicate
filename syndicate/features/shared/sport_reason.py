"""One structure for "why we're looking at this play" (display only; betting change: no).

Written 2026-12-31 after Amyn's "this is EXACTLY the logic all these plays need" (the Justice Hill write-up). Built in
code from saved facts, no model calls. Nothing here changes what is Suggested, ranked, sized or ordered; the board
reads `sport_reason` and `sport_reason_real`.

Facts are `{kind, stance, label, value, n}`:
  kind   role | matchup | script | line_history | history | against | number
  stance for | against | neutral   (any fact whose stance is "against" is shown under "Against it", whatever its kind)

THE RULE (registered in signal_rules_registry.json `definitions.sport_reason_rule` BEFORE any count was run):
  side_supported is True only when at least two of role, matchup, script, line_history support the side AND neither
  role nor matchup argues against it. False when that is not met but at least two of the four have data. None
  (unknown) when fewer than two of the four have data. A recent hit rate ("7 of last 10") is a fact only, never a
  reason by itself: `history` (L5/L10/L20 and against tonight's opponent) is shown with its own stance and sample
  and is NOT in COUNTED (hit rates are already in the price). It can appear under "Against it". Whether history adds
  anything beyond the line is tested on past data first (`.syndicate/` note to follow); only a stat where it does gets
  to count. `number` (our chance against the market, and how that market has graded) is shown and never
  counted. An absent input is unknown, never zero.
"""
from __future__ import annotations

import csv
import statistics
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

SCHEMA = "sport_reason/2"
SUPPORT_MIN = 2                      # of role, matchup, script, line_history
COUNTED = ("role", "matchup", "script", "line_history")
ROLE_MARGIN = 0.15                   # last-10 average must sit this far (of the line) past the line to count
LINE_MOVE = 0.25                     # the line moved this much against the previous line to count
DVP_TOP = 8                          # a top-quarter-of-32 rank (fewest or most allowed) counts
SPREAD_BIG = 7.0
SPREAD_SMALL = 3.0
GRADE_LOSES = "loses_to_market"

# NFL market -> (dvp stat, volume kind). Volume kinds decide what game script means for the stat.
NFL_MARKETS: dict[str, tuple[str | None, str]] = {
    "rushing attempts": ("carries", "run"),
    "rushing yards": ("rush_yds", "run"),
    "receiving yards": ("rec_yds", "pass"),
    "receptions": ("receptions", "pass"),
    "passing yards": ("pass_yds", "pass"),
    "passing attempts": (None, "pass"),
    "passing tds": ("pass_td", "pass"),
    "interceptions": ("interceptions", "neutral"),
}


def _num(v: Any) -> float | None:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _fact(kind: str, stance: str, label: str, value: str, n: int | None = None, source: str | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"kind": kind, "stance": stance, "label": label, "value": value, "n": n}
    if source:
        out["source"] = source
    return out


def _side_sign(side: str) -> int | None:
    s = str(side or "").strip().lower()
    return 1 if s == "over" else -1 if s == "under" else None


def _fmt(x: float) -> str:
    return f"{x:g}"


def evaluate(facts: Sequence[Mapping[str, Any]]) -> bool | None:
    """The registered rule, on facts that carry a `stance` for the played side. See the module docstring."""
    by: dict[str, list[str]] = {}
    for f in facts:
        k = f.get("kind")
        if k in COUNTED and f.get("stance") in ("for", "against", "neutral"):
            by.setdefault(k, []).append(f["stance"])
    known = {k: ("against" if "against" in v else "for" if "for" in v else "neutral") for k, v in by.items()}
    if len(known) < 2:
        return None
    supports = sum(1 for v in known.values() if v == "for")
    if known.get("role") == "against" or known.get("matchup") == "against":
        return False
    return supports >= SUPPORT_MIN


def parse_grade(reasons: Sequence[Any] | None) -> tuple[str | None, str | None]:
    """The sheet's check carries the market grade only as text ("model loses to the book in this market (measured, +4.4% worse)")."""
    for r in reasons or []:
        t = str(r)
        if "loses to the book in this market" in t:
            return GRADE_LOSES, t[t.find("(") + 1: t.rfind(")")] if "(" in t else None
        if "not yet measured" in t:
            return "unmeasured", None
    return None, None


def nfl_prop_reason(row: Mapping[str, Any], *, game: Mapping[str, Any] | None = None,
                    line_history: Sequence[float] | None = None, script_measured: bool = False,
                    usage: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The reason for one NFL player-prop row of the cheat sheet (over or under, one side per row).

    `game`: {"underdog_by": float, "total": float | None} for THIS player's team (positive = the team is the underdog).
    `line_history`: earlier weeks' median line for this player and market, oldest first (the current line is not in it).
    `usage`: the player's USAGE from saved play-by-play (see `nfl_usage_for`): carries, targets, team shares, depth rank. ROLE IS USAGE ONLY:
    without it the role kind is missing. Averages and hit rates of the stat itself are `history`, never role.
    `script_measured`: False (default) = game script is shown as a fact but stays NEUTRAL, because no measured sign per stat and role
    exists yet (a big deficit can bring a second back more work, not less). True only once past games have measured it.
    """
    side = str(row.get("side") or "").lower()
    sign = _side_sign(side)
    market = str(row.get("market") or "").strip().lower()
    line = _num(row.get("line"))
    facts: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    if sign is None or line is None or market not in NFL_MARKETS:
        return _envelope(facts, [{"what": "play", "why": "not an over/under on a market with usage facts (anytime TD and similar have none)"}], side, None)
    dvp_stat, volume = NFL_MARKETS[market]
    check = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    form10 = check.get("form10") if isinstance(check.get("form10"), Mapping) else {}
    values = [v for v in (form10.get("values") or []) if isinstance(v, (int, float))]
    direction = "over" if sign > 0 else "under"

    # ROLE = USAGE (carries, targets, team share, depth spot, who shares the work). Never the stat's own average.
    avg_hist = None
    if len(values) >= 5:
        avg = sum(values) / len(values)
        hit = sum(1 for v in values if (v > line if sign > 0 else v < line))
        avg_hist = (avg, hit, len(values))
    if usage:
        facts.append(_role_fact(market, sign, line, usage))
    else:
        missing.append({"what": "role", "why": "no usage saved for this player (play-by-play carries and targets)"})
    inj = row.get("injury")
    if inj:
        t = str(inj)
        bad = any(w in t.lower() for w in ("out", "doubtful", "questionable"))
        facts.append(_fact("role", "against" if bad else "neutral", "Injury report", t, None, "nflverse injuries"))
    # MATCHUP: what the opponent allows to this stat, league rank.
    dvp = row.get("dvp") if isinstance(row.get("dvp"), Mapping) else None
    if dvp and dvp.get("stat") == dvp_stat and dvp_stat:
        fewest, most, of, per, g = _num(dvp.get("rank_fewest")), _num(dvp.get("nth_most")), _num(dvp.get("of")) or 32, dvp.get("per_game"), _num(dvp.get("games"))
        if fewest is not None and most is None:
            most = of + 1 - fewest
        if fewest is not None and fewest <= DVP_TOP:
            st = "for" if sign < 0 else "against"
            rk = f"{int(fewest)}{_ord(int(fewest))} fewest of {int(of)}"
        elif most is not None and most <= DVP_TOP:
            st = "for" if sign > 0 else "against"
            rk = f"{int(most)}{_ord(int(most))} most of {int(of)}"
        else:
            st, rk = "neutral", f"middle of the league (rank {int(fewest) if fewest else '?'} fewest of {int(of)})"
        facts.append(_fact("matchup", st, f"{row.get('opponent') or 'Opponent'} allows ({dvp_stat})", f"{per} a game, {rk}", int(g) if g else None, "cheat sheet dvp"))
    else:
        missing.append({"what": "matchup", "why": "no defence-vs-position number for this stat"})
    # SCRIPT: spread and total, and what they mean for this kind of stat.
    ub = _num((game or {}).get("underdog_by"))
    if ub is not None and volume in ("run", "pass"):
        if volume == "run":
            lean = -1 if ub >= SPREAD_BIG else 1 if ub <= -SPREAD_SMALL else 0      # a big underdog runs less
        else:
            lean = 1 if ub >= SPREAD_BIG else -1 if ub <= -SPREAD_BIG else 0        # a big underdog throws more
        st = "neutral" if (lean == 0 or not script_measured) else ("for" if lean == sign else "against")
        who = f"underdog by {_fmt(ub)}" if ub >= 0 else f"favourite by {_fmt(-ub)}"
        total = _num((game or {}).get("total"))
        facts.append(_fact("script", st, "Game script", f"his team is the {who}" + (f", total {_fmt(total)}" if total else "") + ("" if script_measured else "; what that does to this stat is not measured, so it is not counted"), None, "game lines"))
    elif volume in ("run", "pass"):
        missing.append({"what": "script", "why": "no spread saved for this game"})
    # LINE HISTORY: a line that moved. It supports the side only when the line moved in the side's favour on ONE outlier game
    # (the book reacted to a result his usage does not back). A move against the side is neutral/against unless role explains it.
    if line_history:
        prev = line_history[-1]
        move = line - prev
        role_st = next((f["stance"] for f in facts if f["kind"] == "role" and f["label"].startswith("Usage")), None)
        if prev > 0 and abs(move) >= LINE_MOVE * prev:
            favourable = (move > 0 and sign < 0) or (move < 0 and sign > 0)
            last = values[0] if values else None
            rest = values[1:5]
            outlier = bool(last is not None and len(rest) >= 3 and sum(rest) / len(rest) > 0 and last >= 1.75 * (sum(rest) / len(rest))) if move > 0 else \
                bool(last is not None and len(rest) >= 3 and last <= 0.5 * (sum(rest) / len(rest)))
            shift = (usage or {}).get("last_game_shift") if usage else None
            if favourable and outlier and shift:
                st, why = "neutral", "moved on one big game, but that game may be a role change, not an outlier"
                lg, mt = shift["me"], shift["mate_line"]
                facts.append(_fact("against", "against", "Work may have shifted", f"in his last game he had {lg[0]} for {lg[1]} ({lg[2]} each) and {shift['mate']} had {mt[0]} for {mt[1]} ({mt[2]} each); a team can feed the man who is producing", None, "play-by-play usage"))
                facts[-1]["blocks_opportunity"] = True       # a possible role change is an argument against his role: same guard as role against
            elif favourable and outlier and role_st != "against":
                st, why = "for", "moved on one outlier game"
            elif favourable:
                st, why = "neutral", "moved our way but not on one outlier game"
            else:
                st, why = ("neutral" if role_st == "for" else "against"), "moved against the play" + (", which his usage explains" if role_st == "for" else "")
        else:
            st, why = "neutral", "little change"
        hist = ", ".join(_fmt(x) for x in line_history[-3:])
        facts.append(_fact("line_history", st, "Line, previous weeks to now", f"{hist} to {_fmt(line)} ({why})", len(line_history), "opening lines saved by week"))
    else:
        missing.append({"what": "line_history", "why": "no earlier line saved for this player and market"})
    # HISTORY: the player's own hit rate on this line, L5 / L10 (/ L20 when supplied) and against tonight's opponent.
    # Shown with a stance and a sample; never counted (hit rates are already in the price).
    hist_bits, h_st = [], []
    adv_hist = row.get("history") if isinstance(row.get("history"), Mapping) else None
    for lab, f in (("L5", check.get("form5")), ("L10", check.get("form10")), ("L20", (adv_hist or {}).get("l20"))):
        if isinstance(f, Mapping) and f.get("games"):
            hits = f.get("hits")
            if "hits" in f and isinstance(hits, (int, float)):
                # the sheet's `hits` is on the row's own side already (form of the played line)
                hist_bits.append(f"{lab} {int(hits)} of {int(f['games'])}")
                h_st.append(hits / f["games"])
    vs = row.get("vs_opponent") if isinstance(row.get("vs_opponent"), Mapping) else None
    if vs and vs.get("games"):
        hist_bits.append(f"vs {row.get('opponent') or 'this opponent'} {int(vs.get('hits') or 0)} of {int(vs['games'])}")
    if avg_hist:
        hist_bits.insert(0, f"last {avg_hist[2]} average {avg_hist[0]:.1f} against the line of {_fmt(line)} ({avg_hist[1]} of {avg_hist[2]} {direction})")
    if hist_bits:
        r10 = h_st[1] if len(h_st) > 1 else (h_st[0] if h_st else None)
        st = "neutral" if r10 is None else "for" if r10 >= 0.7 else "against" if r10 <= 0.3 else "neutral"
        facts.append(_fact("history", st, f"Player history on this line ({direction})", ", ".join(hist_bits), (int(form10.get("games")) if form10.get("games") else None), "cheat sheet form"))
    # NUMBER: ours against the market, and how the market has graded. Shown, never counted.
    pm, pk = _num(check.get("p_model")), _num(check.get("p_market"))
    grade, detail = parse_grade(check.get("reasons"))
    if pm is not None and pk is not None:
        st = "for" if pm - pk >= 0.01 else "against" if pm - pk <= -0.01 else "neutral"
        tail = {"loses_to_market": f"; in this market our number has graded worse than the books ({detail})" if detail else "; in this market our number has graded worse than the books",
                "unmeasured": "; this market has not been graded"}.get(grade or "", "")
        facts.append(_fact("number", st, "Our chance against the market", f"we make it {pm:.0%}, the market {pk:.0%}{tail}", None, "cheat sheet check"))
    elif grade == GRADE_LOSES:
        facts.append(_fact("number", "neutral", "Our number", "withheld here: it graded worse than the books in this market", None, "cheat sheet check"))
    price = _num(check.get("price"))
    if price is not None and pk is not None:
        need = (-price / (-price + 100)) if price < 0 else (100 / (price + 100))
        if need > pk + 1e-9:
            facts.append(_fact("against", "against", "Price", f"at {int(price):+d} you need {need:.1%}; the market says {pk:.1%}", None, "cheat sheet check"))
    if not any(f["stance"] == "against" for f in facts):
        facts.append(_fact("against", "neutral", "Against it", "nothing found against it in the saved data"))
    return _envelope(facts, missing, side, evaluate(facts))


def _role_fact(market: str, sign: int, line: float, u: Mapping[str, Any]) -> dict[str, Any]:
    """Usage-based expectation for the stat against the line. Conservative: for only if BOTH the last-5 and the season usage are past the line on the side."""
    kind = NFL_MARKETS[market][1]
    exp_l5, exp_ss, lab = u.get("exp_l5"), u.get("exp_season"), u.get("label", "")
    st = "neutral"
    if line > 0 and exp_l5 is not None and exp_ss is not None:
        d = [(e - line) * sign for e in (exp_l5, exp_ss)]
        st = "for" if all(x >= ROLE_MARGIN * line for x in d) else "against" if any(x <= -ROLE_MARGIN * line for x in d) else "neutral"
    return _fact("role", st, "Usage", lab, int(u.get("games_l5") or 0) or None, "play-by-play usage 2026")


def nfl_usage_index(usage_json: Mapping[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    """{(initial.last, team): {games: [...sorted lines], teamgames: {week: line}}} from nfl_fantasy_usage_2026.json."""
    team = {(g["team"], g["week"]): g for g in usage_json.get("team_game_lines") or []}
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for r in usage_json.get("player_game_lines") or []:
        e = out.setdefault((r["player_name"], r["team"]), {"games": [], "team": team})
        e["games"].append(r)
    for e in out.values():
        e["games"].sort(key=lambda r: r["week"])
    return out


def _short(name: str) -> str:
    parts = str(name or "").replace("'", "'").split()
    return f"{parts[0][0]}.{parts[-1]}" if len(parts) >= 2 else str(name)


def _last_game_shift(row: Mapping[str, Any], idx: Mapping[tuple[str, str], Mapping[str, Any]], games: Sequence[Mapping[str, Any]], vol: str, yds: str, vol_key: str) -> dict[str, Any] | None:
    """In the player's last game, was he MUCH more efficient than the team's lead player for that stat? If so a jump in his work
    may be a role change (the team feeding the man who is producing), not a one-game outlier. Generic over run and pass volume."""
    last = games[-1]
    me = _short(row.get("player"))
    v, y = float(last.get(vol) or 0), float(last.get(yds) or 0)
    if v < 5:
        return None
    best = None
    for (nm, tm), e in idx.items():
        if tm != str(row.get("team") or "") or nm == me:
            continue
        g = next((x for x in e["games"] if x["week"] == last["week"]), None)
        if g and float(g.get(vol) or 0) >= 5 and (best is None or float(g[vol]) > float(best[1][vol])):
            best = (nm, g)
    if not best:
        return None
    mv, my = float(best[1][vol]), float(best[1].get(yds) or 0)
    eff, meff = y / v, my / mv
    if eff >= 2.0 * max(meff, 0.5) and eff - meff >= 2.0:
        return {"week": last["week"], "me": [int(v), int(y), round(eff, 1)], "mate": best[0], "mate_line": [int(mv), int(my), round(meff, 1)]}
    return None


def nfl_usage_for(row: Mapping[str, Any], idx: Mapping[tuple[str, str], Mapping[str, Any]]) -> dict[str, Any] | None:
    """The usage numbers behind one row's role fact, or None when the player has no saved lines."""
    market = str(row.get("market") or "").strip().lower()
    spec = NFL_MARKETS.get(market)
    e = idx.get((_short(row.get("player")), str(row.get("team") or "")))
    if not spec or not e or not e["games"]:
        return None
    games = e["games"]
    l5 = games[-5:]
    def tot(rs, k): return sum(float(x.get(k) or 0) for x in rs)
    def team_tot(rs, k): return sum(float((e["team"].get((x["team"], x["week"])) or {}).get(k) or 0) for x in rs)
    kind = spec[1]
    n5, ns = len(l5), len(games)
    team_games = len({w for (t, w) in e["team"] if t == str(row.get("team") or "")})
    played = f" (played {ns} of the team's {team_games} games)" if team_games and ns < team_games else ""
    if market in ("rushing attempts", "rushing yards"):
        c5, cs = tot(l5, "carries") / n5, tot(games, "carries") / ns
        ypc = tot(games, "rush_yards") / tot(games, "carries") if tot(games, "carries") else None
        share = tot(l5, "carries") / team_tot(l5, "carries") if team_tot(l5, "carries") else None
        mates = sorted(((tot([x for x in g2["games"] if x["week"] in {y["week"] for y in l5}], "carries"), k[0]) for k, g2 in ((k, v) for k, v in idx.items() if k[1] == str(row.get("team")) and k[0] != _short(row.get("player")))), reverse=True)[:1]
        mate = f"; most work-sharing teammate {mates[0][1]} ({mates[0][0] / n5:.1f} a game)" if mates and mates[0][0] else ""
        e5, es = (c5, cs) if market == "rushing attempts" else (c5 * ypc if ypc else None, cs * ypc if ypc else None)
        shift = _last_game_shift(row, idx, games, "carries", "rush_yards", "carries")
        lab = f"{c5:.1f} carries a game over his last {n5} games played ({share:.0%} of the team's carries); season {cs:.1f} a game over {ns}{played}{mate}" if share is not None else f"{c5:.1f} carries a game over his last {n5}; season {cs:.1f}"
        return {"exp_l5": e5, "exp_season": es, "label": lab, "games_l5": n5, "last_game_shift": shift}
    if market in ("receiving yards", "receptions"):
        t5, ts = tot(l5, "targets") / n5, tot(games, "targets") / ns
        share = tot(l5, "targets") / team_tot(l5, "targets") if team_tot(l5, "targets") else None
        r = tot(games, "receptions") / tot(games, "targets") if tot(games, "targets") else None
        y = tot(games, "rec_yards") / tot(games, "targets") if tot(games, "targets") else None
        k = r if market == "receptions" else y
        e5, es = (t5 * k, ts * k) if k is not None else (None, None)
        lab = f"{t5:.1f} targets a game over his last {n5} games played" + (f" ({share:.0%} of the team's targets)" if share is not None else "") + f"; season {ts:.1f} a game over {ns}{played}"
        return {"exp_l5": e5, "exp_season": es, "label": lab, "games_l5": n5, "last_game_shift": _last_game_shift(row, idx, games, "targets", "rec_yards", "targets")}
    if market in ("passing yards", "passing attempts"):
        a5, a_s = tot(l5, "pass_attempts") / n5, tot(games, "pass_attempts") / ns
        ypa = tot(games, "pass_yards") / tot(games, "pass_attempts") if tot(games, "pass_attempts") else None
        e5, es = (a5, a_s) if market == "passing attempts" else ((a5 * ypa, a_s * ypa) if ypa else (None, None))
        return {"exp_l5": e5, "exp_season": es, "label": f"{a5:.1f} pass attempts a game over his last {n5} games played; season {a_s:.1f} a game over {ns}", "games_l5": n5}
    return None


def _ord(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _envelope(facts: list[dict[str, Any]], missing: list[dict[str, str]], side: str, supported: bool | None) -> dict[str, Any]:
    agree = [f for f in facts if f["kind"] in COUNTED and f["stance"] == "for"]
    against = [f for f in facts if f["stance"] == "against"]
    if supported is True:
        text = "Points the same way as the play: " + "; ".join(f"{f['kind'].replace('_', ' ')}" for f in agree) + "."
    elif supported is False:
        text = ("Not supported: " + "; ".join(f"{f['label']}: {f['value']}" for f in against[:2])) if against else "Not enough of the facts point the same way."
    else:
        text = "Not enough saved data to say."
    if against and supported is True:
        text += " Against it: " + "; ".join(f["label"].lower() for f in against[:2]) + "."
    return {"schema": SCHEMA, "text": text, "side_supported": supported, "facts": facts, "missing": missing}


def sport_reason_real(reason: Mapping[str, Any] | None) -> bool:
    return bool(reason) and reason.get("side_supported") is True


# ---- NFL loaders (saved files only; no network) ----------------------------------------------------------------

def nfl_line_history(root: str | Path) -> dict[tuple[str, str], list[tuple[str, str, float]]]:
    """{(player, market): [(event_key, first_snapshot, median line across books), ...] oldest first}, one entry per GAME.

    Read from tracking/odds_nfl_player_props_opening_2026_wk*.csv. The weekly files are NOT one game each (the wk16 file
    holds the 12-27 Cleveland game and tonight's Cincinnati game), so lines are grouped by `event_key`, never by file.
    """
    base = Path(root) / "nfl_source" / "tracking"
    per: dict[tuple[str, str, str], list[tuple[str, float]]] = {}
    for f in sorted(base.glob("odds_nfl_player_props_opening_2026_wk*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                ln = _try_float(r.get("line"))
                if ln is None:
                    continue
                per.setdefault((r["player_name"].strip().lower(), r["market"].strip().lower(), r["event_key"]), []).append((r.get("snapshot_ts") or "", ln))
    out: dict[tuple[str, str], list[tuple[str, str, float]]] = {}
    for (pl, mk, ev), v in per.items():
        out.setdefault((pl, mk), []).append((ev, min(t for t, _ in v), statistics.median(x for _, x in v)))
    for v in out.values():
        v.sort(key=lambda t: t[1])
    return out


def previous_lines(hist: Sequence[tuple[str, str, float]] | None, current_event: str | None) -> list[float] | None:
    """Earlier games' median lines, oldest first, with the CURRENT game (and anything later) left out."""
    if not hist:
        return None
    cur = next((t for e, t, _ in hist if e == current_event), None)
    prev = [m for e, t, m in hist if e != current_event and (cur is None or t < cur)]
    return prev or None


def _try_float(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def nfl_games_from_sheet(sheet: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """{event_id: {underdog: {team_name: points}, total}} from the sheet's game_lines (a spread row names the team getting the points)."""
    out: dict[str, dict[str, Any]] = {}
    for g in sheet.get("game_lines") or []:
        e = out.setdefault(g.get("event_id"), {"underdog": {}, "total": None})
        ln = _num(g.get("line"))
        if g.get("market") == "spreads" and ln is not None and ln > 0:
            e["underdog"].setdefault(g.get("side_name"), ln)
        elif g.get("market") == "totals" and ln is not None:
            e["total"] = ln
    return out


# ---- worst price still worth taking, same-bet groups, forward paper log --------------------------------------------

REQUIRED_EDGE_PCT = 2.0        # the board's own Suggested floor (layer2_board.SUGGESTED_MIN_EV_PCT); a price must still clear it


def _american(dec: float) -> int:
    return int(round((dec - 1) * 100)) if dec >= 2 else int(round(-100 / (dec - 1)))


def worst_price(p_market: Any, p_model: Any = None, *, required_edge_pct: float = REQUIRED_EDGE_PCT) -> dict[str, Any] | None:
    """The WORST American price still worth taking: the price at which the market's own fair chance still leaves
    `required_edge_pct` of edge. Our number is reported beside it, never used to loosen it (our number has graded
    worse than the books in most markets). A line is not computed: that needs a distribution, and none is stored for
    every stat. Display only."""
    pk = _num(p_market)
    if pk is None or not 0 < pk < 1:
        return None
    dec = (1 + required_edge_pct / 100) / pk
    out: dict[str, Any] = {"worst_price": _american(dec), "basis": f"market fair {pk:.0%} with {required_edge_pct:g}% edge", "worst_line": None}
    pm = _num(p_model)
    if pm is not None and 0 < pm < 1:
        out["break_even_on_our_number"] = _american(1 / pm)
    return out


PRICE_ALLOWANCE = 10           # American-odds points worse than the best price now


def _worse_by(price: float, cents: int) -> int:
    p = price - cents
    if -100 < p < 100:                       # no such American price: +95 pays like -105
        return int(round(-10000 / p)) if p > 0 else int(round(10000 / -p)) * -1 if p < 0 else -10000
    return int(p)


def best_price(row: Mapping[str, Any]) -> tuple[float | None, str | None]:
    bp = row.get("book_prices") if isinstance(row.get("book_prices"), Mapping) else {}
    best = max(((v, k) for k, v in bp.items() if isinstance(v, (int, float))), default=(None, None))
    return best


def take_up_to(row: Mapping[str, Any], reason_fn, ladder: Sequence[float] = ()) -> dict[str, Any]:
    """"Take up to": today's line, plus the next worse line ONLY if the reason still holds there, and the best price now
    less a small fixed allowance. `reason_fn(row_with_other_line)` re-runs the reason. Display only."""
    side = str(row.get("side") or "").lower()
    line = _num(row.get("line"))
    price, book = best_price(row)
    out: dict[str, Any] = {"line": line, "price": None if price is None else _worse_by(price, PRICE_ALLOWANCE),
                           "best_price_now": price, "book": book, "allowance": PRICE_ALLOWANCE}
    if line is None:
        return out
    worse = sorted((x for x in ladder if (x < line if side == "under" else x > line)), reverse=(side == "under"))
    if worse:
        nxt = worse[0]
        if reason_fn({**row, "line": nxt}).get("side_supported") is True:
            out["line"] = nxt
            out["note"] = f"still backed at {_fmt(nxt)}"
    return out


def group_key(row: Mapping[str, Any]) -> str | None:
    """Plays that depend on the same thing share a key: same game, same team, same kind of volume (run or pass)."""
    market = str(row.get("market") or "").strip().lower()
    spec = NFL_MARKETS.get(market)
    if not spec or spec[1] not in ("run", "pass") or not row.get("event_id") or not row.get("team"):
        return None
    return f"{row['event_id']}|{row['team']}|{spec[1]}"


MIN_GRADED_PLAYS = 60          # per sport and per supporting kind, set BEFORE any play was graded
MIN_GAMES = 20                 # distinct games behind them


def paper_record(row: Mapping[str, Any], reason: Mapping[str, Any], *, date: str, sport: str, group: str | None = None) -> dict[str, Any]:
    """One forward paper-test entry for a play that passed. No stake, no balances: percentages are graded later."""
    quote = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    return {
        "schema": "sport_reason_paper/1", "date": date, "sport": sport, "event_id": row.get("event_id"),
        "player": row.get("player"), "market": row.get("market"), "side": row.get("side"), "line": row.get("line"),
        "price": quote.get("price"), "book": quote.get("book"), "group": group,
        "best_price": best_price(row)[0], "best_book": best_price(row)[1],
        "kinds_for": sorted({f["kind"] for f in reason.get("facts", []) if f["kind"] in COUNTED and f["stance"] == "for"}),
        "kinds_against": sorted({f["kind"] for f in reason.get("facts", []) if f["stance"] == "against"}),
        "history_stance": next((f["stance"] for f in reason.get("facts", []) if f["kind"] == "history"), None),
        "min_graded_plays": MIN_GRADED_PLAYS, "min_games": MIN_GAMES,
    }


def log_passing(path: str | Path, entries: Sequence[Mapping[str, Any]]) -> int:
    """Append entries not already logged for (date, event, player, market, side, line). The first sighting's price stays."""
    import json
    p = Path(path)
    seen: set[str] = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            seen.add("|".join(str(r.get(k)) for k in ("date", "event_id", "player", "market", "side", "line")))
    new = [e for e in entries if "|".join(str(e.get(k)) for k in ("date", "event_id", "player", "market", "side", "line")) not in seen]
    if new:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            for e in new:
                fh.write(json.dumps(e, sort_keys=True) + "\n")
    return len(new)


ENV_SWITCH = "SYNDICATE_SPORT_REASON"


def enabled() -> bool:
    import os
    return str(os.environ.get(ENV_SWITCH) or "").strip().lower() in {"1", "on", "true", "yes"}


def stamp_nfl_sheet(sheet: dict[str, Any], data_root: str | Path, *, log_path: str | Path | None = None) -> dict[str, int]:
    """Set `sport_reason`, `sport_reason_real`, `take_up_to` and `same_bet_group` on every over/under row of an NFL cheat sheet.

    DEFAULT OFF (env SYNDICATE_SPORT_REASON; absent = off, returns {} and touches nothing). Display only: it never edits
    `suggested`, ranking, stakes or orders. If `log_path` is given, every play that passes is appended to the forward paper log
    at its first-sighting price. Returns counts: rows, supported, not_supported, unknown, groups.
    """
    if not enabled():
        return {}
    try:
        hist = nfl_line_history(data_root)
    except OSError:
        hist = {}
    games = nfl_games_from_sheet(sheet)
    import json as _json
    try:
        uidx = nfl_usage_index(_json.loads((Path(data_root) / "nfl_source" / "fantasy" / "nfl_fantasy_usage_2026.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        uidx = {}
    ev_name = {g.get("event_id"): g.get("matchup") for g in sheet.get("games") or []}
    date = str(sheet.get("date") or "")
    counts = {"rows": 0, "supported": 0, "not_supported": 0, "unknown": 0}
    entries: list[dict[str, Any]] = []
    groups: set[str] = set()
    for r in sheet.get("rows") or []:
        if str(r.get("side") or "").lower() not in ("over", "under"):
            continue
        ev = games.get(r.get("event_id")) or {}
        under = ev.get("underdog") or {}
        ub = under.get(r.get("team_name"))
        if ub is None and under:
            ub = -max(under.values())          # the other team gets the points: this team is the favourite
        h = previous_lines(hist.get((str(r.get("player") or "").lower(), str(r.get("market") or "").lower())), ev_name.get(r.get("event_id")))
        usage = nfl_usage_for(r, uidx) if uidx else None
        reason = nfl_prop_reason(r, game={"underdog_by": ub, "total": ev.get("total")}, line_history=h, usage=usage)
        chk = r.get("check") if isinstance(r.get("check"), Mapping) else {}
        ladder = sorted({x.get("line") for x in (sheet.get("rows") or []) if x.get("player") == r.get("player") and x.get("market") == r.get("market") and x.get("side") == r.get("side") and isinstance(x.get("line"), (int, float))})
        wp = take_up_to(r, lambda rr: nfl_prop_reason(rr, game={"underdog_by": ub, "total": ev.get("total")}, line_history=h, usage=(nfl_usage_for(rr, uidx) if uidx else None)), ladder)
        gk = group_key(r)
        r["sport_reason"] = reason
        r["sport_reason_real"] = sport_reason_real(reason)
        r["take_up_to"] = wp
        r["same_bet_group"] = gk
        counts["rows"] += 1
        ss = reason["side_supported"]
        counts["supported" if ss is True else "not_supported" if ss is False else "unknown"] += 1
        if ss is True:
            if gk:
                groups.add(gk)
            entries.append(paper_record(r, reason, date=date, sport="nfl", group=gk))
    counts["groups"] = len(groups)
    if log_path and entries:
        log_passing(log_path, entries)
    return counts


# ---- NBA player props (rows carry `adv`: dvp, exp_min, teammates_out, opp pace/def rating, history) -------------------

NBA_DVP_TOP = 7                # of 30


def _windows(adv: Mapping[str, Any]) -> Mapping[str, Any]:
    h = adv.get("history") if isinstance(adv.get("history"), Mapping) else {}
    return h.get("windows") if isinstance(h.get("windows"), Mapping) else {}


def nba_prop_reason(row: Mapping[str, Any], *, lines: Sequence[tuple[str, float]] | None = None, today: str = "", tonight: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The reason for one NBA over/under prop row that carries `adv`. Same rule and fact shape as `nfl_prop_reason`.

    ROLE is minutes: his expected minutes (last 5 games played) and starter probability against his last-20 minutes, times his
    per-minute rate over the last 20. Teammates out are listed and never counted until his own minutes without them are measured
    (the feed is one source, unconfirmed). Pace and defensive rating are shown as script and stay neutral until measured. No line
    history is saved for NBA props yet, so that kind is missing. History (L5/L10/L20, vs the opponent) is shown, never counted.
    """
    adv = row.get("adv") if isinstance(row.get("adv"), Mapping) else {}
    side = str(row.get("side") or "").lower()
    sign = _side_sign(side)
    line = _num(row.get("line"))
    market = str(row.get("market") or "").strip().lower()
    facts: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    if sign is None or line is None or not adv:
        return _envelope(facts, [{"what": "play", "why": "not an over/under row with advanced data"}], side, None)
    direction = "over" if sign > 0 else "under"
    win = _windows(adv)
    l20, l5, l10 = win.get("L20") or {}, win.get("L5") or {}, win.get("L10") or {}
    em = adv.get("exp_min") if isinstance(adv.get("exp_min"), Mapping) else None
    # ROLE
    if em and _num(em.get("value")) and l20 and _num(l20.get("average")) is not None and _num(l20.get("average_usage")):
        rate = float(l20["average"]) / float(l20["average_usage"])
        mins5, mins20 = float(em["value"]), float(l20["average_usage"])
        sp = _num(em.get("starter_prob"))
        lab = f"{mins5:.1f} minutes a game over his last {int(em.get('games') or 5)} games played against {mins20:.1f} over the last {int(l20.get('games') or 20)}" + (f"; starter probability {sp:.0%}" if sp is not None else "")
        # Role means MORE work than usual (over) or less (under), or a line below his work. Minutes against the play stop it counting.
        steady = (mins5 - mins20) * sign >= 0.5
        tn_share = ((tonight or {}).get("share") or {}).get((row.get("player"), (adv.get("identity") or {}).get("team")))
        proj = _f(tn_share.get("minutes_projection_sim")) if tn_share else None
        if proj is not None and (proj - mins20) * sign >= 0.5:
            steady = True; lab += f"; our minutes projection tonight {proj:.1f}"
        if tn_share and _f(tn_share.get("fga_share_l5")) is not None and _f(tn_share.get("fga_share_season")):
            lab += f"; shot share {float(tn_share['fga_share_l5']):.1%} last 5 vs {float(tn_share['fga_share_season']):.1%} season"
            rf_lab = lab
        rf = _role_fact(_NBA_AS_VOLUME, sign, line, {"exp_l5": rate * mins5, "exp_season": rate * mins20, "label": lab, "games_l5": int(em.get("games") or 0)})
        if rf["stance"] == "for" and not steady:
            rf["stance"] = "neutral"; rf["value"] += "; his minutes are not above his usual, so the line alone is not a role reason"
        facts.append(rf)
    else:
        missing.append({"what": "role", "why": "no expected minutes or twenty-game history saved"})
    tm = adv.get("teammates_out") or []
    if tm:
        names = ", ".join(f"{t['player']} ({t.get('avg_min_l10')} min)" for t in tm[:4])
        unconf = any(not t.get("confirmed") for t in tm)
        facts.append(_fact("role", "neutral", "Teammates out", f"{names}" + ("; one feed, unconfirmed" if unconf else "") + "; his own minutes without them are not measured, so this is not counted", len(tm), "league injury report"))
        facts[-1]["weight_kind"] = "teammates_out"; facts[-1]["measured"] = False
    if tonight:
        team = (adv.get("identity") or {}).get("team")
        ww = with_without_fact(tonight["ww"].get((row.get("player"), team)), market, line, sign)
        if ww:
            facts[:] = [f for f in facts if f.get("weight_kind") != "teammates_out"]
            facts.append(ww)
        for extra in (rest_fact(tonight["rest"].get(team), sign),
                      blowout_fact(tonight["game"].get(team), team, tonight["bp"].get((row.get("player"), team)), sign, None)):
            if extra:
                facts.append(extra)
    # MATCHUP
    dv = adv.get("dvp") if isinstance(adv.get("dvp"), Mapping) else None
    if dv and dv.get("rank") and not dv.get("rank_withheld"):
        rk, of = int(dv["rank"]), int(dv.get("of") or 30)       # 1 = fewest allowed, of = most
        if rk <= NBA_DVP_TOP:
            st, txt = ("for" if sign < 0 else "against"), f"{rk}{_ord(rk)} fewest of {of}"
        elif rk >= of + 1 - NBA_DVP_TOP:
            st, txt = ("for" if sign > 0 else "against"), f"{of + 1 - rk}{_ord(of + 1 - rk)} most of {of}"
        else:
            st, txt = "neutral", f"middle of the league (rank {rk} of {of})"
        facts.append(_fact("matchup", st, f"{dv.get('opponent')} allows to {dv.get('pos')}s ({dv.get('stat')})", f"{dv.get('allowed_per_game')} a game against a league average of {dv.get('league_avg')}, {txt}", int(dv.get("games") or 0) or None, "box scores 2026-27"))
    else:
        missing.append({"what": "matchup", "why": "no defence-vs-position number for this position and stat"})
    # SCRIPT (shown, not counted until measured)
    op, od = adv.get("opp_pace") or {}, adv.get("opp_def_rtg") or {}
    if op and od:
        facts.append(_fact("script", "neutral", "Pace and defence", f"{adv.get('identity', {}).get('opponent')} pace {op.get('value')} (league {op.get('league_avg')}, rank {op.get('rank')} of {op.get('of')}); defensive rating {od.get('value')} (league {od.get('league_avg')}, rank {od.get('rank')} of {od.get('of')}); what that does to this stat is not measured, so it is not counted", op.get("games"), "team ratings"))
        facts[-1]["measured"] = False
    role_st = next((f["stance"] for f in facts if f["kind"] == "role" and f["label"] == "Usage"), "neutral")
    lh = nba_line_history_fact(lines, line, sign, role_st, today) if lines else None
    if lh:
        facts.append(lh)
    else:
        missing.append({"what": "line_history", "why": "fewer than two earlier lines for this player and stat in the saved opening quotes"})
    # HISTORY (never counted)
    bits = []
    for lab, w in (("L5", l5), ("L10", l10), ("L20", l20)):
        if w.get("games"):
            bits.append(f"{lab} {int(w.get('hits') or 0)} of {int(w['games'])}" + (" (short)" if w.get("short") else ""))
    vo = (adv.get("history") or {}).get("vs_opp") or {}
    if vo.get("games"):
        bits.append(f"vs {vo.get('opponent')} {sum(1 for m in vo.get('meetings', []) if m.get('hit'))} of {vo['games']}" + (" (small sample)" if vo.get("small_sample") else ""))
    if bits:
        meet = vo.get("meetings") or []
        st = "neutral"
        if len(meet) >= 2:        # L5/L10/L20 overlap what role already uses; only meetings with tonight's opponent add
            h = sum(1 for m in meet if m.get("hit")) / len(meet)
            st = "for" if h >= 0.75 else "against" if h <= 0.25 else "neutral"
        facts.append(_fact("history", st, f"Player history on this line ({direction})", ", ".join(bits), int(l10.get("games") or 0) or None, "box scores 2026-27"))
    # NUMBER and PRICE
    check = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    pm, pk = _num(check.get("p_model")), _num(check.get("p_market"))
    grade, detail = parse_grade(check.get("reasons"))
    if any("worse than the sportsbooks" in str(r) or "worse than the books" in str(r) for r in check.get("reasons") or []):
        grade = GRADE_LOSES
    if pm is not None and pk is not None:
        st = "for" if pm - pk >= 0.01 else "against" if pm - pk <= -0.01 else "neutral"
        if st == "for" and grade == GRADE_LOSES:
            st = "neutral"      # a number that grades worse than the books cannot be support
        tail = "; in this market our number has graded worse than the books" if grade == GRADE_LOSES else ("; this market has not been graded" if grade == "unmeasured" else "")
        facts.append(_fact("number", st, "Our chance against the market", f"we make it {pm:.0%}, the market {pk:.0%}{tail}", None, "cheat sheet check"))
    price = _num(check.get("price"))
    if price is not None and pk is not None:
        need = (-price / (-price + 100)) if price < 0 else (100 / (price + 100))
        if need > pk + 1e-9:
            facts.append(_fact("against", "against", "Price", f"at {int(price):+d} you need {need:.1%}; the market says {pk:.1%}", None, "cheat sheet check"))
    if not any(f["stance"] == "against" for f in facts):
        facts.append(_fact("against", "neutral", "Against it", "nothing found against it in the saved data"))
    return _envelope(facts, missing, side, evaluate(facts))


_NBA_AS_VOLUME = "rushing attempts"   # _role_fact only reads the volume kind for its label; the NBA expectation is already in stat units


# ---- the score: every kind counts, weights registered before any count (starting guess, not fitted) ---------------------

SCORE_WEIGHTS: dict[str, float] = {
    "role": 1.0, "matchup": 1.0,
    "teammates_out": 0.75, "line_history": 0.75, "script": 0.75,
    "history": 0.5, "rest_travel": 0.5, "weather": 0.5, "one_on_one": 0.5, "number": 0.5,
}
WATCH_MIN = 1.0        # score at which a line is Watch
OPPORTUNITY_MIN = 2.0  # score at which a line with a price worth taking is Opportunity
WEIGHTS_STATUS = "starting guess; refit on a fixed schedule from past data with games held out"
# A fact may carry `weight_kind` when its display kind differs from the scoring kind (teammates_out is shown under role).


def _score_kind(f: Mapping[str, Any]) -> str | None:
    k = f.get("weight_kind") or f.get("kind")
    return k if k in SCORE_WEIGHTS else None


def score(facts: Sequence[Mapping[str, Any]], *, price_ok: bool | None = None) -> dict[str, Any]:
    """Score = sum over kinds of (+1 for, -1 against, 0 neutral) x weight. A kind with no fact is a gap, never zero evidence.
    Guard: neither role nor matchup may argue against the play. Stage: watch needs score >= WATCH_MIN; opportunity needs
    score >= OPPORTUNITY_MIN, the guard, and a price our own number says is worth taking (`price_ok`)."""
    per: dict[str, int] = {}
    for f in facts:
        k = _score_kind(f)
        if not k or f.get("measured") is False or f.get("stance") not in ("for", "against", "neutral"):
            continue
        v = {"for": 1, "against": -1, "neutral": 0}[f["stance"]]
        per[k] = v if k not in per else (-1 if -1 in (per[k], v) else max(per[k], v))
    total = round(sum(SCORE_WEIGHTS[k] * v for k, v in per.items()), 3)
    guard = per.get("role", 0) >= 0 and per.get("matchup", 0) >= 0 and not any(f.get("blocks_opportunity") for f in facts)
    gaps = [k for k in SCORE_WEIGHTS if k not in per]
    stage = "all"
    if guard and total >= WATCH_MIN:
        stage = "watch"
        if total >= OPPORTUNITY_MIN and price_ok:
            stage = "opportunity"
    return {"score": total, "stage": stage, "guard": guard, "per_kind": per, "gaps": gaps, "weights_status": WEIGHTS_STATUS}


def price_worth_taking(check: Mapping[str, Any]) -> bool | None:
    """Our own number must clear the price: p_model >= the win rate the price needs. None when there is no price or number."""
    price, pm = _num(check.get("price")), _num(check.get("p_model"))
    if price is None or pm is None:
        return None
    need = (-price / (-price + 100)) if price < 0 else (100 / (price + 100))
    return pm >= need


# ---- NBA prop line history from the saved opening quotes ------------------------------------------------------------------

def nba_prop_lines(dirpath: str, files: Sequence[str] | None = None) -> dict[tuple[str, str], list[tuple[str, float]]]:
    """{(player, market): [(game start, main line)...]} oldest first, from `open_<date>.csv` files (player rows of the saved opening
    quotes). Main line per game = median over books of the line whose over price is nearest even money, at the first snapshot."""
    import csv, glob, statistics
    best: dict[tuple[str, str, str], dict[str, tuple[float, float]]] = {}
    first: dict[tuple[str, str, str], str] = {}
    for fn in (sorted(files) if files is not None else sorted(glob.glob(f"{dirpath}/open_*.csv"))):
        with open(fn, newline="") as fh:
            for rec in csv.reader(fh):
                if len(rec) < 9 or rec[5] != "Over":
                    continue
                ts, ev, start, book, mkt, _o, pl, pt, px = rec[:9]
                if not pl or not mkt.startswith("player_"):
                    continue
                key = (pl, mkt, ev)
                if key in first and first[key] != ts[:13]:
                    continue
                first[key] = ts[:13]
                try:
                    d = abs(abs(float(px)) - 110) if float(px) < 0 else abs(float(px) - 100) + 10
                    best.setdefault(key, {}).setdefault(book, (d, float(pt)))
                    if d < best[key][book][0]:
                        best[key][book] = (d, float(pt))
                except ValueError:
                    continue
                best[key]["_start"] = (0.0, 0.0) if "_start" not in best[key] else best[key]["_start"]
                first[(key[0], key[1], key[2], "s")] = start  # type: ignore[index]
    out: dict[tuple[str, str], list[tuple[str, float]]] = {}
    for key, books in best.items():
        lines = [v[1] for b, v in books.items() if b != "_start"]
        if lines:
            out.setdefault((key[0], key[1]), []).append((first.get((key[0], key[1], key[2], "s"), ""), float(statistics.median(lines))))  # type: ignore[arg-type]
    for v in out.values():
        v.sort()
    return out


def nba_line_history_fact(history: Sequence[tuple[str, float]], line: float, sign: int, role_stance: str, today: str) -> dict[str, Any] | None:
    prior = [ln for st, ln in history if st[:10] < today][-5:]
    if len(prior) < 2:
        return None
    import statistics
    med = float(statistics.median(prior))
    delta = line - med
    big = abs(delta) >= max(0.5, LINE_MOVE * med) if med > 0 else False
    txt = f"tonight's line {line:g}; his last {len(prior)} games' lines {', '.join(f'{x:g}' for x in prior)} (median {med:g})"
    if not big:
        st = "neutral"
    elif delta * sign < 0 and role_stance != "against":      # line set lower than his usual for an over / higher for an under, work not down
        st = "for"; txt += "; the line moved in the play's favour"
    elif delta * sign > 0:
        st = "against"; txt += "; the line moved the other way, usually because his work changed"
    else:
        st = "neutral"
    return _fact("line_history", st, "Line against his last games", txt, len(prior), "saved opening quotes")


# ---- tonight's tables: share of work, with/without a teammate, rest and travel, weather, blowout risk ------------------------
# Files-only inputs (nothing live reads them). Each fact is "known before the game": history before the slate, injuries as of the file.

BLOWOUT_MIN_SHIFT = 1.0      # minutes (NBA/NHL) a player's expected blowout shift must reach to count (starting guess)
WITHOUT_MARGIN = 0.15        # of the line, for a with/without stat difference (same margin as role)
_NBA_STATS = {"player_points": ("pts",), "player_rebounds": ("reb",), "player_assists": ("ast",),
              "player_points_rebounds": ("pts", "reb"), "player_points_assists": ("pts", "ast"), "player_rebounds_assists": ("reb", "ast"),
              "player_points_rebounds_assists": ("pts", "reb", "ast")}


def _read(path: str) -> list[dict[str, str]]:
    import csv, os
    if not os.path.exists(path):
        return []
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def _f(v: Any) -> float | None:
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def load_tonight(dirpath: str, sport: str) -> dict[str, Any]:
    d: dict[str, Any] = {"share": {}, "ww": {}, "rest": {}, "bp": {}, "game": {}}
    for r in _read(f"{dirpath}/share_{sport}.csv"):
        d["share"][(r["player"], r["team"])] = r
    for r in _read(f"{dirpath}/ww_{sport}.csv"):
        d["ww"].setdefault((r["player"], r["team"]), []).append(r)
    for r in _read(f"{dirpath}/rest.csv"):
        if r.get("sport") == sport:
            d["rest"][r["team"]] = r
    for r in _read(f"{dirpath}/bp.csv"):
        if r.get("sport") == sport:
            d["bp"][(r["player"], r["team"])] = r
    for r in _read(f"{dirpath}/bg.csv"):
        if r.get("sport") == sport:
            d["game"][r["home"]] = d["game"][r["away"]] = r
    return d


def rest_fact(rt: Mapping[str, str] | None, sign: int, higher_is_better: bool = True) -> dict[str, Any] | None:
    """Rest and travel: only a clear edge or a clear tax counts (back-to-back, rest advantage of a day or more). Weather: NFL only."""
    if not rt:
        return None
    b2b = str(rt.get("back_to_back")).lower() == "true"
    adv = _f(rt.get("rest_adv"))
    tired = b2b or (adv is not None and adv <= -1)
    rested = (not b2b) and adv is not None and adv >= 1
    bits = [f"{int(_f(rt.get('rest_days')) or 0)} days rest", f"{int(_f(rt.get('games_in_4')) or 0)} games in 4 days", f"{int(_f(rt.get('travel_km')) or 0)} km travelled"]
    if b2b:
        bits.insert(0, "back-to-back")
    if adv is not None:
        bits.append(f"rest advantage {adv:+g} days")
    st = "neutral" if not (tired or rested) else ("for" if (rested and sign > 0) or (tired and sign < 0) else "against")
    return _fact("rest_travel", st, "Rest and travel", ", ".join(bits), None, "schedule")


def weather_fact(rt: Mapping[str, str] | None, market: str, sign: int) -> dict[str, Any] | None:
    if not rt or not rt.get("weather_source"):
        return None
    src, wind, temp, roof = rt.get("weather_source"), _f(rt.get("wind_mph")), _f(rt.get("temp_f")), (rt.get("roof") or "").lower()
    if src == "indoor" or roof in ("dome", "closed"):
        return _fact("weather", "neutral", "Weather", "indoors", None, "weather")
    passing = any(k in market for k in ("pass", "rec", "recv", "reception"))
    st = "neutral"
    if passing and wind is not None and wind >= 15:
        st = "for" if sign < 0 else "against"
    txt = f"{temp:g}°F, wind {wind:g} mph ({src})" if temp is not None and wind is not None else str(src)
    if passing and st != "neutral":
        txt += "; strong wind cuts passing yards"
    return _fact("weather", st, "Weather", txt, None, "weather")


def blowout_fact(game: Mapping[str, str] | None, team: str, bp: Mapping[str, str] | None, sign: int, mins: float | None) -> dict[str, Any] | None:
    """Expected minutes shift from blowout risk: P(blowout in this spread bucket) x (his mean change in a blowout his side wins/loses minus
    his change in close games). Needs 3+ blowouts of his own. Counts only when the shift reaches BLOWOUT_MIN_SHIFT minutes."""
    if not game or not bp:
        return None
    sp, br = _f(game.get("spread_home")), _f(game.get("blowout_rate"))
    if sp is None or br is None:
        return None
    fav_home = sp < 0
    is_fav = (fav_home and game.get("home") == team) or ((not fav_home) and game.get("away") == team and sp > 0) or (sp == 0)
    if str(bp.get("ready")).lower() != "true":
        return _fact("script", "neutral", "Blowout risk", f"spread {sp:+g}; blowout chance {br:.0%}; his own blowout games are too few to measure", _f(bp.get("n_blowouts")) and int(float(bp["n_blowouts"])), "closing lines this season")
    chg = _f(bp.get("mean_blowout_win" if is_fav else "mean_blowout_loss"))
    close = _f(bp.get("mean_close")) or 0.0
    if chg is None:
        return _fact("script", "neutral", "Blowout risk", f"spread {sp:+g}; blowout chance {br:.0%}; he has no blowout games on this side", None, "closing lines this season")
    shift = br * (chg - close)
    st = "for" if shift * sign >= BLOWOUT_MIN_SHIFT else "against" if shift * sign <= -BLOWOUT_MIN_SHIFT else "neutral"
    side = "favourite" if is_fav else "underdog"
    f = _fact("script", st, "Blowout risk", f"{side} by {abs(sp):g}; blowout chance {br:.0%}; in blowouts his side {'wins' if is_fav else 'loses'} his minutes move {chg:+.1f} against {close:+.1f} in close games, so about {shift:+.1f} minutes expected", int(float(bp.get("n_blowouts") or 0)), "closing lines this season")
    return f


def with_without_fact(rows: Sequence[Mapping[str, str]] | None, market: str, line: float, sign: int) -> dict[str, Any] | None:
    """When a teammate who is OUT tonight sat before: his own minutes and the stat with vs without that teammate. Needs 3+ games both ways."""
    out = [r for r in rows or [] if str(r.get("teammate_status")).lower() == "out"]
    if not out:
        return None
    ready = [r for r in out if str(r.get("ready")).lower() == "true"]
    if not ready:
        names = ", ".join(r["teammate"] for r in out[:3])
        return _fact("teammates_out", "neutral", "Teammates out", f"{names} out; fewer than 3 games with and without, so not measured", None, "box scores 2026-27")
    r = max(ready, key=lambda x: _f(x.get("n_without")) or 0)
    stats = _NBA_STATS.get(market)
    if stats:
        diff = sum(_f(r.get(f"{s}_diff")) or 0.0 for s in stats)
        what = "+".join(stats)
        base = line
    else:
        diff, what, base = _f(r.get("minutes_diff")) or 0.0, "minutes", 30.0 * WITHOUT_MARGIN / WITHOUT_MARGIN
    md = _f(r.get("minutes_diff")) or 0.0
    thresh = WITHOUT_MARGIN * (line if stats else 30.0)
    st = "for" if diff * sign >= thresh else "against" if diff * sign <= -thresh else "neutral"
    txt = f"without {r['teammate']} ({r.get('teammate_status')}): {int(float(r['n_without']))} games, {md:+.1f} minutes and {diff:+.1f} {what} against {int(float(r['n_with']))} games with him"
    return _fact("teammates_out", st, "With and without a teammate", txt, int(float(r["n_without"])), "box scores 2026-27")


# ---- NHL player props (sheet `adv` carries history only; role comes from tonight's share-of-work table) ----------------------

def _initial_last(name: str) -> str:
    parts = [p for p in str(name or "").replace(".", ". ").split() if p.lower() not in ("jr.", "sr.", "ii", "iii")]
    return f"{parts[0][0]}. {parts[-1]}" if len(parts) >= 2 else str(name)


NHL_CODES = {
    "anaheim ducks": "ANA", "boston bruins": "BOS", "buffalo sabres": "BUF", "calgary flames": "CGY", "carolina hurricanes": "CAR",
    "chicago blackhawks": "CHI", "colorado avalanche": "COL", "columbus blue jackets": "CBJ", "dallas stars": "DAL", "detroit red wings": "DET",
    "edmonton oilers": "EDM", "florida panthers": "FLA", "los angeles kings": "LAK", "minnesota wild": "MIN", "montreal canadiens": "MTL",
    "nashville predators": "NSH", "new jersey devils": "NJD", "new york islanders": "NYI", "new york rangers": "NYR", "ottawa senators": "OTT",
    "philadelphia flyers": "PHI", "pittsburgh penguins": "PIT", "san jose sharks": "SJS", "seattle kraken": "SEA", "st. louis blues": "STL",
    "st louis blues": "STL", "tampa bay lightning": "TBL", "toronto maple leafs": "TOR", "utah mammoth": "UTA", "utah hockey club": "UTA",
    "vancouver canucks": "VAN", "vegas golden knights": "VGK", "washington capitals": "WSH", "winnipeg jets": "WPG",
}


def nhl_team_code(name: str | None) -> str | None:
    """A full team name ("Calgary Flames", "Montréal Canadiens") to its code; a code passes through; anything else is None."""
    import unicodedata
    t = str(name or "").strip()
    if t.upper() in NHL_CODES.values():
        return t.upper()
    k = "".join(c for c in unicodedata.normalize("NFD", t) if unicodedata.category(c) != "Mn").lower()
    return NHL_CODES.get(k)


def load_tonight_nhl(dirpath: str) -> dict[str, Any]:
    d = load_tonight(dirpath, "nhl")
    d["share_ini"] = {(_initial_last(k[0]) if "." not in k[0][:3] else k[0], k[1]): v for k, v in d["share"].items()}
    d["bp_ini"] = {(k[0], k[1]): v for k, v in d["bp"].items()}
    import json as _j, os as _os
    fn = f"{dirpath}/nhl_dvp.json"
    d["dvp"] = _j.load(open(fn)) if _os.path.exists(fn) else {}
    d["ww_name"] = {}
    d["ww_unmapped"] = set()
    for r in _read(f"{dirpath}/ww_nhl.csv"):
        d["ww_name"].setdefault((r["player"], r["team"]), []).append(r)
        code = nhl_team_code(r["team"])
        if code:
            d["ww_name"].setdefault((r["player"], code), []).append(r)
        else:
            d["ww_unmapped"].add(r["team"])
    return d


def nhl_prop_reason(row: Mapping[str, Any], *, tonight: Mapping[str, Any] | None = None) -> dict[str, Any]:
    adv = row.get("adv") if isinstance(row.get("adv"), Mapping) else {}
    side = str(row.get("side") or "").lower()
    sign = _side_sign(side)
    line = _num(row.get("line"))
    market = str(row.get("market") or "").upper()
    facts: list[dict[str, Any]] = []
    missing: list[dict[str, str]] = []
    if sign is None or line is None or not adv:
        return _envelope(facts, [{"what": "play", "why": "not an over/under row with advanced data"}], side, None)
    code = (adv.get("identity") or {}).get("team")
    who = _initial_last(row.get("player"))
    tn = tonight or {}
    sh = (tn.get("share_ini") or {}).get((who, code))
    win = _windows(adv)
    base = win.get("L10") or win.get("L20") or {}
    # ROLE: time on ice (and power-play share where the feed has it)
    if sh and base.get("games") and _num(base.get("average")) is not None and _num(base.get("average_usage")):
        m5, mss = _f(sh.get("minutes_l5")), _f(sh.get("minutes_season"))
        rate = float(base["average"]) / float(base["average_usage"])
        if m5 and mss:
            lab = f"{m5:.1f} minutes on ice a game over his last 5 against {mss:.1f} this season"
            pp5, pps = _f(sh.get("pp_share_l5")), _f(sh.get("pp_share_season"))
            if pp5 is not None and pps is not None:
                lab += f"; power-play share {pp5:.0%} last 5 vs {pps:.0%}"
            rf = _role_fact(_NBA_AS_VOLUME, sign, line, {"exp_l5": rate * m5, "exp_season": rate * mss, "label": lab, "games_l5": 5})
            if rf["stance"] == "for" and (m5 - mss) * sign < 0.5:
                rf["stance"] = "neutral"; rf["value"] += "; his minutes are not above his usual, so the line alone is not a role reason"
            facts.append(rf)
    if not facts:
        missing.append({"what": "role", "why": "no time-on-ice row for him in tonight's share-of-work table"})
    # TEAMMATES OUT: with/without
    ww = [r for r in (tn.get("ww_name") or {}).get((who, code), [])] or [r for r in (tn.get("ww_name") or {}).get((who, row.get("team")), [])]
    outs = [r for r in ww if "out" in str(r.get("teammate_status")).lower() or "injured" in str(r.get("teammate_status")).lower()]
    ready = [r for r in outs if str(r.get("ready")).lower() == "true"]
    if ready:
        r = max(ready, key=lambda x: _f(x.get("n_without")) or 0)
        md, sd = _f(r.get("minutes_diff")) or 0.0, _f(r.get("shots_diff")) or 0.0
        if market == "SOG":
            d, thr, what = sd, WITHOUT_MARGIN * line, "shots"
        else:
            d, thr, what = md, 2.0, "minutes"
        st = "for" if d * sign >= thr else "against" if d * sign <= -thr else "neutral"
        facts.append(_fact("teammates_out", st, "With and without a teammate", f"without {r['teammate']} ({r.get('teammate_status')}): {int(float(r['n_without']))} games, {md:+.1f} minutes and {sd:+.1f} shots against {int(float(r['n_with']))} games with him", int(float(r["n_without"])), "box scores 2026-27"))
    # REST, BLOWOUT
    for extra in (rest_fact((tn.get("rest") or {}).get(code), sign), blowout_fact((tn.get("game") or {}).get(code), code, (tn.get("bp") or {}).get((row.get("player"), code)) or (tn.get("bp_ini") or {}).get((who, code)), sign, None)):
        if extra:
            facts.append(extra)
    dvp = tn.get("dvp") or {}
    pos = (dvp.get("player_positions") or {}).get(who)
    opp = (adv.get("identity") or {}).get("opponent")
    stat = {"POINTS": "points", "ASSISTS": "assists", "GOALS": "goals", "SOG": "sog"}.get(market)
    cell = ((dvp.get("teams") or {}).get(opp) or {}).get(pos or "", {}).get(stat) if stat else None
    if cell and cell.get("rank"):
        rk, of = int(cell["rank"]), int(cell.get("of") or 32)
        top = max(1, round(of * 0.25))
        if rk <= top:
            st, txt = ("for" if sign < 0 else "against"), f"{rk}{_ord(rk)} fewest of {of}"
        elif rk >= of + 1 - top:
            st, txt = ("for" if sign > 0 else "against"), f"{of + 1 - rk}{_ord(of + 1 - rk)} most of {of}"
        else:
            st, txt = "neutral", f"middle of the league (rank {rk} of {of})"
        facts.append(_fact("matchup", st, f"{opp} allows to {pos}s ({stat})", f"{cell.get('per_game')} a game, {txt}", int(cell.get("games") or 0) or None, "box scores 2026-27"))
    else:
        missing.append({"what": "matchup", "why": "no defence-vs-position cell for this position, team and stat"})
    # HISTORY (only meetings with tonight's opponent)
    vo = (adv.get("history") or {}).get("vs_opp") or {}
    meet = vo.get("meetings") or []
    if len(meet) >= 2:
        h = sum(1 for m in meet if m.get("hit")) / len(meet)
        facts.append(_fact("history", "for" if h >= 0.75 else "against" if h <= 0.25 else "neutral", "Against tonight's opponent", f"{sum(1 for m in meet if m.get('hit'))} of {len(meet)} games", len(meet), "box scores 2026-27"))
    # NUMBER and PRICE
    check = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    pm, pk = _num(check.get("p_model")), _num(check.get("p_market"))
    loses = any("worse than the sportsbooks" in str(r) or "worse than the books" in str(r) for r in check.get("reasons") or [])
    if pm is not None and pk is not None:
        st = "for" if pm - pk >= 0.01 else "against" if pm - pk <= -0.01 else "neutral"
        if st == "for" and loses:
            st = "neutral"
        facts.append(_fact("number", st, "Our chance against the market", f"we make it {pm:.0%}, the market {pk:.0%}" + ("; in this market our number has graded worse than the books" if loses else ""), None, "cheat sheet check"))
    price = _num(check.get("price"))
    if price is not None and pk is not None:
        need = (-price / (-price + 100)) if price < 0 else (100 / (price + 100))
        if need > pk + 1e-9:
            facts.append(_fact("against", "against", "Price", f"at {int(price):+d} you need {need:.1%}; the market says {pk:.1%}", None, "cheat sheet check"))
    return _envelope(facts, missing, side, evaluate(facts))
