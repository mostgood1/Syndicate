"""Blowout-under alerts the app sends ITSELF (plain code, no model). DEFAULT OFF. Display and record only: it never places or sizes a bet.

One alert per game, the first time the Ask blowout flag (`blowout.flag`, through `slate.build`, so the alert and the flag cannot disagree) says the game qualifies at Fanatics
(a 30+ lead) or is weaker at Fanatics (20 to 29), or Fanatics fails and another sportsbook fits. Fanatics first, then the best other sportsbook. The alert is kept in
`<data root>/scenario/blowout_alerts_ncaab.json` (the web reads that one small file), every event is appended to `blowout_alerts_log.jsonl`, and when the game ends the result is
logged against the line shown (won, lost or push). Switch: `scenario/blowout_alerts.json` {"on": true}; absent or false = nothing fires and the banner stays hidden."""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

from syndicate.features.scenario import blowout as BO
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


TYPES_FILE = "alert_types.json"
PRIME_FILE = "blowout_alerts_prime.json"
# Each alert type has its own on/off switch (`scenario/alert_types.json` {"<type>": true|false}); the master switch above still turns everything off. Absent = the type's default.
TYPE_INFO = {"blowout_under": ("Men's blowout under", True), "blowout_under_re": ("Men's blowout under: send again when Fanatics or DraftKings fits within 2 minutes", True), "blowout_under_w": ("Women's blowout under", True), "blowout_close": ("Men's getting close", True),
             "blowout_close_w": ("Women's getting close", True), "gap_total": ("Our number vs the market, full game (5+ points)", False),
             "gap_total_h": ("Our number vs the market, halves", False), "gap_total_q": ("Our number vs the market, quarters", False),
             "women_lead_under": ("Women's lead 20+, our total 3+ under the books (paper test)", False),
             "gap_push_men": ("Phone push for men's gap alerts (off: they still show in the app)", True)}


# Blowout alerts outrank everything: they are listed first and carry their own sound; gap alerts are a soft look.
PRIORITY = {"blowout_under": 3, "blowout_under_w": 3, "blowout_close": 2, "blowout_close_w": 2, "gap_total": 1, "gap_total_h": 1, "gap_total_q": 1, "women_lead_under": 2.5}
SOUND = {3: "blowout", 2.5: "paper_test", 2: "heads_up", 1: "soft"}


def type_on(root, name: str) -> bool:
    default = TYPE_INFO.get(name, (name, True))[1]
    v = _load(Path(root) / "scenario" / TYPES_FILE).get(name)
    return default if v is None else bool(v)


def types(root) -> dict:
    out = {n: {"label": lab, "on": type_on(root, n), "default": d} for n, (lab, d) in TYPE_INFO.items()}
    out["gap_total_h"]["coming"] = out["gap_total_q"]["coming"] = _gap().COMING
    out["gap_total"]["thresholds"] = {lg: _gap().threshold_for(root, lg) for lg in ("nbalive", "ncaamb", "ncaaw")}
    out["gap_total"]["choices"] = list(_gap().THRESHOLDS)
    return out


def set_threshold(root, league: str, value: float) -> dict:
    """The gap a league needs before 'our number vs the market' alerts: 5, 7 or 10 points."""
    g = _gap()
    if league not in ("nbalive", "ncaamb", "ncaaw") or float(value) not in g.THRESHOLDS:
        raise ValueError("league must be nbalive, ncaamb or ncaaw and the gap 5, 7 or 10")
    p = Path(root) / "scenario" / TYPES_FILE
    cur = _load(p)
    cur.setdefault("gap_threshold", {})[league] = float(value)
    tmp = p.with_suffix(".tmp")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, p)
    return types(root)


