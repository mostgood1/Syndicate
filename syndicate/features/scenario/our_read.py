"""OUR READ for Ask's live college card: what OUR data says about this game, before the books. Pure and display only (reads rows the card passes in; no network, no model call).
Today it can say, from what is saved: this game's pace and scoring so far (possessions come from the live box), the fouls and bonus, our own pregame simulation's number for the game
(ratings-based, calibrated to past closing lines on average, not this game's line), and our past-game table's points to go with its range and game count. It does NOT have shooting
splits, turnovers or rebounds yet and says so. It never turns a gap between us and the books into a bet call: our totals table has not been shown to beat the books."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from syndicate.features.scenario import ncaab_chat as CH

_CACHE: dict = {}


def _sim_file(root, day: str) -> dict:
    p = Path(root) / "ncaab_source" / "data" / "pregame_sim" / f"pregame_sim_{day}.json"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8")).get("games") or {}
    except (OSError, ValueError):
        d = {}
    slim = {}
    for eid, g in d.items():
        try:
            h1 = ((g.get("dist") or {}).get("segments") or {}).get("h1", {}).get("total") or {}
            n = sum(h1.values())
            h1m = sum(int(k) * v for k, v in h1.items()) / n if n else None
            pv = g.get("provenance") or g.get("inputs_key") or {}
            if isinstance(pv, str):
                pv = json.loads(pv)
            slim[str(eid)] = {"total": g.get("total_mean"), "home_margin": g.get("home_margin_mean"), "home_win": g.get("home_win_prob"), "h1_total": h1m,
                              "sims": g.get("sims_run"), "raw_total": pv.get("rawPregameTotal"), "calibrated_total": pv.get("pregameTotal"),
                              "calibration_games": (pv.get("priorCalibration") or {}).get("games"), "computed_at": g.get("computed_at")}
        except (TypeError, ValueError, AttributeError):
            continue
    _CACHE[str(p)] = (mt, slim)
    return slim


def profiles(root) -> dict:
    """The season team profiles (scripts/build_ncaab_team_profiles.py), parsed once per file change; {} when the file is missing."""
    p = Path(root) / "scenario" / "ncaab_team_profiles.json"
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    _CACHE[str(p)] = (mt, d)
    return d


def team_lines(g: dict, prof: dict, elapsed_min: float | None, poss_now: float | None) -> list[str]:
    """What each team has done this season (from the saved player-game box) against this game so far. Season-long, so it is the norm to hold the live numbers against."""
    teams, lg = (prof or {}).get("teams") or {}, (prof or {}).get("league") or {}
    h, a = teams.get(str(g.get("home_id"))), teams.get(str(g.get("away_id")))
    if not h or not a:
        return ["The teams: no season profile for one of them yet (needs 3 games in our saved box scores)."]
    out = []
    for name, t in ((g.get("home"), h), (g.get("away"), a)):
        out.append(f"{name} ({t['games']} games): {t['pace']:.0f} possessions a game, scores {t['ortg']:.0f} and allows {t['drtg']:.0f} per 100 possessions, shoots {t['efg'] * 100:.0f}% effective (opponents {t['opp_efg'] * 100:.0f}%), "
                   f"{t['three_rate'] * 100:.0f}% of shots are threes ({t['three_pct'] * 100:.0f}% made), turns it over on {t['tov_rate'] * 100:.0f}% of possessions; its games average {t['total_per_game']:.0f} combined points; opponents faced average a net rating of {t['opp_net']:+.0f}.")
    out.append(f"League average this season: {lg.get('pace', 0):.0f} possessions, {lg.get('ortg', 0):.0f} per 100 possessions, {lg.get('efg', 0) * 100:.0f}% effective shooting, {lg.get('total_per_game', 0):.0f} combined points a game.")
    exp_pace = (h["pace"] + a["pace"]) / 2
    exp_ppp = ((h["ortg"] + a["drtg"]) / 2 + (a["ortg"] + h["drtg"]) / 2) / 2
    out.append(f"Put together, the two teams' norms suggest about {exp_pace:.0f} possessions each and about {exp_ppp:.0f} points per 100 possessions (a rough blend, not a prediction): about {exp_pace * exp_ppp / 100 * 2:.0f} combined points.")
    if elapsed_min and elapsed_min >= 2 and poss_now:
        pace40 = poss_now / elapsed_min * 40
        out.append(f"This game: {pace40:.0f} possessions per 40 minutes against {exp_pace:.0f} expected, " + ("slower" if pace40 < exp_pace * 0.95 else "faster" if pace40 > exp_pace * 1.05 else "about the expected pace") + ". First-half scoring splits are not in our box scores, so the half-by-half norm is not shown.")
    return out


BUNDLED = ("wncaab_similar_game.json", "nba_similar_game.json")


def _similar_file(root, name: str = "ncaab_similar_first_half.json") -> dict:
    p = Path(root) / "scenario" / name
    if not p.exists() and name in BUNDLED:      # the women's and NBA tables ship inside the load bundle (their source files are not on the fleet side)
        p = Path(__file__).resolve().parent / "data" / name
    try:
        mt = p.stat().st_mtime
    except OSError:
        return {}
    hit = _CACHE.get(str(p))
    if hit and hit[0] == mt:
        return hit[1]
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    _CACHE[str(p)] = (mt, d)
    return d


def similar(root, secs_left: float, score: float, total: float | None, books_mid: float | None = None) -> dict | None:
    """Past men's first halves with a similar combined score at this clock and a similar pregame total (scripts/build_ncaab_similar_table.py), or a plain reason. Shown only when the table's own
    held-out check passed."""
    d = _similar_file(root)
    if not d:
        return None
    v = d.get("validation") or {}
    if total is None:
        return {"why": "no pregame total for this game, so no games shaped like it can be picked."}
    spots = d.get("spots") or []
    near = min(spots, key=lambda x: abs(x - secs_left)) if spots else None
    if near is None or abs(near - secs_left) > 30:
        return {"why": "this clock is outside the table (3:00 to 19:00 left in the first half)."}
    idx = spots.index(near)
    bs, bt = d.get("band_score", 4), d.get("band_total", 8)
    to_go = [r[1] - r[2 + idx] for r in d.get("rows") or [] if r[2 + idx] >= 0 and abs(r[2 + idx] - score) <= bs and abs(r[0] - total) <= bt]
    if len(to_go) < 30:
        return {"why": f"only {len(to_go)} past games look like this, too few to show."}
    xs = sorted(to_go)
    n = len(xs)
    q = lambda p: xs[min(n - 1, int(round((n - 1) * p)))]  # noqa: E731
    out = {"n": n, "mean": sum(xs) / n, "p10": q(0.1), "p90": q(0.9), "spot": near, "total_used": total, "validation": v, "passed": bool(v.get("passed"))}
    if books_mid is not None:
        under = sum(1 for x in xs if score + x <= books_mid) / n
        se = (under * (1 - under) / n) ** 0.5 * 1.28
        out["share_at_or_under_books"] = [max(0.0, under - se), min(1.0, under + se)]
    return out


def similar_women(root, secs_left: float, score: float, books_mid: float | None = None, nba: bool = False) -> dict | None:
    """Women's full game (scripts/build_wncaab_similar_table.py): past regulation games with a similar combined score at this clock. These past games carry NO pregame total, so the match is on
    score and clock only. Shown only when the table's own held-out check passed."""
    d = _similar_file(root, "nba_similar_game.json" if nba else "wncaab_similar_game.json")
    if not d:
        return None
    if secs_left > (2880 if nba else 2400) - 360:      # under 6 minutes played: too early for a score-and-clock match to mean anything (and the table was checked at 24:00/12:00 left)
        return {"why": "under 6 minutes have been played, too early for games shaped like this to say anything.", "women": True, "nba": nba}
    v = d.get("validation") or {}
    spots = d.get("spots") or []
    near = min(spots, key=lambda x: abs(x - secs_left)) if spots else None
    if near is None or abs(near - secs_left) > 30:
        return {"why": f"this clock is outside the table (4:00 to {46 if nba else 38}:00 left in the game).", "women": True, "nba": nba}
    idx = spots.index(near)
    bs = d.get("band_score", 5)
    to_go = [r[1] - r[2 + idx] for r in d.get("rows") or [] if r[2 + idx] >= 0 and abs(r[2 + idx] - score) <= bs]
    if len(to_go) < 30:
        return {"why": f"only {len(to_go)} past games look like this, too few to show.", "women": True, "nba": nba}
    xs = sorted(to_go)
    n = len(xs)
    q = lambda p: xs[min(n - 1, int(round((n - 1) * p)))]  # noqa: E731
    out = {"n": n, "mean": sum(xs) / n, "p10": q(0.1), "p90": q(0.9), "spot": near, "total_used": None, "validation": v, "passed": bool(v.get("passed")), "women": True, "nba": nba, "band": bs}
    if books_mid is not None:
        under = sum(1 for x in xs if score + x <= books_mid) / n
        se = (under * (1 - under) / n) ** 0.5 * 1.28
        out["share_at_or_under_books"] = [max(0.0, under - se), min(1.0, under + se)]
    return out


