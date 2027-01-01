#!/usr/bin/env python3
"""Men's college live total lines (first half "h1" and full game "g") per book, keyed by ESPN event id, in the same entry shape as the NFL file. DEFAULT OFF.

Writes ITS OWN file `<data root>/scenario/live_total_lines_ncaab.json` (the NFL writer rewrites `live_total_lines.json` whole every pass, so a merged file would be clobbered):
    {"updated", "source", "games": {espn_id: {"h1": {...}, "g": {...}}}, "skipped": {reason: count}}
Reads, never writes: the fleet quote log  <data root>/ncaab_source/tracking/book_quotes/<ET date>.jsonl  (full game AND first half totals) and, when --probe-dir is given, the per-book probe
recordings <dir>/<night>/books.jsonl (full game only, 30 s polling, decimal prices converted to American). The freshest quote per (game, segment, book, side) wins, whichever file it came from.
No network, no book is called, no credit is spent. ESPN ids come from <data root>/ncaab_source/data/scoreboard/scoreboard_<date>.json by an EXACT, case-folded match of (home name, away name);
a game with no exact match, or with two ESPN games of the same names, is skipped and counted (never guessed). Switch: SYNDICATE_COLLEGE_LIVE_LINES=1.
LIVE RULE (no college score box exists, so the NFL "updated after the last score change" test cannot be used): a book counts live if it updated after tip-off and within LIVE_WINDOW_S of the
freshest book on that game and segment; a book that stopped updating (suspended) falls behind and drops out. Preferred books fanatics, draftkings; else the median of 3 or more live books.
Each entry carries `at` (the BOOK's own update time) so the web computes the age itself, and `source` ("fleet" or "probe")."""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

PREFER = ("fanatics", "draftkings")
SEG = {"h1": "h1", "full": "g"}
SPREAD_SEG = {"full": "g", "h1": "h1", "h2": "h2"}
NOT_BOOKS = ("kalshi", "polymarket")      # exchanges are not sportsbooks: never in the spread table
LIVE_WINDOW_S = 120.0
TAIL_BYTES = 6_000_000
PROBE_TAIL_BYTES = 8_000_000
ENV = "SYNDICATE_COLLEGE_LIVE_LINES"
NBA = False
FOOTBALL = False                         # --ncaaf: quote files are named by the game's UTC date, and a bowl's home/away is only ESPN's listing order
BOX = "live_box_nba.json"                  # the live box that names the games when NBA is set (--nhl points it at the NHL one)
NHL = False                              # --nhl: the NHL file also records its dropped-row counts
FOLDER, OUTNAME = "ncaab_source", "live_total_lines_ncaab.json"      # --women switches these to the women's folder and file


def enabled() -> bool:
    return os.environ.get(ENV, "").strip().lower() in ("1", "true", "on", "yes")


def _ts(s) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00").replace(" ", "T")).timestamp()


def key(name) -> str:
    return " ".join(str(name or "").casefold().split())


# Checked aliases: the odds feed's name -> ESPN's name, each seen on BOTH sides in the 12-08..12-21 quote log and scoreboards (one clear ESPN match each). Not guessed: names that did
# not appear in both (Grand Canyon, N Colorado, SE Missouri St, UMKC) are left out and stay skipped.
ALIASES = {
    "Albany Great Danes": "UAlbany Great Danes", "American Eagles": "American University Eagles", "Appalachian St Mountaineers": "App State Mountaineers",
    "Arkansas-Little Rock Trojans": "Little Rock Trojans", "Army Knights": "Army Black Knights", "Boston Univ. Terriers": "Boston University Terriers",
    "CSU Bakersfield Roadrunners": "Cal State Bakersfield Roadrunners", "CSU Fullerton Titans": "Cal State Fullerton Titans", "CSU Northridge Matadors": "Cal State Northridge Matadors",
    "Cal Baptist Lancers": "California Baptist Lancers", "Central Connecticut St Blue Devils": "Central Connecticut Blue Devils", "Florida Int'l Golden Panthers": "Florida International Panthers",
    "Fort Wayne Mastodons": "Purdue Fort Wayne Mastodons", "GW Revolutionaries": "George Washington Revolutionaries", "Gardner-Webb Bulldogs": "Gardner-Webb Runnin' Bulldogs",
    "Grambling St Tigers": "Grambling Tigers", "IUPUI Jaguars": "IU Indianapolis Jaguars", "LIU Sharks": "Long Island University Sharks", "Loyola (Chi) Ramblers": "Loyola Chicago Ramblers",
    "Loyola (MD) Greyhounds": "Loyola Maryland Greyhounds", "Maryland-Eastern Shore Hawks": "Maryland Eastern Shore Hawks", "Miss Valley St Delta Devils": "Mississippi Valley State Delta Devils",
    "Mt. St. Mary's Mountaineers": "Mount St. Mary's Mountaineers", "New Orleans Privateers": "LSU New Orleans Privateers", "Nicholls St Colonels": "Nicholls Colonels",
    "Prairie View Panthers": "Prairie View A&M Panthers", "SIU-Edwardsville Cougars": "SIU Edwardsville Cougars", "Sam Houston St Bearkats": "Sam Houston Bearkats",
    "Seattle Redhawks": "Seattle U Redhawks", "Tenn-Martin Skyhawks": "UT Martin Skyhawks", "Texas A&M-CC Islanders": "Texas A&M-Corpus Christi Islanders",
    "UT-Arlington Mavericks": "UT Arlington Mavericks",
}


