"""'I placed a bet': one place that records a bet the person says they placed, for every sport and every game state (not started, live, finished), from typed fields or one sentence.
Lane scenario-engine, 2026-12-31. RECORD ONLY: it writes one row to Ask's own ledger (`ask_ledger.json`, rows `ask:<ref>`) and nothing else. It never places a bet, never feeds an order, plan,
sizing or exposure path, and nothing reads these rows to do so (the reader audit in `ask_bets`). Off unless `scenario/ask_log_bets.json` {"on": true}, the same switch as every other Ask save.

Totals (full game or first half) are graded where a final is on file. A spread, moneyline, prop or parlay is saved AS WRITTEN (the person's own words, price, stake, book) and marked "not graded: mark it
won or lost yourself"; `set_result` marks it won, lost, push, void or open later.
Grading: college basketball rows are graded from the final box (see `college_bets`); other sports are saved and listed, and say "not graded yet" until a finals source exists for them.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from syndicate.features.shared import ask_bets as AB

CT = ZoneInfo("America/Chicago")
# league key -> (ledger sport, human league, box file, slate board file)
SOURCES = {
    "ncaab": ("ncaab", "men's college basketball", "live_box_ncaab.json", None),
    "wncaab": ("ncaab", "women's college basketball", "live_box_wncaab.json", None),
    "nba": ("nba", "NBA", "live_box_nba.json", "slate_board_nba.json"),
    "nhl": ("nhl", "NHL", "live_box_nhl.json", "slate_board_nhl.json"),
    "ncaaf": ("ncaaf", "college football", "live_box_ncaaf.json", "slate_board_ncaaf.json"),
    "nfl": ("nfl", "NFL", "live_box_nfl.json", "slate_board_nfl.json"),
}
COLLEGE_BASKETBALL = ("ncaab", "wncaab")
BOOK_WORDS = {"fanatics": "Fanatics", "draftkings": "DraftKings", "dk": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "mgm": "BetMGM", "betrivers": "BetRivers", "caesars": "Caesars",
              "espnbet": "ESPN BET", "espn bet": "ESPN BET", "hard rock": "Hard Rock Bet", "hardrock": "Hard Rock Bet", "bovada": "Bovada", "pinnacle": "Pinnacle", "bet365": "bet365"}
STOP = {"i", "a", "an", "the", "placed", "place", "bet", "took", "take", "played", "got", "on", "at", "for", "in", "of", "and", "my", "to", "with", "game", "total", "under", "over", "u", "o",
        "boosted", "boost", "full", "first", "1st", "half", "1h", "women", "womens", "women's", "mens", "men's", "w", "vs", "v", "versus", "@", "dollars", "stake", "risk", "risked", "odds", "price", "line",
        "points", "pts", "and", "is", "it", "was", "won", "lost"}


# ---- the sentence -----------------------------------------------------------------------------------------------------------------------------------------------------------------------
def parse_sentence(text: str) -> dict:
    """Pull what a person types ('I placed under 146.5 at -110 for $250 on Fanatics, Louisville Boston College') into fields. Missing pieces stay missing; nothing is guessed."""
    t = " " + re.sub(r"\s+", " ", str(text or "")).strip() + " "
    low = t.lower()
    out: dict = {}
    m = re.search(r"\b(under|over|u|o)\s*(\d{1,3}(?:\.\d)?)\b", low)
    if m:
        out["side"] = "under" if m.group(1) in ("under", "u") else "over"
        out["line"] = float(m.group(2))
    if re.search(r"\b(spread|moneyline|money line|ml|parlay|prop|props)\b", low):
        out["unsupported"] = True
    m = re.search(r"(?:\bat\b|@|\bodds\b|\bprice\b)\s*([+-]\s?\d{3,4})\b", low) or re.search(r"(?<![\d.])([+-]\s?\d{3,4})\b", low)
    if m:
        out["price"] = int(m.group(1).replace(" ", ""))
    m = re.search(r"\$\s?(\d+(?:\.\d+)?)", low) or re.search(r"\bfor\s+(\d+(?:\.\d+)?)\s*(?:dollars|bucks)\b", low)
    if m:
        out["stake"] = float(m.group(1))
    if re.search(r"\bboost(?:ed)?\b", low):
        out["boosted"] = True
    if re.search(r"\b(1st half|first half|1h|h1)\b", low):
        out["seg"] = "h1"
    for w in sorted(BOOK_WORDS, key=len, reverse=True):
        if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
            out["book"] = BOOK_WORDS[w]
            break
    if re.search(r"\b(women|womens|women's|wbb|ncaaw)\b", low):
        out["women"] = True
    elif re.search(r"\b(mens|men's|men)\b", low):
        out["women"] = False
    # the team words: whatever is left after the pieces above come out
    rest = low
    for pat in (r"\b(under|over)\s*\d{1,3}(?:\.\d)?\b", r"[+-]\s?\d{3,4}\b", r"\$\s?\d+(?:\.\d+)?", r"\b\d+(?:\.\d+)?\b"):
        rest = re.sub(pat, " ", rest)
    for w in BOOK_WORDS:
        rest = re.sub(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", " ", rest)
    out["team_words"] = [w for w in re.findall(r"[a-z][a-z.'&-]*", rest) if w.strip(".'") not in STOP and len(w) > 1]
    return out


# ---- the games --------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def all_games(root) -> list[dict]:
    """Every game we know of in any state, one dict each: {league, sport, id, away, home, start, state}. Boxes (live and finished), the boards' not-started lists, then finals."""
    sc = Path(root) / "scenario"
    out, seen = [], set()

    def add(league, eid, away, home, start, state):
        key = (league, str(eid))
        if not eid or not away or not home or key in seen:
            return
        seen.add(key)
        out.append({"league": league, "sport": SOURCES[league][0], "id": str(eid), "away": str(away), "home": str(home), "start": start, "state": state})

    for league, (_s, _h, box, board) in SOURCES.items():
        d = _read(sc / box)
        for eid, g in (d.get("games") or {}).items():
            add(league, eid, g.get("away"), g.get("home"), g.get("start"), "post" if g.get("final") else (g.get("state") or "in"))
        for g in d.get("upcoming") or []:
            add(league, g.get("id") or g.get("event_id"), g.get("away"), g.get("home"), g.get("start"), "pre")
        if board:
            for g in _read(sc / board).get("games") or []:
                add(league, g.get("id"), g.get("away"), g.get("home"), g.get("start"), "post" if g.get("final") else (g.get("state") or "pre"))
    for eid, g in (_read(sc / "ask_finals.json").get("games") or {}).items():
        league = "wncaab" if g.get("league") == "womens" else "ncaab"
        add(league, eid, g.get("away"), g.get("home"), g.get("start"), "post")
    return out