def similar_lines(sim: dict | None, score: float, books_mid: float | None) -> list[str]:
    if not sim:
        return []
    if "why" in sim:
        return [f"Games shaped like this: not shown, {sim['why']}"]
    v = sim.get("validation") or {}
    chk = " ".join(f"at {int(k) // 60}:00 left the middle-80% band held {x['inside_80'] * 100:.0f}% of {x['n']:,} games it was not built from (average miss {x['mean_miss']:+.1f})." for k, x in (v.get("spots") or {}).items())
    if not sim["passed"]:
        return [f"Games shaped like this: not shown, the table failed its own check on games it was not built from. {chk}"]
    est = score + sim["mean"]
    if sim.get("women"):
        who = "NBA 2025-26 regulation games" if sim.get("nba") else "women's 2025-26 regulation games"
        out = [f"Games shaped like this ({who}; combined score within {sim.get('band', 5)} of {score:g} at about {sim['spot'] // 60}:00 left in the game; these past games have NO pregame total, so this matches on score and clock only and is less sharp than the men's table): "
               f"{sim['n']} games, an average of {sim['mean']:.0f} more points (the middle 80% from {sim['p10']:.0f} to {sim['p90']:.0f}), so a final total near {est:.0f}. Checked: {chk}"]
        if books_mid is not None and sim.get("share_at_or_under_books"):
            lo, hi = sim["share_at_or_under_books"]
            out.append(f"Of those {sim['n']} games, about {lo * 100:.0f}% to {hi * 100:.0f}% finished at or under the books' middle ({books_mid:g}). That is a past-games share, not a bet call, and it has not been shown to beat the books.")
        return out
    out = [f"Games shaped like this (men's 2025-26 regular season; combined score within 4 of {score:g} at about {sim['spot'] // 60}:00 left in the first half, pregame total within 8 of {sim['total_used']:.0f}, which is our number, the table uses ESPN BET's close): "
           f"{sim['n']} games, an average of {sim['mean']:.0f} more points in the first half (the middle 80% from {sim['p10']:.0f} to {sim['p90']:.0f}), so a first half near {est:.0f}. Checked: {chk}"]
    if books_mid is not None and sim.get("share_at_or_under_books"):
        lo, hi = sim["share_at_or_under_books"]
        out.append(f"Of those {sim['n']} games, about {lo * 100:.0f}% to {hi * 100:.0f}% finished the first half at or under the books' middle ({books_mid:g}). That is a past-games share, not a bet call, and it has not been shown to beat the books.")
    return out


