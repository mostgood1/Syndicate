"""Ask's opening list of today's games for one league (men's college first; women's and NBA join by adding a SLATES entry). Display only, web-safe: reads two small
files the writers keep fresh, no network, no model. Live games first (score, clock, the FANATICS full-game total with its age, one tap = the same answer as typing the
teams); games not started show the tip time and the Fanatics pregame total, marked NOT LIVE, with no bet call. Fanatics is the primary book: when it has no total the row
says so plainly and any other book is labelled as another book, never as Fanatics."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.scenario import blowout as BO

# league -> files under <data root>/scenario and the flags the talk engine reads off a game
SLATES = {
    "ncaamb": {"title": "Men's college basketball", "box": "live_box_ncaab.json", "lines": "live_total_lines_ncaab.json", "periods": 2},
    "ncaaw": {"title": "Women's college basketball", "box": "live_box_wncaab.json", "lines": "live_total_lines_wncaab.json", "periods": 4},
    # NBA: four 12-minute quarters, full game only, the books' view and the pace read; no table has been checked for it yet, so no chance is shown
    # NHL: three 20-minute periods, full game only. The books' view and the game's own read; no table has been checked, so no chance is shown
    "nhllive": {"title": "NHL", "box": "live_box_nhl.json", "lines": "live_total_lines_nhl.json", "periods": 3, "plen": 1200, "hockey": True},
    # College football (bowls): four 15-minute quarters, full game and first half, the books' view and the game's own read; no table has been checked, so no chance is shown
    "ncaaflive": {"title": "College football", "box": "live_box_ncaaf.json", "lines": "live_total_lines_ncaaf.json", "periods": 4, "plen": 900, "football": True},
    "nbalive": {"title": "NBA", "box": "live_box_nba.json", "lines": "live_total_lines_nba.json", "periods": 4, "plen": 720, "nba": True},
}


def _per(g: dict, periods: int) -> int:
    """Seconds in one period: 12 minutes in the NBA (g['plen']), 10 in women's college, 20 in men's."""
    return int(g.get("plen") or (600 if periods == 4 else 1200))
LINE_MAX_AGE_S = 300.0          # a live quote older than this is not shown as a live total
PRE_MAX_AGE_S = 6 * 3600.0      # a pregame quote older than this is "old", still shown with its age
MAX_ROWS = 150


def _load(root, name):
    try:
        return json.loads((Path(root) / "scenario" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _central_day(v):
    """The Central calendar day (YYYY-MM-DD) of an ISO time or epoch seconds; None when it cannot be read. "Today's games" in every count means this day."""
    try:
        from zoneinfo import ZoneInfo
        t = float(v) if isinstance(v, (int, float)) else _ts(v)
        return None if t is None else datetime.fromtimestamp(t, ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return None


def _fan(books):
    return next((b for b in books or [] if "fanatic" in str(b.get("book") or "").lower() and b.get("line") is not None), None)


def _pick(books):
    """Fanatics' row if it has one; else the first other book, flagged so the page never calls it Fanatics."""
    f = _fan(books)
    if f:
        return f, True
    o = next((b for b in books or [] if b.get("line") is not None), None)
    return o, False


def _seen_age(row, now):
    """Seconds since OUR pull last looked at this book's line (the writer's `seen`), or None when the writer did not record it."""
    sn = _ts(row.get("seen")) if row.get("seen") else None
    return round(now - sn) if sn is not None else None


def _fan_row(books, now):
    """Fanatics' live full-game row with its age (since the book last moved the number) and, when recorded, how long ago we last checked it and whether our latest pull dropped it."""
    f = _fan([b for b in books or [] if b.get("live", True)])
    if not f:
        return None
    at = _ts(f.get("at"))
    return {"line": f.get("line"), "over": f.get("over"), "under": f.get("under"), "age_s": round(now - at) if at is not None else None,
            "seen_age_s": _seen_age(f, now), "gone": bool(f.get("gone"))}


