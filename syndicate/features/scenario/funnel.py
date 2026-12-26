"""The betting funnel at the front of Ask: ALL POSSIBLE BETS -> OPPORTUNITY -> PLACE THIS BET, read from the shared scored list.

Contract: `.syndicate/signal_score_file_contract_2026-12-26.md` (decision-engine lane). Web only READS small files a worker writes under
`<data root>/signal_score/` (counts.json, top.json, games/<game key>.json) and never computes a score. A missing file means no funnel; a file older than its
`stale_after_s` is shown as "not current". Everything here is display only and default off (`scenario/ask_funnel.json` {"on": true}, or SYNDICATE_ASK_FUNNEL).
Until a signal is proven the chance used is the market's own, and the page says so."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STAGES = (("all", "All possible bets"), ("opportunity", "Opportunity for betting"), ("place", "Place this bet"))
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
    reasons = counts.get("reason_text") or {}
    why: dict[str, str] = {}
    for st in ("opportunity", "place"):
        if n[st] == 0:
            codes = [((r.get("blocked") or {}).get(st)) for r in rows if (r.get("blocked") or {}).get(st)]
            code = max(set(codes), key=codes.count) if codes else None
            why[st] = reasons.get(code) or FALLBACK_REASON.get(code or "", "Nothing has reached this stage yet.")
    lists: dict[str, list] = {s: [] for s, _ in STAGES}
    for L in (top or {}).get("lists") or []:
        if _matches(L, sport, phase, typ) and L.get("stage") in lists:
            lists[L["stage"]] += [brief(x, now) for x in L.get("items") or []]
    for s in lists:
        lists[s] = sorted(lists[s], key=lambda b: -(b["p"] or 0))[:TOP_N]
    stale_after = (counts.get("stale_after_s") or {}).get(phase or "live", 180)
    age = _age_s(counts.get("updated_at"), now)
    proven = counts.get("proven") or {}
    return {"ok": True, "available": True, "updated_at": counts.get("updated_at"), "age_s": age, "stale": age is None or age > float(stale_after), "model_version": counts.get("model_version"),
            "unproven": not proven.get("any"), "why_unproven": proven.get("why_empty"), "funnel": [{"stage": s, "label": lab, "n": n[s]} for s, lab in STAGES],
            "why_empty": why, "lists": lists, "sports": sorted({r.get("sport") for r in counts.get("stages") or [] if r.get("sport")}),
            "sample": bool((top or {}).get("sample") or counts.get("sample"))}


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
    stage = {"all": "All possible bets", "opportunity": "Opportunity for betting", "place": "Place this bet"}.get(line.get("stage"), "All possible bets")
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
    out.append({"type": "buttons", "items": [{"label": "Why isn't this a Place this bet?", "turn": "funnel:why_not_place"}]})
    return out


def age_phrase(a):
    if a < 90:
        return f"{int(a)} seconds old"
    if a < 5400:
        return f"{a / 60:.0f} minutes old"
    if a < 129600:
        return f"{a / 3600:.0f} hours old"
    return f"{a / 86400:.0f} days old"


STAGE_NAME = {"all": "All possible bets", "opportunity": "Opportunity for betting", "place": "Place this bet"}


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