def pregame(root, eid: str, now: float) -> dict | None:
    et = datetime.fromtimestamp(now, ZoneInfo("America/New_York")).date()
    for d in (et, et - timedelta(days=1)):
        g = _sim_file(root, d.isoformat()).get(str(eid))
        if g:
            return g
    return None


def basis(g: dict, clock: str | None, now: float) -> str:
    """The score, clock and age every number on the card rests on, printed beside the numbers: our live feed has lagged the real game by minutes before."""
    def ago(iso):
        try:
            return max(0, round(now - datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()))
        except (TypeError, ValueError):
            return None
    if g.get("screen_typed"):
        return f"Based on YOUR SCREEN, as you typed it: {g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}" + (f", {clock}" if clock else "") + ". Pace, possessions and shooting from our feed are left out (they belong to the feed's moment); the book lines are the latest we saved and show their own ages."
    t = f"Based on: {g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}" + (f", {clock}" if clock else "")
    feed, play = ago(g.get("updated")), ago(g.get("last_play_at"))
    if g.get("clock_seconds") is not None and float(g.get("clock_seconds") or 0) <= 0 and not g.get("final"):
        play = None      # the clock sits at 0:00 between periods: no plays are logged, so an old last play is not feed lag
        t0 = f"Based on: {g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}" + (f", {clock}" if clock else "")
        return t0 + f" (feed read {feed} s ago; end of a period, so no plays are logged until play resumes). If your screen shows a different score or clock, trust your screen." if feed is not None else t0 + " (end of a period)."
    bits = []
    if feed is not None:
        bits.append(f"feed read {feed} s ago")
    if play is not None:
        bits.append(f"last play logged {play} s ago")
    t += (" (" + ", ".join(bits) + ")") if bits else ""
    lag = max([x for x in (feed, play) if x is not None] or [0])
    t += ". " + (f"Our feed may be behind the real game by {lag // 60 if lag >= 120 else 'a few'} {'minutes' if lag >= 120 else 'seconds'}: if your screen shows a different score or clock, trust your screen." if lag >= 45 else "If your screen shows a different score or clock, trust your screen.")
    return t