def _other_rows(books, now):
    """The other sportsbooks' live full-game rows with their ages (for the blowout flag's second line). Kalshi and Polymarket are not in this file's books; skipped by name anyway."""
    out = []
    for b in books or []:
        n = str(b.get("book") or "").lower()
        if "fanatic" in n or "kalshi" in n or "polymarket" in n or not b.get("live", True) or b.get("line") is None:
            continue
        at = _ts(b.get("at"))
        out.append({"book": n, "line": b.get("line"), "over": b.get("over"), "under": b.get("under"), "age_s": round(now - at) if at is not None else None,
                    "seen_age_s": _seen_age(b, now), "gone": bool(b.get("gone"))})
    return out


def _quote(row, is_fan, now, max_age):
    if not row:
        return None
    at = _ts(row.get("at"))
    age = round(now - at) if at is not None else None
    seen, gone = _seen_age(row, now), bool(row.get("gone"))
    if age is not None and age > max_age and not (seen is not None and seen <= max_age and not gone):
        return {"fanatics": is_fan, "stale": True, "age_s": age, "book": row.get("book"), "seen_age_s": seen, "gone": gone}
    return {"fanatics": is_fan, "book": row.get("book"), "line": row.get("line"), "over": row.get("over"), "under": row.get("under"), "age_s": age, "stale": False,
            "seen_age_s": seen, "gone": gone}


def clock_label(g, periods=2):
    p = int(g.get("period") or 1)
    c = float(g.get("clock_seconds") or 0)
    per = (f"Q{p}" if periods == 4 else f"P{p}" if periods == 3 else "1st half" if p == 1 else "2nd half") if p <= periods else (f"OT{p - periods}" if periods != 3 else "OT")
    return f"{per} {int(c // 60)}:{int(c % 60):02d}"


def _flag(league, g, books, now):
    """Men's: the Fanatics-first flag. Women's: the same spot at any sportsbook (our feed has no Fanatics women's lines)."""
    if league in ("nbalive", "nhllive", "ncaaflive"):
        return None
    if league == "ncaaw":
        fan = _fan_row(books, now)
        return BO.flag_women(g, ([{**fan, "book": "fanatics"}] if fan else []) + _other_rows(books, now), now)
    return BO.flag(g, _fan_row(books, now), now, _other_rows(books, now))


def build(league: str, root, now: float | None = None) -> dict:
    cfg = SLATES.get(league)
    if not cfg:
        return {"league": league, "available": False, "games": []}
    now = time.time() if now is None else now
    box, lines = _load(root, cfg["box"]), _load(root, cfg["lines"])
    out = []
    for eid, g in (box.get("games") or {}).items():
        if g.get("state") != "in" or g.get("final"):
            continue
        books = (((lines.get("games") or {}).get(eid) or {}).get("g") or {}).get("books") or []
        row, is_fan = _pick([b for b in books if b.get("live", True)])
        bt = _ts(box.get("updated"))      # when the score file was written: the desk shows it, our feed runs behind the TV
        out.append({"id": eid, "score_age_s": round(now - bt) if bt is not None else None, "flag": _flag(league, g, books, now), "status": "live", "away": g.get("away"), "home": g.get("home"), "away_pts": g.get("away_pts"), "home_pts": g.get("home_pts"),
                    "clock": clock_label(g, cfg["periods"]), "quote": _quote(row, is_fan, now, LINE_MAX_AGE_S),
                    "turn": f"{g.get('away')} {g.get('home')} what is the total"})
    out.sort(key=lambda r: r["clock"])
    live_ids = {r["id"] for r in out}
    pre = []
    for u in box.get("upcoming") or []:
        if str(u.get("id")) in live_ids:
            continue
        tip = _ts(u.get("start"))
        if tip is not None and tip <= now:
            continue                     # past its tip time: the live box will carry it as soon as ESPN flips it
        books = (((lines.get("pre") or {}).get(str(u.get("id")))) or {}).get("books") or []
        row, is_fan = _pick(books)
        pre.append({"id": str(u.get("id")), "status": "pre", "away": u.get("away"), "home": u.get("home"), "tip": u.get("start"), "tip_ts": tip,
                    "quote": _quote(row, is_fan, now, PRE_MAX_AGE_S), "turn": None})
    pre.sort(key=lambda r: (r["tip_ts"] is None, r["tip_ts"] or 0))
    games = (out + pre)[:MAX_ROWS]
    from syndicate.features.scenario import team_marks as TM
    for r in games:
        TM.stamp(r, league)
    return {"league": league, "title": cfg["title"], "available": True, "updated": box.get("updated"), "live": len(out), "games": games}


