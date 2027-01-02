"""'Our number disagrees with the market by 5 or more points' alerts for basketball (NBA, men's and women's college). DEFAULT OFF (its own switch in `scenario/alert_types.json`: {"gap_total": true}). Display and record only: it never places or sizes a bet.

A "worth a look" at Watch level, never a pick. This rule has no measured record yet; every alert says so.

OUR number comes from a provider you can swap (PROVIDERS): today `resim` = the live re-simulation's number written to `live_evidence/<sport>/<date>.jsonl` (`proj.total` for the full game, the unsettled `segments.h1` mean
for the first half), read from the same record as the score and clock it was made at, so a number is never set against a different moment. Provider `raw` = the same file's un-anchored number
(`extra.rawModelTotal`, NBA only). Which one the page shows is being traced; the alert says which one it used.
The MARKET line is Fanatics, then DraftKings, then the freshest other sportsbook (named), and must be fresh (a change or a re-check within 2 minutes, not dropped from our last pull). Never Kalshi or Polymarket.
Never the market's own number relabelled as ours, never a pregame number against a live line, never a full-game number against a half.
Held until the game has some history: full game after 8 minutes played (men) or the first quarter (women, NBA); the first half after 8 minutes (men) or the first quarter (women, NBA).
One alert per game, segment and direction; again only when the gap grows by another 3 points. Only the live FULL-GAME total is wired. Halves and quarters (and live spreads) sit behind the same interface, off (DORMANT_SEGMENTS): COMING says so on the page."""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

GAP_MIN = 5.0                      # the default in every league (Amyn's number); the page can set 5, 7 or 10 per league
THRESHOLDS = (5.0, 7.0, 10.0)
GROW = 3.0
FRESH_S = 90.0                     # a book line older than this (seen-age) is not compared
REGROW = 2.0                       # the same game and direction alerts again only if the gap grew by this much ...
REMOVE = 3.0                       # ... or the market line moved by this much
FOUL_MARGIN = 8
FOUL_LEFT_S = 240.0
HALF_SEEN: dict = {}               # game id -> when this process first saw it at the half (the book must post a line after that)
EVIDENCE_MAX_AGE_S = 200.0         # a re-simulation refreshes about every 3 minutes; the age is always shown in the alert
TAIL_BYTES = 700_000
SPORTS = {"nba": "nbalive", "ncaab": "ncaamb", "wncaab": "ncaaw"}      # evidence folder -> slate key
SEGMENTS = ("g", "h1", "h2", "q1", "q2", "q3", "q4")      # which segments we read; each group has its own switch (default off): full game, halves, quarters
GROUP = {"g": "gap_total", "h1": "gap_total_h", "h2": "gap_total_h", "q1": "gap_total_q", "q2": "gap_total_q", "q3": "gap_total_q", "q4": "gap_total_q"}
COMING = "Half and quarter alerts compare our number with the same segment's book line. Where no book quotes that segment (women's college halves and every quarter today) there is no book line to compare, so no alert is made; that is not a statement that there are no edges."
PERIOD_S = {"nba": 720.0, "wncaab": 600.0, "ncaab": 1200.0}
HALF_WAIT_S, QUARTER_WAIT_S = 300.0, 180.0        # play in the segment before its alert may fire
SEG_LABEL = {"g": "Full game", "h1": "1st half", "h2": "2nd half", "q1": "1st quarter", "q2": "2nd quarter", "q3": "3rd quarter", "q4": "4th quarter"}
FANATICS_FIRST = ("fanatics", "draftkings")
EXCLUDED = ("kalshi", "polymarket")
def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---- our number: swappable providers. Each takes an evidence record and a segment and returns (number, label) or None.
def _resim(rec: dict, seg: str):
    if rec.get("source") != "live_resim" or rec.get("refusal") or rec.get("closed"):
        return None
    if seg == "g":
        v = _num((rec.get("proj") or {}).get("total"))
        return (v, "the live re-simulation, anchored to the market where the model does so") if v is not None else None
    s = (rec.get("segments") or {}).get(seg) or {}
    if s.get("settled"):
        return None
    v = _num(s.get("total_mean"))               # totals only: the margins are tied to the market or empty
    return (v, f"the live re-simulation ({SEG_LABEL[seg].lower()})") if v is not None else None


def _raw(rec: dict, seg: str):
    if seg != "g" or rec.get("source") != "live_resim" or rec.get("refusal") or rec.get("closed"):
        return None
    v = _num((rec.get("extra") or {}).get("rawModelTotal"))
    return (v, "the live re-simulation before any market adjustment") if v is not None else None


PROVIDERS = {"resim": _resim, "raw": _raw}
PROVIDER = "resim"


# ---- hold: a number from a game that has barely started is still the pregame number
def _segment_clock(sport: str, state: dict, seg: str):
    """(in_progress, seconds_played_in_the_segment) for a segment now; (False, 0) when the segment is over or has not begun."""
    per, left = int((state or {}).get("period") or 0), _num((state or {}).get("clockSeconds"))
    if per < 1 or left is None:
        return False, 0.0
    plen = PERIOD_S[sport]
    into = plen - left
    if sport == "ncaab":                      # two halves
        half = {"g": None, "h1": 1, "h2": 2}.get(seg)
        if seg == "g":
            return True, plen * (per - 1) + into
        return (per == half), into if per == half else 0.0
    if seg == "g":
        return True, plen * (per - 1) + into
    if seg in ("h1", "h2"):
        want = (1, 2) if seg == "h1" else (3, 4)
        return (per in want), (plen * (per - want[0]) + into) if per in want else 0.0
    n = int(seg[1])
    return (per == n), into if per == n else 0.0


