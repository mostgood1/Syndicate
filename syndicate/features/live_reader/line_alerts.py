"""Early-warning alerts from the saved per-book quote stream (NFL, NBA). READ-ONLY: touches no bet, no price, no worker.

Idea: books see a play before our score feed does (ESPN shows a play ~30-40 s late). When several books move the same way at once, something
probably just happened. This module reads quote rows IN TIME ORDER (the tail of `<sport>_source/tracking/book_quotes/<date>.jsonl`) and says so.

Drift matters: a live total falls with the clock all the time (about total/game_seconds per second), so a plain "total moved" is noise (measured: a 1-point
move by 2+ books within 90 s happens in 80% of random windows). Totals are therefore measured against that drift. Spread and moneyline do not drift much.

  eng = AlertEngine(sport="nfl", params=PARAMS["nfl"]); alerts = eng.push(row)   # row: one quote-log row, in captured_at order
  eng.silent(now)                                                                 # market_pulled alerts: books that were updating and stopped

Default thresholds are fitted by scripts/live_line_alerts_study.py on one set of dates and judged on another (results in the script's results file).
Nothing is switched on by importing this: the caller owns the file write (`write_alerts`).
"""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

GAME_SECONDS = {"nfl": 3600.0, "nba": 2880.0}
MARKETS = ("totals", "spreads", "h2h")

# K books, W seconds, move thresholds (points for totals/spreads, probability for the moneyline). Overwritten by the study's fitted values.
PARAMS: dict[str, dict[str, Any]] = {
    "nfl": {"K": 3, "W": 60.0, "totals": 2.0, "spreads": 1.5, "h2h": 0.05, "cooldown": 120.0, "silent_s": 150.0},
    "nba": {"K": 3, "W": 60.0, "totals": 2.0, "spreads": 1.5, "h2h": 0.05, "cooldown": 90.0, "silent_s": 90.0},
}


def _ts(s: Any) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def _imp(price: float) -> float:
    return 100.0 / (price + 100.0) if price > 0 else -price / (-price + 100.0)