BOOK_NAMES = {"fanatics": "Fanatics", "draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "betrivers": "BetRivers", "caesars": "Caesars", "espnbet": "ESPN BET",
              "mybookie.ag": "MyBookie", "bovada": "Bovada", "betus": "BetUS", "betonlineag": "BetOnline", "lowvig": "LowVig", "hardrockbet": "Hard Rock Bet",
              "williamhill_us": "Caesars", "pointsbetus": "PointsBet", "unibet_us": "Unibet", "wynnbet": "WynnBET", "barstool": "ESPN BET", "bally_bet": "Bally Bet"}


def book_name(b: str) -> str:
    return BOOK_NAMES.get(str(b or "").lower()) or str(b or "").replace("_", " ").title()


def _order(b):
    n = str(b.get("book") or "").lower()
    return (0 if "fanatic" in n else 1 if "draftking" in n else 2, n)


def _read(seg: str, g: dict, line, periods: int = 2) -> list[str]:
    """Plain-English read for one total: points so far, pace so far, what the line needs from here, what to watch. Never a bet call."""
    p = int(g.get("period") or 1)
    clock = float(g.get("clock_seconds") or 0)
    pts = int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0)
    half = _per(g, periods)      # a period: 12 minutes in the NBA, 10 in women's college, 20 in men's
    if seg == "h1":
        if p != 1:
            return ["The first half is over."]
        elapsed, span, so_far = half - clock, half, pts
        what = "first half"
    else:
        if p > periods:
            return ["The game is in overtime, so the regulation pace read does not apply."]
        elapsed, span, so_far = (p - 1) * half + (half - clock), periods * half, pts
        what = "game"
    out = []
    em, left = elapsed / 60.0, (span - elapsed) / 60.0
    if em < 2:
        out.append(f"{so_far} points in the first {em:.0f} minutes: too early for a pace read.")
    else:
        pace = so_far / em
        out.append(f"{so_far} points so far in {em:.0f} minutes: {pace:.1f} a minute.")
        if line is not None and left > 0:
            need = (float(line) - so_far) / left
            if need >= pace:
                direction = "The over needs the game to speed up; the under is on pace."
            else:
                direction = "The over is on pace; the under needs the game to slow down."
            out.append(f"The {line:g} line, from here: {need:.1f} points a minute for the rest of the {what} ({left:.0f} minutes) lands about on it, against {pace:.1f} so far. {direction}")
    fouls = [int(g.get("home_fouls_half") or 0), int(g.get("away_fouls_half") or 0)]
    if seg == "g" and p <= periods:
        if g.get("bonus_teams"):
            out.append(f"{int(g.get('bonus_teams'))} team(s) are in the bonus this " + ("quarter" if periods == 4 else "half") + ", so fouls become free throws.")
        else:
            out.append(f"Team fouls this " + ("quarter" if periods == 4 else "half") + f": {g.get('home')} {fouls[0]}, {g.get('away')} {fouls[1]}; neither is in the bonus yet.")
    out.append("What to watch: lines catch up a minute or so after a stoppage, and free throws late in a half move totals fast. This is a read of the pace, not a bet call.")
    return out


def _left_min(seg: str, g: dict, periods: int = 2) -> float | None:
    """Minutes left in the segment (None when it is over or the clock is unknown)."""
    p = int(g.get("period") or 1)
    clock = float(g.get("clock_seconds") or 0)
    per = _per(g, periods)
    if p > periods:
        return None
    if seg == "h1":
        if (periods == 4 and p > 2) or (periods == 2 and p != 1):
            return None
        span = 2 * per if periods == 4 else per
        elapsed = (p - 1) * per + (per - clock)
    else:
        span, elapsed = periods * per, (p - 1) * per + (per - clock)
    return max(0.0, (span - elapsed) / 60.0)