def _tok(name: str) -> list[str]:
    return [w for w in re.findall(r"[a-z][a-z.'&-]*", str(name).lower()) if len(w) > 1]


def _hit(word: str, name_tokens: list[str]) -> bool:
    w = word.strip(".'")
    return any(n == w or (len(w) >= 3 and n.startswith(w)) for n in name_tokens)         # 'pitt' finds Pittsburgh


def find_games(root, words: list[str], women: bool | None = None, sport: str | None = None) -> list[dict]:
    """Games whose BOTH teams are named by the words (a word may be the start of a team's word). Best score first."""
    out = []
    for g in all_games(root):
        if sport and g["league"] != sport and g["sport"] != sport:
            continue
        if women is not None and (g["league"] == "wncaab") != women and g["league"] in COLLEGE_BASKETBALL:
            continue
        a, h = _tok(g["away"]), _tok(g["home"])
        wa = sum(1 for w in words if _hit(w, a))
        wh = sum(1 for w in words if _hit(w, h))
        if wa and wh:
            used = sum(1 for w in words if _hit(w, a) or _hit(w, h))
            out.append((used, wa + wh, g))
    out.sort(key=lambda x: (-x[0], -x[1]))
    best = out[0][0] if out else 0
    return [g for u, _n, g in out if u == best]


def _label(g: dict) -> str:
    return f"{g['away']} @ {g['home']} ({SOURCES[g['league']][1]}, {'not started' if g['state'] in ('pre', 'scheduled') else 'finished' if g['state'] == 'post' else 'live'})"