def set_type(root, name: str, on: bool) -> dict:
    """Turn one alert type on or off (a small file; nothing else changes). Unknown types are refused."""
    if name not in TYPE_INFO:
        raise ValueError("unknown alert type")
    p = Path(root) / "scenario" / TYPES_FILE
    was = type_on(root, name)
    cur = _load(p)
    cur[name] = bool(on)
    tmp = p.with_suffix(".tmp")
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(cur, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, p)
    if on and not was:          # switching a type ON marks the spots that qualify right now as already seen, so it does not flood; only an explicit switch-on does this, never an upgrade
        pp = Path(root) / "scenario" / PRIME_FILE
        prime = _load(pp)
        prime[name] = time.time()
        tmp = pp.with_suffix(".tmp")
        tmp.write_text(json.dumps(prime, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, pp)
    return types(root)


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
    fan_ref = None      # Fanatics' own line beside the other book's, so a higher line is easy to spot (shown even when Fanatics does not fit)
    if alt and not fan and q.get("fanatics") and q.get("line") is not None:
        fan_ref = {"line": q.get("line"), "age_s": q.get("age_s")}
    if alt:
        d = None if not fan_ref else float(alt["line"]) - float(fan_ref["line"])
        far = d is not None and abs(d) > BO.FAR_APART_PTS
        parts.append(f"{alt['book']} total {float(alt['line']):g}, under {int(alt['under']):+d}" + (" (3+ points above the other books: may move soon)" if alt.get("outlier") else "")
                     + ((f" (Fanatics {float(fan_ref['line']):g}: these lines are far apart, check both on your screen; {alt['book']}'s is {BO._age_words(alt.get('age_s'))}, Fanatics' is {BO._age_words(fan_ref.get('age_s'))})" if far
                         else f" (Fanatics {float(fan_ref['line']):g}" + (f", {alt['book']}'s line is {d:g} higher" if d > 0.04 else "") + ")") if fan_ref else ""))
    primary = "Fanatics" if fan else alt["book"]
    ls = fl.get("lines") or []
    head = (ls[0].split(" The game is in the spot")[0] if ls else "").strip()
    why = next((x for x in ls[1:] if not x.startswith(("The game clock has not moved", "Clock stopped"))), "") if not fan else ""     # the real reason Fanatics fails, never the clock note
    return {"rule": "blowout_under", "key": f"blowout_under:{row['id']}", "id": str(row["id"]), "fired_at": now, "away": row.get("away"), "home": row.get("home"), "away_pts": row.get("away_pts"), "home_pts": row.get("home_pts"),
            "clock": row.get("clock"), "state": fl["state"], "primary": primary,
            "fanatics": fan, "alt": ({"book": alt["book"], "line": alt["line"], "under": alt["under"], "age_s": alt.get("age_s"), "outlier": bool(alt.get("outlier"))} if alt else None),
            **({"fanatics_ref": fan_ref} if fan_ref else {}),
            "title": ("Blowout under: " if fan else "Blowout under at another book: ") + score + ", " + str(row.get("clock")),
            "text": "; ".join(parts) + ". " + head + (f" Fanatics does not fit: {why}" if why else "") + " Fanatics comes first. Display only: not a bet call.",
            "link": f"/ask?game={row['id']}", "status": "open", **({"clock_stopped": True} if fl.get("clock_stopped") else {})}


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


def _blowout_rows(root, now):
    return [r for r in (SL.build("ncaamb", root, now).get("games") or []) if r.get("status") == "live"]


def _blowout_settle(alert: dict, root):
    """The finished game's result for this alert, or None while it is still on, or False when the game left the box with no final we saw."""
    box = _load(Path(root) / "scenario" / SL.SLATES["ncaamb"]["box"])
    g = (box.get("games") or {}).get(alert["id"])
    if g and (g.get("final") or g.get("state") == "post"):
        return grade(alert, g.get("home_pts"), g.get("away_pts"))
    return None if g else False


def _women_rows(root, now):
    return [r for r in (SL.build("ncaaw", root, now).get("games") or []) if r.get("status") == "live"]


def _women_settle(alert: dict, root):
    box = _load(Path(root) / "scenario" / SL.SLATES["ncaaw"]["box"])
    g = (box.get("games") or {}).get(alert["id"])
    if g and (g.get("final") or g.get("state") == "post"):
        return grade(alert, g.get("home_pts"), g.get("away_pts"))
    return None if g else False


def women_alert_for(row: dict, now: float) -> dict | None:
    """The women's blowout-under alert for a live women's row (slate.build with ncaaw), or None. One book: the one the flag chose (never Fanatics unless Fanatics ever has women's lines)."""
    fl = row.get("flag")
    if not fl or fl.get("state") not in ("qualifies", "weaker") or fl.get("line") is None:
        return None
    score = f"{row.get('away')} {row.get('away_pts')}, {row.get('home')} {row.get('home_pts')}"
    book = fl.get("book")
    ls = fl.get("lines") or []
    return {"rule": "blowout_under_w", "key": f"blowout_under_w:{row['id']}", "id": str(row["id"]), "fired_at": now, "away": row.get("away"), "home": row.get("home"), "away_pts": row.get("away_pts"),
            "home_pts": row.get("home_pts"), "clock": row.get("clock"), "state": fl["state"], "primary": book,
            "fanatics": {"line": fl["line"], "under": fl["under"]} if book == "Fanatics" else None, "alt": {"book": book, "line": fl["line"], "under": fl["under"], "outlier": False} if book != "Fanatics" else None,
            "title": ("Women's blowout under: " if fl["state"] == "qualifies" else "Women's blowout under (not proven): ") + score + ", " + str(row.get("clock")),
            "text": f"{book} total {float(fl['line']):g}, under {int(fl['under']):+d}. " + (ls[0] if ls else "") + " Fanatics has no women's lines in our feed. Display only: not a bet call.",
            "link": f"/ask?league=ncaaw&game={row['id']}", "status": "open"}


CLOSE_FROM_S, CLOSE_TO_S = 480.0, 360.0      # "getting close": about two minutes before the 6:00 edge of the window (8:00 to 6:00 left), once per game


def _close_alert(row: dict, now: float, women: bool) -> dict | None:
    """A heads-up (not a spot): lead 18+ with 6:00 to 8:00 left and the game not yet in the window. One per game; it never says to bet."""
    fl = row.get("flag")
    if not fl or fl.get("state") != "close" or fl.get("left_s") is None:
        return None
    left = float(fl["left_s"])
    if not (CLOSE_TO_S < left <= CLOSE_FROM_S):
        return None
    lead = int(fl.get("lead") or 0)
    score = f"{row.get('away')} {row.get('away_pts')}, {row.get('home')} {row.get('home_pts')}"
    kind = "Women's" if women else "Men's"
    return {"rule": "blowout_close_w" if women else "blowout_close", "key": f"{'blowout_close_w' if women else 'blowout_close'}:{row['id']}", "id": str(row["id"]), "fired_at": now,
            "away": row.get("away"), "home": row.get("home"), "away_pts": row.get("away_pts"), "home_pts": row.get("home_pts"), "clock": row.get("clock"), "state": "close",
            "primary": None, "fanatics": None, "alt": None,
            "title": f"{kind} game getting close to the blowout-under spot: {score}, {row.get('clock')}",
            "text": f"Lead {lead} with {_fmt_clock(left)} left. The spot opens at 6:00 left with a 20+ lead and a total well above the pace; it may be a few minutes away. Not a bet call. Display only.",
            "link": f"/ask?league={'ncaaw' if women else 'ncaamb'}&game={row['id']}", "status": "open"}


def close_alert_for(row: dict, now: float) -> dict | None:
    return _close_alert(row, now, False)


def women_close_alert_for(row: dict, now: float) -> dict | None:
    return _close_alert(row, now, True)


def _gap():
    from syndicate.features.scenario import gap_alerts
    return gap_alerts


# A rule is {"name", "rows": (root, now) -> live rows, "alert": (row, now) -> alert dict with "rule", "key", "id", "fired_at", "title", "text", "link", "primary", ... or None,
# "settle": (alert, root) -> result dict | None (still on) | False (gone without a result)}. A second rule or sport (another spot, another league's box) plugs in HERE with
# its own row source, trigger and settle; the switch, the one-file store, the log, the banner and the push all stay the same.
RULES = [{"name": "blowout_under", "rows": _blowout_rows, "alert": alert_for, "settle": _blowout_settle},
         {"name": "blowout_under_w", "rows": _women_rows, "alert": women_alert_for, "settle": _women_settle},
         {"name": "blowout_close", "rows": _blowout_rows, "alert": close_alert_for, "settle": _blowout_settle},
         {"name": "blowout_close_w", "rows": _women_rows, "alert": women_close_alert_for, "settle": _women_settle},
         *[{"name": n, "rows": (lambda n: lambda root, now: _gap().rows_for(n)(root, now))(n), "alert": lambda row, now: _gap().alert_for(row, now), "settle": lambda a, root: _gap().settle(a, root)}
           for n in ("gap_total", "gap_total_h", "gap_total_q")],
         {"name": "women_lead_under", "rows": lambda root, now: _gap().lead_rows(root, now), "alert": lambda row, now: _gap().lead_under_alert(row, now), "settle": lambda a, root: _gap().lead_settle(a, root)}]


def _own_sha() -> str:
    try:
        return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    except OSError:
        return "unknown"


_STARTED_SHA = _own_sha()
_STARTED_AT = time.time()


def code_signature() -> dict:
    """{file: (mtime_ns, size)} of every Syndicate module this process has loaded. A long-running loop compares it with a later reading: when a load replaced a file, the loop is running old code."""
    out = {}
    for name, m in list(sys.modules.items()):
        f = getattr(m, "__file__", None)
        if name.startswith("syndicate") and f and f.endswith(".py"):
            try:
                st = os.stat(f)
                out[f] = (st.st_mtime_ns, st.st_size)
            except OSError:
                pass
    return out


def code_changed(before: dict) -> list[str]:
    """The files that changed (or vanished) on disk since `before` was read."""
    now = code_signature()
    return sorted(f for f, v in before.items() if now.get(f) != v)


def code_info() -> dict:
    """What this process is running: the module's own hash when it started, the rules it watches, when it started. Written into the state file so the page can say what is being watched."""
    return {"sha": _STARTED_SHA, "rules": [r["name"] for r in RULES], "started": _STARTED_AT}


WATCH_STATES = ("no_book", "fails_fanatics")
WATCH_EVERY_S = 45.0


def _watch(root, st: dict, row: dict, rule: str, now: float) -> None:
    """A game that is IN the spot but fired nothing: one log line (at most every 45 s per game) with the flag's own reasons, so a quiet job can always be explained afterwards."""
    fl = row.get("flag")
    if not fl or fl.get("state") not in WATCH_STATES or not rule.startswith("blowout_under"):
        return
    w = st.setdefault("watch", {})
    key = f"{rule}:{row.get('id')}"
    if now - float(w.get(key) or 0) < WATCH_EVERY_S:
        return
    w[key] = now
    _log(root, {"event": "watch", "at": now, "rule": rule, "id": str(row.get("id")), "away": row.get("away"), "home": row.get("home"), "score": [row.get("away_pts"), row.get("home_pts")],
                "clock": row.get("clock"), "state": fl["state"], "why": (fl.get("lines") or [])[:5]})


RE_ALERT_S = 120.0         # a spot that fired at another book (or with the clock stopped) and then shows a qualifying Fanatics / DraftKings line within this long (2 minutes) is sent again
RE_ALERT_BOOKS = ("Fanatics", "DraftKings")      # Fanatics first, DraftKings next in line; once per game and book


def re_alert_on(root) -> bool:
    return type_on(root, "blowout_under_re")


def _re_alert(root, alerts: dict, have: dict, a: dict, now: float) -> int:
    """The same spot, a better book: send a NEW alert with that book's own line and price. Never for the book the first alert already named; at most one per game and book."""
    book = a.get("primary")
    if book not in RE_ALERT_BOOKS or book == have.get("primary") or now - float(have.get("fired_at") or 0) > RE_ALERT_S:
        return 0
    if book == "DraftKings" and have.get("primary") == "Fanatics":
        return 0
    key = f"{a['key']}:{book}"
    if key in alerts:
        return 0
    line = a["fanatics"] if book == "Fanatics" else a.get("alt")
    if not line:
        return 0
    stopped = str(a.get("title") or "").startswith("Clock stopped, check the score: ")
    body = str(a.get("title") or "").replace("Clock stopped, check the score: ", "", 1)
    b = dict(a, key=key, fired_at=now, re_alert_of=have["key"],
             title=(f"Clock stopped, check the score. {book} now fits: " if stopped else f"{book} now fits: ") + body.split(": ", 1)[-1])
    b["priority"], b["sound"] = have.get("priority", 3), have.get("sound", "blowout")
    age = line.get("age_s")
    b["text"] = f"{book} now fits, {int(now - float(have.get('fired_at') or now))} s after the first alert" + (f"; this line last moved {int(age)} s before our check" if age is not None else "") + ". " + str(a.get("text") or "")
    alerts[key] = b
    _log(root, {"event": "alert", "at": now, **b})
    try:
        from syndicate.features.scenario import webpush
        r = webpush.broadcast(root, {"id": key, "title": b["title"], "body": b["text"][:300], "link": b["link"]})
        if r.get("skipped") != "off":
            _log(root, {"event": "push", "at": now, "key": key, **r})
    except Exception as exc:  # noqa: BLE001
        _log(root, {"event": "push_failed", "at": now, "key": key, "error": type(exc).__name__})
    return 1


def _phone_line(a: dict, body: bool = False) -> str:
    """What the phone shows for a gap alert: the short detail (book line, price, how old, our number's age, the record line and the tags) first, so it is never cut off; the long text only when there is no detail."""
    d = a.get("detail")
    if not d:
        return str(a.get("text") or "")[: (300 if body else 120)]
    return str(d) if body else f"{a.get('away')} at {a.get('home')}: {d}"[:140]


def _lead_partner(alerts: dict, gap_a: dict | None = None, lead_a: dict | None = None):
    """Women's full-game under: the gap alert and the lead alert for one game are ONE alert. Returns the (gap, lead) pair or None."""
    def ok_gap(x):
        return str(x.get("rule")) == "gap_total" and x.get("seg") == "g" and x.get("direction") == "under" and x.get("league") == "ncaaw" and not x.get("merged_into")
    if gap_a is not None:
        lead = alerts.get(f"women_lead_under:ncaaw:{gap_a['id']}")
        return (gap_a, lead) if lead and ok_gap(gap_a) else None
    cands = [x for x in alerts.values() if ok_gap(x) and x.get("id") == lead_a.get("id")]
    return (max(cands, key=lambda x: float(x.get("fired_at") or 0)), lead_a) if cands else None


def _merge(gap_a: dict, lead: dict) -> None:
    n = lead.get("lead")
    if not n or gap_a.get("merged_lead"):
        lead["merged_into"] = gap_a["key"]
        return
    add = f", and a {n}-point lead"
    gap_a["title"] = str(gap_a.get("title") or "") + add
    gap_a["parts"] = list(gap_a.get("parts") or []) + [{"t": add, "b": False}]
    gap_a["text"] = str(gap_a.get("text") or "") + " Also: women's game with a " + str(n) + "-point lead. " + str(lead.get("text") or "")
    gap_a["merged_lead"] = n
    gap_a["priority"] = max(float(gap_a.get("priority") or 0), float(lead.get("priority") or 0))
    lead["merged_into"] = gap_a["key"]


def _line_45(root, alerts: dict, rule: str, row: dict, now: float) -> None:
    """Log the book's line 45 s or more after a gap alert fired (same book), once, for the table of how the line moved."""
    for av in alerts.values():
        if av.get("rule") != rule or av.get("status") != "open" or "line_45" in av or av.get("id") != str(row.get("id")) or av.get("seg") != row.get("seg"):
            continue
        dt = now - float(av.get("fired_at") or now)
        if dt < 45:
            continue
        r = next((x for x in row.get("rows") or [] if x.get("book") == av.get("book_key") and x.get("line") is not None), None)
        if r or dt > 300:
            av["line_45"] = {"at": now, "after_s": round(dt), "line": float(r["line"]) if r else None}
            _log(root, {"event": "gap_line_45", "at": now, "key": av["key"], "league": av.get("league"), "seg": av.get("seg"), "direction": av.get("direction"), "fired_line": av.get("line"), **av["line_45"]})


def update(root, now: float | None = None) -> dict:
    """One pass over every rule: fire new alerts (once per rule and game), note when Fanatics starts to qualify after a second-book-only alert, settle the finished games.
    Returns {"fired": n, "graded": n, "on": bool}."""
    now = time.time() if now is None else now
    if not enabled(root):
        return {"on": False, "fired": 0, "graded": 0}
    sp = Path(root) / "scenario" / STATE
    st = _load(sp)
    alerts = st.get("alerts") or {}
    for old_key in [k for k, v in alerts.items() if "key" not in v]:      # a store written before rules existed
        v = alerts.pop(old_key); v.setdefault("rule", "blowout_under"); v["key"] = f"blowout_under:{v.get('id', old_key)}"; alerts[v["key"]] = v
    fired = graded = 0
    seen = {k: v for k, v in (st.get("seen") or {}).items() if now - float(v.get("at") or 0) < SHOW_S}
    primed = dict(st.get("primed") or {})
    prime = _load(Path(root) / "scenario" / PRIME_FILE)
    starts = _load(Path(root) / "scenario" / _gap().START_FILE)
    starts_dirty = False
    rules = {r["name"]: r for r in RULES}
    for rule in RULES:
        if not type_on(root, rule["name"]):
            continue
        try:
            rule_rows = rule["rows"](root, now)
        except Exception as exc:  # noqa: BLE001 -- one rule failing must not stop the others
            _log(root, {"event": "rule_failed", "at": now, "rule": rule["name"], "error": f"{type(exc).__name__}: {exc}"[:200]})
            continue
        priming = bool(prime.get(rule["name"])) and primed.get(rule["name"]) != prime.get(rule["name"])
        is_gap = rule["name"].startswith("gap_total")
        for row in rule_rows:
            if is_gap:
                _line_45(root, alerts, rule["name"], row, now)
            if rule["name"] == "gap_total" and row.get("league") == "ncaamb" and row.get("seg") == "g" and not row.get("start") and str(row["id"]) not in starts:
                ent = _gap().start_entry(row, now)
                if ent:                 # kept once per game and never overwritten
                    starts[str(row["id"])] = ent
                    row["start"] = ent
                    starts_dirty = True
                    _log(root, {"event": "mens_start", "at": now, "id": str(row["id"]), **ent})
            a = rule["alert"](row, now)
            if not a:
                if not priming:
                    _watch(root, st, row, rule["name"], now)
                continue
            gk = _gap().gkey_of(a) if is_gap else a["key"]
            if priming:
                seen[gk] = {"at": now, "gap": a.get("gap"), "line": a.get("line")}
                continue
            if a.get("paper"):          # the start discount would create this alert: logged as paper only, never shown or sent
                pk = "paper:" + gk
                if pk not in seen:
                    seen[pk] = {"at": now}
                    _log(root, {"event": "gap_paper", "at": now, **{k: v for k, v in a.items() if k not in ("parts", "text")}})
                continue
            if is_gap:
                same = [x for x in alerts.values() if _gap().gkey_of(x) == gk]
                last = max(same, key=lambda x: float(x.get("fired_at") or 0)) if same else seen.get(gk)
                if not _gap().regrow(last, a):
                    continue
                a["key"] = f"{gk}:{len(same)}"
            elif a["key"] in seen and a["key"] not in alerts:
                continue
            if a.get("clock_stopped") and not str(a.get("title") or "").startswith("Clock stopped"):
                a["title"] = "Clock stopped, check the score: " + str(a.get("title") or "")
            try:      # the record file may mark a rule "paused, tracking on paper": a note only; the alert fires, sends and grades exactly as before
                pn = _gap().paused_note(_gap().record_table(root), rule["name"])
            except Exception:  # noqa: BLE001 -- a note must never stop an alert
                pn = ""
            if pn and not str(a.get("title") or "").startswith(pn):
                a["paused"] = pn
                a["title"] = f"{pn} " + str(a.get("title") or "")
                a["text"] = f"{pn} " + str(a.get("text") or "")
            a.setdefault("priority", PRIORITY.get(rule["name"], 2))
            a.setdefault("sound", SOUND.get(a["priority"], "heads_up"))
            have = alerts.get(a["key"])
            if not have:
                pair = None
                if is_gap:
                    pair = _lead_partner(alerts, gap_a=a)
                elif rule["name"] == "women_lead_under":
                    pair = _lead_partner(alerts, lead_a=a)
                alerts[a["key"]] = a
                if pair:
                    _merge(*pair)
                _log(root, {"event": "alert", "at": now, **a})
                fired += 1
                if a.get("merged_into"):      # the lead alert that joined a gap alert is not a second message
                    continue
                if str(a.get("rule") or "").startswith("gap_total") and a.get("league") == "ncaamb" and (a.get("phone") is False or not type_on(root, "gap_push_men")):
                    continue          # men's gap alerts stay in the app and are not sent to phones while this setting is off
                if str(a.get("rule") or "").startswith("gap_total"):      # gap alerts go to phones grouped (below); blowout pushes stay one per game
                    pending = st.setdefault("gap_pending", [])
                    pending.append(a["key"])
                    continue
                try:        # phones: only when its own switch is on (default off); counts only in the log, never an endpoint
                    from syndicate.features.scenario import webpush
                    r = webpush.broadcast(root, {"id": a["key"], "title": a["title"], "body": a["text"][:300], "link": a["link"]})
                    if r.get("skipped") != "off":
                        _log(root, {"event": "push", "at": now, "key": a["key"], **r})
                except Exception as exc:  # noqa: BLE001
                    _log(root, {"event": "push_failed", "at": now, "key": a["key"], "error": type(exc).__name__})
            elif have.get("primary") != "Fanatics" and a["primary"] == "Fanatics" and not have.get("fanatics_later"):
                have["fanatics_later"] = {"at": now, **(a["fanatics"] or {})}
                _log(root, {"event": "fanatics_later", "at": now, "key": a["key"], "fanatics": a["fanatics"]})
            if rule["name"] == "blowout_under" and a.get("rule") == "blowout_under" and have and re_alert_on(root):
                n = _re_alert(root, alerts, have, a, now)
                fired += n
        if priming:
            primed[rule["name"]] = prime[rule["name"]]
    pend = [k for k in (st.get("gap_pending") or []) if k in alerts]
    if pend and now - float(st.get("gap_push_at") or 0) >= _gap().GROUP_S:      # one phone message per two minutes, listing every gap alert since the last one, biggest first
        grp = _gap().group([alerts[k] for k in pend])
        g = grp[0] if len(grp) == 1 else {"title": f"{len(pend)} games where our number and the market differ", "text": " | ".join(_phone_line(x) for x in grp)[:300], "link": alerts[pend[0]]["link"]}
        if len(grp) == 1 and not g.get("grouped"):
            g = {**g, "text": _phone_line(g, body=True)}
        try:
            from syndicate.features.scenario import webpush
            r = webpush.broadcast(root, {"id": "gap_group:" + pend[0], "title": g["title"], "body": g["text"][:300], "link": g["link"]})
            if r.get("skipped") != "off":
                _log(root, {"event": "push", "at": now, "key": "gap_group", "alerts": len(pend), **r})
        except Exception as exc:  # noqa: BLE001
            _log(root, {"event": "push_failed", "at": now, "key": "gap_group", "error": type(exc).__name__})
        st["gap_push_at"], st["gap_pending"] = now, []
    for key, a in alerts.items():
        rule = rules.get(a.get("rule"))
        if a.get("status") != "open" or not rule:
            continue
        res = rule["settle"](a, root)
        if res:
            a["status"], a["result"] = "final", res
            extra = {k: a.get(k) for k in ("league", "seg", "gap", "ours", "line", "direction", "line_45", "merged_lead", "gap_b", "g0", "o0", "m0", "minutes_left", "start_tag", "phone")} if str(a.get("rule") or "").startswith("gap_total") else {}
            _log(root, {"event": "result", "at": now, "key": key, "primary": a["primary"], **extra, **res})
            graded += 1
        elif res is False and now - float(a.get("fired_at") or now) > 12 * 3600:
            a["status"] = "unknown"          # the game left the box without a final we saw
            _log(root, {"event": "result_unknown", "at": now, "key": key})
    st = {"updated": now, "code": code_info(), "alerts": alerts, "watch": {k: v for k, v in (st.get("watch") or {}).items() if now - float(v) < 3600},
          "gap_pending": st.get("gap_pending") or [], "gap_push_at": st.get("gap_push_at"), "seen": seen, "primed": primed}
    if starts_dirty:
        sf = Path(root) / "scenario" / _gap().START_FILE
        sf.parent.mkdir(parents=True, exist_ok=True)
        t2 = sf.with_suffix(".tmp"); t2.write_text(json.dumps(starts, separators=(",", ":")), encoding="utf-8"); os.replace(t2, sf)
    tmp = sp.with_suffix(".tmp")
    sp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(st, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, sp)
    return {"on": True, "fired": fired, "graded": graded}


STALE_JOB_S = 180.0


def _live_college_games(root) -> int:
    n = 0
    for key in ("ncaamb", "ncaaw"):
        g = (_load(Path(root) / "scenario" / SL.SLATES[key]["box"]).get("games") or {})
        n += sum(1 for x in g.values() if x.get("state") == "in" and not x.get("final"))
    return n


def job_status(root, updated, now: float) -> dict:
    """When the alert job last ran, and a warning when that is over 3 minutes ago while college games are live (so a silent page is never mistaken for 'nothing to alert')."""
    age = None if updated is None else max(0.0, now - float(updated))
    live = _live_college_games(root)
    warn = bool(live) and (age is None or age > STALE_JOB_S)
    out = {"job_age_s": None if age is None else int(age), "live_games": live, "job_warn": warn}
    if warn:
        out["job_warn_text"] = ("The alert job has not run in " + (f"{int(age // 60)} min" if age is not None else "a long time") + f" while {live} college games are live: alerts may be missing. Watch the games yourself.")
    return out


def current(root, now: float | None = None) -> dict:
    """What the web shows: the alerts fired in the last SHOW_S seconds, newest first. One small file read; nothing computed."""
    now = time.time() if now is None else now
    if not enabled(root):
        return {"on": False, "alerts": []}
    st = _load(Path(root) / "scenario" / STATE)
    rows = [a for a in (st.get("alerts") or {}).values() if now - float(a.get("fired_at") or 0) <= SHOW_S and not a.get("merged_into")]
    rows = _gap().group(rows)
    rows.sort(key=lambda a: (-float(a.get("priority") or PRIORITY.get(a.get("rule"), 2)), -float(a.get("fired_at") or 0)))
    out = {"on": True, "alerts": rows[:10], "updated": st.get("updated"), "code": st.get("code")}
    out.update(job_status(root, st.get("updated"), now))
    out["types"] = types(root)
    try:
        from syndicate.features.scenario import webpush
        key = webpush.public_key(root)
        if key and webpush.enabled(root):
            out["push"] = {"on": True, "key": key}
        out["push_state"] = webpush.status(root)
    except Exception:  # noqa: BLE001
        pass
    return out