def _spread_read(seg: str, g: dict, home_line: float, periods: int = 2) -> list[str]:
    """Plain arithmetic for one spread: who is ahead, what each side needs from here to cover, and what to watch. No chance, no bet call."""
    home, away = str(g.get("home")), str(g.get("away"))
    hp, ap = int(g.get("home_pts") or 0), int(g.get("away_pts") or 0)
    margin = hp - ap                      # home minus away
    left = _left_min(seg, g, periods)
    what = "first half" if seg == "h1" else "game"
    lead = f"{home} lead by {margin}" if margin > 0 else f"{away} lead by {-margin}" if margin < 0 else "The game is tied"
    out = [f"{lead} so far." if margin else "The game is tied so far."]
    for team, line, edge in ((home, home_line, margin), (away, -home_line, -margin)):
        cushion = edge + line             # >0: covering now by this much; <0: this many points short
        side = f"{team} {line:+g}"
        if cushion > 0:
            msg = f"{side}: covering right now by {cushion:g}."
        elif cushion < 0:
            need = -cushion
            msg = f"{side}: short by {need:g}; needs to outscore the other side by more than {need:g} over the rest of the {what}"
            if left and left > 0:
                msg += f" ({need / left:.1f} net points a minute for {left:.0f} minutes)"
            msg += "."
        else:
            msg = f"{side}: exactly on the line right now, which would be a push."
        out.append(msg)
    out.append("What to watch: lines catch up a minute or so after a stoppage, and fouls and free throws late in a half move spreads fast. This is arithmetic on the score, not a chance and not a bet call.")
    return out


def _spread_segs(lines: dict, eid: str, g: dict, now: float, periods: int) -> dict:
    out = {}
    sp = ((lines.get("spreads") or {}).get(str(eid)) or {})
    for seg, label in (("g", "Full game"), ("h1", "1st half")):
        if seg == "h1" and (periods == 4 or int(g.get("period") or 1) >= 2):
            continue
        books = [b for b in (sp.get(seg) or {}).get("books") or [] if b.get("home_line") is not None and b.get("live", True)]
        rows = []
        for b in sorted(books, key=_order):
            at = _ts(b.get("at"))
            age = round(now - at) if at is not None else None
            sa = _seen_age(b, now)
            if age is not None and age > LINE_MAX_AGE_S and not (sa is not None and sa <= LINE_MAX_AGE_S and not b.get("gone")):
                continue
            rows.append({"book": book_name(b.get("book")), "fanatics": "fanatic" in str(b.get("book") or "").lower(), "home_line": b["home_line"], "home_price": b.get("home_price"),
                         "away_price": b.get("away_price"), "age_s": age, "seen_age_s": sa, "gone": bool(b.get("gone"))})
        fan = next((r for r in rows if r["fanatics"]), None)
        out[seg] = {"label": label, "fanatics": fan, "books": rows, "read": _spread_read(seg, g, fan["home_line"], periods) if fan else None}
        if not g.get("final") and g.get("state") == "in":
            try:
                from syndicate.features.scenario import book_read as BR
                out[seg]["books_read"] = BR.spread_read(rows, str(g.get("home")), str(g.get("away")), float(int(g.get("home_pts") or 0) - int(g.get("away_pts") or 0)), _left_min(seg, g, periods), fan)
            except Exception as exc:  # noqa: BLE001
                print(f"ASK_SPREAD_PANEL_FAILED {type(exc).__name__}: {exc}", flush=True)
    return out


def _elapsed_min(seg: str, g: dict, periods: int) -> float | None:
    p = int(g.get("period") or 1)
    clock = float(g.get("clock_seconds") or 0)
    per = _per(g, periods)
    if seg == "h1" and ((periods == 4 and p > 2) or (periods == 2 and p != 1)):
        return None
    if p > periods:
        return None
    return ((p - 1) * per + (per - clock)) / 60.0