def _plain(name) -> str:
    """Casefold, drop . ' and the curly apostrophe, & to 'and'. 'St' as the FIRST word means Saint; 'St' anywhere else means State."""
    import re
    t = re.sub(r"[.'\u2019]", "", str(name or "").casefold()).replace("&", "and").split()
    return " ".join(("saint" if i == 0 else "state") if x == "st" else x for i, x in enumerate(t))


_ALIAS_KEYS = {_plain(k): _plain(v) for k, v in ALIASES.items()}


def _canonical(name) -> str | None:
    """The platform's ONE team alias map (`shared/team_aliases.canonical_team`, the registry the logos and the decision engine join on) for this folder's league; None when it
    does not know the name or the package is not importable (a bare script copy): the checked list below then decides alone."""
    slug = {"ncaab_source": "ncaab", "wncaab_source": "wncaab", "nba_source": "nba", "nhl_source": "nhl", "ncaaf_source": "ncaaf"}.get(FOLDER)
    if not slug:
        return None
    try:
        from syndicate.features.shared.team_aliases import canonical_team
        return canonical_team(slug, str(name or "")) or None
    except Exception:  # noqa: BLE001 -- a missing alias map is the old behaviour, never an error
        return None


def norm_key(name) -> str:
    """OPT-IN looser key (--normalize-names): _plain() plus the checked alias list. Both team names must still match one ESPN game; two ESPN games with the same names skip the game."""
    k = _plain(name)
    return _ALIAS_KEYS.get(k, k)


def canon_key(name) -> str:
    """The join key the writer uses with --normalize-names: the alias map's canonical name when it knows the team (so "N Colorado", "SE Missouri St", "Long Beach St 49ers" join their ESPN names:
    37 of 40 Fanatics men's games matched by norm_key alone on 2026-12-31, 40 of 40 with the map), else norm_key. Both sides of every join pass through this one function."""
    c = _canonical(name)
    return "canon:" + c if c else norm_key(name)


def american(dec: float) -> int:
    return int(round((dec - 1) * 100)) if dec >= 2 else int(round(-100 / (dec - 1)))


def tail_lines(path: Path, nbytes: int) -> list[str]:
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - nbytes))
            raw = f.read().decode("utf-8", "ignore").splitlines()
    except OSError:
        return []
    return raw[1:] if size > nbytes else raw


def name_map(scoreboards: list[dict], keyfn=key) -> dict:
    """{(home, away) casefolded: espn id}; a pair that occurs for two ESPN ids maps to None (ambiguous)."""
    out: dict = {}
    for sb in scoreboards:
        for g in sb.get("games", []):
            k = (keyfn(g["home"]["name"]), keyfn(g["away"]["name"]))
            eid = str(g.get("event_id") or g.get("game_id"))
            out[k] = eid if k not in out or out[k] == eid else None
    return out


def _at_of(r: dict) -> tuple[float, bool]:
    """(time, checked_only). The book's own update time when the log has one. NHL rows carry `book_updated_at: null` (measured 2026-12-31: 18,793 of 18,793 rows), and the log writes a row every
    poll, so `captured_at` is when WE CHECKED the line, not when the book moved it: the flag travels to the output so no card says "last moved" for it."""
    if r.get("book_updated_at"):
        return _ts(r["book_updated_at"]), False
    if not NHL:      # every other league keeps its old rule: a row with no book time is not used (it is counted, as "no_book_updated_at")
        raise LookupError("no_book_updated_at")
    return _ts(r["captured_at"]), True


