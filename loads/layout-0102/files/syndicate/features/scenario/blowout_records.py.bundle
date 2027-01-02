"""The blowout-under records, read from ONE file so the Ask card, the alert text and the funnel show the same numbers.

`scenario/blowout_records.json` (schema blowout_records_v1, written by the evaluation owner): rows of {sport, book, lead_band, season, games, hits, return_pct, range90_pct, delay, window, status, plan_size, note}.
DISPLAY ONLY. A missing, unreadable or wrong-schema file means every caller keeps the text and numbers it had before (the constants in blowout.py and signal_score_rules.py). A row that IS in the file
is shown as the file says it, status wording as written; an empty plan_size shows NO plan size (the old dollar amount is never printed beside a new record). Read with a stat-keyed cache: the file is a few KB and nothing is recomputed per request."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

FILE = "blowout_records.json"
SCHEMA = "blowout_records_v1"
_CACHE: dict[str, Any] = {"key": None, "rows": [], "wording": {}}


def _root(root=None):
    if root is not None:
        return Path(root)
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        return Path(data_root())
    except Exception:  # noqa: BLE001 -- a record must never break a page
        return None


def rows(root=None) -> list[dict]:
    r = _root(root)
    if r is None:
        return []
    p = r / "scenario" / FILE
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _CACHE["key"] == key:
            return _CACHE["rows"]
        d = json.loads(p.read_text(encoding="utf-8"))
        ok = isinstance(d, dict) and d.get("schema") == SCHEMA
        out = [x for x in (d.get("rows") or []) if isinstance(x, dict)] if ok else []
        pw = d.get("page_wording") if ok and isinstance(d.get("page_wording"), dict) else {}
        wording = {str(k): v.strip() for k, v in pw.items() if isinstance(v, str) and v.strip()}
    except (OSError, ValueError, AttributeError, TypeError):
        key, out, wording = None, [], {}
    _CACHE["key"], _CACHE["rows"], _CACHE["wording"] = key, out, wording
    return out


def page_wording(name: str, root=None) -> str:
    """The evaluation file's own words for a group on the page (top-level `page_wording`), e.g. 'fanatics_men'; "" when the file has none."""
    rows(root)
    return str(_CACHE["wording"].get(name) or "")


def kind(label) -> str:
    """Which group a row's `book` label names: 'fanatics', 'other' (every other book pooled, the file's words for it have changed: "other books (highest line)", "best line at any other book (usually BetMGM
    or BetRivers)"), or '' for anything else (a single named book, a variant row). Decided HERE, once, so no caller matches on the label's wording."""
    t = str(label or "").strip().lower()
    if t == "fanatics":
        return "fanatics"
    if t.startswith("other") or t.startswith("best line at any other book"):
        return "other"
    return ""


def find(sport: str, book: str, band: str, root=None) -> dict | None:
    """sport 'men'|'women'; book 'fanatics'|'other'; band '20-29'|'30+'. The newest season's row for that combination, or None."""
    want_sport = "men's college" if sport == "men" else "women's college"
    hit = [x for x in rows(root) if str(x.get("sport") or "").lower() == want_sport and str(x.get("lead_band") or "") == band and kind(x.get("book")) == book]
    return max(hit, key=lambda x: str(x.get("season") or "")) if hit else None


def find_book(sport: str, name: str, root=None) -> dict | None:
    """The newest row for ONE named book ("BetMGM alone, same games as the Fanatics row"): sport 'men'|'women', name e.g. 'BetMGM'. These rows carry lead_band '20+'."""
    want_sport = "men's college" if sport == "men" else "women's college"
    hit = [x for x in rows(root) if str(x.get("sport") or "").lower() == want_sport and str(x.get("book") or "").lower().startswith(name.lower() + " alone")]
    return max(hit, key=lambda x: str(x.get("season") or "")) if hit else None