def _panels(league: str, cfg: dict, eid: str, g: dict, seg: str, rows: list, fan, root, now: float) -> dict:
    """OUR READ (our data first) and THE BOOKS (middle, best number, the Fanatics number to look for) for one live total. Display only; no chance from a table that has not been checked."""
    from syndicate.features.scenario import book_read as BR
    from syndicate.features.scenario import ncaab_chat as CH
    from syndicate.features.scenario import ncaab_totals as NT
    from syndicate.features.scenario import our_read as OR
    nba = bool(cfg.get("nba"))
    if cfg.get("football"):
        from syndicate.features.scenario import football_read as FR
        pts = float(int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0))
        left, el = _left_min(seg, g, cfg["periods"]), _elapsed_min(seg, g, cfg["periods"])
        books = BR.total_read(rows, dict(g, women=True), "h1" if seg == "h1" else "g", None, left, el, pts, fan)
        mid = books["middle"] if books else None
        return {"ours": FR.lines(g, seg, el, left, mid), "books_read": books, "basis": OR.basis(dict(g, updated=g.get("updated")), clock_label(g, cfg["periods"]), now)}
    if cfg.get("hockey"):
        from syndicate.features.scenario import hockey_read as HR
        goals = float(int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0))
        left, el = _left_min(seg, g, cfg["periods"]), _elapsed_min(seg, g, cfg["periods"])
        books = BR.total_read(rows, dict(g, women=True), "g", None, None, el, goals, fan, unit="goal")
        mid = books["middle"] if books else None
        return {"ours": HR.lines(g, el, left, mid), "books_read": books, "basis": OR.basis(dict(g, updated=g.get("updated")), clock_label(g, cfg["periods"]), now)}
    women = league in ("ncaaw", "nbalive")      # four-quarter games: full game only, no men's model
    g2 = dict(g, women=True, nba=nba) if women else dict(g)
    score = float(int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0))
    left, el = _left_min(seg, g, cfg["periods"]), _elapsed_min(seg, g, cfg["periods"])
    kind = "h1" if seg == "h1" else "g"
    model = None if women else NT.load_model(root)
    c = "The NBA past-game table has not been checked on games it was not built from, so no chance is shown for it." if nba else CH.calc(g2, model, kind)
    books = BR.total_read(rows, g2, kind, model, left, el, score, fan)
    pre = None if women else OR.pregame(root, eid, now)
    mid = books["middle"] if books else None
    sim = OR.similar(root, left * 60, score, (pre or {}).get("calibrated_total") or (pre or {}).get("total"), mid) if (seg == "h1" and not women and left) else None
    if league in ("ncaaw", "nbalive") and seg == "g" and left:
        sim = OR.similar_women(root, left * 60, score, mid, nba=nba)
    ours = OR.lines(g2, seg, score, el, left, pre, c, mid, women, None if women else OR.profiles(root), sim)
    return {"ours": ours, "books_read": books, "basis": OR.basis(dict(g2, updated=g.get("updated")), clock_label(g, cfg["periods"]), now)}


def _screen(g: dict, screen: dict | None) -> dict:
    """"My screen shows": the score and clock Amyn types replace the feed's. The feed's possessions and team box belong to the feed's moment, so they are dropped, not mixed in."""
    if not screen:
        return g
    g = dict(g)
    for k in ("possessions", "home_box", "away_box", "home_fouls_half", "away_fouls_half", "bonus_teams", "situation"):
        g.pop(k, None)
    g.update(screen, screen_typed=True, last_play_at=None, updated=None)
    return g