def fleet_quotes(lines: list[str], drops: dict | None = None):
    """Yield (home, away, commence_ts, segment, book, side, line, price, at_ts, source) for totals rows of the quote log. `source` is "fleet", or "fleet_checked" when the row has no
    book_updated_at (at_ts is then our check time). `drops`, when given, counts every totals row that cannot be used, by reason (a row is never dropped without a count)."""
    def drop(why: str) -> None:
        if drops is not None:
            drops[why] = drops.get(why, 0) + 1
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            drop("unreadable_json_line")
            continue
        if r.get("kind") != "game" or r.get("market") != "totals" or r.get("segment") not in SEG or r.get("selection") not in ("over", "under"):
            continue
        if r.get("line") is None or r.get("price") is None:
            drop("missing_line_or_price")
            continue
        try:
            at, checked = _at_of(r)
            yield (r["home_team"], r["away_team"], _ts(r["commence_time"]), SEG[r["segment"]], str(r["bookmaker"]).lower(), r["selection"], float(r["line"]), r["price"], at,
                   "fleet_checked" if checked else "fleet")
        except LookupError as exc:
            drop(exc.args[0] if isinstance(exc, LookupError) and not isinstance(exc, KeyError) else f"missing_field_{exc.args[0]}")
        except (ValueError, TypeError):
            drop("unparseable_time_or_number")


def spread_quotes(lines: list[str]):
    """Yield (home, away, commence_ts, segment, book, side, line, price, at_ts) for the SPREAD rows of the quote log (sides home/away; each side's line is its own handicap). Sportsbooks only."""
    for ln in lines:
        if '"market":"spreads"' not in ln:
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        book = str(r.get("bookmaker") or "").lower()
        if r.get("kind") != "game" or r.get("segment") not in SPREAD_SEG or r.get("selection") not in ("home", "away") or any(x in book for x in NOT_BOOKS):
            continue
        if r.get("line") is None or r.get("price") is None:
            continue
        try:
            yield (r["home_team"], r["away_team"], _ts(r["commence_time"]), SPREAD_SEG[r["segment"]], book, r["selection"], float(r["line"]), r["price"], _at_of(r)[0])
        except (LookupError, ValueError, TypeError):   # LookupError covers KeyError and the "no_book_updated_at" from _at_of: one bad row is skipped, never ends the pass
            continue


def build_spreads(quotes, names: dict, now: float, keyfn=key, seen: dict | None = None):
    """Pure. {espn id: {segment: {"books": [{book, home_line, home_price, away_price, at, live, seen?, gone?}], "checked"?}}}. A book's row needs both sides at opposite handicaps
    (home +3.5 with away -3.5); a book whose two sides disagree is skipped, never guessed. `live` = within LIVE_WINDOW_S of the freshest book on that game and segment."""
    last: dict = {}
    for home, away, ct, seg, book, side, line, price, at in quotes:
        eid = names.get((keyfn(home), keyfn(away)))
        if eid is None or at < ct:
            continue
        k = (eid, seg, book, side)
        if k not in last or at >= last[k][0]:
            last[k] = (at, line, price)
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    per: dict = {}
    for (eid, seg, book, side), v in last.items():
        per.setdefault((eid, seg), {}).setdefault(book, {})[side] = v
    out: dict = {}
    for (eid, seg), bks in per.items():
        rows = []
        for book, d in bks.items():
            if "home" not in d or "away" not in d or abs(d["home"][1] + d["away"][1]) > 1e-9:
                continue
            rows.append({"book": book, "home_line": d["home"][1], "home_price": d["home"][2], "away_price": d["away"][2], "at": max(d["home"][0], d["away"][0])})
        if not rows:
            continue
        newest = max(r["at"] for r in rows)
        sn = {r["book"]: (seen or {}).get((eid, seg, r["book"])) for r in rows}
        newest_seen = max([t for t in sn.values() if t] or [0])
        built = []
        for r in sorted(rows, key=lambda r: r["book"]):
            d = {**r, "at": iso(r["at"]), "live": newest - r["at"] <= LIVE_WINDOW_S}
            if sn.get(r["book"]):
                d["seen"] = iso(sn[r["book"]]); d["gone"] = newest_seen - sn[r["book"]] > GONE_S
            built.append(d)
        entry = {"books": built}
        if newest_seen:
            entry["checked"] = iso(newest_seen)
        out.setdefault(eid, {})[seg] = entry
    return out