def label_of(r: dict, default: str) -> str:
    """'At <the file's own words for the book>' so a renamed group shows its new name; the caller's wording when the row has none."""
    b = str((r or {}).get("book") or "").strip()
    if not b:
        return default
    return "At the " + b if b.lower().startswith("best") else "At " + (b if b.lower() == "fanatics" else b[0].lower() + b[1:])


def lead_lines(sport: str, name: str, root=None) -> list[str]:
    """Lines for a single-book LEAD row (not a proven rule): the record as written, the forward rule from the row's note, and plain words that it is a lead. [] when the file has no such row."""
    r = find_book(sport, name, root)
    n = numbers(r)
    if not r or not n:
        return []
    note = str(r.get("note") or "")
    fwd = note[note.find("Forward rule"):].strip() if "Forward rule" in note else ""
    out = [f"Lead, not proven: at {name}'s own line, on the same games as the Fanatics row, the under went {n['ret']:+.1f}% over {n['games']} games (90% range {n['lo']:+.1f}% to {n['hi']:+.1f}%), {r.get('window')}. "
           f"{name} was picked after looking at every book, so the real range is wider. Past results, not a promise."]
    if fwd:
        out.append("It counts as a rule only if the forward test passes. " + fwd)
    return out


def _num(v) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def numbers(r: dict | None) -> dict | None:
    """{games, ret, lo, hi} for a gradable row, else None."""
    if not r:
        return None
    rg = r.get("range90_pct") or []
    g, ret = r.get("games"), _num(r.get("return_pct"))
    lo, hi = (_num(rg[0]), _num(rg[1])) if isinstance(rg, (list, tuple)) and len(rg) == 2 else (None, None)
    if not isinstance(g, int) or isinstance(g, bool) or ret is None or lo is None or hi is None:
        return None
    return {"games": g, "ret": ret, "lo": lo, "hi": hi}


def plan_text(r: dict | None, lead_label: str) -> str | None:
    """The plan-size sentence for a row, or None when the file leaves it empty."""
    v = _num((r or {}).get("plan_size"))
    return f"Plan size for a lead of {lead_label}: ${v:g}." if v else None


def record_text(r: dict, label: str) -> str:
    """One readable record line from a row, the file's status wording as written."""
    n = numbers(r)
    band = str(r.get("band") or r.get("lead_band") or "")
    if not n:
        return f"{label}, lead {band}, {r.get('season')} season: {r.get('status') or 'no record'}."
    hits = r.get("hits")
    won = f"the under won {hits} of {n['games']} games, " if isinstance(hits, int) and not isinstance(hits, bool) else f"over {n['games']} games, "
    out = (f"{label}, lead {band}, {r.get('season')} season ({r.get('window')}): {won}{n['ret']:+.1f}% return (90% range {n['lo']:+.1f}% to {n['hi']:+.1f}%). "
           f"Delay: {r.get('delay')}. Status: {r.get('status')}. Past results, not a promise.")
    note = str(r.get("note") or "").strip()
    return out + (" " + note if note else "")


def lines(sport: str, book: str, band: str, label: str, lead_label: str, fallback: list[str], root=None) -> list[str]:
    """[record line, plan line?] from the file, or `fallback` (the old constants) when the file has no row for this group."""
    r = find(sport, book, band, root)
    if r is None:
        return list(fallback)
    out = [record_text(r, label_of(r, label))]
    p = plan_text(r, lead_label)
    if p:
        out.append(p)
    return out


def paused_note(rule: str, root=None) -> str:
    """The alert record file's (scenario/gap_record.json) `paused_rules` note for a rule, or "" when it has none or the file is missing or broken. A note only: it never turns anything off."""
    if not rule:
        return ""
    r = _root(root)
    if r is None:
        return ""
    try:
        from syndicate.features.scenario import gap_alerts as GA
        return GA.paused_note(GA.record_table(r), rule)
    except Exception:  # noqa: BLE001
        return ""