# ---- saving -----------------------------------------------------------------------------------------------------------------------------------------------------------------------------
def _when(value, now: float) -> float:
    """A backdated time: an ISO time, 'YYYY-MM-DD H:MM AM/PM' in Central, or 'H:MM AM/PM' (today, Central). Empty is now."""
    if value in (None, ""):
        return now
    s = str(value).strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=CT)).timestamp()
    except ValueError:
        pass
    m = re.fullmatch(r"(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})\s*([ap]m)?(?:\s*(?:ct|cst|central))?", s.lower())
    if not m:
        raise ValueError("the time placed must look like 11:39 AM or 2026-12-31 11:39 AM (Central)")
    day = m.group(1) or datetime.fromtimestamp(now, CT).strftime("%Y-%m-%d")
    hh, mm = int(m.group(2)), int(m.group(3))
    if m.group(4):
        hh = hh % 12 + (12 if m.group(4) == "pm" else 0)
    return datetime.fromisoformat(f"{day}T{hh:02d}:{mm:02d}:00").replace(tzinfo=CT).timestamp()


def _central_date(g: dict, placed_ts: float) -> str:
    try:
        return datetime.fromisoformat(str(g.get("start")).replace("Z", "+00:00")).astimezone(CT).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return datetime.fromtimestamp(placed_ts, CT).strftime("%Y-%m-%d")


def _existing(ref: str, ledger_path) -> dict | None:
    from syndicate.features import prediction_ledger as pl
    pid = AB.ASK_ID_PREFIX + ref
    for r in pl.load_all_predictions(ledger_path=AB.ask_ledger_path(ledger_path)):
        if r.get("id") == pid:
            return r
    return None


