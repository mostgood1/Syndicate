"""Our own number for a college basketball game that has not started: the pregame simulation the live-odds worker already writes (`<league>_source/data/pregame_sim/pregame_sim_<date>.json`, one entry per game
keyed by ESPN event id, the same id the slate rows carry). Shown FIRST on the game's card, whether or not any sportsbook has a line for the game. Display only and web-safe: one small read per day file,
cached by its modified time, no model runs here. Never says pick, bet or edge, and never calls the number proven.

`home_margin_mean` is the home team's average winning margin over the simulated games (`sims_run`, usually 200); `home_win_prob` is the share of them the home team won; the spread of results is taken
from the game's own histogram of simulated margins and totals."""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
LEAGUES = {"ncaamb": ("ncaab", "men's college basketball"), "ncaaw": ("wncaab", "women's college basketball")}     # slate key -> (artifact and record key, words)
_CACHE: dict = {}

MEASURED = ("How this number has measured: our college basketball numbers start from team ratings that are refit every day to the books' closing line, so they begin close to the market. In the one check we "
            "have (games on 2026-11-02 and 11-03, 116 games) how far our margin sat from the close said nothing about how the game went. Read it as a second opinion, not a pick.")
NO_LINE = "No sportsbook line for this game in our feed. Our number stands on its own, with nothing to compare it to."


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _sd(hist):
    n = sum(hist.values()) if hist else 0
    if n < 2:
        return None
    m = sum(float(k) * v for k, v in hist.items()) / n
    return math.sqrt(sum(v * (float(k) - m) ** 2 for k, v in hist.items()) / n)


def _day(root, league, date_iso):
    p = Path(root) / f"{league}_source" / "data" / "pregame_sim" / f"pregame_sim_{date_iso}.json"
    try:
        st = p.stat()
    except OSError:
        return {}
    key = (str(p), st.st_mtime_ns, st.st_size)
    if key not in _CACHE:
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        out = {}
        for eid, e in (doc.get("games") or {}).items():
            if not isinstance(e, dict):
                continue
            seg = ((e.get("dist") or {}).get("segments") or {}).get("full") or {}
            out[str(eid)] = {k: e.get(k) for k in ("home_margin_mean", "home_win_prob", "total_mean", "sims_run", "neutral_site", "computed_at", "start_time_utc", "away", "home")} | {"msd": _sd(seg.get("margin")), "tsd": _sd(seg.get("total"))}
        for k in [k for k in _CACHE if k[0] == str(p)]:
            _CACHE.pop(k, None)
        _CACHE[key] = out
    return _CACHE[key]


def _entry(root, league, eid, tip_iso, now):
    try:
        t = datetime.fromisoformat(str(tip_iso).replace("Z", "+00:00"))
    except ValueError:
        t = datetime.fromtimestamp(now, timezone.utc)
    days = []
    for d in (t.astimezone(CENTRAL), t, t.astimezone(CENTRAL) - timedelta(days=1), t.astimezone(CENTRAL) + timedelta(days=1)):
        iso = d.strftime("%Y-%m-%d")
        if iso not in days:
            days.append(iso)
    for iso in days:
        e = _day(root, league, iso).get(str(eid))
        if e:
            return e
    return None


def _when(ts, now):
    t = datetime.fromtimestamp(ts, CENTRAL)
    day = "today" if t.date() == datetime.fromtimestamp(now, CENTRAL).date() else t.strftime("%b %-d")
    return "%s CT %s" % (t.strftime("%-I:%M %p"), day)


def _name(x, fallback):
    return (x or {}).get("name") or fallback if isinstance(x, dict) else fallback


def for_game(slate_key, root, row, now):
    """The card blocks for a pregame slate row {id, away, home, tip, quote}, or None when we hold no simulation for it."""
    lg = LEAGUES.get(slate_key)
    if not lg:
        return None
    league, words = lg
    e = _entry(root, league, row.get("id"), row.get("tip"), now)
    if not e:
        return None
    mg, tot, prob, n = _f(e.get("home_margin_mean")), _f(e.get("total_mean")), _f(e.get("home_win_prob")), int(e.get("sims_run") or 0)
    if mg is None or tot is None:
        return None
    home, away = row.get("home") or _name(e.get("home"), "Home"), row.get("away") or _name(e.get("away"), "Away")
    hs, as_ = (tot + mg) / 2.0, (tot - mg) / 2.0
    fav, fmg = (home, mg) if mg >= 0 else (away, -mg)
    ours = ["Our projected score: %s %.1f, %s %.1f. %s by %.1f, total %.1f." % (home, hs, away, as_, fav, fmg, tot)]
    if e.get("msd") is not None and e.get("tsd") is not None and n:
        ours.append("Spread of results: across our %d simulated games the margin typically moved about %.1f points either way and the total about %.1f." % (n, e["msd"], e["tsd"]))
    if prob is not None and n:
        ours.append("Win chance: %s%s won %d of %d simulated games (%.1f%%). This is a raw count from the simulation, not adjusted to past results." % ("about even, " if 0.45 <= prob <= 0.55 else "", home, round(prob * n), n, prob * 100))
    if e.get("neutral_site"):
        ours.append("Played at a neutral site: no home-court advantage in this number.")
    try:
        made = datetime.fromisoformat(str(e.get("computed_at")).replace("Z", "+00:00")).timestamp()
        ours.append("Made %s." % _when(made, now))
    except ValueError:
        made = None
    secs = [{"h": "Our number", "lines": ours}]
    q = row.get("quote")
    gaps = []
    if q and not q.get("stale") and not q.get("gone") and _f(q.get("line")) is not None:
        ln = _f(q["line"])
        from syndicate.features.scenario.slate import book_name
        who = "Fanatics" if q.get("fanatics") else "%s (not Fanatics)" % (book_name(q.get("book")) if q.get("book") else "Another book")
        secs.append({"h": "The books' number", "lines": ["%s total: %.1f." % (who, ln)]})
        d = tot - ln
        gaps.append("Total: we are %.1f points %s than the book." % (abs(d), "higher" if d >= 0 else "lower") if abs(d) >= 0.05 else "Total: we match the book.")
    else:
        secs.append({"h": "The books' number", "lines": [NO_LINE]})
    if gaps:
        secs.append({"h": "The gap", "lines": gaps})
    from syndicate.features.scenario import record_cells as RC
    rl = RC.lines(root, league, [])
    if not rl:          # the record box says how this number has measured, with a bigger and newer sample: the older check is shown only when there is no record box
        secs.append({"h": "How this number has measured", "lines": [MEASURED]})
    title = "How close we've been" if RC.kind(root, league) == "accuracy" else "Our record so far"
    return {"available": True, "made_at": datetime.fromtimestamp(made, timezone.utc).isoformat(timespec="seconds") if made else None, "sections": secs,
            "record": {"title": title, "lines": rl} if rl else None, "words": words,
            "short": "Our number: %s by %.1f, total %.1f." % (fav, fmg, tot)}


def short_read(slate_key, root, row, now):
    """One line for a slate row ('Our number: Florida by 6.2, total 148.3.'), or None."""
    try:
        r = for_game(slate_key, root, row, now)
    except Exception:  # noqa: BLE001  a row never breaks for this
        return None
    return r["short"] if r else None
