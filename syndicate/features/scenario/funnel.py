"""The betting funnel at the front of Ask: ALL POSSIBLE BETS -> OPPORTUNITY -> PLACE THIS BET, read from the shared scored list.

Contract: `.syndicate/signal_score_file_contract_2026-12-26.md` (decision-engine lane). Web only READS small files a worker writes under
`<data root>/signal_score/` (counts.json, top.json, games/<game key>.json) and never computes a score. A missing file means no funnel; a file older than its
`stale_after_s` is shown as "not current". Everything here is display only and default off (`scenario/ask_funnel.json` {"on": true}, or SYNDICATE_ASK_FUNNEL).
Until a signal is proven the chance used is the market's own, and the page says so."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STAGES = (("all", "All possible bets"), ("opportunity", "Opportunity for betting"), ("place", "Place this bet"))
WATCH_STAGE = ("watch", "Watch")  # a fourth stage the decision engine may write; shown only when the files carry it
TOP_N = 5
_CACHE: dict[str, tuple[float, Any]] = {}

FALLBACK_REASON = {
    "no_proven_signal": "No signal has been proven yet, so nothing can be promoted to Opportunity.",
    "no_opportunity": "No bet has reached Opportunity, so none can be a Place this bet.",
    "fewer_than_3_families": "Fewer than three kinds of evidence agree on it.",
    "price_gate": "The price is past the worst price worth taking.",
    "cell_tripped": "That kind of bet is switched off after losing beyond noise.",
    "stale_data": "The data behind it is too old.",
    "unclear_injury": "A player's status is unclear.",
    "same_game_contradiction": "Another bet in the same game contradicts it.",
    "model_off": "The scoring model is off.",
}
STAT_WORDS = {"player_assists": "assists", "player_points": "points", "player_rebounds": "rebounds", "player_threes": "threes", "player_points_rebounds_assists": "points+rebounds+assists",
              "rec": "catches", "rec_yds": "receiving yards", "rush_yds": "rushing yards", "car": "carries", "pass_yds": "passing yards", "att": "pass attempts", "pass_td": "passing touchdowns"}
MARKET_WORDS = {"spreads": "spread", "spreads_alt": "alternate spread", "totals": "total", "totals_alt": "alternate total", "h2h": "to win", "moneyline": "to win"}


def enabled(root: Path) -> bool:
    import os
    try:
        f = json.loads((root / "scenario" / "ask_funnel.json").read_text(encoding="utf-8"))
        if isinstance(f, dict) and "on" in f:
            return bool(f["on"])
    except Exception:  # noqa: BLE001
        pass
    return str(os.environ.get("SYNDICATE_ASK_FUNNEL", "")).strip().lower() in {"1", "true", "yes", "on"}


def read(path: Path):
    """A small JSON file, parsed once per change of its modified time (a request never re-parses an unchanged file). None when missing or unreadable."""
    try:
        m = path.stat().st_mtime
    except OSError:
        return None
    hit = _CACHE.get(str(path))
    if hit and hit[0] == m:
        return hit[1]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    _CACHE[str(path)] = (m, doc)
    return doc


def _age_s(iso: str | None, now: float) -> float | None:
    try:
        return now - datetime.fromisoformat(str(iso).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def pct(x) -> str:
    return "n/a" if x is None else f"{round(float(x) * 100)}%"


def price_text(p) -> str:
    return "n/a" if p is None else (f"+{int(p)}" if p > 0 else str(int(p)))


def plain_label(line: dict) -> str:
    """'Orlando Magic @ Atlanta Hawks' style names are not in the list, so: player, side, line and stat in words, or the label with the market in words."""
    stat = STAT_WORDS.get(line.get("stat") or "", (line.get("stat") or "").replace("_", " "))
    if line.get("player"):
        name = " ".join(w.capitalize() for w in str(line["player"]).split())
        return f"{name} {line.get('side') or ''} {line.get('line'):g} {stat}".replace("  ", " ") if line.get("line") is not None else f"{name} {stat}"
    lab = str(line.get("label") or line.get("key") or "")
    for k, v in MARKET_WORDS.items():
        lab = re.sub(rf"\b{k}\b", v, lab)
    return lab


def _matches(row: dict, sport, phase, typ) -> bool:
    return (not sport or row.get("sport") == sport) and (not phase or row.get("phase") == phase) and (not typ or row.get("type") == typ)


def brief(line: dict, now: float) -> dict:
    age = _age_s(line.get("book_updated_at") or ((line.get("prices") or [{}])[0] or {}).get("updated_at"), now)
    return {"key": line.get("key"), "game_key": line.get("game_key"), "label": plain_label(line), "sport": line.get("sport"), "phase": line.get("phase"), "type": line.get("type"),
            "p": line.get("p_use"), "price": line.get("best_price"), "book": line.get("best_book"), "age_s": age, "stage": line.get("stage")}


def overview(root: Path, sport=None, phase=None, typ=None, now: float | None = None) -> dict:
    import time
    now = now if now is not None else time.time()
    d = root / "signal_score"
    counts, top = read(d / "counts.json"), read(d / "top.json")
    if not isinstance(counts, dict):
        return {"ok": True, "available": False}
    rows = [r for r in counts.get("stages") or [] if _matches(r, sport, phase, typ)]
    n = {"all": sum(int(r.get("all_lines") or 0) for r in rows), "opportunity": sum(int(r.get("opportunity") or 0) for r in rows), "place": sum(int(r.get("place") or 0) for r in rows)}
    has_watch = any("watch" in r for r in rows) or any(L.get("stage") == "watch" for L in (top or {}).get("lists") or [])
    stages = STAGES + ((WATCH_STAGE,) if has_watch else ())
    if has_watch:
        n["watch"] = sum(int(r.get("watch") or 0) for r in rows)
    reasons = counts.get("reason_text") or {}
    why: dict[str, str] = {}
    for st in ("opportunity", "place"):
        if n[st] == 0:
            codes = [((r.get("blocked") or {}).get(st)) for r in rows if (r.get("blocked") or {}).get(st)]
            code = max(set(codes), key=codes.count) if codes else None
            why[st] = reasons.get(code) or FALLBACK_REASON.get(code or "", "Nothing has reached this stage yet.")
    lists: dict[str, list] = {s: [] for s, _ in stages}
    for L in (top or {}).get("lists") or []:
        if _matches(L, sport, phase, typ) and L.get("stage") in lists:
            lists[L["stage"]] += [brief(x, now) for x in L.get("items") or []]
    for s in lists:
        lists[s] = sorted(lists[s], key=lambda b: -(b["p"] or 0))[:TOP_N]
    stale_after = (counts.get("stale_after_s") or {}).get(phase or "live", 180)
    age = _age_s(counts.get("updated_at"), now)
    proven = counts.get("proven") or {}
    return {"ok": True, "available": True, "updated_at": counts.get("updated_at"), "age_s": age, "stale": age is None or age > float(stale_after), "model_version": counts.get("model_version"),
            "unproven": not proven.get("any"), "why_unproven": proven.get("why_empty"), "funnel": [{"stage": s, "label": lab, "n": n[s]} for s, lab in stages],
            "why_empty": why, "lists": lists, "sports": sorted({r.get("sport") for r in counts.get("stages") or [] if r.get("sport")}),
            "sample": bool((top or {}).get("sample") or counts.get("sample"))}


MAX_PAGE = 50
MAX_OFFSET = 2000


def page(root: Path, stage: str = "all", sport=None, phase=None, typ=None, offset: int = 0, limit: int = TOP_N, now: float | None = None) -> dict:
    """More rows of one stage than the default top five: an offset and limit (limit at most MAX_PAGE, offset at most MAX_OFFSET), filtered by sport, type (game or prop) and
    phase (pregame or live). The writer keeps only its best 10 per sport/phase/type in top.json, so rows past those come from the per-game files (lines with two or more
    books, at most 100 a game): `total` is what those files hold for this filter, `stage_total` is the whole stage's count from counts.json, and `partial` says when the two differ."""
    import time
    now = now if now is not None else time.time()
    stage = stage if stage in {s for s, _ in STAGES} | {WATCH_STAGE[0]} else "all"
    offset = max(0, min(int(offset or 0), MAX_OFFSET))
    limit = max(1, min(int(limit or TOP_N), MAX_PAGE))
    d = root / "signal_score"
    counts = read(d / "counts.json")
    if not isinstance(counts, dict):
        return {"ok": True, "available": False}
    seen: set = set()
    found: list[dict] = []

    def take(ln):
        k = (ln.get("key"), ln.get("game_key"))
        if ln.get("stage") == stage and _matches(ln, sport, phase, typ) and k not in seen:
            seen.add(k)
            found.append(ln)
    for L in (read(d / "top.json") or {}).get("lists") or []:
        for ln in L.get("items") or []:
            take({**ln, "stage": ln.get("stage") or L.get("stage")})
    try:
        names = sorted(p.name for p in (d / "games").glob("*.json"))
    except OSError:
        names = []
    for nm in names:
        for ln in (read(d / "games" / nm) or {}).get("lines") or []:
            take(ln)
    found.sort(key=lambda ln: -(ln.get("p_use") or 0))
    ov = overview(root, sport, phase, typ, now)
    stage_total = next((f["n"] for f in ov.get("funnel", []) if f["stage"] == stage), None)
    return {"ok": True, "available": True, "stage": stage, "offset": offset, "limit": limit, "total": len(found), "stage_total": stage_total,
            "partial": stage_total is not None and stage_total > len(found), "max_limit": MAX_PAGE,
            "items": [brief(x, now) for x in found[offset:offset + limit]]}