class AlertEngine:
    def __init__(self, sport: str, params: Mapping[str, Any] | None = None):
        self.sport = sport
        self.p = dict(params or PARAMS[sport])
        self.last: dict[tuple, dict] = {}                      # (event, market, book) -> {"v","bu","t"}
        self.h2h: dict[tuple, dict] = {}                       # (event, book) -> {"home","away"} implied
        self.moves: dict[tuple, deque] = defaultdict(deque)    # (event, market) -> (t, book, adj_move)
        self.cool: dict[tuple, float] = {}
        self.upd: dict[tuple, dict[str, deque]] = defaultdict(lambda: defaultdict(deque))   # (event, market) -> book -> recent update times
        self.meta: dict[str, dict] = {}

    def _value(self, r: Mapping[str, Any]) -> float | None:
        mk, sel = r.get("market"), r.get("selection")
        if mk == "totals":
            return float(r["line"]) if sel == "over" and r.get("line") is not None else None
        if mk == "spreads":
            return float(r["line"]) if sel == "home" and r.get("line") is not None else None
        if mk == "h2h" and r.get("price") is not None and sel in ("home", "away"):
            d = self.h2h.setdefault((r["event_id"], r["bookmaker"]), {})
            d[sel] = _imp(float(r["price"]))
            if "home" in d and "away" in d:
                return d["home"] / (d["home"] + d["away"])
        return None

    def push(self, r: Mapping[str, Any]) -> list[dict[str, Any]]:
        """One quote row, in captured_at order. Returns the alerts it triggers (usually none)."""
        if r.get("kind") != "game" or r.get("segment") != "full" or r.get("market") not in MARKETS:
            return []
        try:
            t = r["_t"] if "_t" in r else _ts(r["captured_at"])   # "_t"/"_bu": pre-parsed times, for replays over many rows
            if t < (r["_ct"] if "_ct" in r else _ts(r["commence_time"])):
                return []
            v = self._value(r)
            if v is None:
                return []
            bu = r["_bu"] if "_bu" in r else _ts(r.get("book_updated_at") or r["captured_at"])
        except Exception:  # noqa: BLE001
            return []
        ev, mk, bk = r["event_id"], r["market"], r["bookmaker"]
        self.meta[ev] = {"home": r.get("home_team"), "away": r.get("away_team")}
        key = (ev, mk, bk)
        prev = self.last.get(key)
        self.last[key] = {"v": v, "bu": bu, "t": t}
        self.upd[(ev, mk)][bk].append(t)
        if prev is None or bu <= prev["bu"]:
            return []
        move = v - prev["v"]
        if mk == "totals":   # a live total falls with the clock; only what is beyond that counts
            move += float(r["line"]) * min(bu - prev["bu"], 600.0) / GAME_SECONDS[self.sport]
        if move == 0.0:
            return []
        q = self.moves[(ev, mk)]
        q.append((t, bk, move))
        W = float(self.p["W"])
        while q and q[0][0] < t - W:
            q.popleft()
        net: dict[str, float] = defaultdict(float)
        for _, b, m in q:
            net[b] += m
        thr = float(self.p[mk])
        up = [b for b, m in net.items() if m >= thr]
        dn = [b for b, m in net.items() if m <= -thr]
        side, books = ("up", up) if len(up) >= len(dn) else ("down", dn)
        if len(books) < int(self.p["K"]) or t < self.cool.get((ev, mk), 0.0):
            return []
        self.cool[(ev, mk)] = t + float(self.p["cooldown"])
        return [self._alert(ev, mk, "line_jump", t, side, books, {b: round(net[b], 3) for b in books})]

    def silent(self, now: float) -> list[dict[str, Any]]:
        """Moneyline: K+ books that were updating (3+ updates in the 150 s before they stopped) have been silent for silent_s while at least one other book
        kept updating. A review, a timeout or a break looks the same, so this is a weaker signal than line_jump."""
        out = []
        S = float(self.p["silent_s"])
        for (ev, mk), books in list(self.upd.items()):
            if mk != "h2h" or now < self.cool.get((ev, mk, "pull"), 0.0):
                continue
            stopped, alive = [], 0
            for b, dq in books.items():
                while dq and dq[0] < now - 600:
                    dq.popleft()
                if not dq:
                    continue
                if now - dq[-1] < S:
                    alive += 1
                    continue
                busy = [x for x in dq if dq[-1] - 150 <= x <= dq[-1]]
                if len(busy) >= 3 and now - dq[-1] < 2 * S:
                    stopped.append(b)
            if len(stopped) >= int(self.p["K"]) and alive >= 1:
                self.cool[(ev, mk, "pull")] = now + 3 * S
                out.append(self._alert(ev, mk, "market_pulled", now, "", stopped, {}))
        return out

    def _alert(self, ev, mk, kind, t, side, books, moves) -> dict[str, Any]:
        m = self.meta.get(ev, {})
        home, away = m.get("home") or "home", m.get("away") or "away"
        if kind == "line_jump":
            if mk == "totals":
                what = f"{len(books)} books {'raised' if side == 'up' else 'lowered'} the total beyond the clock"
                cause = "a score or a big play is likely" if side == "up" else "a stall or a turnover on a scoring chance is possible"
            else:
                toward = home if side == "up" else away
                what = f"{len(books)} books moved the {'spread' if mk == 'spreads' else 'moneyline'} toward {toward}"
                cause = "a score or a big play is likely"
            text = f"{what}: {cause}."
        else:
            text = f"{len(books)} books that were updating the moneyline went quiet: a review, a timeout, a break or a big play is possible."
        return {"at": datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "t": t, "event_id": ev, "home": home, "away": away, "kind": kind,
                "market": mk, "side": side, "books": sorted(books), "moves": moves, "text": text}


def write_alerts(path: str | os.PathLike, alerts: Iterable[dict[str, Any]], keep: int = 50) -> int:
    """Append to the small alerts file Ask reads ({"alerts":[{"id","at","event_id","home","away","kind","market","side","books","moves","text"}]}, newest last,
    ids increasing). Atomic replace; never raises."""
    try:
        p = Path(path)
        cur = json.loads(p.read_text(encoding="utf-8")).get("alerts", []) if p.exists() else []
        nid = cur[-1]["id"] if cur else 0
        for a in alerts:
            nid += 1
            cur.append({"id": nid, **{k: a[k] for k in ("at", "event_id", "home", "away", "kind", "market", "side", "books", "moves", "text") if k in a}})
        cur = cur[-keep:]
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"written_at": time.time(), "alerts": cur}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, p)
        return len(cur)
    except Exception:  # noqa: BLE001
        return 0