def probe_quotes(lines: list[str]):
    """The probe's books.jsonl rows: {"ts", "sport", "events": [OddsAPI events with bookmakers/markets, decimal prices]}. Full game only."""
    for ln in lines:
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        for ev in r.get("events") or []:
            try:
                ct = _ts(ev["commence_time"])
            except (KeyError, ValueError):
                continue
            for bk in ev.get("bookmakers") or []:
                for m in bk.get("markets") or []:
                    if m.get("key") != "totals":
                        continue
                    at = m.get("last_update") or bk.get("last_update")
                    if not at:
                        continue
                    for o in m.get("outcomes") or []:
                        side = str(o.get("name", "")).lower()
                        if side in ("over", "under") and o.get("point") is not None and o.get("price"):
                            try:
                                yield (ev["home_team"], ev["away_team"], ct, "g", str(bk["key"]).lower(), side, float(o["point"]), american(float(o["price"])), _ts(at), "probe")
                            except (KeyError, ValueError, ZeroDivisionError):
                                continue


def build(quotes, names: dict, now: float, keyfn=key, seen: dict | None = None, drops: dict | None = None):
    """Pure. quotes: iterable of the tuples above. Returns (games, skipped). `drops`, when given, also counts the rows set aside before tip-off."""
    skipped: dict = {}
    last: dict = {}
    for home, away, ct, seg, book, side, line, price, at, src in quotes:
        eid = names.get((keyfn(home), keyfn(away)))
        if eid is None:
            why = "ambiguous_names" if (keyfn(home), keyfn(away)) in names else ("swapped_home_away" if (keyfn(away), keyfn(home)) in names else "no_exact_name_match")
            skipped[why] = skipped.get(why, 0) + 1
            continue
        if at < ct:
            if drops is not None:
                drops["before_tip_off"] = drops.get("before_tip_off", 0) + 1
            continue                      # a pregame quote is never "live"
        k = (eid, seg, book, side)
        if k not in last or at >= last[k][0]:
            last[k] = (at, line, price, src, ct)
    books: dict = {}
    for (eid, seg, book, side), (at, line, price, src, ct) in last.items():
        b = books.setdefault(eid, {}).setdefault(seg, {}).setdefault(book, {"book": book})
        b[side] = price
        if "at" not in b or at > b["at"]:
            b.update(at=at, line=line, source="fleet" if src == "fleet_checked" else src, at_is_checked=(src == "fleet_checked"))
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    games: dict = {}
    for eid, segs in books.items():
        for seg, bk in segs.items():
            rows = [b for b in bk.values() if "line" in b]
            newest = max(b["at"] for b in rows)
            live = [b for b in rows if newest - b["at"] <= LIVE_WINDOW_S]
            pick = next((b for p in PREFER for b in live if b["book"] == p and b.get("over") is not None and b.get("under") is not None), None)
            sn = {b["book"]: (seen or {}).get((eid, seg, b["book"])) for b in rows}
            newest_seen = max([t for t in sn.values() if t] or [0])
            def _row(b, live=live, sn=sn, newest_seen=newest_seen):
                d = {"book": b["book"], "line": b["line"], "over": b.get("over"), "under": b.get("under"), "at": iso(b["at"]), "live": b in live, "source": b["source"]}
                if b.get("at_is_checked"):
                    d["at_is_checked"] = True      # `at` is when we last CHECKED this book's line (the log has no move time for it)
                if sn.get(b["book"]):
                    d["seen"] = iso(sn[b["book"]])
                    d["gone"] = newest_seen - sn[b["book"]] > GONE_S      # our latest pull did not list this book's line
                return d
            entry = {"books": [_row(b) for b in rows], "since": iso(newest - LIVE_WINDOW_S)}
            if newest_seen:
                entry["checked"] = iso(newest_seen)
            if pick:
                entry.update(fresh=True, book=pick["book"], line=pick["line"], over=pick.get("over"), under=pick.get("under"), at=iso(pick["at"]), source=pick["source"])
                if pick.get("at_is_checked"):
                    entry["at_is_checked"] = True
                if sn.get(pick["book"]):
                    entry["seen"] = iso(sn[pick["book"]])
            elif len(live) >= 3:
                med = statistics.median(b["line"] for b in live)
                near = [b for b in live if b["line"] == med and b.get("over") is not None and b.get("under") is not None]
                ref = near[0] if near else live[0]
                entry.update(fresh=True, book="median of %d books" % len(live), line=med, over=ref.get("over"), under=ref.get("under"), at=iso(max(b["at"] for b in live)), source=ref["source"])
                if all(b.get("at_is_checked") for b in live):
                    entry["at_is_checked"] = True
            else:
                entry.update(fresh=False, why="no preferred book (Fanatics, DraftKings) and fewer than 3 others updated within two minutes of the freshest book")
            games.setdefault(eid, {})[seg] = entry
    return games, skipped


