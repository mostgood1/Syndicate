#!/usr/bin/env python3
"""Sport reasons: one plain-words reason per suggested bet, written to its own file. Display data only; DEFAULT OFF.

WHAT IT DOES. For every row the cheat sheets mark `suggested` (cheatsheets/<sport>/<date>.json) it builds a short reason out of facts that are
already STORED on disk, each with its date and its file, and writes them to `<data root>/reports/sport_reasons/sport_reasons_<date>.json`.
It never fetches anything, never calls a model, never touches the board, a ranking, a stake or a bet. Nothing reads its output yet.

THE RULES (from the owner's standing rules, 2026-12-30):
  * A reason comes from a stored fact with its date. If nothing real is stored for a bet the reason says so: "No sport reason stored".
  * The price is never a reason. A reason says nothing about whether the price is good; the sheet's own caution ("Not a bet. Our numbers for
    this market have been worse than the sportsbooks' this season.") is carried through word for word when the sheet has one.
  * Injuries need TWO sources. Both list the player: said as confirmed. One lists the player: "unconfirmed". Only one source is stored for
    the sport: "not checked: only one injury source is stored". NBA = ESPN state + NBA official list; NHL = ESPN state + the NHL's scratch
    list; NFL, college football and soccer have one (ESPN) or none, so they are never called confirmed.
  * Rest is worked out only from stored dates: the player's own last-game dates on the sheet (`form_labels`, when they are dates) and, for
    the NBA, the team's schedule and results (nba_source/data/raw/games_nba_api.csv). Minutes and travel are NOT stored for this season
    (boxscores_history.csv stops in June) and are never guessed.

SWITCH. Off unless `<data root>/sport_reasons/switch.json` is {"on": true} or --force is given. Off: prints one line, writes nothing, exit 0.

    python scripts/sport_reasons.py --data-root ~/syndicate-prod/data --date 2026-12-30 --sports nba,nhl,ncaaf,soccer,nfl --force
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from datetime import date as _date
from datetime import datetime, timedelta, timezone
from pathlib import Path

SPORTS = ("nba", "nhl", "nfl", "ncaaf", "soccer")
OUT_WORDS = ("out", "injured reserve", "suspension", "suspended", "inactive")
NO_REASON = "No sport reason stored for this bet."
ONE_SOURCE_NOTE = "Injuries: not checked, only one injury source is stored for this sport."


# --------------------------------------------------------------------------- small helpers
def norm(name) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def game_day(row: dict) -> str | None:
    """The game's calendar day in US Central (UTC-6 in winter is close enough for a day label; DST shifts it by an hour only)."""
    t = row.get("commence_time")
    try:
        dt = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (dt - timedelta(hours=6)).date().isoformat()


def is_iso_day(s) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(s or "")))


def _days(a: str, b: str) -> int:
    return (_date.fromisoformat(a) - _date.fromisoformat(b)).days


def key_of(row: dict) -> str:
    return "|".join([str(row.get("event_id")), norm(row.get("player")), str(row.get("market")), str(row.get("side")), str(row.get("line"))])


# --------------------------------------------------------------------------- facts (pure)
def fact_projection(row: dict, as_of: str):
    p, line, side = row.get("projected"), row.get("line"), row.get("side")
    if p is None or line is None or side not in ("over", "under"):
        return None
    lean = p > line if side == "over" else p < line
    word = "above" if p > line else "below" if p < line else "level with"
    txt = f"Our projection is {p:g} against the line {line:g}, {word} it" + (" (agrees with the {} side)".format(side) if lean else " (does not agree with the {} side)".format(side)) + "."
    return {"kind": "projection", "text": txt, "agrees": bool(lean), "as_of": as_of, "source": "cheatsheets row `projected`"}


def fact_form(row: dict, as_of: str):
    f5 = ((row.get("check") or {}).get("form5") or {})
    f10 = ((row.get("check") or {}).get("form10") or {})
    side = row.get("side")
    if not f10.get("games"):
        return None
    labels = [x for x in (row.get("form_labels") or []) if is_iso_day(x)]
    span = f" ({labels[-1]} to {labels[0]})" if labels else ""
    parts = []
    if f5.get("games"):
        parts.append(f"{f5['hits']} of the last {f5['games']}")
    parts.append(f"{f10['hits']} of the last {f10['games']}")
    return {"kind": "form", "text": f"The {side} line was met in " + ", ".join(parts) + f" games{span}.", "as_of": labels[0] if labels else as_of,
            "source": "cheatsheets row `check.form5/form10`"}


