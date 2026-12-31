"""The My bets page's view model: ONE list of the person's saved bets, read from Ask's own ledger through `college_bets.listing` (the same rows `/api/ask/college_bets`
serves). No second store, nothing is written, nothing here places, sizes or exits a bet. Display only; betting change: no.

What the page shows, in the order a bettor asks: what is open (games not over), then results (today, yesterday, and every saved bet), grouped by game with logos, one line per bet.
- "Open" holds only bets whose game has not finished. A bet whose game date has passed with no matching final is "waiting for a final", listed apart, never counted as open or at risk.
- The all-time tile is labelled "Saved bets since <date>": bets never saved are not in it, so it is not the person's full record.
- Profit is at the saved price (`college_bets.profit_at`); a bet with no price shows its result without a profit rather than a guess.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from syndicate.features.scenario import college_bets as CB
from syndicate.features.shared import team_logos as TL

SETTLED = {"won", "lost", "push"}


def _fmt_money(v: float | None, *, sign: bool = False) -> str:
    if v is None:
        return "\u2014"
    s = f"{abs(v):,.2f}"
    if sign:
        return ("+$" if v > 0 else "\u2212$" if v < 0 else "$") + s
    return "$" + s


def _fmt_price(p: Any) -> str:
    try:
        v = int(float(p))
    except (TypeError, ValueError):
        return "\u2014"
    return f"+{v}" if v > 0 else f"\u2212{abs(v)}"


def _logo(name: Any) -> str | None:
    """ESPN logo for a college team: the men's snapshots first, then the women's (a few schools only exist in one)."""
    for sport in ("ncaab", "wncaab"):
        try:
            u = TL.logo_url(sport, name)
        except Exception:  # noqa: BLE001 -- a logo must never break a row
            u = None
        if u:
            return u
    return None


def _chicago(ts: str | None) -> str | None:
    """YYYY-MM-DD in Chicago for an ISO timestamp."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except (TypeError, ValueError, ImportError):
        return None


def _boxes(root) -> dict[str, dict]:
    """Live box games (men's and women's), keyed by event id, each tagged with its league's period length. Missing files are fine."""
    out: dict[str, dict] = {}
    for fname, periods, per_min, sport in (("live_box_ncaab.json", 2, 20.0, "ncaab"), ("live_box_wncaab.json", 4, 10.0, "wncaab")):
        try:
            games = json.loads((Path(root) / "scenario" / fname).read_text(encoding="utf-8")).get("games") or {}
        except (OSError, ValueError):
            continue
        for eid, g in games.items():
            if isinstance(g, dict):
                out[str(eid)] = {**g, "_periods": periods, "_per_min": per_min, "_sport": sport}
    return out


def our_number(root, sport: str, event_id: Any, away: Any, home: Any, now: float) -> dict | None:
    """OUR projected final total for a game in play, read from the SAME live snapshot the rail's evidence log reads (`live/<sport>_live_resim.json`, one small file, no network):
    the first lane of the game with a fresh scalar `projection.total`. Returns {"total", "age_s"} or None; never a guess, and a refused or missing lane is None."""
    from syndicate.features.shared import live_evidence_log as LE
    from syndicate.features.shared.refresh_state_store import read_json_file

    name = LE.LIVE_SNAPSHOTS.get(sport)
    if not name:
        return None
    try:
        snap = read_json_file(Path(root) / "live" / name)
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(snap, dict):
        return None

    def norm(x: Any) -> str:
        return "".join(ch for ch in str(x or "").lower() if ch.isalnum())

    for game in snap.get("games") or []:
        if not isinstance(game, dict):
            continue
        same = str(game.get("event_id") or "") == str(event_id) or (norm(game.get("away_name") or game.get("away")) == norm(away) and norm(game.get("home_name") or game.get("home")) == norm(home))
        if not same:
            continue
        for lane in game.get("gameLens") or []:
            proj = lane.get("projection") if isinstance(lane, dict) and isinstance(lane.get("projection"), dict) else {}
            tot = proj.get("total")
            if isinstance(tot, (int, float)) and not (lane.get("liveResimRefusal") or lane.get("refusal")):
                as_of = lane.get("liveStateAsOf") or snap.get("generatedAt")
                age = None
                try:
                    age = max(0, round(now - datetime.fromisoformat(str(as_of).replace("Z", "+00:00")).timestamp()))
                except (TypeError, ValueError):
                    pass
                return {"total": round(float(tot), 1), "age_s": age}
    return None