def place(root, body: dict, ledger_path=None, now: float | None = None) -> dict:
    """The one entry point. body: either {"text": "<sentence>"} or fields (all optional where the game can be found by names):
    league (ncaab|wncaab|nba|nhl|ncaaf|nfl), game_id, away, home, seg ("g"|"h1"), side, line, price, stake, book, boosted, placed_at, confirm_duplicate, game_choice.
    Returns {"saved": True, ...} or {"saved": False, "why": ...} or {"saved": False, "ask": "which_game"|"duplicate", ...}; never raises for bad input."""
    now = time.time() if now is None else now
    if not AB.enabled(root):
        return {"saved": False, "why": "saving bets is off"}
    b = dict(body or {})
    p = parse_sentence(b["text"]) if b.get("text") else {}
    for k in ("side", "line", "price", "stake", "book", "boosted", "seg"):         # typed fields win over the sentence
        if b.get(k) not in (None, ""):
            p[k] = b[k]
    no_total = b.get("text") and p.get("side") is None and p.get("line") is None and not b.get("side")      # no over/under number in the sentence: a spread, prop, parlay or anything else, saved as written
    if p.get("unsupported") or no_total or str(b.get("kind") or "") == "other":
        return place_other(root, b, p, ledger_path, now)
    try:
        side = "over" if str(p.get("side") or "").lower() in ("over", "o") else "under" if str(p.get("side") or "").lower() in ("under", "u") else None
        line = float(p["line"]) if p.get("line") not in (None, "") else None
        price = int(float(str(p["price"]).replace(" ", ""))) if p.get("price") not in (None, "") else None
        stake = float(p["stake"]) if p.get("stake") not in (None, "") else None
    except (TypeError, ValueError):
        return {"saved": False, "why": "the line, price and stake must be numbers"}
    missing = [n for n, v in (("side (over or under)", side), ("line", line), ("price (like -110)", price), ("stake in dollars", stake)) if v is None]
    if missing:
        return {"saved": False, "why": "I still need: " + ", ".join(missing), "got": {k: v for k, v in p.items() if k != "team_words"}}
    if abs(price) < 100:
        return {"saved": False, "why": "the price must be American odds like -110 or +120"}
    seg = "h1" if str(p.get("seg") or "g") == "h1" else "g"
    # the game
    league = str(b.get("league") or "").lower() or None
    if league and league not in SOURCES:
        return {"saved": False, "why": "league must be one of " + ", ".join(SOURCES)}
    g = None
    if b.get("game_id"):
        cand = [x for x in all_games(root) if x["id"] == str(b["game_id"]) and (not league or x["league"] == league)]
        if len(cand) == 1:
            g = cand[0]
        elif not cand and b.get("away") and b.get("home") and league:
            g = {"league": league, "sport": SOURCES[league][0], "id": str(b["game_id"]), "away": str(b["away"])[:60], "home": str(b["home"])[:60], "start": b.get("start"), "state": "post"}
        elif len(cand) > 1:
            return {"saved": False, "ask": "which_game", "why": "two games have that id", "choices": [{"league": x["league"], "game_id": x["id"], "label": _label(x)} for x in cand]}
    if g is None:
        words = p.get("team_words") or [w for w in _tok(" ".join(str(b.get(k) or "") for k in ("away", "home")))]
        if b.get("choice"):
            words = []
        cand = find_games(root, words, women=p.get("women"), sport=league) if words else []
        if not cand:
            return {"saved": False, "why": "I could not find that game. Name both teams, or send the league and game id.", "got": {k: v for k, v in p.items() if k != "team_words"}}
        if len(cand) > 1:
            return {"saved": False, "ask": "which_game", "why": "More than one game fits. Which one?", "choices": [{"league": x["league"], "game_id": x["id"], "label": _label(x)} for x in cand[:6]]}
        g = cand[0]
    try:
        placed_ts = _when(b.get("placed_at"), now)
    except ValueError as exc:
        return {"saved": False, "why": str(exc)}
    typed = str(p.get("book") or "").strip()[:60]
    key = re.sub(r"[^a-z0-9]", "", typed.lower()) or "other"
    book_key = key if key in AB.BOOKS else "other"
    college = g["league"] in COLLEGE_BASKETBALL
    unit = "goals" if g["sport"] == "nhl" else "points"
    seg_label = "1st half" if seg == "h1" else "Full game"
    sel = f"{side.title()} {line:g} {g['away']} @ {g['home']} ({seg_label})"
    ref = AB.bet_ref(g["sport"], g["id"], seg, side, f"{line:g}", price)
    dup = _existing(ref, ledger_path)
    if dup and not b.get("confirm_duplicate"):
        return {"saved": False, "ask": "duplicate", "why": "You already saved this exact bet (same game, side, line and price). Save another copy?", "existing": {"id": dup.get("id"), "selection": dup.get("selection"), "stake": dup.get("stake")},
                "confirm_with": {"confirm_duplicate": True}}
    if dup:
        ref = f"{ref}-{uuid.uuid4().hex[:6]}"
    grading = ("from the final box score" if seg == "g" else "not graded yet (first-half scores are not kept)") if college else "not graded yet (no finals source for this sport yet)"
    row = AB.record_placed_ask(sport=g["sport"], market="total" if seg == "g" else "total_h1", selection=sel, price=price, stake=stake, book=book_key, boosted=bool(p.get("boosted")), ref=ref,
                               game_key=f"{g['sport']}|{_central_date(g, placed_ts)}|{g['id']}", game_date=_central_date(g, placed_ts), ledger_path=ledger_path,
                               now=datetime.fromtimestamp(placed_ts, timezone.utc),
                               extra={"college": college, "placed_api": True, "league": g["league"], "event_id": g["id"], "segment": seg, "side": side, "line": line, "unit": unit,
                                      "book_name": typed or None, "home": g["home"], "away": g["away"], "grading": grading, "backdated": abs(placed_ts - now) > 600})
    return {"saved": True, "ref": ref, "id": row.get("id") if isinstance(row, dict) else AB.ASK_ID_PREFIX + ref, "selection": sel, "league": g["league"], "game_id": g["id"], "game": _label(g),
            "side": side, "line": line, "price": price, "stake": stake, "book": typed or book_key, "boosted": bool(p.get("boosted")), "placed_at": datetime.fromtimestamp(placed_ts, CT).strftime("%Y-%m-%d %I:%M %p CT"),
            "grading": grading, "note": "Recorded only. Nothing was placed."}


# ---- any other bet, saved as written; the person marks the result ------------------------------------------------------------------------------------------------------------------------------
RESULTS = ("won", "lost", "push", "void", "open")
MANUAL = "ask_manual_results.json"