def rules(root: Path) -> dict:
    """The decision engine's rules file, returned as written. Not available when it is missing or unreadable."""
    doc = read(root / "signal_score" / "rules.json")
    if doc is None:
        return {"ok": True, "available": False, "message": "not available"}
    return {"ok": True, "available": True, "rules": doc}


def find_line(root: Path, key: str, game_key: str | None) -> dict | None:
    d = root / "signal_score"
    if game_key:
        doc = read(d / "games" / (re.sub(r"[^a-z0-9@_-]", "_", game_key.lower().replace("|", "_")) + ".json"))
        for ln in (doc or {}).get("lines") or []:
            if ln.get("key") == key:
                return ln
    for L in (read(d / "top.json") or {}).get("lists") or []:
        for ln in L.get("items") or []:
            if ln.get("key") == key:
                return ln
    return None


def reason_sentences(line: dict) -> list[str]:
    """The reason in plain words from the codes and numbers in the list (the list carries codes, Ask writes the sentences). The football reason comes first when the list has one."""
    nums = line.get("reason_numbers") or {}
    out = []
    if line.get("reason_text"):
        out.append(str(line["reason_text"]))
    bits = []
    if line.get("p_market") is not None:
        bits.append(f"the books put it at {pct(line['p_market'])}" + (f" ({nums['books_quoting']} books quoting)" if nums.get("books_quoting") else ""))
    if nums.get("sim_p") is not None:
        bits.append(f"our simulation says {pct(nums['sim_p'])}")
    if bits:
        out.append(plain_label(line) + ": " + ", ".join(bits) + ".")
    out.append(FALLBACK_REASON.get(line.get("reason_code") or "", "") or "No reason code was given.")
    return out


