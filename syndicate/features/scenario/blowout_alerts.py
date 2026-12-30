"""Blowout-under alerts the app sends ITSELF (plain code, no model). DEFAULT OFF. Display and record only: it never places or sizes a bet.

One alert per game, the first time the Ask blowout flag (`blowout.flag`, through `slate.build`, so the alert and the flag cannot disagree) says the game qualifies at Fanatics
(a 30+ lead) or is weaker at Fanatics (20 to 29), or Fanatics fails and another sportsbook fits. Fanatics first, then the best other sportsbook. The alert is kept in
`<data root>/scenario/blowout_alerts_ncaab.json` (the web reads that one small file), every event is appended to `blowout_alerts_log.jsonl`, and when the game ends the result is
logged against the line shown (won, lost or push). Switch: `scenario/blowout_alerts.json` {"on": true}; absent or false = nothing fires and the banner stays hidden."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from syndicate.features.scenario import slate as SL

STATE = "blowout_alerts_ncaab.json"
LOG = "blowout_alerts_log.jsonl"
SWITCH = "blowout_alerts.json"
SHOW_S = 6 * 3600          # an alert stays on the banner list this long after it fires (the game is over well before)
FIRING = ("qualifies", "weaker", "fails_fanatics")


def enabled(root) -> bool:
    try:
        f = json.loads((Path(root) / "scenario" / SWITCH).read_text(encoding="utf-8"))
        return bool(isinstance(f, dict) and f.get("on"))
    except (OSError, ValueError):
        return False


def _fmt_clock(left_s) -> str:
    left_s = float(left_s or 0)
    return f"{int(left_s // 60)}:{int(left_s % 60):02d}"


def alert_for(row: dict, now: float) -> dict | None:
    """The alert a live list row (slate.build) should fire, or None. Fanatics first; the second book only when the flag carries one."""
    fl = row.get("flag")
    if not fl or fl.get("state") not in FIRING:
        return None
    alt = fl.get("alt")
    fan_ok = fl["state"] in ("qualifies", "weaker")
    if not fan_ok and not alt:
        return None
    q = row.get("quote") or {}
    fan = {"line": q.get("line"), "under": q.get("under"), "over": q.get("over"), "age_s": q.get("age_s")} if fan_ok and q.get("fanatics") else None
    if fan_ok and not fan:
        return None
    score = f"{row.get('away')} {row.get('away_pts')}, {row.get('home')} {row.get('home_pts')}"
    parts = []
    if fan:
        parts.append(f"Fanatics total {float(fan['line']):g}, under {int(fan['under']):+d}")
    if alt:
        parts.append(f"{alt['book']} total {float(alt['line']):g}, under {int(alt['under']):+d}" + (" (3+ points above the other books: may move soon)" if alt.get("outlier") else ""))
    primary = "Fanatics" if fan else alt["book"]
    ls = fl.get("lines") or []
    head = (ls[0].split(" The game is in the spot")[0] if ls else "").strip()
    why = ls[1] if (not fan and len(ls) > 1) else ""
    return {"id": str(row["id"]), "fired_at": now, "away": row.get("away"), "home": row.get("home"), "away_pts": row.get("away_pts"), "home_pts": row.get("home_pts"),
            "clock": row.get("clock"), "state": fl["state"], "primary": primary,
            "fanatics": fan, "alt": ({"book": alt["book"], "line": alt["line"], "under": alt["under"], "outlier": bool(alt.get("outlier"))} if alt else None),
            "title": ("Blowout under: " if fan else "Blowout under at another book: ") + score + ", " + str(row.get("clock")),
            "text": "; ".join(parts) + ". " + head + (f" Fanatics does not fit: {why}" if why else "") + " Fanatics comes first. Display only: not a bet call.",
            "link": f"/ask?game={row['id']}", "status": "open"}


def grade(alert: dict, home_pts, away_pts) -> dict:
    """Result against each line the alert showed: the under wins when the final total is below the line, pushes on it."""
    total = float(home_pts or 0) + float(away_pts or 0)
    def one(line):
        return None if line is None else ("won" if total < float(line) else "push" if total == float(line) else "lost")
    return {"final_total": total, "home_pts": home_pts, "away_pts": away_pts,
            "fanatics": one((alert.get("fanatics") or {}).get("line")), "alt": one((alert.get("alt") or {}).get("line"))}


def _load(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _log(root, rec: dict) -> None:
    p = Path(root) / "scenario" / LOG
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, separators=(",", ":")) + "\n")


def update(root, now: float | None = None) -> dict:
    """One pass: fire new alerts, note when Fanatics starts to qualify after a second-book-only alert, grade the finished games. Returns {"fired": n, "graded": n, "on": bool}."""
    now = time.time() if now is None else now
    if not enabled(root):
        return {"on": False, "fired": 0, "graded": 0}
    sp = Path(root) / "scenario" / STATE
    st = _load(sp)
    alerts = st.get("alerts") or {}
    built = SL.build("ncaamb", root, now)
    fired = graded = 0
    for row in built.get("games") or []:
        if row.get("status") != "live":
            continue
        a = alert_for(row, now)
        if not a:
            continue
        have = alerts.get(a["id"])
        if not have:
            alerts[a["id"]] = a
            _log(root, {"event": "alert", "at": now, **a})
            fired += 1
            try:        # phones: only when its own switch is on (default off); counts only in the log, never an endpoint
                from syndicate.features.scenario import webpush
                r = webpush.broadcast(root, {"id": a["id"], "title": a["title"], "body": a["text"][:300], "link": a["link"]})
                if not r.get("skipped") or r["skipped"] != "off":
                    _log(root, {"event": "push", "at": now, "id": a["id"], **r})
            except Exception as exc:  # noqa: BLE001
                _log(root, {"event": "push_failed", "at": now, "id": a["id"], "error": type(exc).__name__})
        elif have.get("primary") != "Fanatics" and a["primary"] == "Fanatics" and not have.get("fanatics_later"):
            have["fanatics_later"] = {"at": now, **(a["fanatics"] or {})}
            _log(root, {"event": "fanatics_later", "at": now, "id": a["id"], "fanatics": a["fanatics"]})
    box = _load(Path(root) / "scenario" / SL.SLATES["ncaamb"]["box"])
    for eid, a in alerts.items():
        if a.get("status") != "open":
            continue
        g = (box.get("games") or {}).get(eid)
        if g and (g.get("final") or g.get("state") == "post"):
            a["status"] = "final"
            a["result"] = grade(a, g.get("home_pts"), g.get("away_pts"))
            _log(root, {"event": "result", "at": now, "id": eid, "primary": a["primary"], **a["result"]})
            graded += 1
        elif not g and now - float(a.get("fired_at") or now) > 12 * 3600:
            a["status"] = "unknown"          # the game left the box without a final we saw
            _log(root, {"event": "result_unknown", "at": now, "id": eid})
    st = {"updated": now, "alerts": alerts}
    tmp = sp.with_suffix(".tmp")
    sp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(st, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, sp)
    return {"on": True, "fired": fired, "graded": graded}


def current(root, now: float | None = None) -> dict:
    """What the web shows: the alerts fired in the last SHOW_S seconds, newest first. One small file read; nothing computed."""
    now = time.time() if now is None else now
    if not enabled(root):
        return {"on": False, "alerts": []}
    st = _load(Path(root) / "scenario" / STATE)
    rows = [a for a in (st.get("alerts") or {}).values() if now - float(a.get("fired_at") or 0) <= SHOW_S]
    rows.sort(key=lambda a: -float(a.get("fired_at") or 0))
    out = {"on": True, "alerts": rows[:10], "updated": st.get("updated")}
    try:
        from syndicate.features.scenario import webpush
        key = webpush.public_key(root)
        if key and webpush.enabled(root):
            out["push"] = {"on": True, "key": key}
    except Exception:  # noqa: BLE001
        pass
    return out