def build_pre(quotes, names: dict, now: float, keyfn=key) -> dict:
    """Pure. The latest PREGAME full-game total per book for games not yet started (Ask's opening list shows it, marked not live). {eid: {"tip", "books": [...]}}"""
    last: dict = {}
    for home, away, ct, seg, book, side, line, price, at, src in quotes:
        if seg != "g" or at >= ct or ct <= now:
            continue
        eid = names.get((keyfn(home), keyfn(away)))
        if eid is None:
            continue
        k = (eid, book, side)
        if k not in last or at >= last[k][0]:
            last[k] = (at, line, price, ct)
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    out: dict = {}
    for (eid, book, side), (at, line, price, ct) in last.items():
        e = out.setdefault(eid, {"tip": iso(ct), "_b": {}})
        b = e["_b"].setdefault(book, {"book": book})
        b[side] = price
        if "at" not in b or at > _ts(b["at"]):
            b.update(at=iso(at), line=line)
    for e in out.values():
        e["books"] = sorted(e.pop("_b").values(), key=lambda b: 0 if b["book"] == "fanatics" else (1 if b["book"] == "draftkings" else 2))
    return out


_EID_RX = re.compile(r'"event_id":"([0-9a-f]+)"')


def event_index(paths: list[Path]) -> dict:
    """{odds event id: (home, away, commence ts)} for game rows, read by streaming each WHOLE quote file once (no tail: a game whose line has not moved lately still has its names here).
    A line is parsed only the first time its event id is seen, so a pass costs one cheap regex per line."""
    out: dict = {}
    for p in paths:
        try:
            with open(p, "rb") as f:
                for raw in f:
                    if b'"kind":"game"' not in raw:
                        continue
                    m = _EID_RX.search(raw.decode("utf-8", "ignore"))
                    if not m or m.group(1) in out:
                        continue
                    try:
                        r = json.loads(raw)
                        out[m.group(1)] = (r["home_team"], r["away_team"], _ts(r["commence_time"]))
                    except (ValueError, KeyError):
                        continue
        except OSError:
            continue
    return out


def _state_rows(states: list[dict], market: str, segs: dict):
    """Yield (event id, segment, book, side, line, price, seen ts) for the state files' keys of one market: the CURRENT line of every book, as last looked at."""
    for st in states:
        for k, v in st.items():
            parts = k.split("|")
            if len(parts) < 9 or parts[1] != "game" or parts[5] != market or parts[4] not in segs or len(v) < 3 or not v[2] or v[0] is None or v[1] is None:
                continue
            try:
                yield parts[2], segs[parts[4]], parts[3].lower(), parts[6], float(v[0]), v[1], _ts(v[2])
            except ValueError:
                continue


def state_pre(states: list[dict], index: dict, names: dict, now: float, keyfn=key) -> dict:
    """Pure. {espn id: {"tip", "books": [{book, line, over, under, seen}]}} for games not yet started, from the state files: every book's NEWEST-SEEN full-game total with both sides (a book that
    quoted 208.5 at 06:02 and 206.5 at 16:35 is at 206.5). `seen` is when we last looked at that line, written every pull whether or not it moved, so a steady line is not old."""
    best: dict = {}
    for eid_o, seg, book, side, line, price, t in _state_rows(states, "totals", {"full": "g"}):
        hn = index.get(eid_o)
        if not hn or hn[2] <= now:
            continue
        eid = names.get((keyfn(hn[0]), keyfn(hn[1])))
        if eid is None:
            continue
        cur = best.setdefault((eid, book), {})
        cur.setdefault(line, {"tip": hn[2]})[side] = price
        cur[line]["seen"] = max(t, cur[line].get("seen", 0))
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    out: dict = {}
    for (eid, book), lines in best.items():
        ok = [(ln, d) for ln, d in lines.items() if "over" in d and "under" in d]
        if not ok:
            continue
        ln, d = max(ok, key=lambda x: x[1]["seen"])
        e = out.setdefault(eid, {"tip": iso(d["tip"]), "books": []})
        e["books"].append({"book": book, "line": ln, "over": d["over"], "under": d["under"], "seen": iso(d["seen"]), "at": iso(d["seen"]), "at_is_seen": True})   # the state file keeps no move time: `at` is the last look until the tail knows better
    for e in out.values():
        e["books"].sort(key=lambda b: 0 if b["book"] == "fanatics" else (1 if b["book"] == "draftkings" else 2))
    return out