def _pct(a, b) -> str:
    return f"{a / b * 100:.0f}%" if b else "n/a"


def shooting_lines(g: dict, prof: dict | None, women: bool = False) -> list[str]:
    """This game's shooting by type, turnovers and offensive rebounds against each team's season norm, and which of tempo, shooting or turnovers explains the scoring so far.
    Only when the live box carries the team totals (home_box / away_box) AND both teams have a season profile; otherwise []."""
    hb, ab = g.get("home_box"), g.get("away_box")
    if not hb or not ab:
        return []
    teams = {} if women else (prof or {}).get("teams") or {}      # season norms are built for men's college only
    ht, at = teams.get(str(g.get("home_id"))), teams.get(str(g.get("away_id")))
    out = []
    for name, b, t in ((g.get("home"), hb, ht), (g.get("away"), ab, at)):
        efg = (b["fgm"] + 0.5 * (b.get("tpm") or 0)) / b["fga"] if b["fga"] else None
        line = f"{name} so far: {b['fgm']:g} of {b['fga']:g} shots ({_pct(b['fgm'], b['fga'])})"
        if b.get("tpa") is not None:
            line += f", {b['tpm']:g} of {b['tpa']:g} threes"
        line += f", {b['ftm']:g} of {b['fta']:g} free throws"
        if b.get("tov") is not None:
            line += f", {b['tov']:g} turnovers"
        if b.get("orb") is not None:
            line += f", {b['orb']:g} offensive rebounds"
        if efg is not None and t and t.get("efg"):
            line += f"; effective shooting {efg * 100:.0f}% against its season {t['efg'] * 100:.0f}%"
        if b["fga"] < 8:
            line += f" (only {b['fga']:g} shots so far: too few to read)"
        out.append(line + ".")
    if women:
        out.append("No season norms are built for these teams yet, so this is only what has happened in this game; it is not compared with how they usually shoot.")
    fga = hb["fga"] + ab["fga"]
    if ht and at and fga >= 10:
        efg_now = (hb["fgm"] + ab["fgm"] + 0.5 * ((hb.get("tpm") or 0) + (ab.get("tpm") or 0))) / fga
        efg_norm = (ht["efg"] + at["efg"]) / 2
        poss = (g.get("possessions") or 0) * 2
        tov_now = ((hb.get("tov") or 0) + (ab.get("tov") or 0)) / poss if poss else None
        tov_norm = (ht["tov_rate"] + at["tov_rate"]) / 2
        why = []
        if efg_now <= efg_norm - 0.05:
            why.append(f"cold shooting (combined effective {efg_now * 100:.0f}% against about {efg_norm * 100:.0f}% from their season numbers)")
        elif efg_now >= efg_norm + 0.05:
            why.append(f"hot shooting (combined effective {efg_now * 100:.0f}% against about {efg_norm * 100:.0f}%)")
        if tov_now is not None and tov_now >= tov_norm + 0.04:
            why.append(f"turnovers ({tov_now * 100:.0f}% of possessions against about {tov_norm * 100:.0f}%)")
        elif tov_now is not None and tov_now <= tov_norm - 0.04:
            why.append(f"few turnovers ({tov_now * 100:.0f}% against about {tov_norm * 100:.0f}%)")
        out.append(("What explains the scoring so far: " + "; ".join(why) + ". " if why else "Shooting and turnovers are close to both teams' norms, so the scoring so far is mostly the pace of play. ")
                   + f"Only {fga:g} shots have been taken: a small sample, so these rates can move a lot.")
    return out