def live_read(row: dict, box: dict | None) -> dict | None:
    """Score, clock and the arithmetic of a full-game total on a game in play: total now, room left, points a minute needed against the pace so far. None when the game is not in play."""
    if not box or box.get("state") != "in" or box.get("final"):
        return None
    ap, hp = box.get("away_pts"), box.get("home_pts")
    per, secs = box.get("period"), box.get("clock_seconds")
    if ap is None or hp is None or per is None or secs is None:
        return None
    periods, per_min = box["_periods"], box["_per_min"]
    label = f"{'H' if periods == 2 else 'Q'}{per}" if per <= periods else "OT"
    clock = f"{int(secs // 60)}:{int(secs % 60):02d}"
    out = {"away_pts": int(ap), "home_pts": int(hp), "period_label": label, "clock": clock, "sport": box.get("_sport")}
    if row.get("segment") == "g" and per <= periods:
        total_min = periods * per_min
        left_min = (periods - per) * per_min + secs / 60.0
        played = total_min - left_min
        total = int(ap) + int(hp)
        try:
            line = float(row.get("line"))
        except (TypeError, ValueError):
            return out
        room = line - total
        out.update({"total_now": total, "line": line, "side": row.get("side"), "minutes_left": round(left_min, 1),
                    "room": round(room, 1), "pace_so_far": round(total / played, 1) if played > 0.5 else None,
                    "pace_needed": round(room / left_min, 1) if left_min > 0.1 and room > 0 else None})
    return out


def _record(rows: list[dict]) -> dict:
    won = sum(1 for r in rows if r["result"] == "won")
    lost = sum(1 for r in rows if r["result"] == "lost")
    push = sum(1 for r in rows if r["result"] == "push")
    profit = round(sum(r["profit"] or 0.0 for r in rows if r["result"] in SETTLED), 2)
    staked = round(sum(float(r["stake"] or 0) for r in rows if r["result"] in SETTLED), 2)
    rec = f"{won}-{lost}" + (f"-{push}" if push else "")
    return {"bets": len(rows), "record": rec, "profit": profit, "profit_text": _fmt_money(profit, sign=True), "staked_text": _fmt_money(staked),
            "tone": "pos" if profit > 0 else "neg" if profit < 0 else "flat"}


