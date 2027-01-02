"""Our own number for an NBA or NHL game that has not started, shown FIRST on its card, then the books' number, the gap, and our record. Display only and web-safe: one small file per day already written by the
workers (NBA `nba_source/data/processed/game_cards_<date>.csv`, joined by the ESPN game id; NHL `nhl_source/data/processed/predictions_<date>.csv`, joined by the two team names), cached by modified time. No model
runs here. Never says pick, bet or edge, and never calls the number proven.

NBA `pred_margin` is the home team's margin (home minus away) and `pred_total` the total. NHL `proj_home_goals` / `proj_away_goals` are the projected goals; `p_home_ml` is the home win chance, and when the file's
`anchor_state` is "anchored" that chance has been pulled `anchor_weight` of the way toward the market's price, which the card says."""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path

from syndicate.features.scenario import football_pregame as FP

_CACHE: dict = {}


def _rows(path: Path):
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    if _CACHE.get(str(path), (None,))[0] != key:
        try:
            with open(path, encoding="utf-8", newline="") as fh:
                _CACHE[str(path)] = (key, list(csv.DictReader(fh)), st.st_mtime)
        except (OSError, csv.Error, ValueError):
            return None
    return _CACHE[str(path)][1], _CACHE[str(path)][2]


def _days(game, now):
    out = []
    try:
        t = datetime.fromisoformat(str(game.get("start")).replace("Z", "+00:00"))
    except ValueError:
        t = datetime.fromtimestamp(now, timezone.utc)
    for d in (t.astimezone(FP.CENTRAL), t, t.astimezone(FP.CENTRAL) - timedelta(days=1)):
        iso = d.strftime("%Y-%m-%d")
        if iso not in out:
            out.append(iso)
    return out


def _nba_row(root, game, now):
    for day in _days(game, now):
        got = _rows(Path(root) / "nba_source" / "data" / "processed" / f"game_cards_{day}.csv")
        if got:
            for r in got[0]:
                if str(r.get("game_id")) == str(game.get("id")):
                    return r, got[1]
    return None, None


def _nhl_row(root, game, now):
    for day in _days(game, now):
        got = _rows(Path(root) / "nhl_source" / "data" / "processed" / f"predictions_{day}.csv")
        if got:
            for r in got[0]:
                if str(r.get("home")) == str(game.get("home")) and str(r.get("away")) == str(game.get("away")):
                    return r, got[1]
    return None, None


def numbers(sport, root, game, now):
    """Our pregame numbers for an NBA / NHL board game as the page reads them: {"margin": HOME margin, "total", "win": home win chance or None, "made_at": file time or None}, the SAME file and
    the SAME fields the board card's "Our number" lines are written from, so the page and the card cannot disagree. None when we hold no number for the game."""
    if game.get("status") != "pre" or sport not in ("nba", "nhl"):
        return None
    f = FP._f
    if sport == "nba":
        r, mt = _nba_row(root, game, now)
        if not r:
            return None
        mg, tot, win = f(r.get("pred_margin")), f(r.get("pred_total")), None
    else:
        r, mt = _nhl_row(root, game, now)
        if not r:
            return None
        hg, ag = f(r.get("proj_home_goals")), f(r.get("proj_away_goals"))
        if hg is None or ag is None:
            return None
        mg, tot, win = hg - ag, hg + ag, f(r.get("p_home_ml"))
    if mg is None or tot is None:
        return None
    return {"margin": mg, "total": tot, "win": win, "made_at": mt}


def for_game(sport, root, game, now):
    """{"available", "made_at", "sections", "gaps"} for a pregame NBA / NHL board game, or None when we hold no number for it."""
    if game.get("status") != "pre" or sport not in ("nba", "nhl"):
        return None
    home, away = game.get("home") or "Home", game.get("away") or "Away"
    f = FP._f
    if sport == "nba":
        r, mt = _nba_row(root, game, now)
        if not r:
            return None
        mg, tot = f(r.get("pred_margin")), f(r.get("pred_total"))
        win = None
        if mg is None or tot is None:
            return None
    else:
        r, mt = _nhl_row(root, game, now)
        if not r:
            return None
        hg, ag = f(r.get("proj_home_goals")), f(r.get("proj_away_goals"))
        if hg is None or ag is None:
            return None
        mg, tot, win = hg - ag, hg + ag, f(r.get("p_home_ml"))
    hs, as_ = (tot + mg) / 2.0, (tot - mg) / 2.0
    fav, fmg = (home, mg) if mg >= 0 else (away, -mg)
    unit = "goals" if sport == "nhl" else "points"
    ours = ["Our projected score: %s %.1f, %s %.1f. %s by %.1f, total %.1f." % (home, hs, away, as_, fav, fmg, tot)]
    if win is not None:
        ours.append("Win chance: %s%s %.1f%%." % ("about even, " if 0.45 <= win <= 0.55 else "", home, win * 100))
        aw, an = f(r.get("anchor_weight")), str(r.get("anchor_state") or "")
        if an == "anchored" and aw:
            ours.append("That win chance is blended %d%% of the way toward the market's price, so it is not fully our own." % round(aw * 100))
    if mt and mt <= now + 60:      # (a write time in the future is never shown) the time the day's projection file was last written (its own modified time), never the time this page was built
        ours.append("Our file for this day was last written %s." % FP._when(mt, now))
    secs = [{"h": "Our number", "lines": ours}]
    lines, books, gaps = game.get("lines") or {}, [], []
    row, who = FP._view_row(lines.get("spread"))
    if row and f(row.get("home_line")) is not None:
        hl = f(row["home_line"])
        books.append("%s spread: %s %s, %s %s." % (who, home, FP._sgn(hl), away, FP._sgn(-hl)))
        bfav, bmg = (home, -hl) if hl <= 0 else (away, hl)
        if sport == "nba":      # hockey's 1.5 is a fixed handicap, not the book's margin, so hockey gets no margin line
            gaps.append("Margin: we have %s by %.1f; the book has %s by %.1f." % (fav, fmg, bfav, bmg) if fmg > 0 else "Margin: we have the game even; the book has %s by %.1f." % (bfav, bmg))
    row, who = FP._view_row(lines.get("total"))
    if row and f(row.get("line")) is not None:
        tl = f(row["line"])
        books.append("%s total: %.1f (over %s, under %s)." % (who, tl, FP._price(row.get("over")), FP._price(row.get("under"))))
        d = tot - tl
        gaps.append("Total: we are %.1f %s %s than the book." % (abs(d), unit, "higher" if d >= 0 else "lower") if abs(d) >= 0.05 else "Total: we match the book.")
    row, who = FP._view_row(lines.get("ml"))
    if row and win is not None:
        bp = FP._prob_from_prices(row.get("home"), row.get("away"))
        if bp is not None:
            books.append("%s moneyline: %s %s, %s %s. Without the book's margin that is %.1f%% for %s." % (who, home, FP._price(row.get("home")), away, FP._price(row.get("away")), bp * 100, home))
            dd = (win - bp) * 100
            gaps.append("Win chance: we have %s %.1f points %s than the book." % (home, abs(dd), "higher" if dd >= 0 else "lower"))
    if books:
        secs.append({"h": "The books' number", "lines": books})
        secs.append({"h": "The gap", "lines": gaps + ["A gap is where we and the book differ. It is not a reason to bet."]})
    else:
        secs.append({"h": "The books' number", "lines": ["No sportsbook line for this game in our feed. Our number stands on its own, with nothing to compare it to."]})
    return {"available": True, "made_at": datetime.fromtimestamp(mt, timezone.utc).isoformat(timespec="seconds") if mt else None, "sections": secs}