def bet_blocks(line: dict, now: float | None = None, unproven: bool = True) -> list[dict]:
    import time
    now = now if now is not None else time.time()
    T = lambda t: {"type": "text", "text": t}
    stage = {"all": "All possible bets", "opportunity": "Opportunity for betting", "place": "Place this bet", "watch": "Watch"}.get(line.get("stage"), "All possible bets")
    out = [T(f"{plain_label(line)} is on the {STAGE_NAME.get(stage, stage)} list." + (" Unproven: the scored list has not proved any signal yet, so the chance below is the market's own and there is no edge claimed." if unproven else ""))]
    out += [T(s) for s in reason_sentences(line)]
    sig = line.get("signals") or []
    out.append(T("Signals: " + ("; ".join(f"{s.get('name')} ({s.get('points')} points, {s.get('direction')})" for s in sig) if sig else "none counted yet.")))
    miss = line.get("missing") or []
    if miss:
        out.append(T("What is missing: " + "; ".join(f"{m.get('what')} ({m.get('effect')})" for m in miss) + "."))
    drop = line.get("drop_if") or []
    if drop:
        out.append(T("What would drop it: " + "; ".join(drop_text(d) for d in drop) + "."))
    prices = sorted([p for p in line.get("prices") or [] if p.get("price") is not None], key=lambda p: -(p["price"] if p["price"] > 0 else 100 / -p["price"] * 100))
    if prices:
        parts = []
        for p in prices[:4]:
            a = _age_s(p.get("updated_at"), now)
            basis = "book's own time" if p.get("updated_at_basis") == "book" else "when we saw it"
            parts.append(f"{price_text(p['price'])} at {p.get('book')} ({'age unknown' if a is None else age_phrase(a)}, {basis})")
        out.append(T("Best price across the books we record: " + "; ".join(parts) + "."))
    ex = (line.get("exit") or {}).get("even_out_price")
    if ex is not None:
        out.append(T(f"Exit plan: the other side at {price_text(ex)} or better gets you out even."))
    lv = line.get("live") or {}
    if lv.get("source") not in (None, "none") and lv.get("as_of"):
        out.append(T(f"Live feed: {lv.get('score_away')}-{lv.get('score_home')}, period {lv.get('period')}, {lv.get('clock')} (source {lv.get('source')}, {int(lv.get('age_s') or 0)} seconds old). The TV may be ahead of this."))
    out.append({"type": "text", "text": "If you bet it, tell me like this: I bet it at -110, $20."})
    out.append({"type": "buttons", "items": [{"label": "Why isn't this a Place this bet?", "turn": "funnel:why_not_place"}, {"label": "Tell me if it moves", "turn": "funnel:watch"}]})
    return out


