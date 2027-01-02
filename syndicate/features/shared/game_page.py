"""The single game page's data (display only, DEFAULT OFF: `SYNDICATE_GAME_PAGE=on` turns the page on; absent = the route answers 404).

One game, one page: the header, the lines (Fanatics first, every book named with the age of OUR last look), the projection beside them, the verdict, the next possession(s), a
momentum read and the game info. NOTHING here places, sizes or gates a bet, and nothing here fetches: it reads the per-sport board file the worker writes
(`scenario/slate_board_<sport>.json`, see `scripts/write_slate_board.py`) and, best effort, the book-grid artifact for our projection. Web does no heavy work.

Rules this module keeps (Amyn's, 2026-12-25..31):
  * The sport reason leads and price is never the reason: the verdict comes from the signal registry (`signal_rules`), and with no registered rule for the sport and market it is
    "No pick" with that plain reason. A bookmaker's number is NEVER shown as ours: "our line" is the projection or it is withheld with the reason.
  * Fanatics first; another book is only named, with its age, when Fanatics has no quote or in the "best other" column.
  * "Next drive" and "Momentum" are DESCRIPTIONS of the game from its own feed (score, clock, possession, recent scoring). Neither is a prediction, and each says so.
  * A player is shown as Out only when two sources agree. This first version shows NO injuries (one feed only), and says so.
"""
from __future__ import annotations

import os
from functools import lru_cache
import re
import time
import unicodedata
from collections.abc import Mapping
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

SWITCH = "SYNDICATE_GAME_PAGE"
SPORTS = ("nba", "nhl", "ncaaf", "ncaab", "wncaab", "nfl", "soccer")
TITLES = {"nba": "NBA", "nhl": "NHL", "ncaaf": "College football", "ncaab": "College basketball", "wncaab": "Women's college basketball", "nfl": "NFL", "soccer": "Soccer"}
MARKET_LABEL = {"spread": "Spread", "total": "Total", "ml": "Moneyline"}
# Basketball: the league's own pace is about 100 possessions per team per 48 minutes; shown as "about", with the assumption stated on the page.
BASKETBALL_POSS_PER_TEAM_MIN = 100 / 48
COLLEGE_BASKETBALL_POSS_PER_TEAM_MIN = 68 / 40   # about 68 possessions a team in 40 minutes (assumption, said as such on the page)
NO_RULE = "No tested betting rule for {sport} game lines yet: the numbers are shown and no bet is called."


def enabled(environ: Mapping[str, str] | None = None) -> bool:
    env = os.environ if environ is None else environ
    return str(env.get(SWITCH, "")).strip().lower() in {"1", "on", "true", "yes"}


SWITCH_FILE = "scenario/game_page.switch"