def held(sport: str, state: dict, seg: str) -> str | None:
    ok, played = _segment_clock(sport, state, seg)
    if not ok:
        return "no clock" if not (state or {}).get("period") else "that segment is not being played now"
    if seg == "g":
        if sport == "ncaab":
            return None if played >= 8 * 60 else "under 8 minutes played"
        return None if int((state or {}).get("period") or 0) >= 2 else "first quarter not over"
    if seg in ("h1", "h2"):
        return None if played >= HALF_WAIT_S else "under 5 minutes played in the half"
    return None if played >= QUARTER_WAIT_S else "under 3 minutes played in the quarter"


def segment_open(sport: str, state: dict, seg: str) -> bool:
    return _segment_clock(sport, state, seg)[0]


# ---- the market line
def pick_market(rows: list[dict] | None):
    """(row, tier) for the line to compare with: Fanatics, then DraftKings, then the freshest other sportsbook; None when none is fresh. Rows: {book, line, over, under, age_s, seen_age_s, gone}."""
    fresh = []
    for r in rows or []:
        key = str(r.get("book") or "").lower().replace(" ", "")
        if any(x in key for x in EXCLUDED) or r.get("line") is None or r.get("gone"):
            continue
        age, seen = r.get("age_s"), r.get("seen_age_s")
        ok = (seen <= FRESH_S) if seen is not None else (age is not None and age <= FRESH_S)
        if ok:
            fresh.append((key, r))
    for i, name in enumerate(FANATICS_FIRST):
        for key, r in fresh:
            if name in key:
                return r, ("fanatics" if i == 0 else "draftkings")
    if not fresh:
        return None
    key, r = min(fresh, key=lambda kr: (kr[1].get("seen_age_s") if kr[1].get("seen_age_s") is not None else kr[1].get("age_s") or 1e9))
    return r, "other"


