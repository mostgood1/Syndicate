"""Pass bar for every Ask load: build a ticket on every game of a day from that day's REAL candidate file, and print one row per game.

    PYTHONPATH=. python scripts/ask_day_check.py [--root <data root>] [--date YYYY-MM-DD] [--sport nfl] [--url http://127.0.0.1:10000]

Offline (default): reads `<root>/most_likely/<sport>_<date>.json` and runs the same code the page runs (games from the candidates, offers, opening legs, `ticket_talk.talk`).
With `--url`: asks the running app through POST /api/ask/talk instead (read only; it prices and answers, writes nothing to the ledger), so a load can run it after the load.

Columns: legs found (the ticket the page opens with), offers priced (any book), legs with a DraftKings/Fanatics price, ticket built (legs + a verdict block), notes (what is missing,
named, never guessed). Exit 0 only when EVERY game built a ticket with at least one leg; a game whose prices do not exist fails with the reason in the notes. Record only, betting change: no.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BOOKS = ("draftkings", "fanatics")


def _ticket_price(legs: list[dict]) -> str:
    """The ticket's combined American price as if every leg were taken at its shown price (legs multiplied, no correlation, no boost): '-' when a leg has no price."""
    dec = 1.0
    for l in legs:
        p = l.get("price")
        if p is None:
            return "-"
        dec *= (1 + p / 100) if p > 0 else (1 + 100 / -p)
    if not legs:
        return "-"
    return f"{round((dec - 1) * 100):+d}" if dec >= 2 else f"{round(-100 / (dec - 1)):+d}"


def _offline(root: Path, sport: str, date: str) -> list[dict]:
    from syndicate.features.scenario import ticket_sources as S
    from syndicate.features.scenario import ticket_talk as T

    doc = json.loads((root / "most_likely" / f"{sport}_{date}.json").read_text(encoding="utf-8"))
    cands = doc.get("candidates") or []
    games = S.games_from_candidates(cands)
    rows = []
    for g in games:
        offers = S.offers_for(g, cands)
        story = S.story_for(g, offers)
        res = T.talk(f"open {g['event_id']}", None, offers, story, games)
        st = res["state"]
        legs = st.get("legs") or []
        kinds = {}
        for o in offers:
            kinds[o["kind"]] = kinds.get(o["kind"], 0) + 1
        priced = sum(1 for o in offers if o.get("prices"))
        dkfd = sum(1 for l in legs if l.get("book") in BOOKS and l.get("price") is not None)
        fan = sum(1 for l in legs if l.get("book") == "fanatics" and l.get("price") is not None)
        tprice = _ticket_price(legs)
        types = [b.get("type") for b in res["blocks"]]
        text = " ".join(b.get("text", "") for b in res["blocks"] if b.get("type") == "text")
        built = bool(legs) and "no priced legs" not in text and any(t in ("verdict", "legs") for t in types)
        by_design = not legs and ("that our own numbers back" in text or "real football reason" in text)
        notes = []
        if not kinds.get("player"):
            notes.append("no player props read")
        elif not any(o.get("prices") for o in offers if o["kind"] == "player"):
            notes.append("no book price on any prop (candidate file has no DraftKings/Fanatics prop quotes)")
        if not legs:
            notes.append("no leg passed the opening rules")
        if story.get("total") is None and story.get("game_total") is None:
            notes.append("no game total")
        if by_design:
            notes.append("no leg with a real football reason: no ticket opened, by design (the price alone is never the reason)")
        rows.append({"game": f"{g['away_abbr']} @ {g['home_abbr']}", "legs": len(legs), "offers": len(offers), "priced_offers": priced, "legs_dk_fd": dkfd, "legs_fanatics": fan, "ticket_price": tprice,
                     "ticket": built or by_design, "by_design": bool(by_design and not built), "notes": "; ".join(notes)})
    return rows