def fact_vs_opponent(row: dict, as_of: str):
    v = row.get("vs_opponent")
    if not v or not v.get("games"):
        return None
    res = v.get("results") or []
    dates = [r.get("label") for r in res if is_iso_day(r.get("label"))]
    same = "at this line" if v.get("same_line") else "at other lines"
    shown = f", the latest {dates[0]}" if dates else ""
    n_shown = len(res)
    note = f" ({n_shown} listed)" if n_shown and n_shown < v["games"] else ""
    return {"kind": "vs_opponent", "text": f"Against {row.get('opponent')}: {v['hits']} of {v['games']} past games met the {row.get('side')} {same}{note}{shown}.",
            "as_of": dates[0] if dates else as_of, "source": "cheatsheets row `vs_opponent`"}


def fact_matchup(row: dict, as_of: str):
    m = row.get("matchup")
    if isinstance(m, dict) and m.get("nth_most") and m.get("of"):
        return {"kind": "matchup", "text": f"{m.get('opponent')} allow the {_ord(m['nth_most'])}-most of {m['of']} teams in this stat ({m.get('per_game', 0):.1f} a game).",
                "as_of": as_of, "source": "cheatsheets row `matchup`"}
    r = row.get("matchup_ratings")
    if isinstance(r, dict) and r.get("opp_xga") is not None:
        return {"kind": "matchup", "text": f"{row.get('opponent')} concede {r['opp_xga']:g} expected goals a game ({r.get('opp_ga', 0):g} real goals a game).", "as_of": as_of,
                "source": "cheatsheets row `matchup_ratings`"}
    return None


def fact_goalie(row: dict, as_of: str):
    p = row.get("pvp")
    if isinstance(p, dict) and p.get("summary"):
        return {"kind": "goalie", "text": f"{p['summary']}.", "as_of": as_of, "source": "cheatsheets row `pvp`"}
    return None


def _ord(n) -> str:
    n = int(n)
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def fact_player_rest(row: dict):
    """Days since the player's own last game on the sheet (only when the sheet's form labels are dates)."""
    gd = game_day(row)
    labels = [x for x in (row.get("form_labels") or []) if is_iso_day(x)]
    if not gd or not labels:
        return None
    last = max(labels)
    d = _days(gd, last)
    if d < 0:
        return None
    word = "a back-to-back (played yesterday)" if d == 1 else f"{d} days since the player's last game ({last})"
    return {"kind": "player_rest", "text": f"Player rest: {word}.", "days": d, "as_of": last, "note": "the player's own last game on the sheet: missed team games would look like extra rest",
            "source": "cheatsheets row `form_labels`"}


def team_rest(team: str, gd: str, games: list[dict]):
    """NBA: the team's schedule and results. games = [{date, home_team, visitor_team}]."""
    mine = sorted({g["date"] for g in games if team in (g.get("home_team"), g.get("visitor_team")) and g["date"] < gd})
    if not mine:
        return None
    last = mine[-1]
    d = _days(gd, last)
    recent = [x for x in mine if _days(gd, x) <= 7]
    word = "a back-to-back (played yesterday)" if d == 1 else f"{d} days since the team's last game ({last})"
    return {"kind": "team_rest", "text": f"Team rest: {word}; {len(recent)} games in the last 7 days.", "days": d, "games_7d": len(recent), "as_of": last,
            "source": "nba_source/data/raw/games_nba_api.csv"}


# --------------------------------------------------------------------------- injuries (two sources or unconfirmed)
def _is_out(status: str) -> bool:
    s = str(status or "").lower()
    return any(w in s for w in OUT_WORDS) and "day-to-day" not in s


