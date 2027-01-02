"""Our own number for a college football game card: the smartsim2 projection for the game (its score, spread of results, win count), the books' number beside it, the gap in plain words, why the number
is what it is, and how this model has measured so far. Display only and web-safe: one small CSV per week that the refresh worker already writes (`ncaaf_source/data/smartsim2_projections_<season>_wk<N>.csv`),
joined to the board's game by its id (the same ESPN/CFBD id) and checked by team name; no model runs here. It never says "pick", "bet" or "edge", and it never calls this number proven.

`home_win_rate` is, in the generator (scripts/generate_smartsim2_ncaaf_projections.py, `home_win_rate = sum(1 for m in margins if m > 0) / seeds`), the share of the simulated games in which the home team
outscored the away team. It is a raw count: no adjustment to past results. A tie is not a home win."""
from __future__ import annotations

import csv
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
FILES_KEPT = 3                                   # newest weekly files read (a bowl slate can sit in the last one or two)
_CACHE: dict = {}                                # (path, mtime_ns, size) -> {game_id: row}

# measured, and dated: the 2026-10-02 backtest (.syndicate/findings_2026-10-02_ncaaf_lines_props_backtest.md), last season, weeks 3-14, 626 games, model minus the books' close, positive = model worse
BIG_GAP = 7.0      # margin points between our number and the book's at which the measured warning sits right beside the gap
BIG_GAP_LINE = ("A big gap on this model has not been a reason to bet: in the 2026-10-02 backtest (113 games) how far our margin sat from the books' close had no link to how the game went "
                "(correlation -0.09), and the model was less accurate than the books overall.")