def merge_pre(tail_pre: dict, st_pre: dict) -> dict:
    """The state files supply every book's current line and its `seen`; where the log's tail holds the same book and line, its `at` (when the book last MOVED) is kept. A game only the
    tail knows keeps its tail rows."""
    out = {eid: {**e, "books": [dict(b) for b in e["books"]]} for eid, e in st_pre.items()}
    for eid, e in tail_pre.items():
        if eid not in out:
            out[eid] = e
            continue
        have = {b["book"]: b for b in out[eid]["books"]}
        for b in e["books"]:
            h = have.get(b["book"])
            if h is None:
                out[eid]["books"].append(b)
            elif h.get("line") == b.get("line") and b.get("at"):
                h["at"] = b["at"]
                h.pop("at_is_seen", None)
    return out


def state_spreads(states: list[dict], index: dict, names: dict, now: float, keyfn=key) -> dict:
    """Pure. The same shape as build_spreads, for games NOT yet started, from the state files: each book's newest-seen handicap with both sides at opposite lines; `pre` marks it and `live` is
    false. {espn id: {segment: {"books": [{book, home_line, home_price, away_price, at, seen, live, gone, pre}], "checked"}}}. Sportsbooks only (no Kalshi / Polymarket)."""
    best: dict = {}
    for eid_o, seg, book, side, line, price, t in _state_rows(states, "spreads", SPREAD_SEG):
        if any(x in book for x in NOT_BOOKS) or side not in ("home", "away"):
            continue
        hn = index.get(eid_o)
        if not hn or hn[2] <= now:
            continue
        eid = names.get((keyfn(hn[0]), keyfn(hn[1])))
        if eid is None:
            continue
        d = best.setdefault((eid, seg, book), {})
        d.setdefault(side, []).append((line, price, t))
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731
    out: dict = {}
    for (eid, seg, book), d in best.items():
        pair = None
        for hl, hp, ht in d.get("home", []):
            for al, ap, at_ in d.get("away", []):
                if abs(hl + al) < 1e-9 and (pair is None or min(ht, at_) > pair[0]):
                    pair = (min(ht, at_), hl, hp, ap)
        if pair:
            out.setdefault(eid, {}).setdefault(seg, []).append({"book": book, "home_line": pair[1], "home_price": pair[2], "away_price": pair[3], "at": iso(pair[0]), "seen": iso(pair[0]),
                                                                  "live": False, "gone": False, "pre": True, "_t": pair[0]})
    for eid, segs in out.items():
        for seg, rows in list(segs.items()):
            newest = max(_ts(r["seen"]) for r in rows)
            for r in rows:
                r.pop("_t", None)
                r["gone"] = newest - _ts(r["seen"]) > GONE_S
            segs[seg] = {"books": sorted(rows, key=lambda r: r["book"]), "checked": iso(newest)}
    return out


GONE_S = 100.0     # a book whose last check is this far behind the game's newest check is not offering the line in our latest pull


def event_names(lines: list[str]) -> dict:
    """{odds event id: (home, away)} from quote-log rows (the state file keys only carry the odds event id)."""
    out: dict = {}
    for ln in lines:
        if '"market":"totals"' not in ln and '"market":"spreads"' not in ln:
            continue
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        if r.get("event_id") and r.get("home_team") and r.get("away_team"):
            out[str(r["event_id"])] = (r["home_team"], r["away_team"])
    return out