def injury_fact(player: str, sources: dict[str, dict]) -> dict:
    """sources = {source_name: {norm_player: {status, as_of}} } for the sources stored for this sport (a source with no file is simply absent)."""
    n = norm(player)
    listed = {name: m[n] for name, m in sources.items() if n in m}
    if len(sources) < 2:
        return {"kind": "injury", "text": ONE_SOURCE_NOTE, "confirmed": False, "checked": False, "as_of": None, "source": ", ".join(sources) or "none stored"}
    if not listed:
        return {"kind": "injury", "text": f"Not on either injury list ({' and '.join(sources)}).", "confirmed": True, "checked": True, "listed": False,
                "as_of": max((v["as_of"] for m in sources.values() for v in list(m.values())[:1]), default=None), "source": " + ".join(sources)}
    outs = [k for k, v in listed.items() if _is_out(v["status"])]
    if len(listed) == len(sources) and len(outs) == len(sources):
        return {"kind": "injury", "text": "Listed OUT by both sources: this bet may void or already be off. Check before anything else.", "confirmed": True, "checked": True, "listed": True,
                "out": True, "as_of": max(v["as_of"] for v in listed.values()), "source": " + ".join(sources)}
    if len(listed) == len(sources):
        st = "; ".join(f"{k}: {v['status']}" for k, v in listed.items())
        return {"kind": "injury", "text": f"Listed by both sources, not both OUT ({st}).", "confirmed": True, "checked": True, "listed": True, "out": False,
                "as_of": max(v["as_of"] for v in listed.values()), "source": " + ".join(sources)}
    k, v = next(iter(listed.items()))
    return {"kind": "injury", "text": f"UNCONFIRMED: only {k} lists the player ({v['status']}); the other source does not.", "confirmed": False, "checked": True, "listed": True,
            "out": _is_out(v["status"]), "as_of": v["as_of"], "source": k}


# --------------------------------------------------------------------------- reason (pure)
def build_reason(row: dict, sport: str, as_of: str, injury_sources: dict, nba_games: list[dict] | None) -> dict:
    facts = []
    for fn in (fact_projection, fact_form, fact_vs_opponent, fact_matchup, fact_goalie):
        f = fn(row, as_of)
        if f:
            facts.append(f)
    r = fact_player_rest(row)
    if r:
        facts.append(r)
    gd = game_day(row)
    if sport == "nba" and nba_games and gd:
        tr = team_rest(row.get("team_name") or row.get("team"), gd, nba_games)
        if tr:
            facts.append(tr)
    inj = injury_fact(row.get("player"), injury_sources)
    facts.append(inj)
    cautions = [c for c in ((row.get("check") or {}).get("reasons") or []) if str(c).startswith(("Not a bet", "Not proven"))]
    real = [f for f in facts if f["kind"] != "injury" and f["kind"] not in ("player_rest", "team_rest")]
    missing = [k for k in ("projection", "form", "vs_opponent", "matchup", "goalie") if k not in {f["kind"] for f in facts}]
    if not real:
        text = NO_REASON
    else:
        text = " ".join(f["text"] for f in facts if f["kind"] != "injury") + " " + inj["text"]
    if cautions:
        text += " Sheet caution: " + " ".join(cautions)
    return {"key": key_of(row), "sport": sport, "event_id": row.get("event_id"), "player": row.get("player"), "team": row.get("team_name") or row.get("team"),
            "opponent": row.get("opponent"), "game_day": gd, "market": row.get("market"), "side": row.get("side"), "line": row.get("line"),
            "reason": text.strip(), "has_reason": bool(real), "facts": facts, "not_stored": missing, "cautions": cautions,
            "says_nothing_about_price": True}