def place_other(root, b: dict, p: dict, ledger_path=None, now: float | None = None) -> dict:
    """A spread, moneyline, prop or parlay (or anything not a total): the description exactly as typed, the American price, the stake, the book. No game is needed (a matching game is attached when the
    names find exactly one). Not graded by us: the row says so, and the person sets won, lost, push or void."""
    now = time.time() if now is None else now
    desc = re.sub(r"\s+", " ", str(b.get("description") or b.get("text") or "")).strip()[:300]
    try:
        price = int(float(str(p.get("price")).replace(" ", ""))) if p.get("price") not in (None, "") else None
        stake = float(p["stake"]) if p.get("stake") not in (None, "") else None
    except (TypeError, ValueError):
        return {"saved": False, "why": "the price and stake must be numbers"}
    missing = [n for n, v in (("what the bet is (your own words)", desc), ("price (like -110 or +450)", price), ("stake in dollars", stake)) if not v]
    if missing:
        return {"saved": False, "why": "I still need: " + ", ".join(missing)}
    if abs(price) < 100:
        return {"saved": False, "why": "the price must be American odds like -110 or +450"}
    try:
        placed_ts = _when(b.get("placed_at"), now)
    except ValueError as exc:
        return {"saved": False, "why": str(exc)}
    typed = str(p.get("book") or "").strip()[:60]
    key = re.sub(r"[^a-z0-9]", "", typed.lower()) or "other"
    book_key = key if key in AB.BOOKS else "other"
    day = datetime.fromtimestamp(placed_ts, CT).strftime("%Y-%m-%d")
    ref = AB.bet_ref("other", re.sub(r"[^a-z0-9]", "", desc.lower())[:60], price, f"{stake:g}", day)
    dup = _existing(ref, ledger_path)
    if dup and not b.get("confirm_duplicate"):
        return {"saved": False, "ask": "duplicate", "why": "You already saved this exact bet today (same words, price and stake). Save another copy?",
                "existing": {"id": dup.get("id"), "selection": dup.get("selection"), "stake": dup.get("stake")}, "confirm_with": {"confirm_duplicate": True}}
    if dup:
        ref = f"{ref}-{uuid.uuid4().hex[:6]}"
    grading = "not graded: mark it won or lost yourself"
    row = AB.record_placed_ask(sport=str(b.get("sport") or "other")[:20], market="other", selection=desc, price=price, stake=stake, book=book_key, boosted=bool(p.get("boosted")), ref=ref,
                               game_date=day, ledger_path=ledger_path, now=datetime.fromtimestamp(placed_ts, timezone.utc),
                               extra={"college": False, "placed_api": True, "manual_grade": True, "book_name": typed or None, "grading": grading, "backdated": abs(placed_ts - now) > 600})
    return {"saved": True, "ref": ref, "id": row.get("id") if isinstance(row, dict) else AB.ASK_ID_PREFIX + ref, "selection": desc, "price": price, "stake": stake, "book": typed or book_key,
            "boosted": bool(p.get("boosted")), "placed_at": datetime.fromtimestamp(placed_ts, CT).strftime("%Y-%m-%d %I:%M %p CT"), "grading": grading, "note": "Recorded only. Nothing was placed."}


def manual_results(root) -> dict:
    return _read(Path(root) / "scenario" / MANUAL).get("results") or {}


def set_result(root, bet_id: str, result: str, now: float | None = None) -> dict:
    """The person marks a saved bet won, lost, push, void or back to open. Only ever a mark on our own record; allowed for any saved Ask bet id."""
    import os
    result = str(result or "").lower()
    if result not in RESULTS:
        return {"saved": False, "why": "result must be one of " + ", ".join(RESULTS)}
    bet_id = str(bet_id or "")
    if not bet_id.startswith(AB.ASK_ID_PREFIX):
        return {"saved": False, "why": "that is not a saved Ask bet"}
    path = Path(root) / "scenario" / MANUAL
    cur = manual_results(root)
    if result == "open":
        cur.pop(bet_id, None)
    else:
        cur[bet_id] = {"result": result, "at": datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"results": cur}, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)
    return {"saved": True, "id": bet_id, "result": result}