def card(league: str, root, eid: str, now: float | None = None, screen: dict | None = None) -> dict:
    cfg = SLATES.get(league)
    now = time.time() if now is None else now
    if not cfg:
        return {"available": False}
    box, lines = _load(root, cfg["box"]), _load(root, cfg["lines"])
    g = (box.get("games") or {}).get(str(eid))
    if not g:
        return {"available": False, "why": "That game is not on right now."}
    if screen:
        screen = dict(screen, period=min(int(screen.get("period") or 1), cfg["periods"]))
    g = _screen(dict(g, plen=cfg.get("plen")) if cfg.get("plen") else g, screen)
    done = bool(g.get("final")) or g.get("state") != "in"
    segs = {}
    for seg, label in (("g", "Full game"), ("h1", "1st half")):
        if seg == "h1" and (((cfg["periods"] in (3, 4)) and not cfg.get("football")) or int(g.get("period") or 1) >= (3 if cfg.get("football") else 2)):      # women's, NBA, NHL: full game only; football keeps its first half until halftime
            continue
        books = [b for b in ((((lines.get("games") or {}).get(str(eid)) or {}).get(seg) or {}).get("books") or []) if b.get("line") is not None and b.get("live", True)]
        rows = []
        for b in sorted(books, key=_order):
            at = _ts(b.get("at"))
            age = round(now - at) if at is not None else None
            sa = _seen_age(b, now)
            if age is not None and age > LINE_MAX_AGE_S and not (sa is not None and sa <= LINE_MAX_AGE_S and not b.get("gone")):
                continue            # old AND not recently re-checked (a quiet market we did check stays listed)
            rows.append({"book": book_name(b.get("book")), "fanatics": "fanatic" in str(b.get("book") or "").lower(), "line": b.get("line"), "over": b.get("over"), "under": b.get("under"), "age_s": age,
                         "seen_age_s": _seen_age(b, now), "gone": bool(b.get("gone"))})
        fan = next((r for r in rows if r["fanatics"]), None)
        segs[seg] = {"label": label, "fanatics": fan, "books": rows, "read": None if (cfg.get("hockey") or cfg.get("football")) else _read(seg, g, fan["line"] if fan else None, cfg["periods"])}
        if not done:
            try:
                segs[seg].update(_panels(league, cfg, str(eid), g, seg, rows, fan, root, now))
            except Exception as exc:  # noqa: BLE001 -- the panels are extras: the card still serves without them
                print(f"ASK_CARD_PANELS_FAILED {type(exc).__name__}: {exc}", flush=True)
    return {"available": True, "league": league, "id": str(eid), "away": g.get("away"), "home": g.get("home"), "away_pts": g.get("away_pts"), "home_pts": g.get("home_pts"),
            "points": int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0), "clock": clock_label(g, cfg["periods"]), "final": done, "segments": segs,
            "names": f"{g.get('away')} {g.get('home')}", "updated": box.get("updated"),
            "spreads": _spread_segs(lines, eid, g, now, cfg["periods"]), "home_team": g.get("home"), "away_team": g.get("away"),
            "flag": None if done else _flag(league, g, ((((lines.get("games") or {}).get(str(eid)) or {}).get("g") or {}).get("books")), now)}


# ---- The all-sports board: one small file per sport (`scenario/slate_board_<sport>.json`, written by scripts/write_slate_board.py from ESPN's free scoreboard and the lines we already
# save). Display only: games, scores and lines, Fanatics first, other books labelled as other books, and the plain statement that no tested rule exists for the sport.
BOARDS = {"nba": "NBA", "nhl": "NHL", "ncaaf": "College football", "nfl": "NFL", "soccer": "Soccer"}
BOARD_STALE_PRE_S = 3 * 3600      # a pregame line we have not looked at for this long is marked old (the recorder looks at some sports about once an hour; the age is always shown)
BOARD_STALE_LIVE_S = 120          # a live line older than this is not shown as a live price
NO_RULE = "We have no tested betting rule for this sport yet: the games and their lines are shown, and no pick is made."
BOARD_OTHER_FIRST = ("draftkings", "fanduel", "betmgm", "caesars", "betrivers", "espnbet", "hardrockbet", "bovada")