def available_ids(root) -> dict:
    """{sport: [game id, ...]} for every game that has a row on the saved board file, i.e. every game whose page will answer (a link shows only for these, so nobody lands on a 404).
    Reads only the writer's saved files; nothing is computed."""
    import json
    from pathlib import Path
    out = {}
    for sp in SPORTS:
        try:
            d = json.loads((Path(root) / "scenario" / ("slate_board_%s.json" % sp)).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        ids = [str(g.get("id")) for g in (d.get("games") or []) if isinstance(g, dict) and g.get("id")]
        if ids:
            out[sp] = ids
    return out


def _team_key(sport: str, value: Any) -> str:
    from syndicate.features.shared import team_aliases as TA

    try:
        canon = TA.canonical_team(sport, value)
    except Exception:  # noqa: BLE001  a lookup never breaks a link
        canon = None
    return TA.normalize(canon or value)


def _same_team(sport: str, a: Any, b: Any) -> bool:
    ka, kb = _team_key(sport, a), _team_key(sport, b)
    if not ka or not kb:
        return False
    return ka == kb or kb.startswith(ka + " ") or ka.startswith(kb + " ")      # 'Florida' / 'Florida Gators'


def resolve_board_id(sport: str, away: Any, home: Any, start: Any, rows: list, window_hours: float = 4.0) -> str | None:
    """The game page's id (the ESPN id on the saved board) for a game named by a surface whose own ids are not ESPN's: sport, BOTH teams (codes, short or full names, spelled either way), and
    the start time within `window_hours` (compared as moments in time, so a late game that crosses midnight UTC still matches). Exactly one board game must fit; none or two give None (no link)."""
    from datetime import datetime

    def moment(v):
        try:
            return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
        except (TypeError, ValueError):
            return None

    want = moment(start)
    found = []
    for r in rows or []:
        if not isinstance(r, Mapping) or not r.get("id"):
            continue
        if not (_same_team(sport, away, r.get("away")) and _same_team(sport, home, r.get("home"))):
            continue
        got = moment(r.get("start"))
        if want is not None and got is not None and abs(want - got) > window_hours * 3600:
            continue
        found.append(str(r["id"]))
    return found[0] if len(found) == 1 else None


def board_rows(root, sport: str) -> list:
    import json
    from pathlib import Path

    try:
        d = json.loads((Path(root) / "scenario" / ("slate_board_%s.json" % sport)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [g for g in (d.get("games") or []) if isinstance(g, dict)]


def switched_on(root: Any = None, environ: Mapping[str, str] | None = None) -> bool:
    """On when the env switch says so OR the switch FILE `<data root>/scenario/game_page.switch` holds `on`. The file needs no restart (a web reload cannot add an env key, and the
    data root is the one place every web worker already reads live), so turning the page on or off is one file write; absent = off."""
    if enabled(environ):
        return True
    try:
        return (Path(str(root)) / SWITCH_FILE).read_text(encoding="utf-8").strip().lower() in {"1", "on", "true", "yes"} if root is not None else False
    except OSError:
        return False


def _norm(name: Any) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().casefold()
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", s).split())


def fmt_line(x: Any, *, signed: bool = True) -> str:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return "-"
    txt = f"{abs(v):g}"
    if not signed:
        return txt
    return ("+" if v > 0 else "-" if v < 0 else "") + txt if v != 0 else "PK"


def fmt_price(p: Any) -> str:
    try:
        v = int(round(float(p)))
    except (TypeError, ValueError):
        return ""
    return f"+{v}" if v > 0 else str(v)


def age_text(seconds: Any) -> str:
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return "no look yet"
    if s < 90:
        return f"{int(s)}s"
    if s < 5400:
        return f"{int(s // 60)}m"
    return f"{s / 3600:.1f}h" if s < 172800 else f"{int(s // 86400)}d"


# ---------------------------------------------------------------- lines
def _team_words(game: Mapping[str, Any]) -> tuple[str, str]:
    return str(game.get("away") or "Away"), str(game.get("home") or "Home")


_SPORT: ContextVar[str] = ContextVar("game_page_sport", default="")
COLLEGE = ("ncaaf", "ncaab", "wncaab")


_MASCOT_MODIFIERS = {"fighting", "fightin", "golden", "blue", "red", "green", "mean", "yellow", "scarlet", "crimson", "purple", "black", "wild", "sun", "tar", "nittany", "thundering", "ragin", "runnin", "horned", "demon", "rainbow", "lady", "orange", "mountain", "flying", "running", "screaming", "delta"}


def _abbr(team: str, sport: str | None = None) -> str:
    """Short name inside one game: the nickname for pro teams (Spurs, Bengals), the school for college ("Nebraska", "Michigan State": the last word is the mascot). The league
    code arrives with the shared identity helper."""
    words = str(team or "").split()
    if not words:
        return ""
    college = (sport or _SPORT.get()) in COLLEGE
    if not (college and len(words) > 1):
        return words[-1]
    words = words[:-1]      # the mascot; a one-word school stays whole, a modifier left behind ("Fighting", "Golden", "Blue") goes too
    while len(words) > 1 and words[-1].strip("'\u2019").lower() in _MASCOT_MODIFIERS:
        words = words[:-1]
    return " ".join(words)


def _price_text(p: Any) -> str:
    t = fmt_price(p)
    return f" ({t})" if t else ""


def _quote_text(key: str, r: Mapping[str, Any], away: str, home: str) -> str:
    """The row as a bettor reads it, one line per side's price, from the board file's own fields (spread: home line; total: one line; ml: both prices)."""
    if key == "spread" and r.get("home_line") is not None:
        hl = float(r["home_line"])
        h = f"{_abbr(home)} {fmt_line(hl)}{_price_text(r.get('home_price'))}"
        a = f"{_abbr(away)} {fmt_line(-hl)}{_price_text(r.get('away_price'))}"
        return f"{h} / {a}" if hl < 0 else f"{a} / {h}"
    if key == "total" and r.get("line") is not None:
        return f"{float(r['line']):g} (O {fmt_price(r.get('over')) or '-'} / U {fmt_price(r.get('under')) or '-'})"
    if key == "ml" and (r.get("home") is not None or r.get("away") is not None):
        a, h = f"{_abbr(away)} {fmt_price(r.get('away')) or '-'}", f"{_abbr(home)} {fmt_price(r.get('home')) or '-'}"
        return f"{h} / {a}" if (r.get("home") or 0) < (r.get("away") or 0) else f"{a} / {h}"
    return ""


def _quote(key: str, r: Mapping[str, Any] | None, away: str, home: str) -> dict[str, Any] | None:
    if not r:
        return None
    line = r.get("home_line") if key == "spread" else r.get("line") if key == "total" else None
    return {"book": r.get("book_name") or r.get("book"), "line": line, "text": _quote_text(key, r, away, home), "age_s": r.get("seen_age_s"),
            "age": age_text(r.get("seen_age_s")), "stale": bool(r.get("stale")), "is_board_only": str(r.get("book")).lower() == "board"}


def lines_table(game: Mapping[str, Any]) -> list[dict[str, Any]]:
    """One row per market: Fanatics' quote (or why there is none), another book clearly NAMED, each with the age of our last look. `spread.line` is the HOME line."""
    away, home = _team_words(game)
    out = []
    for key in ("spread", "total", "ml"):
        view = (game.get("lines") or {}).get(key) or {}
        rows = view.get("all") or [r for r in (view.get("fanatics"), view.get("other")) if r]
        fan = next((r for r in rows if str(r.get("book")).lower() == "fanatics"), None)
        other = next((r for r in rows if str(r.get("book")).lower() != "fanatics"), None)
        out.append({"market": key, "label": MARKET_LABEL[key], "fanatics": _quote(key, fan, away, home), "other": _quote(key, other, away, home),
                    "why_not": None if fan else "No Fanatics quote yet" if other else "No line saved for this game yet"})
    return out


# ---------------------------------------------------------------- our numbers
def chip_projection(chip: Mapping[str, Any]) -> dict[str, Any]:
    """OUR live number from the rail's own game chip (`intervals.final` of a live re-sim chip, the same source as the rail's 'Proj final ...' line), in the shape `our_numbers` reads, with the
    chip's own time and its wording (`chip_proj_line.proj_line`). {} when the chip has no projection."""
    from syndicate.features.shared.chip_proj_line import proj_line

    iv = (chip or {}).get("intervals") or {}
    fin = iv.get("final") or {}
    if fin.get("home_margin") is None and fin.get("total") is None:
        return {}
    out: dict[str, Any] = {"spreads": {"projected": fin.get("home_margin")}, "totals": {"projected": fin.get("total")},
                           "h2h": {"projected": fin.get("home_margin"), "model_prob_over": fin.get("home_win_prob"), "model_prob_draw": fin.get("draw_prob"), "model_prob_away": fin.get("away_win_prob")}}
    out["_live"] = iv.get("source") == "live_resim"
    out["_sim_ran"] = iv.get("as_of")
    out["_wording"] = proj_line(chip)
    return out


def match_chip(chips: Any, page: Mapping[str, Any]) -> dict[str, Any] | None:
    """The rail chip for this game: by ESPN id (`game_key`), else (college chips are keyed like '16_Florida_Nebraska') by BOTH team names, the chip's short name being the start of
    ESPN's full one ('Florida' / 'Florida Gators')."""
    def same(short: Any, full: Any) -> bool:
        a, b = str(short or "").strip().lower(), str(full or "").strip().lower()
        return bool(a) and (b == a or b.startswith(a + " "))

    for c in chips or []:
        if str(c.get("game_key")) == str(page.get("id")):
            return dict(c)
    for c in chips or []:
        if same((c.get("away") or {}).get("name"), page.get("away")) and same((c.get("home") or {}).get("name"), page.get("home")):
            return dict(c)
    return None


def shared_projection(sport: str, home: Any, away: Any, commence: Any, slate_date: str) -> dict[str, dict[str, Any]]:
    """OUR projection from the SAME loaders the rail chips and the NBA page read (`nba_game_projections`, `nfl_game_projections`), never a second derivation.
    Returns {"h2h": {projected (home margin), model_prob_over (home win)}, "spreads": {...}, "totals": {projected}} or {} (the page then says why).
    Sports without a shared loader wired here return {} (withheld, not guessed)."""
    try:
        if sport == "nba":
            from syndicate.features.shared.game_chip_intervals import _segment_means
            from syndicate.features.shared.nba_game_projections import load_nba_game_projections

            entry = load_nba_game_projections(slate_date).lookup(home, away, commence)
            dist = getattr(entry, "dist", None) if entry is not None else None
            if not isinstance(dist, dict) or not isinstance(dist.get("segments"), dict):
                return {}
            total, margin = _segment_means(dist["segments"].get("full"))
            if total is None or margin is None:
                return {}
            win = getattr(entry, "p_home_win", None)
            ran = _file_time(getattr(entry, "smart_sim_path", ""))
        elif sport == "nfl":
            from syndicate.features.shared.nfl_game_projections import load_nfl_game_projections

            from datetime import date as _d

            from syndicate.features.shared.football_season import football_season

            # the loader takes its season from the YEAR of the date it is given, and January's games belong to the season that began in the autumn (PR 664): hand it that season's year
            try:
                season_date = f"{football_season(_d.fromisoformat(str(slate_date)[:10]))}-{str(slate_date)[5:10]}"
            except ValueError:
                season_date = slate_date
            entry = load_nfl_game_projections(season_date).lookup(commence, home, away)
            if not entry or entry.get("margin_mean") is None or entry.get("total_mean") is None:
                return {}
            total, margin, win = float(entry["total_mean"]), float(entry["margin_mean"]), entry.get("home_win_rate")
        else:
            return {}
    except Exception as exc:  # noqa: BLE001 -- an extra: the page serves without it
        print(f"GAME_PAGE_PROJECTION_FAILED {sport} {type(exc).__name__}: {exc}"[:200], flush=True)
        return {}
    out = {"h2h": {"projected": margin, "model_prob_over": win}, "spreads": {"projected": margin}, "totals": {"projected": total}}
    if sport == "nba" and ran:
        out["_sim_ran"] = ran
    return out


def _file_time(path: Any) -> str | None:
    """When the sim file was last written (ISO UTC), or None. The sim re-runs when the line moves, so this is the run the numbers come from."""
    try:
        return datetime.fromtimestamp(Path(str(path)).stat().st_mtime, tz=__import__("datetime").timezone.utc).isoformat(timespec="seconds") if path else None
    except OSError:
        return None


# Typical spread of the final margin in each sport (points, or goals), used ONLY to check that a win chance and a projected margin describe the same game. Never shown, never used for a price.
MARGIN_SD = {"nba": 12.0, "ncaab": 11.0, "wncaab": 11.0, "nfl": 13.5, "ncaaf": 16.0, "nhl": 2.3, "soccer": 1.7}
WIN_AGREE_TOLERANCE = 0.2


def win_agrees(sport: str | None, margin: float, p_home: float, p_draw: float | None = None, p_away: float | None = None) -> bool:
    """True when a win chance and the projected HOME margin tell the same story. Two-way sports: P(home) must be within 0.2 of the normal curve at that margin. Soccer needs all three
    chances (win, draw, loss, adding to 100% within 3 points) and the home-minus-away gap must be within 0.2 of the curve's. A disagreement means something upstream is wrong, so the
    page shows no win chance rather than a number that contradicts the score."""
    import math

    sd = MARGIN_SD.get(str(sport or ""), 12.0)
    phi = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
    if sport == "soccer":
        if p_draw is None or p_away is None or abs(p_home + p_draw + p_away - 1) > 0.03:
            return False
        return abs((p_home - p_away) - (2 * phi(margin / sd) - 1)) <= WIN_AGREE_TOLERANCE
    return abs(p_home - phi(margin / sd)) <= WIN_AGREE_TOLERANCE


def our_numbers(game: Mapping[str, Any], projections: Mapping[str, Mapping[str, Any]] | None, sport: str | None = None) -> dict[str, Any]:
    """Our line from the sim's own projection, or None with the reason. `projections` is {market: {"projected", "model_prob_over"}} with `projected` the HOME margin
    for spreads and moneylines and the total for totals (the board file's own convention). Never a bookmaker's number."""
    p = dict(projections or {})
    ran = p.pop("_sim_ran", None)
    live = bool(p.pop("_live", False))
    wording = p.pop("_wording", None)
    out: dict[str, Any] = {"available": bool(p), "why": None if p else "No sim projection for this game yet", "sim_ran": ran, "live": live, "wording": wording,
                           "sim_ran_label": (f"{'live re-sim as of' if live else 'sim last ran'} {start_label(ran).split(' ', 3)[-1]}") if ran else None}
    away, home = game.get("away") or "Away", game.get("home") or "Home"
    sp = p.get("spreads") or p.get("h2h")
    if sp and sp.get("projected") is not None:
        m = float(sp["projected"])
        fav, dog = (home, away) if m > 0 else (away, home)
        out["spread"] = {"team": fav if m else "Pick'em", "short": _abbr(fav) if m else "Pick'em", "home_margin": m, "margin": round(abs(m), 1), "text": f"{_abbr(fav)} -{abs(m):.1f}" if m else "Pick'em"}
    ml = p.get("h2h")
    if ml and ml.get("model_prob_over") is not None and sp and sp.get("projected") is not None:
        ph = float(ml["model_prob_over"])
        pd_ = None if ml.get("model_prob_draw") is None else float(ml["model_prob_draw"])
        pa_ = None if ml.get("model_prob_away") is None else float(ml["model_prob_away"])
        if not win_agrees(sport, float(sp["projected"]), ph, pd_, pa_):
            out["ml_withheld"] = "our win chance does not match our projected score, so none is shown"
        elif sport == "soccer":
            parts = sorted([(ph, _abbr(home)), (pd_, "Draw"), (pa_, _abbr(away))], key=lambda x: -x[0])
            out["ml"] = {"team": home, "short": parts[0][1], "prob": round(parts[0][0], 3), "big": f"{parts[0][1]} {round(parts[0][0] * 100)}%",
                         "sub": " · ".join(f"{n} {round(v * 100)}%" for v, n in parts[1:]), "text": " · ".join(f"{n} {round(v * 100)}%" for v, n in parts), "three": True}
        else:
            win = (home, ph) if ph >= 0.5 else (away, 1 - ph)
            out["ml"] = {"team": win[0], "short": _abbr(win[0]), "prob": round(win[1], 3), "big": f"{round(win[1] * 100)}%", "sub": _abbr(win[0]),
                         "text": f"{_abbr(win[0])} {round(win[1] * 100)}%"}
    tot = p.get("totals")
    if tot and tot.get("projected") is not None:
        out["total"] = {"value": round(float(tot["projected"]), 1), "text": f"{float(tot['projected']):.1f}"}
    if out.get("spread") and out.get("total"):
        m = float(sp["projected"])            # home margin; the same two numbers as the tiles, so the score below cannot disagree with them
        t = float(tot["projected"])
        h_, a_ = (t + m) / 2, (t - m) / 2
        one = round(h_) == round(a_)         # a tie once rounded would sit beside "by 0.5": show one decimal so the two agree
        out["final"] = {"home": round(h_, 1) if one else round(h_), "away": round(a_, 1) if one else round(a_), "home_name": _abbr(home), "away_name": _abbr(away)}
    return out


BIG_GAP_POINTS = {"nba": 7.0, "ncaab": 7.0, "wncaab": 7.0}


def big_gap_note(sport: str, ours: Mapping[str, Any], table: list[dict[str, Any]]) -> str | None:
    """A warning under the tiles when our number sits far from Fanatics' (7+ points in basketball; football has its own from the football card). It says what the gap is and that a gap alone is
    not a reason to bet; it claims no record, since none is measured for live lines by situation yet."""
    lim = BIG_GAP_POINTS.get(sport)
    if lim is None or not ours.get("available"):
        return None
    fan = {r["market"]: r["fanatics"] for r in table}
    bits = []
    sp, q = ours.get("spread"), fan.get("spread")
    if sp and q and q.get("line") is not None:
        d = abs(float(sp["home_margin"]) + float(q["line"]))
        if d >= lim:
            bits.append(f"our margin is {d:.1f} points from Fanatics'")
    tt, q = ours.get("total"), fan.get("total")
    if tt and q and q.get("line") is not None:
        d = abs(float(tt["value"]) - float(q["line"]))
        if d >= lim:
            bits.append(f"our total is {d:.1f} points from Fanatics'")
    if not bits:
        return None
    return "A big gap: " + " and ".join(bits) + ". A gap alone is not a reason to bet: the book may know something we do not (an injury, a lineup, a hot hand), and we have no live record by situation yet."


def hero_tiles(game: Mapping[str, Any], ours: Mapping[str, Any], table: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Our number as the page's hero for a game before it starts: the projected final, then margin / total / win chance, each beside Fanatics' line and the gap when there is one.
    Built from the same `ours` the lines table uses, so the two cannot disagree. None when we have no number (the page then shows nothing in its place)."""
    if game.get("status") != "pre" or not ours.get("available") or not (ours.get("spread") or ours.get("total") or ours.get("ml")):
        return None
    fan = {r["market"]: r["fanatics"] for r in table}
    home = _abbr(game.get("home") or "")
    tiles: list[dict[str, Any]] = []
    sp = ours.get("spread")
    if sp:
        q = fan.get("spread")
        gap = None
        if q and q.get("line") is not None:
            d = float(sp["home_margin"]) + float(q["line"])
            gap = None if abs(d) < 0.05 else f"we are {abs(d):.1f} points {'higher' if d > 0 else 'lower'} on {home}"
        tiles.append({"h": "Margin", "big": f"{sp['short']} by {sp['margin']:.1f}" if sp.get("margin") else "Even", "book": q["text"] if q else None, "age": q["age"] if q else None, "stale": bool(q and q["stale"]), "gap": gap})
    tt = ours.get("total")
    if tt:
        q = fan.get("total")
        gap = None
        if q and q.get("line") is not None:
            d = float(tt["value"]) - float(q["line"])
            gap = "we match the book" if abs(d) < 0.05 else f"we are {abs(d):.1f} points {'higher' if d > 0 else 'lower'}"
        tiles.append({"h": "Total", "big": tt["text"], "book": q["text"] if q else None, "age": q["age"] if q else None, "stale": bool(q and q["stale"]), "gap": gap})
    ml = ours.get("ml")
    if ml:
        tiles.append({"h": "Win chance", "big": ml["big"], "sub": ml["sub"], "book": None, "age": None, "stale": False, "gap": None})
    f = ours.get("final")
    return {"score": f"{f['away_name']} {f['away']:g}, {f['home_name']} {f['home']:g}" if f else None, "tiles": tiles, "label": ours.get("sim_ran_label")}


def read_cards(game: Mapping[str, Any], ours: Mapping[str, Any], table: list[dict[str, Any]]) -> list[dict[str, str]]:
    """ONE card for the verdict: the stage word from the registry's four ('Place this bet', 'Opportunity', 'Watch', 'No pick') and the plain facts behind it. This version can only say
    'No pick': no game-line rule is registered for these sports."""
    fan = {r["market"]: r["fanatics"] for r in table}
    bits: list[str] = []
    live_game = game.get("status") == "live"
    s, t = (ours.get("spread"), ours.get("total")) if (not live_game or ours.get("live")) else (None, None)   # never a pregame number against a live line
    if s and fan.get("spread") and fan["spread"].get("line") is not None:
        bits.append(f"Our margin {s['text']}, Fanatics {_fanatics_spread(fan['spread'], game)}.")
    if t and fan.get("total") and fan["total"].get("line") is not None:
        bits.append(f"Our total {t['value']:.1f}, Fanatics {float(fan['total']['line']):g}.")
    if not bits:
        return []
    bits.append("A gap alone is not a reason to bet.")
    return [{"head": "No pick on the game lines", "body": " ".join(bits), "stage": "No pick"}]


def sport_reasons(root: str | Path, slate_date: str, game: Mapping[str, Any], table: list[dict[str, Any]]) -> dict[str, Any]:
    """The decision engine's own sport reasons (`nba_reasons.reason_for`, PR 624; college and NHL next), so this page, the board and The Syndicate say the same thing. Asked for each
    market side at Fanatics' line. {"real": [text], "context": [text], "available": bool}: `available` False when that module is not in this build (PR 624 unmerged) or the sport has none."""
    out: dict[str, Any] = {"available": False, "real": [], "context": []}
    if game.get("league_slug") != "nba" or game.get("status") != "pre":
        return out
    try:
        from syndicate.features.shared import nba_reasons as nr
    except ImportError:
        return out
    try:
        ctx = nr.Context(root, slate_date)
        fan = {r["market"]: r["fanatics"] for r in table}
        asks = []
        if (fan.get("total") or {}).get("line") is not None:
            asks += [("totals", "over", float(fan["total"]["line"])), ("totals", "under", float(fan["total"]["line"]))]
        if (fan.get("spread") or {}).get("line") is not None:
            hl = float(fan["spread"]["line"])
            asks += [("spreads", "home", hl), ("spreads", "away", -hl)]
        asks.append(("h2h", "home", None))
        asks.append(("h2h", "away", None))
        seen: set[str] = set()
        for market, side, line in asks:
            r = nr.reason_for(ctx, {"sport": "nba", "ht": game.get("home"), "at": game.get("away"), "market": market, "side": side, "line": line, "phase": "pregame"})
            if not r:
                continue
            out["available"] = True
            for f in r.get("for") or []:
                if f["text"] not in seen:
                    seen.add(f["text"])
                    out["real"].append(f["text"])
            for f in r.get("context") or []:
                if f["text"] not in seen:
                    seen.add(f["text"])
                    out["context"].append(f["text"])
    except Exception as exc:  # noqa: BLE001 -- an extra
        print(f"GAME_PAGE_REASONS_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
    return out


def reason_line(read: Mapping[str, Any] | None) -> str | None:
    """The first sentence of the read, a reason a fan would say, from the read file's own ratings (per 100 trips): net rating for each side, with points for and against.
    None without ratings. League ranks are not in the file, so none are shown."""
    if not read:
        return None
    try:
        a, h = read["away"], read["home"]
        an, hn = a["off_rtg"] - a["def_rtg"], h["off_rtg"] - h["def_rtg"]
        aname = _read_name(read, "away")
        hname = _read_name(read, "home")
    except (KeyError, TypeError):
        return None

    def side(name: str, t: Mapping[str, Any], net: float) -> str:
        verb = "outscore teams by" if net >= 0 else "are outscored by"
        return f"the {name} {verb} {abs(net):.1f} per 100 trips ({t['off_rtg']:.1f} scored, {t['def_rtg']:.1f} allowed)"

    return f"On the season, {side(aname, a, an)}; {side(hname, h, hn)}."


def _read_name(read: Mapping[str, Any], side: str) -> str:
    import re as _re

    for sent in read.get("sentences") or []:
        hit = _re.search(r"Pace [\d.]+ \(([^)]+)\) vs [\d.]+ \(([^)]+)\)", sent)
        if hit:
            return _abbr(hit.group(1 if side == "away" else 2), "nba")
    return (read.get(side) or {}).get("code") or side


# ---------------------------------------------------------------- game state words
def _fanatics_spread(q: Mapping[str, Any], game: Mapping[str, Any]) -> str:
    hl = float(q["line"])
    return f"{_abbr(game.get('home'))} {fmt_line(hl)}" if hl < 0 else f"{_abbr(game.get('away'))} {fmt_line(-hl)}"


def updated_label(iso: Any, now: float) -> str:
    """'checked 3 minutes ago (12:05 PM CT)' for the board file's write time."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return "at an unknown time"
    mins = max(0, int((now - dt.timestamp()) // 60))
    ago = "just now" if mins < 1 else f"{mins} minute{'s' if mins != 1 else ''} ago" if mins < 90 else f"{mins // 60} hours ago"
    return f"{ago} ({start_label(iso).split(' ', 3)[-1]})"


def clock_words(game: Mapping[str, Any]) -> str:
    st = game.get("status")
    if st == "final":
        return game.get("detail") or "Final"
    if st == "live":
        return game.get("detail") or "Live"
    return ""


def start_label(iso: Any) -> str:
    """'Thu, Dec 31 12:10 PM CT' (Central, DST-aware by the app's own helper when present)."""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return ""
    try:
        from zoneinfo import ZoneInfo
        dt = dt.astimezone(ZoneInfo("America/Chicago"))
    except Exception:  # noqa: BLE001
        dt = dt - timedelta(hours=6)
    return dt.strftime("%a, %b %d %I:%M %p CT").replace(" 0", " ")


# ---------------------------------------------------------------- next drive / next possessions
def _mins_left(game: Mapping[str, Any], periods: int, period_min: float) -> float | None:
    try:
        p = int(game.get("period"))
        mm, ss = str(game.get("clock") or "0:00").split(":")[-2:]
        return max(0, periods - p) * period_min + int(float(mm)) + int(float(ss)) / 60
    except (TypeError, ValueError):
        return None


@lru_cache(maxsize=1)
def _drive_table() -> dict[str, Any]:
    import json

    return json.loads((Path(__file__).with_name("football_drive_base_rates.json")).read_text(encoding="utf-8"))


def drive_base_rate(down: Any, distance: Any, yards_to_endzone: Any) -> dict[str, Any] | None:
    """The NFL drive row for this down and field position (past NFL regular-season drives, 2023-2025; see the file's `source` and `rules`). None when the situation is incomplete."""
    try:
        d, yte = int(down), int(yards_to_endzone)
    except (TypeError, ValueError):
        return None
    if d not in (1, 2, 3, 4) or not 1 <= yte <= 99:
        return None
    name = {1: "1st", 2: "2nd", 4: "4th"}.get(d)
    if d == 3:
        try:
            name = "3rd short" if int(distance) <= 3 else "3rd long"
        except (TypeError, ValueError):
            return None
    rows = [r for r in _drive_table()["rows"] if r["down"] == name]
    for r in rows:
        lo, _, hi = str(r["yards_to_end_zone"]).partition("-")
        if int(lo) <= yte <= int(hi):
            return r
    return None


def _mmss(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def drive_facts(sport: str, game: Mapping[str, Any], sit: Mapping[str, Any], poss: str | None, away: str, home: str, a: int, h: int, total: float | None) -> list[str]:
    """Base-rate sentences for the next drive: what past NFL drives from this spot did, and what each result does to the score and the total. Past cases only, never a forecast."""
    row = drive_base_rate(sit.get("down"), sit.get("distance"), sit.get("yards_to_endzone"))
    if not row:
        return []
    clock = _clock_s(game.get("clock"))
    try:
        period = int(game.get("period"))
    except (TypeError, ValueError):
        period = None
    if clock is not None and period:
        left_half = clock + (900 if period in (1, 3) else 0) if period <= 4 else clock
        if left_half < row["avg_seconds_used"] + 15:
            return [f"Too little time left in the half for a normal drive here (past drives from this spot used about {_mmss(row['avg_seconds_used'])}), so the rates are not shown."]
    pct = lambda x: f"{round(x * 100)}%"  # noqa: E731
    label = "These drive odds use NFL rates. " if sport == "ncaaf" else ""
    out = [f"{label}From this spot, past NFL drives ended in a touchdown {pct(row['touchdown'])} of the time, a field goal {pct(row['field_goal'])} and no points {pct(row['no_points'])} "
           f"({row['cases']:,} past drives, about {_mmss(row['avg_seconds_used'])} of game time)."]
    if poss:
        for pts, word, share in ((7, "touchdown", row["touchdown"]), (3, "field goal", row["field_goal"])):
            na, nh = (a + pts, h) if _norm(poss) in _norm(away) else (a, h + pts)
            tail = f" and the game total to {na + nh}" + (f" (line {total:g})" if total is not None else "") if True else ""
            out.append(f"A {word} makes it {_abbr(away, sport)} {na}, {_abbr(home, sport)} {nh}{tail}.")
    return out


def next_drive(sport: str, game: Mapping[str, Any], lines: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """One possession (or a few) ahead, in each sport's own terms. DESCRIPTIVE: current facts, what the next scoring event would do to the score and to the total/spread
    we are looking at, never a forecast of the possession. `lines` = {"total": float|None, "spread_home": float|None} from Fanatics' current line."""
    if game.get("status") != "live":
        return {"available": False, "why": "Shows once the game is live." if game.get("status") == "pre" else "The game is over."}
    a, h = game.get("away_pts") or 0, game.get("home_pts") or 0
    away, home = _abbr(game.get("away") or "Away", sport), _abbr(game.get("home") or "Home", sport)
    lines = lines or {}
    facts: list[str] = []
    out: dict[str, Any] = {"available": True, "label": "Description of the game right now, not a prediction", "sport": sport}
    total = lines.get("total")
    pts = a + h
    sit = game.get("situation") or {}
    if sport in ("nfl", "ncaaf"):
        poss = _abbr(sit.get("possession_team") or "", sport) or None
        dd = sit.get("down_distance") or sit.get("short_down_distance")
        head = f"{poss} ball" if poss else "Possession not in the feed"
        if dd:
            head += f" · {dd}"
        out["head"] = head
        if sit.get("is_red_zone"):
            facts.append("Inside the red zone: this drive is likely to end in points of some kind or a turnover.")
        base = drive_facts(sport, game, sit, poss, away, home, a, h, total)
        facts += base or [f"A touchdown (7) would make it {_score_after(away, home, a, h, poss, 7)}; a field goal (3) {_score_after(away, home, a, h, poss, 3)}."]
        if total is not None:
            facts.append(f"The game has {pts} points; it needs {max(0.0, total - pts):g} more to reach the {total:g} line." if total > pts else f"The game has {pts} points, already past the {total:g} line.")
        ml = _mins_left(game, 4, 15)
        if ml is not None:
            facts.append(f"About {ml:.0f} game minutes left; each team usually gets a handful of drives in that time.")
    elif sport in ("ncaab", "wncaab"):
        ml = _mins_left(game, 2, 20) if sport == "ncaab" else _mins_left(game, 4, 10)
        out["head"] = f"Next few possessions · {game.get('detail') or ''}".strip(" ·")
        pace = game.get("pace")
        if ml is not None and pace:
            facts.append(f"About {ml * pace['game'] / 40:.0f} possessions left for each team: our ratings have {away} at {pace['away']:g} and {home} at {pace['home']:g} possessions per 40 minutes (league average {pace['league']:g}), so we expect about {pace['game']:g} in this game.")
        elif ml is not None:
            facts.append(f"About {ml * COLLEGE_BASKETBALL_POSS_PER_TEAM_MIN:.0f} possessions left for each team (about 68 per 40 minutes; a league average, not this game's pace: no team pace for it yet).")
        facts.append(f"Margin now: {away if a > h else home} by {abs(a - h)}." if a != h else "Tied.")
        if total is not None:
            facts.append(f"The game has {pts} points; the total line is {total:g}.")
            if ml is not None and 0 < ml < 40:
                played = 40 - ml
                facts.append(f"Pace so far: {pts / played:.2f} points a minute. To reach {total:g} the rest of the game needs {max(0.0, total - pts) / ml:.2f} a minute "
                             f"({'faster' if (total - pts) / ml > pts / played else 'slower'} than so far). Arithmetic on the clock, not a forecast.")
    elif sport == "nba":
        ml = _mins_left(game, 4, 12)
        out["head"] = f"Next few possessions · {game.get('detail') or ''}".strip(" ·")
        if ml is not None:
            poss = ml * BASKETBALL_POSS_PER_TEAM_MIN
            facts.append(f"About {poss:.0f} possessions left for each team (league pace of 100 per 48 minutes; assumption, not this game's pace).")
        facts.append(f"Margin now: {away if a > h else home} by {abs(a - h)}." if a != h else "Tied.")
        if total is not None:
            facts.append(f"The game has {pts} points; the total line is {total:g}.")
            if ml is not None and 0 < ml < 48:
                played = 48 - ml
                facts.append(f"Pace so far: {pts / played:.2f} points a minute. To reach {total:g} the rest of the game needs {max(0.0, total - pts) / ml:.2f} a minute "
                             f"({'faster' if (total - pts) / ml > pts / played else 'slower'} than so far). Arithmetic on the clock, not a forecast.")
    elif sport == "nhl":
        out["head"] = f"Next shifts · {game.get('detail') or ''}".strip(" ·")
        pen = (game.get("momentum") or {}).get("last_penalty")
        if pen:
            facts.append(f"A penalty was called: {pen}. A power play is a scoring chance, usually under a 20-25 percent goal rate in the two minutes.")
        else:
            facts.append("No penalty called in the recent plays we have.")
        facts.append(f"{away} {a}, {home} {h}." + (f" Total line {total:g}, {pts} goals so far." if total is not None else ""))
    else:
        out["head"] = game.get("detail") or "Live"
        facts.append(f"{away} {a}, {home} {h}.")
    out["facts"] = facts
    return out


def _score_after(away: str, home: str, a: int, h: int, poss: str | None, pts: int) -> str:
    if poss and _norm(poss) in _norm(away):
        return f"{away} {a + pts}, {home} {h}"
    if poss and _norm(poss) in _norm(home):
        return f"{away} {a}, {home} {h + pts}"
    return f"{pts} more for the team with the ball"


# ---------------------------------------------------------------- momentum
def momentum(plays: list[Mapping[str, Any]] | None, away: str, home: str, sport: str = "", game_status: str = "pre") -> dict[str, Any]:
    """One simple view for every sport, from play-by-play: the scoring run now, the last few scores, and the margin after each score. A DESCRIPTION of the game so far.
    Not a prediction until a test shows it predicts something (none has been run). `plays`: oldest first, each {"away", "home", "scoring": bool, "team": "away"|"home"|None, "text", "clock"}."""
    if not plays:
        return {"available": False, "why": "Play-by-play appears once the game starts." if (game_status or "pre") == "pre" else "Play-by-play has not reached this page yet."}
    # A score is a CHANGE in the running score, not the feed's scoring flag: ESPN's score fields can lag the flagged play by a play or more (a free throw flagged with the old score), so the flag
    # only supplies the text and clock of the score that the next change belongs to.
    scores: list[dict[str, Any]] = []
    deltas = []
    prev: tuple[int, int] | None = None
    pending: Mapping[str, Any] | None = None
    for p in plays:
        a, h = int(p.get("away") or 0), int(p.get("home") or 0)
        if p.get("scoring"):
            pending = p
        if prev is not None and (a, h) != prev and a >= prev[0] and h >= prev[1]:     # a score that goes DOWN is the feed correcting itself (seen in a real summary): no score, just the new baseline
            deltas.append(("away", a - prev[0]) if a > prev[0] else ("home", h - prev[1]))
            scores.append({**(pending or p), "away": a, "home": h})
            pending = None
        prev = (a, h)
    if not scores:
        last = plays[-1]
        quiet = int(last.get("away") or 0) + int(last.get("home") or 0) == 0
        return {"available": True, "label": "Describes the game so far; not a prediction", "run": None, "recent": [], "margins": [],
                "head": "No scoring yet." if quiet else f"No scoring in the last {len(plays)} plays we have."}
    margins = [int(p.get("home") or 0) - int(p.get("away") or 0) for p in scores]
    run_team, run_pts = None, 0
    run_n = 0
    for team, d in reversed(deltas):
        if run_team in (None, team):
            run_team, run_pts, run_n = team, run_pts + d, run_n + 1
        else:
            break
    name = {"away": _abbr(away, sport), "home": _abbr(home, sport)}
    recent = [{"team": name[t], "pts": d, "text": p.get("text"), "clock": p.get("clock"), "when": f"{period_label(sport, p.get('period'))} {p.get('clock') or ''}".strip()}
              for (t, d), p in zip(deltas[-5:], scores[-5:])]
    took = _run_took(scores[-run_n:]) if run_team and run_n else None
    head = (f"{name[run_team]} {'has' if sport in COLLEGE else 'have'} scored the last {run_pts} points{(' in ' + took) if took else ''}." if run_team and run_pts >= 1 else "No run.")
    pen = next((p.get("text") for p in reversed(plays[-8:]) if "penalty" in str(p.get("type") or p.get("text") or "").lower()), None)
    return {"available": True, "label": "Describes the game so far; not a prediction", "head": head, "run": {"team": name.get(run_team), "points": run_pts, "took": took},
            "recent": recent, "margins": margins[-24:], "last_penalty": pen}


def period_label(sport: str, n: Any) -> str:
    """Q1..Q4 then OT (football, basketball); P1..P3 then OT (hockey); '' when the feed has no period."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if sport == "ncaab":
        return f"H{n}" if n <= 2 else "OT" if n == 3 else f"{n - 2}OT"
    reg, letter = (3, "P") if sport == "nhl" else (4, "Q")
    return f"{letter}{n}" if n <= reg else "OT" if n == reg + 1 else f"{n - reg}OT"


def _clock_s(text: Any) -> int | None:
    hit = re.search(r"(\d+):(\d{2})(?:\.\d+)?\s*$", str(text or ""))
    return int(hit.group(1)) * 60 + int(hit.group(2)) if hit else None


def _run_took(run_scores: list[Mapping[str, Any]]) -> str | None:
    """'3:10 of game time' for a run inside one period (the clocks count down), else 'N scores' when it crosses a period or the clock is missing."""
    if not run_scores:
        return None
    first, last = run_scores[0], run_scores[-1]
    if first.get("period") is not None and first.get("period") == last.get("period"):
        a, b = _clock_s(first.get("clock")), _clock_s(last.get("clock"))
        if a is not None and b is not None and a >= b:
            sec = a - b
            return f"{sec // 60}:{sec % 60:02d} of game time" if sec else "one play"
    n = len(run_scores)
    return f"{n} score{'s' if n != 1 else ''}"


def parse_broadcasts(comp: Mapping[str, Any]) -> list[str]:
    """TV names from an ESPN scoreboard competition: national first, then geo names, deduped. Empty when the feed has none (the page then says nothing)."""
    names: list[str] = []
    for b in comp.get("broadcasts") or []:
        names += [str(n) for n in b.get("names") or []]
    for g in comp.get("geoBroadcasts") or []:
        m = (g.get("media") or {}).get("shortName")
        if m and str((g.get("type") or {}).get("shortName") or "").lower() != "radio":
            names.append(str(m))
    seen, out = set(), []
    for n in names:
        if n and n.lower() not in seen:
            seen.add(n.lower())
            out.append(n)
    return out


def parse_standings(doc: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """{ESPN team id: {overall, streak, last10, seed, home, road, points_for, points_against}} from an ESPN standings feed (every conference and division, any depth)."""
    out: dict[str, dict[str, Any]] = {}

    def walk(node: Mapping[str, Any]) -> None:
        for e in ((node.get("standings") or {}).get("entries")) or []:
            st = {x.get("name"): x.get("displayValue") for x in e.get("stats") or []}
            out[str((e.get("team") or {}).get("id"))] = {"overall": st.get("overall"), "streak": st.get("streak"), "last10": st.get("Last Ten Games"), "seed": st.get("playoffSeed"),
                                                          "home": st.get("Home"), "road": st.get("Road"), "pf": st.get("avgPointsFor"), "pa": st.get("avgPointsAgainst"), "group": node.get("name")}
        for c in node.get("children") or []:
            walk(c)

    walk(doc)
    return out


def parse_news(doc: Mapping[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    """Headline, link and time of the league's newest ESPN articles. Headline and source only: the page links out and never reproduces the story."""
    out = []
    for a in (doc.get("articles") or [])[:limit]:
        link = (((a.get("links") or {}).get("web")) or {}).get("href")
        if a.get("headline") and link:
            cats = a.get("categories") or []
            out.append({"headline": a["headline"], "link": link, "published": a.get("published"), "team_ids": [str(c.get("teamId")) for c in cats if c.get("type") == "team" and c.get("teamId") is not None],
                        "picks": _is_picks(a, cats)})
    return out


_PICKS_WORDS = ("bet", "pick", "odds", "prop", "parlay", "fantasy", "dfs", "sportsbook", "wager", "prediction")


def _is_picks(article: Mapping[str, Any], cats: list[Mapping[str, Any]]) -> bool:
    """Betting and fantasy-pick articles are kept out of the page: another site's picks never sit beside our read."""
    text = " ".join([str(article.get("headline") or ""), str(((article.get("links") or {}).get("web") or {}).get("href") or "")] + [str(c.get("description") or "") for c in cats if c.get("type") in ("topic", "league")]).lower()
    return any(w in text for w in _PICKS_WORDS)


def pick_news(news: list[Mapping[str, Any]], home_id: Any, away_id: Any, league_title: str) -> list[dict[str, Any]]:
    """Stories tagged with either team first; with none, ONE league story labelled 'Around the <league>'. Never a betting or fantasy-picks story."""
    ok = [n for n in news or [] if not n.get("picks")]
    ids = {str(home_id), str(away_id)}
    mine = [dict(n, label=None) for n in ok if ids & set(n.get("team_ids") or [])][:3]
    if mine:
        return mine
    return [dict(ok[0], label=f"Around the {league_title}")] if ok else []


def _flat_plays(summary: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Basketball and hockey carry top-level `plays`; football carries them inside `drives` (previous drives, then the current one)."""
    if summary.get("plays"):
        return list(summary["plays"])
    drives = summary.get("drives") or {}
    out: list[Mapping[str, Any]] = []
    for d in list(drives.get("previous") or []) + ([drives["current"]] if drives.get("current") else []):
        out += list(d.get("plays") or [])
    return out


def parse_plays(summary: Mapping[str, Any], limit: int = 80) -> list[dict[str, Any]]:
    """ESPN game-summary plays trimmed to what the page needs, oldest first (checked against real NBA, NHL and football summaries, 2026-12-31)."""
    out = []
    for p in _flat_plays(summary)[-limit:]:
        out.append({"text": p.get("text"), "type": (p.get("type") or {}).get("text"), "scoring": bool(p.get("scoringPlay")), "away": p.get("awayScore"), "home": p.get("homeScore"),
                    "period": (p.get("period") or {}).get("number"), "clock": (p.get("clock") or {}).get("displayValue")})
    return out


def parse_box(summary: Mapping[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    """Team stat lines from the summary's boxscore: [{label, away, home}] in the feed's own order and words (first downs, total yards, ...)."""
    teams = {t.get("homeAway"): {x.get("label"): x.get("displayValue") for x in t.get("statistics") or []} for t in (summary.get("boxscore") or {}).get("teams") or []}
    away, home = teams.get("away") or {}, teams.get("home") or {}
    return [{"label": k, "away": away.get(k), "home": home.get(k)} for k in away if k in home and k][:limit]


def parse_situation(summary: Mapping[str, Any]) -> dict[str, Any]:
    """Football possession and down and distance from the current drive's last play (the scoreboard's situation can lack the text; the summary's header situation is null)."""
    cur = (summary.get("drives") or {}).get("current") or {}
    plays = cur.get("plays") or []
    if not plays:
        return {}
    team = cur.get("team") or {}
    end: Mapping[str, Any] = {}
    for p in reversed(plays):      # the newest play can be a timeout with no down text; take the newest one that has it
        for key in ("end", "start"):
            if (p.get(key) or {}).get("downDistanceText"):
                end = p[key]
                break
        if end:
            break
    yte = end.get("yardsToEndzone")
    return {"possession_team": team.get("displayName"), "down_distance": end.get("downDistanceText"), "is_red_zone": bool(yte is not None and yte <= 20),
            "down": end.get("down"), "distance": end.get("distance"), "yards_to_endzone": yte}


# ---------------------------------------------------------------- the question engine's pregame read (file the worker writes)
def pregame_read(root: str | Path, sport: str, home: Any, away: Any) -> dict[str, Any] | None:
    """The sport reasons for a pregame game, from `scenario/pregame_read_<sport>.json` (written by the question engine's `write_pregame_read_nba.py`; ~1.5 KB a game). This page
    shows its sentences and numbers as they are and writes none of its own. The file may hold a list or a {"games": ...} map; a block is the game's when its sentences name
    both teams. Missing file, missing game, or an unavailable block: None (the page shows nothing in that spot)."""
    import json

    try:
        doc = json.loads((Path(root) / "scenario" / f"pregame_read_{sport}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    games = doc.get("games", doc) if isinstance(doc, dict) else doc
    blocks = list(games.values()) if isinstance(games, dict) else list(games or [])
    if isinstance(doc, dict) and "sentences" in doc:
        blocks = [doc]
    h, a = _norm(home), _norm(away)
    for b in blocks:
        if not isinstance(b, dict) or not b.get("available", True):
            continue
        text = _norm(" ".join(str(x) for x in b.get("sentences") or []))
        if h and a and h in text and a in text:
            return b
    return None


_FOLD_MARKERS = ("Simulation run", "books' own number", "pulls its raw")
_REASON_FIRST = ("Ratings", "Pace", "Neither team", "back to back", "without")


def plain_times(text: str, ref_iso: Any = None) -> str:
    """'18:09 UTC' -> '12:09 PM CT' and '2026-12-30' -> 'Dec 30', so no UTC or ISO text reaches the page."""
    try:
        from zoneinfo import ZoneInfo
        ref = datetime.fromisoformat(str(ref_iso).replace("Z", "+00:00")) if ref_iso else datetime.now(ZoneInfo("UTC"))
        zone = ZoneInfo("America/Chicago")
    except Exception:  # noqa: BLE001
        return text

    def clock(m: re.Match) -> str:
        dt = ref.astimezone(ZoneInfo("UTC")).replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0).astimezone(zone)
        return dt.strftime("%I:%M %p CT").lstrip("0")

    text = re.sub(r"\b(\d{1,2}):(\d{2}) UTC\b", clock, text)
    return re.sub(r"\b(\d{4})-(\d{2})-(\d{2})\b", lambda m: datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%b %d").replace(" 0", " "), text)


def split_read(sentences: list[str], ref_iso: Any = None) -> dict[str, list[str]]:
    """Short read: team facts first (ratings, pace, rest, who is out per the sim), then our number; the 'how much of it comes from the books' text is folded under a tap."""
    # The sim's out list is ONE source: its names are not shown as out until a second source agrees.
    sentences = [plain_times(x, ref_iso) for x in sentences if "own out list" not in x]
    fold = [x for x in sentences if any(m in x for m in _FOLD_MARKERS)]
    rest = [x for x in sentences if x not in fold]
    rest.sort(key=lambda x: 0 if any(k in x for k in _REASON_FIRST[:2]) else 1 if any(k in x for k in _REASON_FIRST[2:4]) else 3 if "without" in x else 2)
    return {"lead": rest, "fold": fold}


def with_reason(sp: dict[str, list[str]], reasons: Mapping[str, Any], ratings: str | None) -> dict[str, list[str]]:
    """First lines of the read: the engine's real sport reasons when it has any; else ONE short line saying so, then the ratings as context (never presented as the reason)."""
    rest = [x for x in sp["lead"] if not x.startswith(("Ratings", "Pace "))]
    if reasons.get("real"):
        head = list(reasons["real"])
    elif reasons.get("available") or not reasons.get("real"):
        head = list(reasons.get("context") or []) + ([ratings] if ratings else [])
    return {**sp, "lead": head + rest}


def parse_roster(summary: Mapping[str, Any]) -> dict[str, list[str]]:
    """{ESPN team id: [player names]} from the summary's boxscore players (the game's own list for each team, filled before tip-off for the NBA)."""
    out: dict[str, list[str]] = {}
    for t in (summary.get("boxscore") or {}).get("players") or []:
        names = [((a.get("athlete") or {}).get("displayName")) for st in t.get("statistics") or [] for a in st.get("athletes") or []]
        out[str((t.get("team") or {}).get("id"))] = [n for n in names if n]
    return out


def players_and_ratings(read: Mapping[str, Any] | None, away: str, home: str, roster: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Ratings under the team names and each side's top players, straight from the read block."""
    if not read:
        return {"away": {}, "home": {}}
    out: dict[str, Any] = {}
    for side, name in (("away", away), ("home", home)):
        t = read.get(side) or {}
        off, de = t.get("off_rtg"), t.get("def_rtg")
        out[side] = {"rating": f"offense {off:.1f} · defense {de:.1f} per 100" if off is not None and de is not None else None,
                     "top": [{"name": p.get("name"), "text": f"{p.get('pts'):.1f} pts in {p.get('min'):.0f} min"} for p in t.get("top") or [] if p.get("pts") is not None and p.get("min") is not None
                         and (not (roster or {}).get(side) or p.get("name") in roster[side])],
                     "checked": bool((roster or {}).get(side)),
                     "back_to_back": t.get("back_to_back")}
    return out


# ---------------------------------------------------------------- assemble
def build(sport: str, eid: str, root: str | Path, *, now: float | None = None, projections: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    from syndicate.features.scenario import slate

    now = time.time() if now is None else now
    _SPORT.set(sport)
    if sport not in SPORTS:
        return {"available": False, "why": "That sport has no game page yet."}
    card = slate.board_card(sport, root, eid, now)
    if not card.get("available"):
        return {"available": False, "over_or_gone": True, "why": "This game is no longer on the board. Games leave it after they finish, so it may be over. Its final score is on the scoreboard."}
    g = card["game"]
    raw = next((x for x in (slate._board_file(root, sport).get("games") or []) if str(x.get("id")) == str(eid)), {})
    g = {**g, "league_slug": sport, "period": raw.get("period"), "clock": raw.get("clock"), "situation": raw.get("situation") or {}, "plays": raw.get("plays"), "pace": college_pace(sport, raw)}
    table = lines_table(g)
    if not projections and sport in ("nba", "nhl") and g.get("status") == "pre":      # no shared/rail projection: the board card's own file, so the page and the card agree
        try:
            from syndicate.features.scenario import pro_pregame as _PP
            n = _PP.numbers(sport, root, card["game"], now)
        except Exception:  # noqa: BLE001  a page never breaks for this
            n = None
        if n:
            projections = {"spreads": {"projected": n["margin"]}, "totals": {"projected": n["total"]}, "h2h": {"projected": n["margin"], "model_prob_over": n["win"]},
                           "_sim_ran": (__import__("datetime").datetime.fromtimestamp(n["made_at"], __import__("datetime").timezone.utc).isoformat() if n.get("made_at") else None)}
    ours = our_numbers(g, projections, sport)
    if ours.get("sim_ran"):
        try:
            ours["sim_age_s"] = max(0, int(now - datetime.fromisoformat(str(ours["sim_ran"]).replace("Z", "+00:00")).timestamp()))
        except ValueError:
            pass
    fan = {r["market"]: r["fanatics"] for r in table}
    cur = {"total": _num((fan.get("total") or {}).get("line")), "spread_home": _num((fan.get("spread") or {}).get("line"))}
    mom = momentum(raw.get("plays"), g.get("away"), g.get("home"), sport, g["status"])
    if g["status"] != "pre" and mom.get("head") == "No scoring yet." and ((g.get("away_pts") or 0) + (g.get("home_pts") or 0)) > 0:
        mom = {"available": False, "why": "Play-by-play has not reached this page yet."}   # points are on the board, so "no scoring" would be false
    box = raw.get("box") or []
    if g["status"] == "pre" or all(str(v).strip() in ("", "0", "0-0", "0.0", "None") for r in box for v in (r.get("away"), r.get("home"))):
        box = []
    g["momentum"] = mom
    pr = pregame_read(root, sport, g.get("home"), g.get("away"))
    college = None
    if sport == "ncaaf":
        from syndicate.features.shared import game_page_college as GC
        cc = GC.football_card(sport, root, card["game"], now)
        sec = {x.get("h"): x.get("lines") or [] for x in ((cc or {}).get("sections") or [])}
        _hero = GC.tiles(cc)
        _tot = next((t.get("big") for t in (_hero or {}).get("tiles") or [] if t.get("h") == "Total"), None)
        try:
            _tot = float(_tot) if _tot is not None else None
        except (TypeError, ValueError):
            _tot = None
        shape = GC.football_shape(root, eid, _abbr(g.get("home") or ""), _abbr(g.get("away") or ""), _tot)
        _old = None
        try:
            _made = __import__("datetime").datetime.fromisoformat(str((cc or {}).get("made_at") or "").replace("Z", "+00:00")).timestamp()
            _h = (now - _made) / 3600
            if _h >= 6:
                _old = "Our number was made %d hours ago, so it may be out of date. It is redone when the week's file is rewritten." % round(_h)
        except (ValueError, TypeError):
            pass
        college = {"old_note": _old, "shape": shape, "card": cc, "hero": GC.name_the_book(GC.tiles(cc), table), "measured": GC.summary(root, sport), "big_line": next((x for x in (sec.get("The gap") or []) if str(x).startswith("A big gap")), None), "why": sec.get("Why our number is what it is") or [], "books": [x for x in (sec.get("The gap") or []) if not x.startswith("Our record below")],
                   "record": [x for x in ((cc or {}).get("record_lines") or []) if str(x).strip() and len(str(x)) <= 320 and "registered rule" not in str(x) and str(x) not in GC.summary(root, sport)], "out": GC.out_list(root, g.get("home"), g.get("away")), "weather": GC.weather(root, eid)}
    avail = None
    if sport not in ("ncaab", "wncaab"):
        from syndicate.features.shared import game_page_college as GC0
        avail = GC0.availability(root, sport, card["game"], now)
    record_box = None
    record_title = "How we have done"
    if sport != "ncaaf":
        from syndicate.features.shared import game_page_college as GC
        record_box = GC.summary(root, sport) or None
        record_title = GC.record_title(root, sport)          # whichever sports the evaluation owner's file has; a sport that is not there yet shows no box
    shown = [r for r in table if r["fanatics"] or r["other"] or ours.get(r["market"])]
    return {"available": True, "odds_event": raw.get("odds_event"), "pregame_read": pr, "pace": g.get("pace"), "college": college, "gap_note": big_gap_note(sport, ours, table), "avail": avail, "record_box": record_box, "record_title": record_title, "lines_shown": shown, "hero": hero_tiles({**g, "status": g["status"]}, ours, table), "read_split": with_reason(split_read(list((pr or {}).get("sentences") or []), g.get("start")), sport_reasons(root, _slate_date(raw.get("start")), g, table), reason_line(pr)), "records": raw.get("records") or {}, "news": pick_news(raw.get("news") or [], raw.get("home_id"), raw.get("away_id"), TITLES[sport] if sport != "ncaaf" else "league"), "started_waiting": g["status"] == "pre" and _started(raw.get("start"), now), "box": box, "box_pending": g["status"] != "pre" and not box, "teams": players_and_ratings(pr, g.get("away"), g.get("home"), {"away": (raw.get("roster") or {}).get("away"), "home": (raw.get("roster") or {}).get("home")}), "sport": sport, "title": TITLES[sport], "id": str(eid), "status": g["status"], "away": g.get("away"), "home": g.get("home"), "away_short": _abbr(g.get("away")), "home_short": _abbr(g.get("home")), "away_code": ((pr or {}).get("away") or {}).get("code") or raw.get("away_abbr") or _abbr(g.get("away"))[:3].upper(),
            "home_code": ((pr or {}).get("home") or {}).get("code") or raw.get("home_abbr") or _abbr(g.get("home"))[:3].upper(),
            "away_pts": g.get("away_pts"), "home_pts": g.get("home_pts"), "start": g.get("start"), "start_label": start_label(g.get("start")), "words": clock_words(g),
            "lines": table, "has_lines": any(r["fanatics"] or r["other"] for r in table), "ours": ours, "read": read_cards(g, ours, table), "next_drive": next_drive(sport, g, cur), "next_title": {"nba": "Next possessions", "ncaab": "Next possessions", "wncaab": "Next possessions", "wnba": "Next possessions", "nhl": "Next few minutes"}.get(sport, "Next drive"), "momentum": mom,
            "tv": raw.get("tv") or [], "updated": card.get("updated"), "updated_label": updated_label(card.get("updated"), now),
            "info_pending": ["Who is out (shown only when two sources agree; none yet)", "Standings and last 5", "News"]}


def _started(start: Any, now: float) -> bool:
    try:
        return datetime.fromisoformat(str(start).replace("Z", "+00:00")).timestamp() <= now
    except ValueError:
        return False


def college_pace(sport: str, raw: Mapping[str, Any]) -> dict[str, Any] | None:
    """Each team's own tempo from the ratings table the college sim uses (`live_team_model.table_for_game`, possessions per 40 minutes), and the pace this pairing implies
    (tempo_home x tempo_away / league tempo, the sim's own formula). None when there is no table or either team is missing: the page then says the league average is an assumption."""
    if sport not in ("ncaab", "wncaab") or not raw.get("home_id") or not raw.get("away_id"):
        return None
    try:
        import datetime as _dt

        from syndicate.features.ncaab import live_team_model as LT

        day = _dt.date.fromisoformat(_slate_date(raw.get("start")))
        table = LT.table_for_game(day, dirs=LT.ratings_dirs("wncaab" if sport == "wncaab" else "ncaab"))
        home, away = table.teams.get(str(raw["home_id"])), table.teams.get(str(raw["away_id"]))
        if home is None or away is None:
            return None
        return {"home": round(home.tempo, 1), "away": round(away.tempo, 1), "league": round(table.league_tempo, 1), "game": round(home.tempo * away.tempo / table.league_tempo, 1), "as_of": str(table.as_of)}
    except Exception:  # noqa: BLE001 - a table that is missing or odd leaves the league-average wording
        return None


def _slate_date(start: Any) -> str:
    """Central calendar date of the start (the date the team files and projections are keyed by)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago")).date().isoformat()
    except Exception:  # noqa: BLE001
        from syndicate.features.shared import game_time as _gt
        return _gt.slate_today().isoformat()


def _num(x: Any) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---- one choice of OUR number for a game, used by the page route and by anything that shows the page's facts (the Ask card extras), so the two cannot disagree ----
def projections(sport: str, game: dict) -> dict:
    """OUR projection from the loaders the rail and the NBA page share (`game_page.shared_projection`); {} when there is none."""
    from syndicate.features.shared.timezone import central_today_iso

    return shared_projection(sport, game.get("home"), game.get("away"), game.get("start"), central_today_iso())


def espn_codes(chip: dict, page: dict, sport: str) -> dict:
    """For college, ESPN's team abbreviation (the page's own) wins everywhere, including inside the projection text; the chip's label (FLO) never overrides it."""
    if sport not in COLLEGE or not chip:
        return chip
    return {**chip, "away": {**(chip.get("away") or {}), "abbr": page.get("away_code")}, "home": {**(chip.get("home") or {}), "abbr": page.get("home_code")}}


def live_chip(sport: str, page: dict, live: bool = True) -> dict | None:
    """The rail's own live chip for this game (same cached scoreboard build the rail reads), with its interval projection refreshed at serve time as the scoreboard does. None when absent."""
    try:
        from syndicate.features.shared.game_chip_intervals import attach_interval_projections
        from syndicate.features.shared.game_chip_scoreboard import build_game_chips
        from syndicate.features.shared.timezone import central_today_iso

        date = central_today_iso()
        chips = build_game_chips(date, [sport])
        chip = match_chip(chips, page)
        if chip is None:
            return None
        attach_interval_projections([chip], date, live_only=live)
        return chip
    except Exception as exc:  # noqa: BLE001 -- an extra
        print(f"GAME_PAGE_CHIP_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
        return None



def build_with_numbers(sport: str, eid: str, root: str | Path, *, now: float | None = None) -> tuple[dict[str, Any], dict | None]:
    """The page dict with OUR numbers in, and the rail chip used (or None). Live: the live chip. Pregame: NBA/NFL shared loaders, then the rail's pregame chip (NHL, college, soccer).
    Exactly what the page route did inline; NBA/NHL pregame still fall back to `pro_pregame.numbers` inside `build` when no projection exists."""
    probe = build(sport, eid, root, now=now)
    chip = None
    if probe.get("available"):
        is_live = probe.get("status") == "live"
        chip = live_chip(sport, probe) if is_live else None
        proj = chip_projection(espn_codes(chip, probe, sport)) if chip else {}
        if not proj and not is_live:
            proj = projections(sport, probe)
            if not proj:
                chip = live_chip(sport, probe, live=False)
                proj = chip_projection(espn_codes(chip, probe, sport)) if chip else {}
        if proj:
            probe = build(sport, eid, root, now=now, projections=proj)
    return probe, chip