# --------------------------------------------------------------------------- readers (disk)
def read_injury_sources(root: Path, sport: str, day: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    espn = _read_json(root / "news" / "_state" / f"{sport}_injuries.json")
    if isinstance(espn, dict):
        out["ESPN"] = {norm(v.get("athlete")): {"status": v.get("status"), "as_of": str(v.get("source_updated_at") or "")[:10]} for v in espn.values() if isinstance(v, dict)}
    if sport == "nba":
        p = root / "nba_source" / "data" / "raw" / "injuries.csv"
        try:
            with p.open(encoding="utf-8", newline="") as fh:
                latest: dict[str, dict] = {}
                for r in csv.DictReader(fh):
                    if r.get("source") == "nba_official" and r.get("date") and r["date"] >= (_date.fromisoformat(day) - timedelta(days=1)).isoformat():
                        n = norm(r.get("player"))
                        if n not in latest or r["date"] >= latest[n]["as_of"]:
                            latest[n] = {"status": r.get("status"), "as_of": r["date"]}
            out["NBA official"] = latest
        except OSError:
            pass
    if sport == "nhl":
        p = root / "news" / "nhl" / "gameinfo" / f"{day}.jsonl"
        try:
            games: dict[str, dict] = {}
            for line in p.read_text(encoding="utf-8").splitlines():
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                games[str(r.get("game_id"))] = r      # later lines are later changes: keep the last
            scr: dict[str, dict] = {}
            for r in games.values():
                for k in ("away_scratches", "home_scratches"):
                    for s in r.get(k) or []:
                        scr[norm(s.get("name"))] = {"status": "Scratched (INACTIVE)", "as_of": str(r.get("captured_at") or "")[:10]}
            out["NHL scratch list"] = scr
        except OSError:
            pass
    return out


def read_nba_games(root: Path, day: str):
    p = root / "nba_source" / "data" / "raw" / "games_nba_api.csv"
    try:
        with p.open(encoding="utf-8", newline="") as fh:
            lo = (_date.fromisoformat(day) - timedelta(days=15)).isoformat()
            return [{"date": r["date"], "home_team": r["home_team"], "visitor_team": r["visitor_team"]} for r in csv.DictReader(fh) if r.get("date", "") >= lo]
    except OSError:
        return None


def switch_on(root: Path) -> bool:
    d = _read_json(root / "sport_reasons" / "switch.json")
    return isinstance(d, dict) and d.get("on") is True


def run(root: Path, day: str, sports, force: bool = False, out_path: Path | None = None) -> dict:
    if not (force or switch_on(root)):
        return {"written": False, "why": "off: sport_reasons/switch.json is not {\"on\": true} and --force was not given"}
    rows_out, per_sport = [], {}
    nba_games = read_nba_games(root, day) if "nba" in sports else None
    for sp in sports:
        sheet = _read_json(root / "cheatsheets" / sp / f"{day}.json")
        if not isinstance(sheet, dict):
            per_sport[sp] = {"sheet": False, "suggested": 0, "with_reason": 0}
            continue
        as_of = str(sheet.get("generated_at") or day)[:10]
        inj = read_injury_sources(root, sp, day)
        sug = [r for r in (sheet.get("rows") or []) if r.get("suggested")]
        built = [build_reason(r, sp, as_of, inj, nba_games) for r in sug]
        rows_out.extend(built)
        per_sport[sp] = {"sheet": True, "sheet_generated_at": sheet.get("generated_at"), "suggested": len(sug), "with_reason": sum(1 for b in built if b["has_reason"]),
                         "injury_sources": sorted(inj)}
    # college basketball: no suggested bets are stored today (bet_slip picks are empty); the card's own read lives on the Syndicate page.
    per_sport["ncaab"] = {"sheet": False, "suggested": 0, "with_reason": 0,
                          "note": "No stored suggested college bet to attach a reason to (the college bet slip lists no picks); the card's read is built on request on the Syndicate page."}
    doc = {"version": 1, "date": day, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "sports": per_sport, "rows": rows_out,
           "rules": "Stored facts with their date only; price is never a reason; injuries need two sources or say unconfirmed; minutes and travel are not stored."}
    path = out_path or (root / "reports" / "sport_reasons" / f"sport_reasons_{day}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return {"written": True, "path": str(path), "rows": len(rows_out), "per_sport": per_sport}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--date", default=datetime.now(timezone.utc).date().isoformat())
    ap.add_argument("--sports", default=",".join(SPORTS))
    ap.add_argument("--out", default=None)
    ap.add_argument("--force", action="store_true", help="run even when the switch file is off")
    a = ap.parse_args(argv)
    res = run(Path(a.data_root).expanduser(), a.date, [s for s in a.sports.split(",") if s in SPORTS], a.force, Path(a.out) if a.out else None)
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
