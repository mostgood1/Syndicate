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
    t = f"Based on: {g.get('away')} {g.get('away_pts')}, {g.get('home')} {g.get('home_pts')}" + (f", {clock}" if clock else "")
    feed, play = ago(g.get("updated")), ago(g.get("last_play_at"))
    bits = []
    if feed is not None:
        bits.append(f"feed read {feed} s ago")
    if play is not None:
        bits.append(f"last play logged {play} s ago")
    t += (" (" + ", ".join(bits) + ")") if bits else ""
    lag = max([x for x in (feed, play) if x is not None] or [0])
    t += ". " + (f"Our feed may be behind the real game by {lag // 60 if lag >= 120 else 'a few'} {'minutes' if lag >= 120 else 'seconds'}: if your screen shows a different score or clock, trust your screen." if lag >= 45 else "If your screen shows a different score or clock, trust your screen.")
    return t


def lines(g: dict, seg: str, score: float, elapsed_min: float | None, mins_left: float | None, pre: dict | None, c, books_mid: float | None, women: bool = False) -> list[str]:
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
    out.append("Shooting splits (made and missed shots by type), turnovers and rebounds are not in yet, so I cannot say whether a slow or fast start is shooting or turnovers; the possession count above only says how fast they are playing.")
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
            out.append(f"Both numbers: ours {est:.0f} (range {lo:.0f} to {hi:.0f}), the books' middle {books_mid:g}; between them is {min(est, books_mid):.0f} to {max(est, books_mid):.0f}. " + ("The books' line sits ABOVE our table: our table is on the under side of it." if d > 0.5 else "The books' line sits BELOW our table: our table is on the over side of it." if d < -0.5 else "The books and our table agree."))
            out.append(f"The books' middle is {books_mid:g}: " + ("about the same as our table." if abs(d) < 1.5 else f"{abs(d):.0f} points {'above' if d > 0 else 'below'} our table. They differ because the books price the teams and the pregame total, which this table does not have yet; this is not a bet call."))
    else:
        out.append(f"Our past-game table: {c}")
    return out