def seen_map(states: list[dict], ev_names: dict, names: dict, keyfn=key, market: str = "totals", segs: dict | None = None) -> dict:
    """{(espn id, segment, book): newest time WE LOOKED} from the quote log's state files. Their third slot is the last-seen time, written every pull whether or not the price moved,
    so a quiet market (seen now, moved long ago) and a book that dropped the line (seen long ago) can be told apart. Keys: ncaab|game|<event>|<book>|<segment>|totals|<side>||<line>."""
    out: dict = {}
    for st in states:
        for k, v in st.items():
            parts = k.split("|")
            if len(parts) < 9 or parts[1] != "game" or parts[5] != market or parts[4] not in (segs or SEG) or len(v) < 3 or not v[2]:
                continue
            hn = ev_names.get(parts[2])
            eid = names.get((keyfn(hn[0]), keyfn(hn[1]))) if hn else None
            if eid is None:
                continue
            try:
                t = _ts(v[2])
            except ValueError:
                continue
            kk = (eid, (segs or SEG)[parts[4]], parts[3].lower())
            if t > out.get(kk, 0):
                out[kk] = t
    return out


def probe_files(probe_dir: Path, now: datetime) -> list[Path]:
    out = []
    for k in (1, 0):
        d = (now.astimezone(timezone.utc).date() - timedelta(days=k)).isoformat()
        p = probe_dir / d / "books.jsonl"
        if p.exists():
            out.append(p)
    return out