def book_label(r: dict, tier: str) -> str:
    n = str(r.get("book") or "").replace("_", " ")
    names = {"fanatics": "Fanatics", "draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "betrivers": "BetRivers", "bovada": "Bovada", "williamhill us": "Caesars", "caesars": "Caesars", "espnbet": "ESPN BET"}
    return names.get(n.lower(), n.title()) + ("" if tier != "other" else " (not Fanatics)")


def level_of(gap: float, thr: float | None = None) -> int:
    return int((abs(gap) - (GAP_MIN if thr is None else thr)) // GROW)


def threshold_for(root, league: str) -> float:
    """The gap needed in one league: `scenario/alert_types.json` {"gap_threshold": {"nbalive": 7}} (5, 7 or 10); anything else, or absent, is 5."""
    try:
        v = float((json.loads((Path(root) / "scenario" / "alert_types.json").read_text(encoding="utf-8")).get("gap_threshold") or {}).get(league))
    except (OSError, ValueError, TypeError):
        return GAP_MIN
    return v if v in THRESHOLDS else GAP_MIN


def _line_age(r: dict):
    return r.get("seen_age_s") if r.get("seen_age_s") is not None else r.get("age_s")


def at_half(sport: str, state: dict, seg: str, now: float, gid, rows):
    """(is_halftime, hold): at the end of the first half the alert is labelled Halftime and held until the chosen book has posted a line after the break began."""
    per, left = int((state or {}).get("period") or 0), _num((state or {}).get("clockSeconds"))
    end_first = (per == 1 and sport == "ncaab") or (per == 2 and sport != "ncaab")
    if not (end_first and left is not None and left <= 0.5):
        HALF_SEEN.pop(str(gid), None)
        return False, False
    first = HALF_SEEN.setdefault(str(gid), now)
    return True, not any(r.get("age_s") is not None and r["age_s"] <= now - first for r in rows)


NO_RECORD = "Record: not graded yet."
RECORD_LEAGUE = {"nba": "NBA", "nbalive": "NBA", "ncaamb": "NCAAB_M", "ncaab": "NCAAB_M", "ncaaw": "NCAAB_W", "wncaab": "NCAAB_W"}
RECORD_SEG = {"g": "full"}
EARLY_NOTE = "Early in games the market's number has been closer than ours (56,061 readings: the line was closer about 60% of the time with over 20 minutes left; ours was closer 64% of the time in the last 5 minutes)."


def record_table(root) -> dict:
    """The evaluation thread's own file, `scenario/gap_record.json` (schema alert_records_v1: rows by league, segment, book, lead band with games, hit_rate, return_pct, lo95_pct, hi95_pct). The sentence is built here from the numbers."""
    try:
        t = json.loads((Path(root) / "scenario" / "gap_record.json").read_text(encoding="utf-8"))
        return t if isinstance(t, dict) and isinstance(t.get("rows"), list) else {}
    except (OSError, ValueError):
        return {}


def paused_note(table: dict, rule: str) -> str:
    """The file's own `paused_rules` map ({"blowout_under_w": "Paused: tracking on paper."}): a note shown on that rule's alerts. It changes no firing, no push and no grade, and it is not a switch."""
    try:
        v = (table.get("paused_rules") or {}).get(rule) if isinstance(table, dict) else None
    except AttributeError:
        return ""
    return str(v).strip()[:120] if v else ""


def record_line(table: dict, league: str, seg: str, lead: float = 0.0) -> str:
    """One short line: the row for this league and segment with 30+ games (Fanatics first for men's full game, otherwise the middle book); the range decides the words.
    Range wholly below 0: Look, don't bet. Crossing 0: Not proven. Wholly above 0: Good so far, not proven yet. No such row: not graded yet."""
    lg, sg = RECORD_LEAGUE.get(league), RECORD_SEG.get(seg, seg)
    band = "20plus" if lead >= 20 else "under20"
    mn = int(table.get("min_games_to_display") or 30) if isinstance(table, dict) else 30
    rows = [r for r in (table.get("rows") or []) if r.get("league") == lg and r.get("segment") == sg and r.get("lead_band") == band and int(r.get("games") or 0) >= max(mn, 30)]
    order = ("fanatics", "middle") if (lg == "NCAAB_M" and sg == "full") else ("middle",)
    for book in order:
        r = next((x for x in rows if x.get("book") == book), None)
        if not r:
            continue
        try:
            ret, lo, hi, n = float(r["return_pct"]), float(r["lo95_pct"]), float(r["hi95_pct"]), int(r["games"])
        except (KeyError, TypeError, ValueError):
            continue
        name = "Fanatics" if book == "fanatics" else "the middle book"
        word = "Look, don't bet" if hi < 0 else "Good so far, not proven yet" if lo > 0 else "Not proven"
        return f"{word}: this rule {'lost' if ret < 0 else 'made'} {abs(ret):.1f}% at {name} over {n} games (range {lo:+.0f}% to {hi:+.0f}%, saved games)."
    return NO_RECORD


RULE_BOOKS = {"draftkings": "DraftKings", "fanduel": "FanDuel", "fanatics": "Fanatics"}


def rule_record_line(table: dict, book: str | None) -> str:
    """Men's full game, an alert that PASSED the start-gap rule: that rule's own record for the book the alert names (all dates, quote up to 120 s old), from the file's `start_gap_rule_men` block. The word comes from the range, as for every record line (wholly below 0: Look, don't bet; crossing 0: Not proven, or the file's own `alert_word`; wholly above 0: Good so far, not proven yet). No book is preferred.
    A book without a row says so; another book's row is never borrowed, and the old all-gaps record is never printed on such an alert."""
    key = str(book or "").lower().replace(" ", "").replace("_", "")
    name = next((v for k, v in RULE_BOOKS.items() if k in key), None)
    label = name or str(book or "this book")
    rows = ((table.get("start_gap_rule_men") or {}).get("rows") or []) if isinstance(table, dict) else []
    r = next((x for x in rows if name and x.get("book") == name.lower() and str(x.get("window") or "").startswith("all dates") and x.get("quote") == "fresh_le_120s" and int(x.get("games") or 0) >= 30), None)
    if not r:
        return f"Not proven: the game-driven rule has no record yet for {label}."
    try:
        ret, lo, hi, n = float(r["return_pct"]), float(r["lo95_pct"]), float(r["hi95_pct"]), int(r["games"])
    except (KeyError, TypeError, ValueError):
        return f"Not proven: the game-driven rule has no record yet for {label}."
    blk = table.get("start_gap_rule_men") or {}
    word = "Look, don't bet" if hi < 0 else "Good so far, not proven yet" if lo > 0 else (str(blk.get("alert_word") or "").strip() or "Not proven")      # the file may word a range that crosses 0 (for example "About break-even so far"); it can never soften a range wholly below 0
    tail = "" if hi < 0 else " Not a bet call." if lo > 0 else " Worth a look, not a bet."
    return f"{word}: under this game-driven rule {name} {'lost' if ret < 0 else 'made'} {abs(ret):.1f}% over {n} games (range {lo:+.0f}% to {hi:+.0f}%, saved games).{tail}"


def early_men(item: dict) -> bool:
    """Men's game before the last 5 minutes."""
    if item.get("league") != "ncaamb":
        return False
    st = item["state"]
    per, left = int(st.get("period") or 0), float(st.get("clockSeconds") or 0)
    return per < 2 or (per == 2 and left > 300)


def _read_starts(root) -> dict:
    try:
        d = json.loads((Path(root) / "scenario" / START_FILE).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def foul_table(root) -> dict:
    """Late-foul allowance, measured per league by the games owner: `scenario/late_foul_adjust.json` {"ncaaw": [{"max_left_s": 240, "max_margin": 8, "add": 3.0}, ...]} (first matching row wins, full game only).
    Absent, empty or unreadable means no change: our number is compared as it is."""
    try:
        t = json.loads((Path(root) / "scenario" / "late_foul_adjust.json").read_text(encoding="utf-8"))
        return t if isinstance(t, dict) else {}
    except (OSError, ValueError):
        return {}


def foul_add(table: dict, league: str, state: dict, home, away, seg: str) -> float:
    if seg != "g" or not table.get(league):
        return 0.0
    try:
        left, margin = float((state or {}).get("clockSeconds") or 0), abs(float(home) - float(away))
    except (TypeError, ValueError):
        return 0.0
    if int((state or {}).get("period") or 0) < (2 if league == "ncaamb" else 4):
        return 0.0
    for r in table[league]:
        try:
            if left <= float(r["max_left_s"]) and margin <= float(r["max_margin"]):
                return float(r["add"])
        except (KeyError, TypeError, ValueError):
            continue
    return 0.0


def _foul_note(item: dict, direction: str) -> str:
    st = item["state"]
    try:
        margin = abs(float(item["home_pts"]) - float(item["away_pts"]))
        left = float(st.get("clockSeconds") or 0)
        per = int(st.get("period") or 0)
    except (TypeError, ValueError):
        return ""
    last = per >= (2 if item["sport"] == "ncaab" else 4)
    if direction == "under" and last and left <= FOUL_LEFT_S and margin <= FOUL_MARGIN:
        return " Late fouling can push this up: our number does not count end-game fouling."
    return ""


# ---- men's full game: the start-gap discount (spec: .syndicate/spec_2027-01-01_mens_start_gap_discount.md). Phone alert = today's gap 5+ AND the discounted gap 5+, same sign.
START_FILE = "mens_start.json"
START_MIN_LEFT = 37.0               # the first live reading must come within 3.0 minutes of tip
DISCOUNT_MIN = 5.0


def minutes_left(sport: str, state: dict) -> float | None:
    """Regulation minutes left in a men's game: first half 20 + clock/60 (halftime counts 20.0), second half clock/60, overtime 0; clamped to [0, 40]."""
    per, left = int((state or {}).get("period") or 0), _num((state or {}).get("clockSeconds"))
    if per < 1 or left is None:
        return None
    m = 20 + left / 60 if per == 1 else left / 60 if per == 2 else 0.0
    return max(0.0, min(40.0, m))


def middle_line(rows: list[dict]):
    """(median main line, number of books) over the US books with a main line and a quote up to 300 s old; Kalshi, Polymarket and Pinnacle never count."""
    mids = []
    for r in rows or []:
        key = str(r.get("book") or "").lower().replace(" ", "").replace("_", "")
        if r.get("line") is None or r.get("gone") or not any(b in key for b in US_BOOKS) or not _main_line(r):
            continue
        seen = _line_age(r)
        if seen is None or seen > MID_MAX_AGE_S:
            continue
        mids.append(float(r["line"]))
    if not mids:
        return None, 0
    mids.sort()
    n = len(mids)
    return (mids[n // 2] if n % 2 else (mids[n // 2 - 1] + mids[n // 2]) / 2), n


def start_entry(item: dict, now: float) -> dict | None:
    """The record kept once per game: our total and the middle line at the first reading that passes the alert filters with 37.0+ minutes left. None when this reading does not qualify."""
    if item.get("league") != "ncaamb" or item.get("seg") != "g":
        return None
    ml = item.get("minutes_left")
    lag = item.get("lag_s")
    if ml is None or ml < START_MIN_LEFT or item.get("mid") is None or int(item.get("nbooks") or 0) < MIN_BOOKS:
        return None
    if lag is None or lag > MAX_READING_LAG_S or "lagging" in str(item.get("score_source") or "").lower():
        return None
    o0, m0 = float(item["ours"]), float(item["mid"])
    return {"o0": round(o0, 2), "m0": round(m0, 2), "g0": round(o0 - m0, 2), "minutes_left": round(ml, 2), "at": now}


def discounted(gap: float, start: dict, ml: float) -> float:
    return gap - float(start["g0"]) * (ml / 40.0)


def start_decision(gap: float, start: dict | None, ml: float | None, thr: float = GAP_MIN) -> dict:
    """{"phone": bool, "tag": None|"no_start"|"start_gap"|"created", "gap_b": float|None}: phone only when today's gap and the discounted gap are both 5+ with the same sign;
    no start reading means no phone alert at any clock; a discounted gap of 5+ with today's gap under the threshold is paper only."""
    if not start or ml is None:
        return {"phone": False, "tag": "no_start", "gap_b": None}
    gb = discounted(gap, start, ml)
    same = gb * gap > 0
    if abs(gap) >= thr and abs(gb) >= DISCOUNT_MIN and same:
        return {"phone": True, "tag": None, "gap_b": round(gb, 2)}
    if abs(gap) < thr and abs(gb) >= DISCOUNT_MIN and same:
        return {"phone": False, "tag": "created", "gap_b": round(gb, 2)}
    return {"phone": False, "tag": "start_gap", "gap_b": round(gb, 2)}


def alert_for(item: dict, now: float) -> dict | None:
    """item: {sport, league, id, away, home, away_pts, home_pts, clock, state, seg, ours, ours_label, rows}. The alert for it, or None.
    Not sent when our number is older than EVIDENCE_MAX_AGE_S, when the book line's age is over FRESH_S, or at the half until the book has posted a new line."""
    seg = item["seg"]
    if held(item["sport"], item["state"], seg) or not segment_open(item["sport"], item["state"], seg):
        return None
    oage = item.get("ours_age_s")
    if oage is None or oage > EVIDENCE_MAX_AGE_S:
        return None
    pick = pick_market(item["rows"])
    if not pick:
        return None
    row, tier = pick
    mens = item.get("league") == "ncaamb" and seg == "g"
    fan_row = None
    if mens:          # this alert type shows the best number of DraftKings and FanDuel, then BetMGM; Fanatics is shown after them; no book is preferred by the rule's record
        fan_row = next((r for k, r in _fresh_rows(item["rows"]) if "fanatics" in k), None)
        mid_ok = item.get("mid") is not None and int(item.get("nbooks") or 0) >= MIN_BOOKS
        mens_pick = mens_book_pick(item["rows"], float(item["ours"]) - (float(item["mid"]) if mid_ok else float(row["line"])))
        if mens_pick:
            row, tier = mens_pick, "mens_best"
    gap_row = float(item["ours"]) - float(row["line"])
    gap = float(item["ours"]) - float(item["mid"]) if mens and mid_ok else gap_row      # men's full game: the test is on the middle of the US books, as tested; the chosen book's line is shown after it
    thr = float(item.get("threshold") or GAP_MIN)
    dec = start_decision(gap, item.get("start"), item.get("minutes_left"), thr) if mens else None
    if abs(gap) < thr and not (dec and dec["tag"] == "created"):
        return None
    half, hold = at_half(item["sport"], item["state"], seg, now, item["id"], [row])
    if hold:
        return None
    direction = "over" if gap > 0 else "under"
    book = book_label(row, tier)
    price = row.get("over" if direction == "over" else "under")
    price_txt = f", {direction} {int(price):+d}" if price is not None else ""
    lage = _line_age(row)
    chk = f"checked {int(lage)} s ago" if lage is not None else "check time unknown"
    score = f"{item['away']} {item['away_pts']}, {item['home']} {item['home_pts']}"
    word = "above" if gap > 0 else "below"
    fa = float(item.get("foul_add") or 0)
    rec = item.get("record") or NO_RECORD
    if mens and dec and dec["phone"]:          # the gap comes from this game: show the record of THAT rule for the book named
        rec = rule_record_line(item.get("rtab") or {}, row.get("book"))
    ours_s, line_s = f"{float(item['ours']):.1f}", f"{float(row['line']):g}"
    fan_txt = ""
    if tier == "mens_best":
        fp = fan_row.get(direction) if fan_row else None
        fan_txt = "The book shown has the best number for this side of the books we check; this rule's record does not make any one book better than another. " + (f"Fanatics {float(fan_row['line']):g}{(' (' + direction + ' ' + format(int(fp), '+d') + ')') if fp is not None else ''}. " if fan_row else "Fanatics has no fresh line. ")
    lead = f"{'Halftime, ' if half else ''}{SEG_LABEL[seg]}: Ours {ours_s} vs Market {book} {line_s}"
    mid_txt = ""
    if mens and mid_ok:
        need = float(item["ours"]) + (thr if direction == "under" else -thr)
        mid_txt = (f" The test is on the middle of the US books ({float(item['mid']):g}); {book}'s own line is {abs(gap_row):.1f} points {'below' if gap_row > 0 else 'above'} our number."
                   + ("" if abs(gap_row) >= thr and (gap_row > 0) == (gap > 0) else f" Its line has moved so the gap to it is under {thr:g}: wait for {need:g} or {'higher' if direction == 'under' else 'lower'}."))
    text = (f"{lead}{price_txt}, {chk}. Our number ({item['ours_label']}, {float(oage):.0f} s old) is {abs(gap):.1f} points {word} the {'middle line' if mens and mid_ok else 'line'} (it leans {direction}).{mid_txt} {score}, {item['clock']}. "
            f"{fan_txt if tier == 'mens_best' else 'Fanatics comes first for you; this is not a Fanatics line, so check your screen. ' if tier != 'fanatics' else 'Check that your Fanatics screen shows the same line. '}"
            f"{rec}{(' ' + EARLY_NOTE) if early_men(item) else ''} Worth a look, at Watch level: a gap can mean the market knows something we do not (an injury, a lineup).{(f' Our number includes +{fa:g} for late fouling (measured table).') if fa > 0 else ('' if item.get('foul_table_on') else _foul_note(item, direction))} Not a bet call. Display only.")
    parts = [{"t": f"{'Halftime, ' if half else ''}{SEG_LABEL[seg]}: Ours ", "b": False}, {"t": ours_s, "b": True}, {"t": f" vs Market {book} ", "b": False}, {"t": line_s, "b": True}, {"t": f" ({direction}{price_txt.replace(', ' + direction, '')}), {item['away']} {item['away_pts']}, {item['home']} {item['home_pts']}, {item['clock']}", "b": False}]
    extra = {}
    if dec:
        st0 = item.get("start") or {}
        fa0 = float(item.get("foul_add") or 0)
        gb_raw = discounted(gap - fa0, item.get("start"), item.get("minutes_left")) if item.get("start") and item.get("minutes_left") is not None else None
        extra = {"gap_nofoul": round(gap - fa0, 2), "gap_b_nofoul": round(gb_raw, 2) if gb_raw is not None else None, "foul_add": fa0, "phone": dec["phone"], "start_tag": dec["tag"], "gap_b": dec["gap_b"], "g0": st0.get("g0"), "o0": st0.get("o0"), "m0": st0.get("m0"), "start_at": st0.get("at"), "minutes_left": item.get("minutes_left")}
        if dec["tag"] == "created":
            extra["paper"] = True
        gbs = f"{dec['gap_b']:+.1f}" if dec["gap_b"] is not None else "n/a"
        note = {None: f" The gap comes from this game: today's gap {gap:+.1f}, start-adjusted gap {gbs}.",
                "no_start": " Look, don't bet: no start reading for this game, so the gap may be mostly our pregame number. Not sent to the phone.",
                "start_gap": f" Look, don't bet: mostly our pregame number (today's gap {gap:+.1f}, start-adjusted gap {gbs}). Not sent to the phone.",
                "created": f" Paper only: the start-adjusted gap is {gbs} while today's gap is {gap:+.1f}."}[dec["tag"]]
        text += note
        detail_add = {None: " Gap comes from this game.", "no_start": " Look, don't bet: no start reading.", "start_gap": " Look, don't bet: mostly our pregame number.", "created": " Paper only."}[dec["tag"]]
    else:
        detail_add = ""
    if tier == "mens_best":
        detail_add += (f" Fanatics {float(fan_row['line']):g}." if fan_row else " Fanatics: no fresh line.")
    return {**extra, "rule": GROUP[seg], "key": f"{GROUP[seg]}:{item['league']}:{item['id']}:{seg}:{direction}", "gkey": f"{GROUP[seg]}:{item['league']}:{item['id']}:{seg}:{direction}", "league": item["league"],
            "id": str(item["id"]), "fired_at": now, "away": item["away"], "home": item["home"],
            "away_pts": item["away_pts"], "home_pts": item["home_pts"], "clock": item["clock"], "state": "watch", "level": "watch", "seg": seg, "direction": direction, "gap": round(gap, 1), "gap_book": round(gap_row, 1),
            "threshold": thr, "ours": round(float(item["ours"]), 1), "line": float(row["line"]), "primary": book, "book_key": row.get("book"), "line_age_s": lage, "ours_age_s": round(float(oage)), "fanatics": None, "alt": None,
            "title": f"{lead} ({direction}), {score}, {item['clock']}", "parts": parts, "record": rec, "detail": f"{book} {line_s}{price_txt}, {chk}; our number {float(oage):.0f} s old. {rec}{detail_add}",
            "text": text, "link": f"/ask?league={item['league']}&game={item['id']}", "status": "open"}


def regrow(last: dict | None, a: dict) -> bool:
    """A second alert for the same game, segment and direction only when the gap grew by REGROW or the market line moved by REMOVE."""
    if not last:
        return True
    return abs(float(a["gap"])) - abs(float(last.get("gap") or 0)) >= REGROW or abs(float(a["line"]) - float(last.get("line") or 0)) >= REMOVE


def gkey_of(a: dict) -> str:
    """The game-segment-direction key; alerts stored before it existed end in a level number that is dropped."""
    if a.get("gkey"):
        return a["gkey"]
    k = str(a.get("key") or "")
    return k.rsplit(":", 1)[0] if k.count(":") >= 5 else k


# ---- reading the live files (the alert job only; the web never reads the evidence file)
def _tail_records(path: Path) -> list[dict]:
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except OSError:
        return []
    out = []
    for ln in data.split(b"\n")[1:] if size > TAIL_BYTES else data.split(b"\n"):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def latest_by_game(root, sport: str, now: float) -> dict:
    """{event_id: newest live_resim record seen within EVIDENCE_MAX_AGE_S}. Today's and yesterday's Central-date files."""
    out = {}
    base = Path(root) / "live_evidence" / sport
    days = {(datetime.fromtimestamp(now, timezone.utc) + timedelta(hours=-6 - 24 * k)).strftime("%Y-%m-%d") for k in (0, 1)}
    for day in sorted(days):
        for rec in _tail_records(base / f"{day}.jsonl"):
            try:
                at = datetime.fromisoformat(str(rec.get("observed_at")).replace("Z", "+00:00")).timestamp()
            except ValueError:
                continue
            if now - at <= EVIDENCE_MAX_AGE_S and rec.get("source") == "live_resim":
                out[str(rec.get("event_id"))] = rec
    return out


LEAGUE_DIR = {"ncaamb": "ncaab", "ncaaw": "wncaab", "nbalive": "nba", "nhllive": "nhl", "ncaaflive": "ncaaf"}      # slate key -> live_evidence folder
_RESIM_CACHE: dict = {}
CACHE_S = 10.0


def resim_for(root, league: str, eid, seg: str, now: float) -> dict | None:
    """Our live re-simulated total for one game and segment: THE number the alerts use (same record, same reader, same freshness limit), for the headline and the rail to show. None when there is no fresh
    reading. The folder's tail is parsed at most once every 10 s per sport in a process, so a page request never re-reads it."""
    sport = LEAGUE_DIR.get(league)
    if not sport:
        return None
    key = (str(root), sport)
    hit = _RESIM_CACHE.get(key)
    if not hit or abs(now - hit[0]) > CACHE_S:
        hit = (now, latest_by_game(root, sport, now))
        _RESIM_CACHE[key] = hit
    rec = hit[1].get(str(eid))
    got = _resim(rec, seg) if rec else None
    if not got:
        return None
    try:
        obs = datetime.fromisoformat(str(rec.get("observed_at")).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return {"value": got[0], "label": got[1], "as_of": rec.get("as_of"), "observed_at": rec.get("observed_at"), "age_s": round(now - obs), "score_source": (rec.get("state") or {}).get("scoreSource")}


def resim_status(root, league: str, eid, now: float) -> dict:
    """{"refusal": the live re-sim's own code (e.g. key_player_out, on_floor_incomplete) or None, "our_age_s": seconds since our last live reading or None} for one game: what the desk shows as
    'Our number is paused: ...' instead of a blank. Same cache and reader as resim_for, so a page request never re-reads the folder."""
    out = {"refusal": None, "our_age_s": None}
    sport = LEAGUE_DIR.get(league)
    if not sport:
        return out
    key = (str(root), sport)
    hit = _RESIM_CACHE.get(key)
    if not hit or abs(now - hit[0]) > CACHE_S:
        hit = (now, latest_by_game(root, sport, now))
        _RESIM_CACHE[key] = hit
    rec = hit[1].get(str(eid))
    if not rec:
        return out
    ref = rec.get("refusal")
    if isinstance(ref, dict):
        ref = ref.get("code") or ref.get("reason")
    out["refusal"] = str(ref) if ref else None
    try:
        out["our_age_s"] = max(0, round(now - datetime.fromisoformat(str(rec.get("observed_at")).replace("Z", "+00:00")).timestamp()))
    except ValueError:
        pass
    return out


def items(root, now: float, provider: str | None = None, rule: str | None = None) -> list[dict]:
    """One item per live game and segment where we have our number, from the same record as the score and clock."""
    from syndicate.features.scenario import slate as SL
    prov = PROVIDERS[provider or PROVIDER]
    out = []
    for sport, league in SPORTS.items():
        cfg = SL.SLATES[league]
        thr = threshold_for(root, league)
        ftab = foul_table(root)
        starts = _read_starts(root) if league == "ncaamb" else {}
        rtab = record_table(root)
        lines = SL._load(root, cfg["lines"]).get("games") or {}
        for eid, rec in latest_by_game(root, sport, now).items():
            st = rec.get("state") or {}
            try:
                obs = datetime.fromisoformat(str(rec.get("observed_at")).replace("Z", "+00:00")).timestamp()
                oage = now - obs
            except ValueError:
                obs, oage = None, None
            try:
                lag = obs - datetime.fromisoformat(str(rec.get("as_of")).replace("Z", "+00:00")).timestamp() if obs is not None else None      # how far behind its own observation the reading was made
            except ValueError:
                lag = None
            for seg in SEGMENTS:
                if rule and GROUP[seg] != rule:
                    continue
                got = prov(rec, seg)
                if not got:
                    continue
                books = (((lines.get(eid) or {}).get(seg) or {}).get("books")) or []
                rows = []
                for b in books:
                    if b.get("line") is None or not b.get("live", True):
                        continue
                    at, sn = SL._ts(b.get("at")), SL._seen_age(b, now)
                    rows.append({"book": b.get("book"), "line": b.get("line"), "over": b.get("over"), "under": b.get("under"), "age_s": round(now - at) if at is not None else None,
                                 "seen_age_s": sn, "gone": bool(b.get("gone"))})
                per = int(st.get("period") or 1)
                left = float(st.get("clockSeconds") or 0)
                out.append({"sport": sport, "league": league, "id": eid, "away": rec.get("away_name") or rec.get("away"), "home": rec.get("home_name") or rec.get("home"),
                            "away_pts": st.get("awayScore"), "home_pts": st.get("homeScore"), "clock": f"{'Q' if sport != 'ncaab' else 'half '}{per} {int(left // 60)}:{int(left % 60):02d}" if sport != "ncaab" else f"{'1st' if per == 1 else '2nd'} half {int(left // 60)}:{int(left % 60):02d}",
                            "state": st, "seg": seg, "ours": got[0] + foul_add(ftab, league, st, st.get("homeScore"), st.get("awayScore"), seg), "minutes_left": minutes_left(sport, st) if league == "ncaamb" else None, "start": starts.get(str(eid)), "mid": middle_line(rows)[0], "nbooks": middle_line(rows)[1],
                            "rtab": rtab if league == "ncaamb" else None, "record": record_line(rtab, league, seg, abs(float(st.get("homeScore") or 0) - float(st.get("awayScore") or 0))), "foul_add": foul_add(ftab, league, st, st.get("homeScore"), st.get("awayScore"), seg), "foul_table_on": bool(ftab.get(league)) and seg == "g", "ours_label": got[1], "ours_age_s": oage, "lag_s": lag, "score_source": st.get("scoreSource"), "rows": rows, "threshold": thr})
    return out


GROUP_S = 120.0


def group(alerts: list[dict]) -> list[dict]:
    """Gap alerts that opened within two minutes of each other become ONE entry listing the games, biggest gap first. Everything else passes through unchanged. Display only."""
    gaps = sorted([a for a in alerts if str(a.get("rule") or "").startswith("gap_total")], key=lambda a: -float(a.get("fired_at") or 0))
    rest = [a for a in alerts if not str(a.get("rule") or "").startswith("gap_total")]
    groups, cur = [], []
    for a in gaps:
        if cur and float(cur[-1]["fired_at"]) - float(a["fired_at"]) > GROUP_S:
            groups.append(cur); cur = []
        cur.append(a)
    if cur:
        groups.append(cur)
    out = []
    for g in groups:
        if len(g) == 1:
            out.append(g[0]); continue
        g = sorted(g, key=lambda a: -abs(float(a.get("gap") or 0)))
        lines = [f"{a['away']} at {a['home']} ({SEG_LABEL.get(a.get('seg'), 'Full game')}, {a.get('clock')}): our {a['ours']:g} vs {a['primary']} {a['line']:g}, {abs(float(a['gap'])):.1f} {'above' if a['gap'] > 0 else 'below'}" + (f". {a['record']}" if a.get("record") else "") for a in g]
        out.append({**g[0], "key": "gap_group:" + g[0]["key"], "grouped": len(g), "items": g, "fired_at": max(float(a["fired_at"]) for a in g),
                    "title": f"{len(g)} games where our number and the market differ (biggest first)", "text": " | ".join(lines) + ". Worth a look, at Watch level: no measured record yet. Not a bet call. Display only.",
                    "link": g[0]["link"]})
    return rest + out


def rows_for(rule: str):
    return lambda root, now: items(root, now, rule=rule)


def settle(alert: dict, root):
    """Result when the game is over: the final total against our number and the line, which was closer. First-half totals are not kept, so no result for them (None until 12 hours then unknown)."""
    from syndicate.features.scenario import slate as SL
    key = {"nba": "nbalive", "ncaamb": "ncaamb", "ncaaw": "ncaaw"}.get(alert["key"].split(":")[1], alert["key"].split(":")[1])
    cfg = SL.SLATES.get(key)
    if not cfg:
        return False
    try:
        box = json.loads((Path(root) / "scenario" / cfg["box"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    g = (box.get("games") or {}).get(alert["id"])
    if not g:
        return False
    if not (g.get("final") or g.get("state") == "post"):
        return None
    total = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    if alert.get("seg") != "g":
        return {"final_total": None, "note": "first-half totals are not kept, so this one is not graded"}
    ours, line = float(alert["ours"]), float(alert["line"])
    return {"final_total": total, "ours": ours, "line": line, "closer": "ours" if abs(total - ours) < abs(total - line) else ("market" if abs(total - ours) > abs(total - line) else "tie")}


# ---- Women's college, lead 20+ in any quarter, our live total at least 3 under the books' middle line: the under (a registered paper test, own switch, default off)
LEAD_MIN = 20
UNDER_BY = 3.0
MIN_BOOKS = 3                       # the middle is the median of at least three US sportsbooks
MID_MAX_AGE_S = 300.0               # a quote that goes into the middle may be this old
ENTRY_DELAY_S = 45.0                # the bet price is the first one captured at or after our reading plus this
MAX_READING_LAG_S = 90.0            # our reading's as_of must be this close to when it was observed
US_BOOKS = ("fanatics", "draftkings", "fanduel", "betmgm", "betrivers", "bovada", "caesars", "williamhill", "espnbet", "hardrockbet")      # never Pinnacle, Kalshi, Polymarket
NAMED_ORDER = ("draftkings", "fanduel", "betmgm", "betrivers")
NAMED = {"draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "betrivers": "BetRivers"}
PAPER = "Paper test: plan on about +10% (0 to +20%), 140 games this season, found looking back"


def _fresh_rows(rows):
    out = []
    for r in rows or []:
        key = str(r.get("book") or "").lower().replace(" ", "").replace("_", "")
        if any(x in key for x in EXCLUDED) or r.get("line") is None or r.get("gone"):
            continue
        a = _line_age(r)
        if a is not None and a <= FRESH_S:
            out.append((key, r))
    return out


def mens_book_pick(rows, gap0: float):
    """Men's full-game gap alert: the better of DraftKings and FanDuel (fresh line, best number for the side, then best price), otherwise BetMGM; None if none is fresh."""
    side = "over" if gap0 > 0 else "under"
    fresh = _fresh_rows(rows)
    for names in (("draftkings", "fanduel"), ("betmgm",)):
        c = [r for k, r in fresh if any(n in k for n in names)]
        if c:
            return min(c, key=lambda r: ((float(r["line"]) if side == "over" else -float(r["line"])), -(_dec(r.get(side)) or 0)))
    return None


def _dec(a):
    try:
        a = float(a)
    except (TypeError, ValueError):
        return None
    return 1 + (100 / abs(a) if a < 0 else a / 100) if abs(a) >= 100 else None


def _main_line(r: dict) -> bool:
    """One row per book already (its latest); it counts only when both prices sit near -110 (decimal 1.6 to 2.25), so an alternate rung is never the book's middle."""
    o, u = _dec(r.get("over")), _dec(r.get("under"))
    return o is not None and u is not None and 1.6 <= o <= 2.25 and 1.6 <= u <= 2.25


def lead_rows(root, now: float) -> list[dict]:
    return [i for i in items(root, now, rule="gap_total") if i["sport"] == "wncaab" and i["seg"] == "g"]


def lead_under_alert(item: dict, now: float) -> dict | None:
    """Women's only, full game, lead 20+ in any quarter. Fires when our live total is 3+ under the median of at least three US sportsbooks' main lines (each book once, quote up to 300 s old),
    once per game, at the first of DraftKings, FanDuel, BetMGM, BetRivers (in that order) whose price was captured at or after our reading + 45 s. Our reading must have been made within 90 s of its
    observation and not from a lagging score feed. Never on the lead alone, never men's or NBA."""
    if item.get("sport") != "wncaab" or item.get("seg") != "g":
        return None
    st = item["state"]
    lead = abs(int(item.get("home_pts") or 0) - int(item.get("away_pts") or 0))
    oage = item.get("ours_age_s")
    if lead < LEAD_MIN or oage is None or int(st.get("period") or 0) < 1:
        return None
    lag = item.get("lag_s")
    if lag is None or lag > MAX_READING_LAG_S or "lagging" in str(item.get("score_source") or "").lower():
        return None
    mids, named = [], []
    for r in item["rows"]:
        key = str(r.get("book") or "").lower().replace(" ", "").replace("_", "")
        if r.get("line") is None or r.get("gone") or not any(b in key for b in US_BOOKS) or not _main_line(r):
            continue
        seen = r.get("seen_age_s") if r.get("seen_age_s") is not None else r.get("age_s")
        if seen is None or seen > MID_MAX_AGE_S:
            continue
        mids.append(float(r["line"]))
        want = next((w for w in NAMED_ORDER if w in key), None)
        if want and seen <= oage - ENTRY_DELAY_S:                       # captured at or after our reading + 45 s
            named.append((NAMED_ORDER.index(want), want, r))
    if len(mids) < MIN_BOOKS or not named:
        return None
    mids.sort()
    mid = mids[len(mids) // 2] if len(mids) % 2 else (mids[len(mids) // 2 - 1] + mids[len(mids) // 2]) / 2
    gap = mid - float(item["ours"])
    if gap < UNDER_BY:
        return None
    _, want, row = min(named, key=lambda x: x[0])
    book = NAMED[want]
    under = row.get("under")
    price_txt = f", under {int(under):+d}" if under is not None else ""
    score = f"{item['away']} {item['away_pts']}, {item['home']} {item['home_pts']}"
    text = (f"{PAPER}. Lead {lead}; our live total {float(item['ours']):.1f} is {gap:.1f} under the middle of the books' lines ({mid:g}, {len(mids)} US sportsbooks). "
            f"{book} total {float(row['line']):g}{price_txt}. Not Fanatics (our feed has no Fanatics women's lines): check your {book} screen. Watch level, a paper test and not a proven rule. Not a bet call. Display only.")
    return {"rule": "women_lead_under", "key": f"women_lead_under:{item['league']}:{item['id']}", "id": str(item["id"]), "fired_at": now, "away": item["away"], "home": item["home"],
            "away_pts": item["away_pts"], "home_pts": item["home_pts"], "clock": item["clock"], "state": "watch", "level": "watch", "seg": "g", "direction": "under", "gap": round(gap, 1), "lead": lead, "league": item["league"],
            "ours": round(float(item["ours"]), 1), "line": float(row["line"]), "primary": book, "fanatics": None, "alt": {"book": book, "line": float(row["line"]), "under": under, "outlier": False},
            "title": f"Women's lead {lead}, our total under the books: {score}, {item['clock']}", "text": text, "link": f"/ask?league={item['league']}&game={item['id']}", "status": "open"}


def lead_settle(alert: dict, root):
    from syndicate.features.scenario import slate as SL
    box = json.loads((Path(root) / "scenario" / SL.SLATES["ncaaw"]["box"]).read_text(encoding="utf-8")) if (Path(root) / "scenario" / SL.SLATES["ncaaw"]["box"]).exists() else {}
    g = (box.get("games") or {}).get(alert["id"])
    if not g:
        return False
    if not (g.get("final") or g.get("state") == "post"):
        return None
    total = float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0)
    line = float(alert["line"])
    return {"final_total": total, "line": line, "under": "won" if total < line else "push" if total == line else "lost"}