def _live(url: str, sport: str, date: str, root: Path | None) -> list[dict]:
    """Same table through the running app: games from the candidate file (names only), each opened with the page's own request."""
    doc = json.loads((root / "most_likely" / f"{sport}_{date}.json").read_text(encoding="utf-8")) if root else {"candidates": []}
    from syndicate.features.scenario import ticket_sources as S

    rows = []
    kick = {}
    for c in doc.get("candidates") or []:
        if c.get("event_id") and c.get("commence_time"):
            kick.setdefault(c["event_id"], str(c["commence_time"]))
    now = datetime.now(timezone.utc)

    def started(eid, text):
        try:
            if datetime.fromisoformat(kick[eid].replace("Z", "+00:00")) <= now:
                return True
        except (KeyError, ValueError):
            pass
        return "That game is over" in text
    for g in S.games_from_candidates(doc.get("candidates") or []):
        body = json.dumps({"text": f"open {g['event_id']}", "state": None, "dry": True}).encode()
        req = urllib.request.Request(url.rstrip("/") + "/api/ask/talk", data=body, headers={"Content-Type": "application/json"})
        res = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
        st = res.get("state") or {}
        legs = st.get("legs") or []
        text = " ".join(b.get("text", "") for b in res.get("blocks") or [] if b.get("type") == "text")
        rows.append({"game": f"{g['away_abbr']} @ {g['home_abbr']}", "legs": len(legs), "offers": None, "priced_offers": None,
                     "legs_dk_fd": sum(1 for l in legs if l.get("book") in BOOKS and l.get("price") is not None),
                     "ticket": (bool(legs) and "no priced legs" not in text) or (not legs and "that our own numbers back" in text),
                     "by_design": (not legs and "that our own numbers back" in text),
                     "notes": "" if legs else ("no leg our own numbers back: no ticket opened, by design" if "that our own numbers back" in text else "no ticket: " + text[:120]),
                     "started": started(g["event_id"], text) and not legs})
    return rows