def headline(live: dict | None, table: float | None, market: float | None, market_label: str, unit: str = "point", fan_line: float | None = None) -> dict | None:
    """The one comparison Amyn reads first: OUR number against the market line, in one place, numbers marked for bold. 'Ours' is our live re-simulated total (the same value and reading the alerts use,
    gap_alerts.resim_for); when there is no fresh re-simulation it is the past-game table's number, labelled 'Ours (past games)', and at a gap of 10 or more no under/over side is given then.
    The table keeps its own line underneath and, when the two disagree by 5 or more, a plain line says so. Display only; a lower number is a comparison, not a bet call."""
    if market is None:
        return None
    market = float(market)
    if live and live.get("value") is not None:
        ours, label, source = float(round(float(live["value"]))), "Ours", "the live re-simulation"
    elif table is not None:
        ours, label, source = float(round(float(table))), "Ours (past games)", "our past-game table"
    else:
        return None
    d = market - ours                                       # positive: the market is above ours, ours is on the under side
    gap = abs(d)
    u = unit if gap == 1 else unit + "s"
    if gap < 1.5:
        verdict, side = "about the same: no edge", None
    elif source == "our past-game table" and gap >= 10:
        verdict, side = f"{gap:g} {u} apart; a gap this big from the table alone is not read as a side, so check your screen", None
    else:
        verdict, side = f"ours is {gap:g} {u} {'lower' if d > 0 else 'higher'} ({'under' if d > 0 else 'over'} side)", ("under" if d > 0 else "over")
        if gap >= 10:
            verdict += "; a gap this big usually means the score, clock or line is off, so check your screen"
    parts = [{"t": f"{label} ", "b": False}, {"t": f"{ours:.0f}", "b": True}, {"t": " · ", "b": False}, {"t": f"{market_label} ", "b": False}, {"t": f"{market:g}", "b": True}, {"t": f" · {verdict}", "b": False}]
    out = {"text": "".join(x["t"] for x in parts), "parts": parts, "ours": round(ours, 1), "market": market, "market_label": market_label, "gap": round(gap, 1), "side": side, "ours_source": source,
           "note": "A comparison of two numbers, not a bet call."}
    if live and live.get("value") is not None:
        out["live"] = {"value": round(float(live["value"]), 1), "as_of": live.get("as_of"), "age_s": live.get("age_s")}
    if table is not None:
        out["table"] = round(float(table), 1)
        out["table_line"] = f"Past-game table: {float(table):.0f}."
        if live and live.get("value") is not None and abs(float(live["value"]) - float(table)) >= 5:
            out["disagree"] = f"Our live re-simulation says {float(live['value']):.0f} and our past-game table says {float(table):.0f}: they differ by {abs(float(live['value']) - float(table)):.0f} {unit}s."
    if fan_line is not None:
        out["fanatics_line"] = float(fan_line)
    return out