def age_phrase(a):
    if a < 90:
        return f"{int(a)} seconds old"
    if a < 5400:
        return f"{a / 60:.0f} minutes old"
    if a < 129600:
        return f"{a / 3600:.0f} hours old"
    return f"{a / 86400:.0f} days old"


STAGE_NAME = {"all": "All possible bets", "opportunity": "Opportunity for betting", "place": "Place this bet", "watch": "Watch"}


def drop_text(d):
    c, v = str(d.get("condition") or ""), d.get("value")
    if c in ("quote_age_s", "quote_older_than_s") and isinstance(v, (int, float)):
        return "the best quote getting older than " + age_phrase(v).replace(" old", "")
    return f"{c.replace('_', ' ')} {v}"


def why_not_place(line: dict) -> list[dict]:
    codes = list(line.get("disqualifiers") or [])
    if line.get("stage") != "place":
        codes = [line.get("reason_code")] + codes if line.get("reason_code") else codes
    sent = [FALLBACK_REASON.get(c, str(c)) for c in codes if c] or ["It has not passed the gates for the Place stage."]
    return [{"type": "text", "text": f"{plain_label(line)}: " + " ".join(sent)}]


# ---------------------------------------------------------------- step 2: chat answers that read the scored list
SPORTS = {"nfl": "nfl", "nba": "nba", "nhl": "nhl", "ncaab": "ncaab", "ncaaf": "ncaaf", "wnba": "wnba", "wncaab": "wncaab", "soccer": "soccer", "mlb": "mlb"}
RE_BEST = re.compile(r"\b(?:best|top|strongest)\b.*\b(?:bets?|props?|opportunit\w+|plays?|lines?)\b|\bwhat should i bet\b|\bwhat.?s (?:the )?best\b|\bshow me (?:the )?(?:opportunit\w+|funnel)\b")
RE_GOOD = re.compile(r"\bis (.{3,60}?) (?:a )?good(?: bet)? (?:at|for|@) ([+-]?\s?\d{3,4})\b")
RE_PARLAY = re.compile(r"\b(?:parlay|ticket|sgp|combo)\b.*\b(?:best|top|highest)[- ]?(?:scored|ranked|rated)?\b.*\b(?:legs?|list|funnel|scored)\b|\b(?:best|top)[- ]?(?:scored|ranked)\b.*\b(?:parlay|legs?|ticket)\b|\bfrom the (?:list|funnel)\b")
NUM_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "2": 2, "3": 3, "4": 4, "5": 5}