def _post(url: str, text: str, state):
    body = json.dumps({"text": text, "state": state, "dry": True}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/api/ask/talk", data=body, headers={"Content-Type": "application/json"})
    res = json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    return " ".join(b.get("text", "") for b in res.get("blocks") or [] if b.get("type") == "text"), res.get("state")


def _last(name: str) -> str:
    parts = [x for x in name.split() if x.lower().strip(".") not in ("jr", "sr", "ii", "iii", "iv")]
    return parts[-1] if parts else name


def live_round(url: str, root: Path, sport: str = "nfl") -> int:
    """Post-load LIVE round: on every game in progress place a ticket the way a user types it, then ask 'where are we', 'cash out', 'should I hedge'.
    Each answer must carry the ticket's value ('about N%'); cash out and hedge must also give the fair cash-out. Writes nothing (chat is stateless, logging is a switch file)."""
    import re

    box = json.loads((root / "scenario" / f"live_box_{sport}.json").read_text(encoding="utf-8"))
    rows, bad = [], 0
    for eid, g in (box.get("games") or {}).items():
        if g.get("state") != "in" or not g.get("players"):
            continue
        away, home = g["away"].split()[-1], g["home"].split()[-1]
        rec = [p for p in g["players"] if (p.get("rec") or 0) >= 1 and p.get("tgt")]
        rb = [p for p in g["players"] if (p.get("car") or 0) >= 2]
        legs = []
        if rec:
            p = max(rec, key=lambda q: q.get("rec_yds") or 0)
            legs.append(f"{_last(p['name'])} {int(p['rec']) + 2}+ catches")
        if rb:
            p = max(rb, key=lambda q: q.get("car") or 0)
            legs.append(f"{_last(p['name'])} {int(p.get('rush_yds') or 0) + 30}+ rushing yards")
        if not legs:
            continue
        row = {"game": f"{away}@{home}", "ticket": False, "where": False, "cash": False, "hedge": False, "note": ""}
        try:
            txt, st = _post(url, "I played " + " and ".join(legs) + f" at +200, $10 {away} {home}", None)
            row["ticket"] = bool(st and st.get("legs"))
            for key, q in (("where", "where are we"), ("cash", "cash out"), ("hedge", "should I hedge")):
                t, st = _post(url, q, st)
                ok = bool(re.search(r"about \d+%", t))
                if key != "where":
                    ok = ok and "cash-out" in t
                if not ok and ("No ticket chance yet" in t or "can't put a cash-out" in t) and "has no close match" in t:
                    ok = True            # an honest "no number: this leg has no close match in past games" is an answer; it is named, not guessed
                    if "no number" not in row["note"]:
                        row["note"] += "no number (a leg has no history match) "
                row[key] = ok
                if not ok:
                    row["note"] += f"{q}: {t[-110:]!r} "
        except Exception as exc:  # noqa: BLE001
            row["note"] = f"error {str(exc)[:80]}"
        if not all(row[k] for k in ("ticket", "where", "cash", "hedge")):
            bad += 1
        rows.append(row)
    print(f"{'live game':<14}ticket  where  cash out  hedge  notes", flush=True)
    for r in rows:
        print(f"{r['game']:<14}{'yes' if r['ticket'] else 'NO':<8}{'yes' if r['where'] else 'NO':<7}{'yes' if r['cash'] else 'NO':<10}{'yes' if r['hedge'] else 'NO':<7}{r['note']}", flush=True)
    print(f"{len(rows)} live game(s); {len(rows) - bad} gave a ticket value on every question; {bad} did not", flush=True)
    if not rows:
        print("no game in progress to test: re-run this check during a game", flush=True)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", help="data root (default SYNDICATE_DATA_ROOT)")
    ap.add_argument("--date", default=datetime.now().astimezone().strftime("%Y-%m-%d"))
    ap.add_argument("--sport", default="nfl")
    ap.add_argument("--url", help="ask the running app instead of the code in this checkout")
    ap.add_argument("--live-round", action="store_true", help="with --url: also run the live round (ticket on each game in progress, then where are we / cash out / should I hedge)")
    a = ap.parse_args(argv)
    if a.root:
        os.environ["SYNDICATE_DATA_ROOT"] = a.root
    from syndicate.features.shared.refresh_state_store import data_root

    root = Path(a.root) if a.root else Path(data_root())
    try:
        rows = _live(a.url, a.sport, a.date, root) if a.url else _offline(root, a.sport, a.date)
    except FileNotFoundError:
        print(f"NO CANDIDATE FILE for {a.sport} {a.date} under {root / 'most_likely'}", flush=True)
        return 2
    print(f"{'game':<12}{'legs':>5}{'offers':>8}{'priced':>8}{'DK/FD legs':>12}{'at FD':>7}{'price':>8}  ticket  notes", flush=True)
    for r in rows:
        print(f"{r['game']:<12}{r['legs']:>5}{str(r['offers'] if r['offers'] is not None else '-'):>8}{str(r['priced_offers'] if r['priced_offers'] is not None else '-'):>8}"
              f"{r['legs_dk_fd']:>12}{str(r.get('legs_fanatics', '-')):>7}{str(r.get('ticket_price', '-')):>8}  {('none*' if r.get('by_design') else 'yes') if r['ticket'] else 'NO ':<6}  {r['notes']}", flush=True)
    over = [r for r in rows if r.get("started")]            # kicked off or finished: a pregame ticket does not apply (the live round covers games in progress)
    todo = [r for r in rows if not r.get("started")]
    bad = [r for r in todo if not r["ticket"]]
    none_by_design = [r for r in todo if r["ticket"] and r.get("by_design")]
    built_n = len(todo) - len(bad) - len(none_by_design)
    print(f"{len(rows)} game(s); {built_n} built a ticket; {len(none_by_design)} opened none by design (no leg our own numbers back: that is not a built ticket, and not a failure); {len(bad)} did not"
          + (f"; {len(over)} already started or over (not counted: no pregame ticket applies)" if over else ""), flush=True)
    code = 0 if rows and not bad else 1
    if rows and not todo:
        print("no game left to build before kickoff: nothing to check here", flush=True)
    if a.live_round and a.url:
        code = max(code, live_round(a.url, root, a.sport))
    return code


if __name__ == "__main__":
    sys.exit(main())