MEASURED = ("How this number has measured: in the 2026-10-02 backtest on last season's games (weeks 3 to 14), the model's full-game margin was about 0.9 points less accurate than the books' closing number "
            "and its total about 2.2 points less accurate. Its win chances scored worse than the books' too. Model changes since then are not measured here. "
            "Read it as a second opinion, not a pick.")


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _rows(root) -> dict:
    """{game_id: row} over the newest weekly files, newest file winning."""
    d = Path(root) / "ncaaf_source" / "data"
    try:
        files = sorted(d.glob("smartsim2_projections_*_wk*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)[:FILES_KEPT]
    except OSError:
        return {}
    out: dict = {}
    for p in files:
        try:
            st = p.stat()
            key = (str(p), st.st_mtime_ns, st.st_size)
            if key not in _CACHE:
                with open(p, encoding="utf-8", newline="") as fh:
                    _CACHE[key] = {str(r.get("game_id")): r for r in csv.DictReader(fh)}
                for k in [k for k in _CACHE if k[0] == str(p) and k != key]:
                    _CACHE.pop(k, None)
            for gid, r in _CACHE[key].items():
                out.setdefault(gid, r)
        except (OSError, ValueError, csv.Error):
            continue
    return out


def _same(short, full, schools=()) -> bool:
    """The projection file names a school ("Iowa"); the board names school and mascot ("Iowa Hawkeyes"). "Iowa State Cyclones" starts with "Iowa " too, so a longer school name that also starts the board's
    name (from `schools`, every school in the files) means this is NOT a match."""
    a, b = str(short or "").strip().lower(), str(full or "").strip().lower()
    if not a or not (b == a or b.startswith(a + " ")):
        return False
    return not any(len(o) > len(a) and (b == o or b.startswith(o + " ")) for o in schools)


def _prob_from_prices(home, away):
    """The home side's chance once the book's margin is removed, from two American prices; None if either is missing."""
    def imp(p):
        p = _f(p)
        if p is None or p == 0:
            return None
        return 100.0 / (p + 100.0) if p > 0 else -p / (-p + 100.0)
    h, a = imp(home), imp(away)
    return h / (h + a) if h and a else None


def _price(p) -> str:
    p = _f(p)
    return "n/a" if p is None else ("+%d" % round(p) if p > 0 else "%d" % round(p))


def _sgn(x: float) -> str:
    return ("+%.1f" % x) if x > 0 else ("%.1f" % x)


def _when(ts: float, now: float) -> str:
    dt = datetime.fromtimestamp(ts, timezone.utc).astimezone(CENTRAL)
    day = "today" if dt.date() == datetime.fromtimestamp(now, timezone.utc).astimezone(CENTRAL).date() else dt.strftime("%a")
    return "%s CT %s" % (dt.strftime("%-I:%M %p"), day)


def _why(src) -> list[str]:
    """Plain words for the parts of `rating_source` that we know; anything we do not recognise is left out, never guessed."""
    s = str(src or "")
    out = []
    if "inseason_blend_ppa" in s:
        thru = re.search(r"through_wk(\d+)", s)
        out.append("Team strength blends this season's points-added-per-play numbers" + (" through week %s" % thru.group(1) if thru else "") + " with a starting rating from last year's SP+.")
    elif "prior_cfbd_sp_plus" in s:
        out.append("Team strength comes from last year's SP+ ratings.")
    if "level_shrink" in s:
        out.append("The ratings are pulled part of the way back toward the average team.")
    if "neutral_site_symmetric" in s:
        out.append("The game is treated as a neutral site (no home-field advantage).")
    if "close_anchor" in s:
        out.append("The numbers are pulled toward the market's closing number.")
    out.append("Ratings only: injuries, inactives and weather are not in this number yet.")
    return out


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    n = len(xs)
    return None if not n else (xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0)


def _consensus(view, key, min_books=3):
    """(value, n): the middle number across every book's row for this market, which is what the record file's gaps are measured against. None when fewer than `min_books` books have it."""
    rows = (view or {}).get("all") or []
    vals = [_f(r.get(key)) for r in rows]
    vals = [v for v in vals if v is not None]
    return (_median(vals), len(vals)) if len(vals) >= min_books else (None, len(vals))


_SMALL: dict = {}


def _small(path, loader):
    """A small file, cached by its modified time; None when missing or unreadable."""
    try:
        st = path.stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime_ns, st.st_size)
    if _SMALL.get(str(path), (None,))[0] != key:
        try:
            _SMALL[str(path)] = (key, loader(path))
        except (OSError, ValueError, csv.Error):
            return None
    return _SMALL[str(path)][1]


def _ct(ts):
    """'2027-01-01T10:15:54Z' -> '4:15 AM CT Jan 1' (Central, never UTC on a card)."""
    try:
        t = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if not t.tzinfo:
            t = t.replace(tzinfo=timezone.utc)
        return t.astimezone(CENTRAL).strftime("%-I:%M %p CT %b %-d")
    except (TypeError, ValueError):
        return "at an unknown time"


def _caution(root):
    """A plain caution about our college totals, shown only while `scenario/card_cautions.json` carries {"ncaaf_totals_low": true}; clearing the key turns it off with no code change."""
    d = _small(Path(root) / "scenario" / "card_cautions.json", lambda p: json.loads(p.read_text(encoding="utf-8")))
    return "Our college totals are running about 2 points low right now." if isinstance(d, dict) and d.get("ncaaf_totals_low") is True else None


def _weather(root, gid, now):
    """The kickoff forecast for the game from `scenario/cfb_weather_latest.csv` (copied from the weather collector), or None. Says nothing about a roof: a venue is called indoor only when the file says so."""
    wp = Path(root) / "scenario" / "cfb_weather_latest.csv"
    try:
        if now - wp.stat().st_mtime > 6 * 3600:      # the copy has stopped: an old forecast is not shown as current
            return None
    except OSError:
        return None
    rows = _small(wp, lambda p: list(csv.DictReader(open(p, encoding="utf-8", newline=""))))
    mine = [r for r in rows or [] if str(r.get("event_id")) == str(gid)]
    if not mine:
        return None
    r = max(mine, key=lambda x: str(x.get("collected_at")))
    bits = []
    if _f(r.get("temp_f")) is not None:
        bits.append("%d\u00b0F" % round(_f(r["temp_f"])))
    if _f(r.get("wind_mph")) is not None:
        bits.append("wind %d mph%s" % (round(_f(r["wind_mph"])), " " + r["wind_dir"] if r.get("wind_dir") else ""))
    if _f(r.get("precip_pct")) is not None:
        bits.append("%d%% chance of precipitation" % round(_f(r["precip_pct"])))
    if r.get("short_forecast"):
        bits.append(str(r["short_forecast"]).lower())
    if not bits:
        return None
    return "Forecast near kickoff at %s: %s. Read %s; the number above does not include weather." % (r.get("venue") or "the stadium", ", ".join(bits), _ct(r.get("collected_at")))


def _view_row(view):
    """(row, who): Fanatics' row when it has one, else the first other book clearly labelled as not Fanatics."""
    if not view:
        return None, None
    if view.get("fanatics"):
        return view["fanatics"], "Fanatics"
    o = view.get("other")
    if o:
        return o, "%s (not Fanatics; Fanatics has no line in our feed)" % (o.get("book_name") or o.get("book"))
    return None, None


def for_game(sport: str, root, g: dict, now: float) -> dict | None:
    """`g` is the card's game dict (slate._board_game output, full). None when there is nothing honest to show."""
    if sport != "ncaaf":
        return None
    rows = _rows(root)
    r = rows.get(str(g.get("id")))
    if not r:
        return None
    schools = {str(x.get(k) or "").strip().lower() for x in rows.values() for k in ("home_team", "away_team")}
    ch, ca = str(r.get("home_team") or ""), str(r.get("away_team") or "")
    flipped = False
    if _same(ch, g.get("home"), schools) and _same(ca, g.get("away"), schools):
        pass
    elif _same(ch, g.get("away"), schools) and _same(ca, g.get("home"), schools):
        flipped = True
    else:
        return None                                    # the id matched but the names do not: show nothing rather than another game's number
    hs, as_, mg, tot, msd, tsd, win, seeds = (_f(r.get(k)) for k in ("home_score_mean", "away_score_mean", "margin_mean", "total_mean", "margin_stdev", "total_stdev", "home_win_rate", "seeds_used"))
    if None in (hs, as_, mg, tot):
        return None
    home, away = (ca, ch) if flipped else (ch, ca)
    if flipped:
        hs, as_, mg = as_, hs, -mg
        win = None if win is None else 1.0 - win
    try:
        made = datetime.fromisoformat(str(r.get("generated_at")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        made = None
    fav, fmg = (home, mg) if mg >= 0 else (away, -mg)
    ours = ["Our projected score: %s %.1f, %s %.1f. %s by %.1f, total %.1f." % (home, hs, away, as_, fav, fmg, tot)]
    if msd is not None and tsd is not None and seeds:
        ours.append("Spread of results: across our %d simulated games the margin typically moved about %.1f points either way and the total about %.1f." % (int(seeds), msd, tsd))
    if win is not None and seeds:
        ours.append("Win chance: %s%s won %d of %d simulated games (%.1f%%). This is a raw count from the simulation, not adjusted to past results." % ("about even, " if 0.45 <= win <= 0.55 else "", home, round(win * seeds), int(seeds), win * 100))
    if made:
        ours.append("Made %s." % _when(made, now))
    cau = _caution(root)
    if cau:
        ours.append(cau)
    secs = [{"h": "Our number", "lines": ours}]
    books, gaps, spots = [], [], []
    gap_vals: dict = {}
    lines = g.get("lines") or {}
    row, who = _view_row(lines.get("ml"))
    if row and win is not None:
        bp = _prob_from_prices(row.get("home"), row.get("away"))
        if bp is not None:
            books.append("%s moneyline: %s %s, %s %s. Without the book's margin that is %.1f%% for %s." % (who, home, _price(row.get("home")), away, _price(row.get("away")), bp * 100, home))
            d = (win - bp) * 100
            gap_vals["win_points"] = round(abs(d), 1)
            gaps.append("Win chance: we have %s %.1f points %s than the book." % (home, abs(d), "higher" if d >= 0 else "lower"))
    row, who = _view_row(lines.get("spread"))
    if row and _f(row.get("home_line")) is not None:
        hl = _f(row["home_line"])
        books.append("%s spread: %s %s, %s %s." % (who, home, _sgn(hl), away, _sgn(-hl)))
        bfav, bmg = (home, -hl) if hl <= 0 else (away, hl)          # the book's favourite and its margin
        gaps.append("Margin: we have %s by %.1f; the book has %s by %.1f%s." % (fav, fmg, bfav, bmg, " (the other team)" if fav != bfav and bmg > 0 and fmg > 0 else ""))
        gap_vals["margin_points"] = round(abs(mg + hl), 1)
        if abs(mg + hl) >= BIG_GAP:
            gaps.append(BIG_GAP_LINE)
        chl, nch = _consensus(lines.get("spread"), "home_line")
        if chl is not None:        # the record is measured against the consensus line (the middle of the books), not one book's: the spot uses it, and the card says so
            cgap = (-mg) - chl                                  # our home line minus the consensus home line
            ours_home = cgap < 0                                 # our home margin is bigger than the consensus: the side we would bet is home
            role_home_fav = chl < 0                              # a pick'em (0) counts as underdog, as in the record file
            side = ("favorite" if role_home_fav else "underdog") if ours_home else ("favorite" if (chl > 0) else "underdog")
            spots.append({"market": "spread", "phase": "pregame", "side": side, "gap": abs(cgap)})
            gaps.append("Our record below is measured against the consensus spread, %s %s (the middle of %d books)." % (home, _sgn(chl), nch))
    row, who = _view_row(lines.get("total"))
    if row and _f(row.get("line")) is not None:
        tl = _f(row["line"])
        books.append("%s total: %.1f (over %s, under %s)." % (who, tl, _price(row.get("over")), _price(row.get("under"))))
        d = tot - tl
        gap_vals["total_points"] = round(abs(d), 1)
        gaps.append("Total: we are %.1f points %s than the book." % (abs(d), "higher" if d >= 0 else "lower") if abs(d) >= 0.05 else "Total: we match the book.")
        ctl, nct = _consensus(lines.get("total"), "line")
        if ctl is not None:
            cd = tot - ctl
            spots.append({"market": "total", "phase": "pregame", "side": "over" if cd >= 0 else "under", "gap": abs(cd)})
            gaps.append("Our record below is measured against the consensus total, %.1f (the middle of %d books)." % (ctl, nct))
    if books:
        secs.append({"h": "The books' number", "lines": books})
        secs.append({"h": "The gap", "lines": gaps + ["A gap is where we and the book differ. It is not a reason to bet: see how this number has measured."]})
    wx = _weather(root, g.get("id"), now)
    if wx:
        secs.append({"h": "Weather", "lines": [wx]})
    secs.append({"h": "Why our number is what it is", "lines": _why(r.get("rating_source"))})
    from syndicate.features.scenario import record_cells as RC
    rl = RC.lines(root, "ncaaf", spots)
    if not rl:          # the record box says how this number has measured, with a bigger and newer sample: the older backtest line is shown only when there is no record box
        secs.append({"h": "How this number has measured", "lines": [MEASURED]})
    return {"available": True, "made_at": datetime.fromtimestamp(made, timezone.utc).isoformat(timespec="seconds") if made else None, "sections": secs, "gaps": gap_vals, "big_gap": gap_vals.get("margin_points", 0) >= BIG_GAP, "record_lines": rl}


def live_for_game(root, g: dict, now: float) -> dict | None:
    """Our live re-simulated total beside the books' live total, with the time it was made. None without a fresh reading."""
    if g.get("status") != "live":
        return None
    from syndicate.features.scenario import gap_alerts as GA
    try:
        got = GA.resim_for(root, "ncaaflive", g.get("id"), "g", now)
    except Exception:  # noqa: BLE001  the card never breaks for this
        got = None
    if not got:
        return None
    age = got.get("age_s")
    try:
        made = _when(datetime.fromisoformat(str(got.get("observed_at")).replace("Z", "+00:00")).timestamp(), now)
    except ValueError:
        made = None
    ours = ["Our live projected total: %.1f points (%s)." % (got["value"], got.get("label") or "live re-simulation"),
            "Made %s%s." % (made or "just now", (", %d seconds ago" % age) if age is not None else "")]
    secs = [{"h": "Our live number", "lines": ours}]
    row, who = _view_row((g.get("lines") or {}).get("total"))
    if row and _f(row.get("line")) is not None:
        d = got["value"] - _f(row["line"])
        secs.append({"h": "The books' live number and the gap", "lines": ["%s live total: %.1f. We are %.1f points %s." % (who, _f(row["line"]), abs(d), "higher" if d >= 0 else "lower")]})
    return {"available": True, "sections": secs}