def lines(g: dict, seg: str, score: float, elapsed_min: float | None, mins_left: float | None, pre: dict | None, c, books_mid: float | None, women: bool = False, prof: dict | None = None, sim: dict | None = None, live: float | None = None) -> list[str]:
    """The OUR READ lines for one segment ('g' full game or 'h1' first half). c is CH.calc's result (a dict, or a plain reason string)."""
    out: list[str] = []
    what = "first half" if seg == "h1" else "game"
    # 1. this game
    poss = g.get("possessions")
    if elapsed_min and elapsed_min >= 2:
        t = f"This game so far: {score:g} points in {elapsed_min:.0f} minutes, {score / elapsed_min:.1f} a minute"
        if poss:
            per40 = poss / elapsed_min * 40
            t += f". About {poss:g} possessions each so far, a pace of {per40:.0f} per 40 minutes, scoring {score / (2 * poss) * 100:.0f} points per 100 possessions"
        out.append(t + ".")
    else:
        out.append(f"{score:g} points so far; too early in the {what} for a pace read.")
    hf, af, bt = g.get("home_fouls_half"), g.get("away_fouls_half"), int(g.get("bonus_teams") or 0)
    if hf is not None and af is not None:
        out.append(f"Team fouls this {'quarter' if women else 'half'}: {g.get('home')} {hf}, {g.get('away')} {af}; " + (f"{bt} team(s) in the bonus." if bt else "neither team is in the bonus yet."))
    sl = shooting_lines(g, prof, women)
    out.extend(sl or ["Shooting splits (made and missed shots by type), turnovers and rebounds are not in yet, so I cannot say whether a slow or fast start is shooting or turnovers; the possession count above only says how fast they are playing."])
    if prof and not women:
        out.extend(team_lines(g, prof, elapsed_min, poss))
    # 2. our pregame number
    if pre and pre.get("total") is not None and not women:
        t = f"Our pregame number for this game: {pre['total']:.1f} points ({pre['total'] / 40:.1f} a minute"
        if seg == "h1" and pre.get("h1_total") is not None:
            t += f", {pre['h1_total']:.1f} in the first half"
        t += f"; {pre.get('sims') or '?'} simulated games from player ratings"
        if pre.get("raw_total") is not None:
            t += f", {pre['raw_total']:.1f} before calibrating to past closing lines on average ({pre.get('calibration_games') or '?'} games)"
        out.append(t + "). That is our ratings talking, not this game's betting line.")
        if elapsed_min and elapsed_min >= 2:
            exp_pm = (pre["h1_total"] / 20 if (seg == "h1" and pre.get("h1_total") is not None) else pre["total"] / 40)
            now_pm = score / elapsed_min
            out.append(f"Against that, the game is running {now_pm:.1f} a minute where we expected {exp_pm:.1f}: " + ("slower" if now_pm < exp_pm * 0.95 else "faster" if now_pm > exp_pm * 1.05 else "about as expected") + ".")
    out.extend(similar_lines(sim, score, books_mid))
    # 3. our past-game table
    if isinstance(c, dict):
        to_go = c["to_go"]
        sd = c["sd"]
        est = score + to_go
        lo, hi = score + max(0.0, to_go - 1.28 * sd), score + to_go + 1.28 * sd
        checked = seg == "g" and c.get("period") == 2 and not women
        base = "men's 2025-26 second-half spots, 5,871 games in the table" if checked else "past games at this clock and lead"
        out.append(f"Our past-game table ({base}; {c.get('n') or '?'} similar spots): about {to_go:.0f} more points, so a final {what} total near {est:.0f}, with the middle 80% of those games from about {lo:.0f} to {hi:.0f}.")
        if not checked:
            out.append("This table is only checked on second halves of men's games (it ran high on Virginia-Clemson yesterday) and has no pregame-total filter yet, so only points and a range are shown here, no chance.")
        if books_mid is not None:
            d = books_mid - est
            if live is not None:       # the headline's own number first: our live re-simulation; the table is named past games, never 'ours'
                dl = books_mid - live
                out.append(f"Both numbers: ours {live:.0f} (live re-simulation), the books' middle {books_mid:g}; past games say {est:.0f} (range {lo:.0f} to {hi:.0f}). " + ("The books' line sits ABOVE ours: ours is on the under side of it." if dl > 0.5 else "The books' line sits BELOW ours: ours is on the over side of it." if dl < -0.5 else "The books and ours agree."))
            else:
                out.append(f"Both numbers: past games {est:.0f} (range {lo:.0f} to {hi:.0f}), the books' middle {books_mid:g}; between them is {min(est, books_mid):.0f} to {max(est, books_mid):.0f}. " + ("The books' line sits ABOVE the past-games number: past games are on the under side of it." if d > 0.5 else "The books' line sits BELOW the past-games number: past games are on the over side of it." if d < -0.5 else "The books and past games agree."))
            out.append(f"The books' middle is {books_mid:g}: " + ("about the same as the past-games number." if abs(d) < 1.5 else f"{abs(d):.0f} points {'above' if d > 0 else 'below'} the past-games number. They differ because the books price the teams and the pregame total, which this table does not have yet; this is not a bet call."))
    else:
        out.append(f"Our past-game table: {c}")
    return out