def build(root, ledger_path=None, now: float | None = None, today: str | None = None) -> dict:
    """Everything the page needs, from the saved-bets list. `today` is the Chicago date (injected in tests)."""
    t = time.time() if now is None else now
    if today is None:
        try:
            from zoneinfo import ZoneInfo

            today = datetime.fromtimestamp(t, ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
        except ImportError:
            today = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    boxes = _boxes(root)
    raw = CB.listing(root, ledger_path=ledger_path, limit=500, now=t)
    rows: list[dict] = []
    for r in raw:
        name = f"{r.get('away')} @ {r.get('home')}"
        row = {**r, "matchup": name, "away_logo": _logo(r.get("away")), "home_logo": _logo(r.get("home")),
               "price_text": _fmt_price(r.get("odds")), "stake_text": _fmt_money(float(r["stake"])) if r.get("stake") not in (None, "") else "\u2014",
               "pick": f"{'1st half ' if r.get('segment') == 'h1' else ''}{str(r.get('side') or '').lower()} {r.get('line'):g}" if isinstance(r.get("line"), (int, float)) else str(r.get("selection") or ""),
               "saved_day": _chicago(r.get("saved_at")), "profit_text": _fmt_money(r["profit"], sign=True) if r.get("profit") is not None else None}
        row["pick"] = row["pick"][:1].upper() + row["pick"][1:]
        if row["result"] == "open":
            row["live"] = live_read(row, boxes.get(str(r.get("event_id"))))
            if row["live"] and row["live"].get("total_now") is not None:
                try:
                    row["live"]["ours"] = our_number(root, row["live"].get("sport") or "ncaab", r.get("event_id"), r.get("away"), r.get("home"), t)
                except Exception:  # noqa: BLE001 -- our number is an extra: the tile says "none yet"
                    row["live"]["ours"] = None
        rows.append(row)
    open_rows = [r for r in rows if r["result"] == "open"]
    waiting = [r for r in rows if r["result"] == "not confirmed"]
    settled = [r for r in rows if r["result"] in SETTLED]
    for r in settled:
        r["day"] = r.get("game_date") or r.get("saved_day")
    first_saved = min((r["saved_day"] for r in rows if r.get("saved_day")), default=None)
    days = {"today": [r for r in settled if r["day"] == today], "yesterday": [r for r in settled if r["day"] == yesterday]}
    older = [r for r in settled if r["day"] not in (today, yesterday)]

    def group(items: list[dict]) -> list[dict]:
        by: dict[str, dict] = {}
        for r in items:
            g = by.setdefault(str(r.get("event_id")) + "|" + str(r.get("segment") if False else ""), {"matchup": r["matchup"], "away_logo": r["away_logo"], "home_logo": r["home_logo"],
                                                                                                 "final_score": r.get("final_score"), "bets": []})
            g["bets"].append(r)
        return list(by.values())

    since = None
    if first_saved:
        try:
            since = date.fromisoformat(first_saved).strftime("%b %-d")
        except ValueError:
            since = first_saved
    at_risk = round(sum(float(r["stake"] or 0) for r in open_rows), 2)
    return {
        "today": today, "yesterday": yesterday,
        "open": group(open_rows), "open_count": len(open_rows), "at_risk_text": _fmt_money(at_risk),
        "waiting": waiting, "waiting_count": len(waiting),
        "tiles": {"today": _record(days["today"]), "yesterday": _record(days["yesterday"]), "all": _record(settled), "since": since},
        "results": [{"label": "Today", "date": today, "groups": group(days["today"])}, {"label": "Yesterday", "date": yesterday, "groups": group(days["yesterday"])},
                    {"label": "Earlier", "date": None, "groups": group(older)}],
        "total_saved": len(rows),
    }


def build_empty() -> dict:
    """The page's model with no bets (a missing or broken ledger): every list empty, every tile 0-0."""
    z = _record([])
    return {"today": "", "yesterday": "", "open": [], "open_count": 0, "at_risk_text": _fmt_money(0.0), "waiting": [], "waiting_count": 0,
            "tiles": {"today": z, "yesterday": z, "all": z, "since": None},
            "results": [{"label": "Today", "date": None, "groups": []}, {"label": "Yesterday", "date": None, "groups": []}, {"label": "Earlier", "date": None, "groups": []}],
            "total_saved": 0}


def womens_saveable() -> bool:
    """True once the saved-bets route takes women's games (PR 646 sets `college_bets.SAVES_WOMENS = True`). Until then the form says so in plain words and the note goes away by itself."""
    return bool(getattr(CB, "SAVES_WOMENS", False))


def _log_leagues():
    return (("ncaamb", "Men's college", True), ("ncaaw", "Women's college", womens_saveable()))


def log_games(root, now: float | None = None) -> list[dict]:
    """Today's games for the Log a bet form: live first, then upcoming, with the Fanatics (else best-listed) line and prices when we have them. `can_save` is True only where the saved-bets
    route can take the game today (men's college games on the live list); every other game carries `why_not`, so the form explains instead of failing."""
    from syndicate.features.scenario import slate as SL

    out: list[dict] = []
    for league, label, can in _log_leagues():
        try:
            sl = SL.build(league, root, now=now)
        except Exception:  # noqa: BLE001
            continue
        for g in sl.get("games") or []:
            q = g.get("quote") or {}
            live = g.get("status") == "live"
            ok = bool(can and live)
            out.append({"id": str(g.get("id")), "league": league, "label": label, "away": g.get("away"), "home": g.get("home"), "status": g.get("status"),
                        "when": g.get("clock") if live else g.get("tip"), "line": None if q.get("stale") else q.get("line"), "over": q.get("over"), "under": q.get("under"),
                        "book": q.get("book"), "can_save": ok,
                        "why_not": None if ok else ("Women's games can be saved soon." if not can else "Only games in play can be saved today; this one hasn't started.")})
    out.sort(key=lambda r: (r["status"] != "live", str(r["when"] or "")))
    return out