def _filters(tl: str):
    sport = next((v for k, v in SPORTS.items() if re.search(rf"\b{k}\b", tl)), None)
    phase = "live" if re.search(r"\b(live|in.?play|right now|now)\b", tl) else "pregame" if re.search(r"\b(pregame|tonight|today|tomorrow|before)\b", tl) else None
    typ = "prop" if re.search(r"\bprops?\b", tl) else "game" if re.search(r"\b(game lines?|spreads?|totals?|moneylines?)\b", tl) else None
    return sport, phase, typ


def _pick_stage(ov: dict) -> str:
    n = {f["stage"]: f["n"] for f in ov["funnel"]}
    return "place" if n.get("place") else "opportunity" if n.get("opportunity") else "all"


def _line_text(b: dict) -> str:
    return f"{b['label']}: {pct(b['p'])} by the market" + (f", best price {price_text(b['price'])} at {b.get('book')} ({age_phrase(b['age_s']) if b.get('age_s') is not None else 'age unknown'})" if b.get("price") is not None else "") + "."


def _unproven_note(ov: dict) -> str:
    return "These are ranked by the market's own chance, not by an edge, and none of this is a recommendation to bet." if ov.get("unproven") else ""


MIN_PAYOUT_PRICE = -1500


def _worth_a_look(items: list[dict]) -> tuple[list[dict], bool]:
    """Drop lines priced so short there is nothing to win (worse than -1500); fall back to all of them when that leaves none. -> (items, dropped)"""
    keep = [b for b in items if b.get("price") is None or b["price"] > MIN_PAYOUT_PRICE]
    return (keep, True) if keep and len(keep) < len(items) else ((keep, False) if keep else (items, False))


def _search_lines(root: Path, words: list[str]) -> list[dict]:
    d = root / "signal_score"
    seen, out = set(), []
    words = [w for w in words if len(w) >= 3]
    docs = [(read(d / "top.json") or {})]
    gdir = d / "games"
    if gdir.is_dir():
        for f in list(gdir.glob("*.json"))[:400]:
            if any(w in f.name.lower() for w in words):
                docs.append(read(f) or {})
    for doc in docs:
        items = list(doc.get("lines") or []) + [i for L in doc.get("lists") or [] for i in L.get("items") or []]
        for ln in items:
            if ln.get("key") in seen:
                continue
            lab = plain_label(ln).lower() + " " + str(ln.get("game_key") or "").lower()
            if words and all(w in lab for w in words):
                seen.add(ln.get("key")); out.append(ln)
    return out