def _board_file(root, sport):
    try:
        return json.loads((Path(root) / "scenario" / f"slate_board_{sport}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _market_view(rows, now, live):
    """{"fanatics": row|None, "other": row|None, "others": n}: Fanatics' row when it has one, else the first other book clearly labelled; each with the age of our last look."""
    def view(r):
        sn = _ts(r.get("seen"))
        age = round(now - sn) if sn is not None else None
        stale = age is None or age > (BOARD_STALE_LIVE_S if live else BOARD_STALE_PRE_S)
        return {**{k: v for k, v in r.items() if k != "seen"}, "book_name": book_name(r.get("book")), "seen_age_s": age, "stale": stale}
    fan = next((r for r in rows if str(r.get("book")).lower() == "fanatics"), None)
    others = [r for r in rows if str(r.get("book")).lower() != "fanatics"]
    others.sort(key=lambda r: (BOARD_OTHER_FIRST.index(r["book"]) if r["book"] in BOARD_OTHER_FIRST else 99, r["book"]))
    return {"fanatics": view(fan) if fan else None, "other": view(others[0]) if (others and not fan) else None, "others": len(others), "all": [view(r) for r in ([fan] if fan else []) + others]}


def _board_game(g, now, full=False, sport_hint=None):
    live = g.get("state") == "in"
    status = "live" if live else "final" if g.get("final") or g.get("state") == "post" else "pre"
    mk = g.get("markets") or {}
    out = {"id": g["id"], "status": status, "league": g.get("league"), "away": g.get("away"), "home": g.get("home"), "away_pts": g.get("away_pts"), "home_pts": g.get("home_pts"),
           "detail": g.get("detail"), "start": g.get("start"), "lines": {k: _market_view(mk.get(k) or [], now, live) for k in ("ml", "spread", "total")}, "has_lines": bool(g.get("books")),
           "board_only": g.get("books") == ["board"]}
    from syndicate.features.scenario import team_marks as TM
    TM.stamp(out, g.get("league") if g.get("league") in TM.SPORT_OF else sport_hint or "")
    if not full:
        for v in out["lines"].values():
            v.pop("all", None)
    else:
        from syndicate.features.scenario import board_summary as BS
        for k, v in out["lines"].items():
            v["summary"] = BS.summary(k, v.get("all") or [])
    return out


def board(sport: str, root, now: float | None = None) -> dict:
    if sport not in BOARDS:
        return {"league": sport, "available": False, "games": []}
    now = time.time() if now is None else now
    d = _board_file(root, sport)
    if not d:
        return {"league": sport, "title": BOARDS[sport], "available": False, "games": [], "why": "The board file for this sport has not been written yet."}
    games = [_board_game(g, now, sport_hint=sport) for g in d.get("games") or []]
    order = {"live": 0, "pre": 1, "final": 2}
    games.sort(key=lambda g: (order[g["status"]], g.get("start") or ""))
    return {"league": sport, "title": BOARDS[sport], "available": True, "updated": d.get("updated"), "live": sum(1 for g in games if g["status"] == "live"), "games": games[:MAX_ROWS],
            "with_lines": sum(1 for g in games if g["has_lines"]), "no_rule": NO_RULE}


def board_card(sport: str, root, eid: str, now: float | None = None) -> dict:
    now = time.time() if now is None else now
    d = _board_file(root, sport) if sport in BOARDS else {}
    g = next((x for x in d.get("games") or [] if str(x.get("id")) == str(eid)), None)
    if not g:
        return {"available": False, "why": "That game is not on the board right now."}
    return {"available": True, "league": sport, "title": BOARDS[sport], "game": _board_game(g, now, full=True, sport_hint=sport), "no_rule": NO_RULE, "updated": d.get("updated")}


def board_tabs(root, now: float | None = None) -> dict:
    """{sport: {"title", "games", "live"}} for the tab labels: one small read per sport file."""
    now = time.time() if now is None else now
    today = _central_day(now)
    out = {}
    for s, t in BOARDS.items():
        d = _board_file(root, s)
        gs = d.get("games") or []
        out[s] = {"title": t, "games": sum(1 for g in gs if not (g.get("final") or g.get("state") == "post")), "live": sum(1 for g in gs if g.get("state") == "in"), "have_file": bool(d),
                  "today": sum(1 for g in gs if _central_day(g.get("start")) in (None, today))}
    return out