def one_pass(root: Path, probe_dir: Path | None, keyfn=key) -> int:
    from zoneinfo import ZoneInfo
    now = datetime.now(timezone.utc)
    et = now.astimezone(ZoneInfo("America/New_York")).date()
    days = [(et + timedelta(days=k)).isoformat() for k in (-1, 0, 1)]
    sbs = []
    if NBA:
        # the NBA has no saved scoreboard folder: the live box (ESPN ids with team names) is the id list
        try:
            lb = json.loads((root / "scenario" / BOX).read_text(encoding="utf-8"))
            sbs.append({"games": [{"event_id": eid, "home": {"name": g["home"]}, "away": {"name": g["away"]}} for eid, g in (lb.get("games") or {}).items() if g.get("home") and g.get("away")]})
        except (OSError, ValueError):
            pass
    for d in ([] if NBA else days):
        try:
            sbs.append(json.loads((root / FOLDER / "data" / "scoreboard" / f"scoreboard_{d}.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    names = name_map(sbs, keyfn)
    if FOOTBALL:      # a game total does not depend on which side is "home": match a neutral-site bowl in either order
        for (h_, a_), eid_ in list(names.items()):
            names.setdefault((a_, h_), eid_)
    qdir = root / FOLDER / "tracking" / "book_quotes"
    fleet_lines: list[str] = []
    qdays = sorted({et.isoformat(), now.date().isoformat(), (now + timedelta(days=1)).date().isoformat()}) if FOOTBALL else days[:2]
    for d in qdays:
        fleet_lines += tail_lines(qdir / f"{d}.jsonl", TAIL_BYTES)
    probe_lines: list[str] = []
    for p in (probe_files(probe_dir, now) if probe_dir else []):
        probe_lines += tail_lines(p, PROBE_TAIL_BYTES)
    drops: dict = {}
    quotes = list(fleet_quotes(fleet_lines, drops)) + list(probe_quotes(probe_lines))
    n_totals = len(quotes)
    states: list[dict] = []
    for d in qdays:
        try:
            st = json.loads((qdir / f"{d}.state.json").read_text(encoding="utf-8"))
            states.append(st if isinstance(st, dict) else {})
        except (OSError, ValueError):
            pass
    seen = seen_map(states, event_names(fleet_lines), names, keyfn) if states else {}
    games, skipped = build(quotes, names, time.time(), keyfn, seen, drops)
    for why, n in skipped.items():
        drops[why] = drops.get(why, 0) + n
    spreads = {} if NBA else build_spreads(list(spread_quotes(fleet_lines)), names, time.time(), keyfn,
                                           seen_map(states, event_names(fleet_lines), names, keyfn, "spreads", SPREAD_SEG) if states else {})
    qfiles = [qdir / f"{d}.jsonl" for d in qdays]
    index = event_index(qfiles) if states else {}
    st_pre = state_pre(states, index, names, time.time(), keyfn) if states else {}
    pre = merge_pre(build_pre(quotes, names, time.time(), keyfn), st_pre)
    if not NBA:       # before tip the tail builder skips every game (at < commence): the state files carry the pregame handicaps
        for eid, segs in (state_spreads(states, index, names, time.time(), keyfn) if states else {}).items():
            for seg, entry in segs.items():
                spreads.setdefault(eid, {}).setdefault(seg, entry)
    doc = {"updated": now.isoformat(timespec="seconds"), "source": "fleet book_quotes log" + (" + probe recordings" if probe_lines else ""), "games": games, "skipped": skipped,
           "pre": pre, "spreads": spreads}
    if NHL:      # only the NHL file carries the count: the college and NBA files stay byte-identical
        doc["dropped"] = dict(sorted(drops.items()))
        doc["rows_read"] = n_totals
    print(f"live total lines {OUTNAME}: totals rows read {n_totals}, games written {len(games)}, dropped {dict(sorted(drops.items())) or 'none'}", flush=True)
    if not games and n_totals:
        print(f"WARNING {OUTNAME}: {n_totals} totals rows read but no game written (see dropped above)", flush=True)
    out = root / "scenario" / OUTNAME
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    return len(games)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--probe-dir", default=None, help="folder with <night>/books.jsonl from the per-book probe (e.g. ~/inplay/ncaab_probe)")
    ap.add_argument("--normalize-names", action="store_true", help="opt-in looser name key (St at the start = Saint, elsewhere State; punctuation dropped; a checked alias list); measured 93% vs 58% matched on 12-08..12-21 quote games; default is the exact rule")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=int, default=0)
    ap.add_argument("--nba", action="store_true", help="NBA games (nba_source quotes; ids and names from scenario/live_box_nba.json) into live_total_lines_nba.json")
    ap.add_argument("--nhl", action="store_true", help="NHL games (nhl_source quotes; ids and names from scenario/live_box_nhl.json) into live_total_lines_nhl.json")
    ap.add_argument("--ncaaf", action="store_true", help="college football (ncaaf_source quotes; ids and names from scenario/live_box_ncaaf.json) into live_total_lines_ncaaf.json")
    ap.add_argument("--women", action="store_true", help="the women's folder (wncaab_source) and file live_total_lines_wncaab.json")
    a = ap.parse_args()
    global FOLDER, OUTNAME, NBA, BOX, FOOTBALL, NHL
    if a.women:
        FOLDER, OUTNAME = "wncaab_source", "live_total_lines_wncaab.json"
    if a.nba:
        FOLDER, OUTNAME, NBA = "nba_source", "live_total_lines_nba.json", True
    if a.nhl:
        FOLDER, OUTNAME, NBA, BOX, NHL = "nhl_source", "live_total_lines_nhl.json", True, "live_box_nhl.json", True
    if a.ncaaf:
        FOLDER, OUTNAME, NBA, BOX, FOOTBALL = "ncaaf_source", "live_total_lines_ncaaf.json", True, "live_box_ncaaf.json", True
    if not enabled():
        print(f"{ENV} is not set: nothing written (default off).")
        return 0
    if a.root:
        root = Path(a.root)
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    probe = Path(a.probe_dir).expanduser() if a.probe_dir else None
    if a.nhl:      # the alias map is what joins "Montréal" to "Montreal": make the repo importable whatever --root says (other leagues keep their old import behaviour)
        here = Path(__file__).resolve().parents[1]      # an installed copy (for example under ml_refresh/scripts) has no package beside it: look where the fleet checkout is
        for cand in (here, Path(os.environ.get("SYNDICATE_REPO_ROOT") or "/nonexistent"), Path.home() / "Syndicate"):
            if (cand / "syndicate" / "features" / "shared" / "team_aliases.py").is_file():
                sys.path.insert(0, str(cand))
                print(f"nhl live total lines: club alias map from {cand}", flush=True)
                break
        else:
            print("WARNING nhl live total lines: no repo with the club alias map found (tried beside the script, $SYNDICATE_REPO_ROOT, ~/Syndicate): clubs spelled differently will not join", flush=True)
    keyfn = canon_key if (a.normalize_names or a.nhl) else key      # ESPN and the odds feed spell NHL clubs differently ("St. Louis" / "St Louis", "Montreal" / "Montréal"): the alias map joins them
    while True:
        try:
            n = one_pass(root, probe, keyfn)
        except Exception as exc:  # noqa: BLE001 -- one bad pass must not end a --loop run
            if a.once or not a.loop:
                raise
            print(f"PASS FAILED {type(exc).__name__}: {exc}", flush=True)
            time.sleep(a.loop)
            continue
        print(f"college live total lines for {n} game(s)", flush=True)
        if a.once or not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    sys.exit(main())