def answer(root: Path, text: str, now: float | None = None) -> list[dict] | None:
    """Blocks for a question the scored list can answer, or None to let the other engines read it. Reads only the small files; makes no number of its own beyond arithmetic on the list's."""
    now = now or time.time()
    tl = text.lower().strip()
    if not tl or not enabled(root):
        return None
    m = RE_GOOD.search(tl)
    if m:
        words = [w for w in re.findall(r"[a-z0-9.]+", m.group(1)) if w not in ("the", "a", "to", "win", "wins", "over", "under", "this", "that")]
        raw = m.group(2).replace(" ", "")
        price = int(raw) if raw.startswith("-") else abs(int(raw))
        found = _search_lines(root, words)
        if not found:
            return [{"type": "text", "text": "I can't find that on the scored list, so I won't price it. Tell me the game and the market and I'll look again."}]
        ln = max(found, key=lambda x: x.get("p_market") or 0)
        p = ln.get("p_use") if ln.get("p_use") is not None else ln.get("p_market")
        dec = 1 + price / 100 if price > 0 else 1 + 100 / -price
        ov = overview(root, now=now)
        out = [{"type": "text", "text": reason_sentences(ln)[0] if reason_sentences(ln) else plain_label(ln)}]
        if p is None:
            return out + [{"type": "text", "text": "The list has no chance for it."}]
        edge = p * dec - 1
        best = ln.get("best_price")
        if best is not None and dec > (1 + best / 100 if best > 0 else 1 + 100 / -best) * 1.05:
            return out + [{"type": "text", "text": f"{price_text(price)} is a better price than any book on the list has for {plain_label(ln)} (best is {price_text(best)} at {ln.get('best_book')}), so check the line and the side before betting it."}]
        out.append({"type": "text", "text": f"{plain_label(ln)} at {price_text(price)} needs {pct(1 / dec)} to break even. The list has it at {pct(p)}" + (" (the market's own number: no edge is proven)" if ov.get("unproven") else "") + f", so that price is {'ahead of' if edge > 0.02 else 'behind' if edge < -0.02 else 'about even with'} it ({edge * 100:+.1f}% on a dollar)."})
        if ln.get("best_price") is not None:
            out.append({"type": "text", "text": f"Best price on the list: {price_text(ln['best_price'])} at {ln.get('best_book')}" + (f" ({age_phrase(a)})" if (a := _age_s(ln.get("book_updated_at"), now)) is not None else "") + "."})
        if ln.get("stage") != "place":
            out.append({"type": "text", "text": "It is not on Place this bet: " + " ".join(why_not_place(ln)[0]["text"].split(": ", 1)[1:])})
        return out
    if RE_PARLAY.search(tl):
        n = next((v for k, v in NUM_WORDS.items() if re.search(rf"\b{k}\b", tl)), 3)
        sport, phase, typ = _filters(tl)
        ov = overview(root, sport, phase, typ, now)
        if not ov.get("available"):
            return None
        stage = _pick_stage(ov)
        picks, games = [], set()
        pool, _ = _worth_a_look(ov["lists"].get(stage, []))
        for b in pool:
            if b.get("game_key") in games:
                continue
            picks.append(b); games.add(b.get("game_key"))
            if len(picks) >= n:
                break
        if not picks:
            return [{"type": "text", "text": "The scored list has nothing for that filter right now."}]
        joint = 1.0
        for b in picks:
            joint *= b["p"] or 0
        out = []
        top_line = find_line(root, picks[0]["key"], picks[0].get("game_key"))
        if top_line:
            out.append({"type": "text", "text": reason_sentences(top_line)[0]})
        out.append({"type": "text", "text": ("Closest I can build from the best-scored legs:\n" if stage != "place" else "From Place this bet:\n") + "\n".join(f"{i + 1}. {_line_text(b)}" for i, b in enumerate(picks))})
        out.append({"type": "text", "text": f"If the legs were independent they land together about {pct(joint)} of the time (the list does not model how they move together)."})
        if stage != "place":
            out.append({"type": "text", "text": f"None of these reached {'Place this bet' if stage == 'opportunity' else 'Opportunity'}: " + ov["why_empty"].get("place" if stage == "opportunity" else "opportunity", "") + " So this is the closest, not a recommendation. " + _unproven_note(ov).replace("These are ranked", "The legs are ranked").replace(", and none of this is a recommendation to bet.", ".")})
        return out
    if RE_BEST.search(tl):
        sport, phase, typ = _filters(tl)
        ov = overview(root, sport, phase, typ, now)
        if not ov.get("available"):
            return None
        stage = _pick_stage(ov)
        items, dropped = _worth_a_look(ov["lists"].get(stage, []))
        n = {f["stage"]: f["n"] for f in ov["funnel"]}
        head = f"{n['all']:,} possible bets, {n['opportunity']} reached Opportunity, {n['place']} reached Place this bet."
        out = [{"type": "text", "text": head}]
        if stage != "place":
            out.append({"type": "text", "text": ov["why_empty"].get("place" if stage == "opportunity" else "opportunity", "")})
        if not items:
            return out + [{"type": "text", "text": "Nothing on the list for that filter."}]
        out.append({"type": "text", "text": ("Best by the market's chance:\n" if stage == "all" else "Best of that stage:\n") + "\n".join(f"{i + 1}. {_line_text(b)}" for i, b in enumerate(items[:5]))})
        note = _unproven_note(ov) + (" I left out lines priced worse than -1500: there is nothing to win." if dropped else "")
        if note.strip():
            out.append({"type": "text", "text": note.strip()})
        if ov.get("stale"):
            out.append({"type": "text", "text": f"Not current: the list is {age_phrase(ov['age_s'])}."})
        return out
    return None
