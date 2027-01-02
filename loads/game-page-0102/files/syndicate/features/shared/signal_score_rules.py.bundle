"""Signal-score RULE rows: the live blowout-under rules as funnel stages (Watch / Opportunity / Place). DEFAULT OFF, display and record only.

Lane `signal-scoring` (Bet scoring owner), 2026-12-31. This file is separate from `top.json` / `games/` / `counts.json`: those come from MODEL signals that must beat the
market's own chance on unseen games (none has). A RULE signal is different: it is a fixed spot with a past-games record at a real price and a forward test registered
before it ran. So it carries its own evidence tag and its own file, `<data root>/signal_score/rules.json`.

STAGES (nothing here places, sizes or holds a bet):
  watch        the game is near or in the spot but the rule is not earning a bet yet: getting close (`getting_close`), in the spot with the line or price failing
               (`line_or_price_fails`), or every rule condition on but the past record at that price type is not above zero (`unproven_record`).
  opportunity  every rule condition is on right now (it is the same `blowout.flag` the Ask page and the alerts use, so they cannot disagree: quote under 60 s old,
               under -125 or better, points a minute above the score) AND the past record for that group has a 90% lower bound above 0 at the price 45 seconds
               after the trigger. Evidence is tagged `past_record`, never "proven".
  place        needs the rule's REGISTERED forward test to have passed (`signal_score/rule_forward_status.json`, written by whoever reads the test; absent = running).
               Pass mark (.syndicate/prereg_2026-12-30_blowout_under_forward_test.md): lower 95% game-clustered bound above 0 and return >= +5% at the executable
               entry, at the record's minimum games (Fanatics 30+ 40, Fanatics 20-29 60, Other 30+ 60, Other 20-29 100). So Place is 0 until a test passes.

HEADLINE RETURN is the price 45 seconds AFTER the trigger (what a person can actually get), from
`.syndicate/data_2026-12-30_rebuild_ncaab_blowout_45s.txt` and `..._rebuild_wncaab_blowout.txt` (this season's saved quotes). Trigger-price figures are not used.

SPORT REASON: the trigger (lead, minutes left, points a minute) is not a reason. The reason says why scoring should slow: the game's own pace so far against the pace the
line needs, team fouls and the bonus, the free-throw rate, and a general line about benches. What our feed does not carry (substitutions, the last few minutes' pace) is
listed under `missing`, never guessed."""

from __future__ import annotations

import calendar
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from syndicate.features.scenario import blowout as BO
from syndicate.features.scenario import slate as SL

ENV_FLAG = "SYNDICATE_SIGNAL_SCORE_RULES"
SWITCH_FILE = "rules_switch.json"
FILENAME = "rules.json"
STATUS_FILE = "rule_forward_status.json"
SUBDIR = "signal_score"
SCHEMA = "signal_score_rules_v1"
STALE_AFTER_S = 90
MAX_SCORE_AGE_S = 90.0     # the box file must have been written this recently, or the game is not judged at all
_ON = frozenset({"1", "true", "on", "yes"})
DEVELOPMENT_NOTE = "This record comes from this season's development games, the ones the rule was fitted on; the forward test has not read yet."
POOLED_NOTE = "Games where Fanatics did not fit the rule and another book did, graded at that book's price 45 seconds later (this season's saved quotes). For comparison, the same rule pooled over every book with Fanatics in the pool: lead 30+ +30.3% [+21.1, +39.5] on 242 games, lead 20 to 29 +25.2% [+17.2, +32.8] on 338 games; with Fanatics simply left out of the pool: lead 30+ +30.2% on 241 games, lead 20 to 29 +26.2% on 336 games."
MOVES_NOTE = "The line often moves within 45 seconds (it was unchanged only about 45% of the time in the record): check the line and price on your screen."
BASIS = "price 45 seconds after the trigger, this season's saved quotes"

# group -> (label, games, return %, 90% low, 90% high, forward-test minimum games, plan size shown (display only))
# men's: data_2026-12-30_rebuild_ncaab_blowout_45s.txt; women's: data_2026-12-30_rebuild_wncaab_blowout.txt
RECORDS: dict[str, dict[str, Any]] = {
    "men_fanatics_30": {"label": "Men's, Fanatics, lead 30+", "games": 122, "ret": 17.1, "lo": 2.4, "hi": 30.8, "min_games": 40, "plan": "Plan size shown on Ask: $50."},
    "men_fanatics_20_29": {"label": "Men's, Fanatics, lead 20 to 29", "games": 151, "ret": 11.4, "lo": -0.9, "hi": 23.8, "min_games": 60, "plan": None},
    "men_other_30": {"label": "Men's, not at Fanatics (Fanatics does not fit; highest qualifying line at another book), lead 30+", "games": 239, "ret": 27.5, "lo": 18.1, "hi": 36.6, "min_games": 60, "plan": "Plan size shown on Ask: $50."},
    "men_other_20_29": {"label": "Men's, not at Fanatics (Fanatics does not fit; highest qualifying line at another book), lead 20 to 29", "games": 322, "ret": 28.9, "lo": 21.0, "hi": 37.2, "min_games": 100, "plan": "Plan size shown on Ask: $25."},
    "women_30": {"label": "Women's, any sportsbook, lead 30+", "games": 118, "ret": 46.5, "lo": 35.3, "hi": 58.2, "min_games": 40, "plan": "Plan size shown on Ask: $25."},
    "women_20_29": {"label": "Women's, any sportsbook, lead 20 to 29", "games": 75, "ret": 11.4, "lo": -5.8, "hi": 28.9, "min_games": 60, "plan": None},
}
RULES = (
    {"rule_id": "blowout_under_men", "name": "Men's blowout under", "sport": "ncaab", "league": "ncaamb",
     "text": "Second half, lead 20+, 3:00 to 6:00 left, a total at least 4.2 points a minute above the score, quote under 60 s old, under at -125 or better. Fanatics first."},
    {"rule_id": "blowout_under_women", "name": "Women's blowout under", "sport": "wncaab", "league": "ncaaw",
     "text": "Fourth quarter, lead 20+, 2:00 to 6:00 left, a total at least 3.8 points a minute above the score, quote under 60 s old, under at -125 or better, any sportsbook."},
)
REASON_TEXT = {
    "forward_test_not_passed": "Place needs the rule's registered forward test to pass first; it is still running, so no rule bet is a Place this bet yet.",
    "forward_test_stopped": "The rule's forward test hit its stop rule (return at or below -20% over its first 30 games); it waits for Amyn's decision.",
}


def rules_enabled(root: Path | str | None = None) -> bool:
    if str(os.environ.get(ENV_FLAG) or "").strip().lower() in _ON:
        return True
    if root is not None:
        try:
            f = json.loads((Path(root) / SUBDIR / SWITCH_FILE).read_text(encoding="utf-8"))
            return bool(isinstance(f, dict) and f.get("on"))
        except (OSError, ValueError):
            return False
    return False


def _slug(value: Any) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(value or "").lower()).strip("_")


def _read(path: Path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def forward_status(root: Path | str) -> dict[str, dict[str, Any]]:
    """Per record group: {"state": running|passed|stopped, "games": n}. Absent file or group = running with an unknown count."""
    doc = _read(Path(root) / SUBDIR / STATUS_FILE).get("records") or {}
    out = {}
    for group, rec in RECORDS.items():
        s = doc.get(group) if isinstance(doc.get(group), dict) else {}
        state = str(s.get("state") or "running").lower()
        out[group] = {"state": state if state in ("running", "passed", "stopped") else "running", "games": s.get("games"), "min_games": rec["min_games"]}
    return out


def _fmt_clock(left_s: float) -> str:
    return f"{int(left_s // 60)}:{int(left_s % 60):02d}"


def sport_reason(g: Mapping[str, Any], *, line: float | None, periods: int, lead: int, leader: str | None) -> dict[str, Any]:
    """Why the game should slow down, from the box record only. Facts carry their source; what the feed lacks goes to `missing`."""
    per = float(g.get("plen") or (600 if periods == 4 else 1200))
    p = int(g.get("period") or periods)
    left = float(g.get("clock_seconds") or 0)
    pts = int(g.get("home_pts") or 0) + int(g.get("away_pts") or 0)
    elapsed_min = ((p - 1) * per + (per - left)) / 60.0
    left_min = left / 60.0
    facts: list[dict[str, Any]] = []
    parts: list[str] = []
    missing = ["substitutions (whether the bench is in): not in our feed", "scoring pace over the last few minutes: our feed keeps whole-game totals only"]
    if leader:
        parts.append(f"{leader} lead by {lead} with {_fmt_clock(left)} left.")
    if elapsed_min >= 5 and pts:
        pace = pts / elapsed_min
        facts.append({"fact": "points_per_minute_so_far", "value": round(pace, 2), "source": "live box score"})
        if line is not None and left_min > 0:
            need = (float(line) - pts) / left_min
            facts.append({"fact": "points_per_minute_the_line_needs", "value": round(need, 2), "source": "book line and live box score"})
            parts.append(f"The game has scored {pace:.1f} points a minute; the line needs {need:.1f} a minute from here, {need / pace:.1f} times that pace, for the over to win. The under wins if scoring does not speed up.")
    poss = g.get("possessions")
    if poss and elapsed_min >= 5:
        facts.append({"fact": "possessions_per_40_minutes", "value": round(float(poss) / elapsed_min * 40, 1), "source": "live box score"})
    hb, ab = g.get("home_box") or {}, g.get("away_box") or {}
    fta, fga = float(hb.get("fta") or 0) + float(ab.get("fta") or 0), float(hb.get("fga") or 0) + float(ab.get("fga") or 0)
    if fga >= 40:
        facts.append({"fact": "free_throw_attempts_per_shot", "value": round(fta / fga, 2), "source": "live box score"})
    half = "quarter" if periods == 4 else "half"
    hf, af = int(g.get("home_fouls_half") or 0), int(g.get("away_fouls_half") or 0)
    bonus = int(g.get("bonus_teams") or 0)
    facts.append({"fact": "team_fouls_this_" + half, "value": [hf, af], "source": "live box score"})
    facts.append({"fact": "teams_in_the_bonus", "value": bonus, "source": "live box score"})
    if bonus:
        parts.append(f"{bonus} team(s) are in the bonus this {half}, so fouls turn into free throws that add points and stop the clock: a risk to the under.")
    else:
        parts.append(f"Team fouls this {half}: {hf} and {af}; neither is in the bonus, so fouling is not yet adding free throws.")
    general = ("General reasoning, not a measurement in this game: with a lead this size the leader usually empties the bench and runs the clock, and the trailing team stops "
               "forcing the pace, which tends to slow scoring while the book's total still carries the pace the game had earlier.")
    return {"text": " ".join(parts), "facts": facts, "missing": missing, "general": general}


def _group(rule_id: str, lead: int, fanatics: bool) -> str:
    strong = lead >= BO.STRONG_LEAD
    if rule_id == "blowout_under_women":
        return "women_30" if strong else "women_20_29"
    return ("men_fanatics_" if fanatics else "men_other_") + ("30" if strong else "20_29")


_GROUP_KEY = {"men_fanatics_30": ("men", "fanatics", "30+"), "men_fanatics_20_29": ("men", "fanatics", "20-29"), "men_other_30": ("men", "other", "30+"), "men_other_20_29": ("men", "other", "20-29"),
              "women_30": ("women", "other", "30+"), "women_20_29": ("women", "other", "20-29")}


def _rec(group: str) -> tuple[dict[str, Any], dict | None]:
    """The group's figures: the record file's row when it has a gradable one (the same file the Ask card reads), else the table above. Returns (figures, file row or None)."""
    base = RECORDS[group]
    try:
        from syndicate.features.scenario import blowout_records as BR
        row = BR.find(*_GROUP_KEY[group])
        n = BR.numbers(row)
    except Exception:  # noqa: BLE001 -- a record must never break the funnel
        row, n = None, None
    if not n:
        return base, None
    plan = BR.plan_text(row, "30+" if group.endswith("30") else "20 to 29")
    return {**base, "games": n["games"], "ret": n["ret"], "lo": n["lo"], "hi": n["hi"], "plan": (plan.replace("Plan size for", "Plan size shown on Ask for") if plan else None)}, row


_PAUSE_KEY = {"blowout_under_women": "blowout_under_w", "blowout_under_men": "blowout_under"}


def _paused_note(rule_id: str) -> str:
    """The record file's own `paused_rules` note for this rule ("Paused: tracking on paper."), or "". Read with the alerts' reader; any failure means not paused."""
    try:
        from syndicate.features.scenario import blowout_records as BR
        return BR.paused_note(_PAUSE_KEY.get(rule_id, ""))
    except Exception:  # noqa: BLE001 -- a note must never break the funnel
        return ""


def _record(group: str) -> dict[str, Any]:
    r, row = _rec(group)
    out = {"group": group, "label": r["label"], "basis": BASIS if row is None else f"{row.get('delay')}; {row.get('window')}", "games": r["games"], "return_pct": r["ret"], "low_90": r["lo"], "high_90": r["hi"]}
    if row is not None:
        out["status"] = row.get("status")
    if group.startswith("women"):
        out["note"] = DEVELOPMENT_NOTE
    if group.startswith("men_other"):
        out["note"] = POOLED_NOTE
    return out


def _needs(group: str, stage: str, status: Mapping[str, Any], conditions_on: bool) -> dict[str, list[dict[str, Any]]]:
    r, _row = _rec(group)
    st = status[group]
    opp = [
        {"need": "every_rule_condition_on_now", "status": "met" if conditions_on else "unmet"},
        {"need": "record_low_bound_above_zero", "status": "met" if r["lo"] > 0 else "unmet", "low_90": r["lo"], "games": r["games"]},
    ]
    place = [
        {"need": "opportunity", "status": "met" if stage in ("opportunity", "place") else "unmet"},
        {"need": "forward_test_passed", "status": "met" if st["state"] == "passed" else "unmet", "state": st["state"], "games": st["games"], "min_games": r["min_games"]},
        {"need": "no_stop_rule", "status": "unmet" if st["state"] == "stopped" else "met"},
    ]
    return {"opportunity": opp, "place": place}


def row_for(rule: Mapping[str, Any], game: Mapping[str, Any], box_game: Mapping[str, Any], now: float, status: Mapping[str, Any], date: str) -> dict[str, Any] | None:
    """One rule row for a live slate row (`slate.build`) or None. `game` is the slate row (id, flag, quote, scores, clock); `box_game` the live box record."""
    fl = game.get("flag")
    if not fl:
        return None
    sa = game.get("score_age_s")
    if sa is None or sa > MAX_SCORE_AGE_S:
        return None
    periods = 4 if rule["league"] == "ncaaw" else 2
    hp, ap = int(game.get("home_pts") or 0), int(game.get("away_pts") or 0)
    lead = abs(hp - ap)
    leader = game.get("home") if hp > ap else game.get("away")
    state = fl.get("state")
    rid = rule["rule_id"]
    bet = None
    fanatics = False
    stage, watch_kind, group, conditions_on = "watch", None, None, False
    q = game.get("quote") or {}
    if rid == "blowout_under_women":
        if state in ("qualifies", "weaker") and fl.get("line") is not None:
            bet = {"book": fl.get("book"), "line": fl["line"], "under": fl.get("under"), "line_age_s": fl.get("age_s"), "seen_age_s": fl.get("seen_age_s")}
            conditions_on, group = True, _group(rid, lead, False)
        elif state == "no_book":
            watch_kind = "line_or_price_fails"
        elif state == "close":
            watch_kind = "getting_close"
        else:
            return None
    else:
        if state in ("qualifies", "weaker") and q.get("line") is not None and q.get("fanatics"):
            bet = {"book": "Fanatics", "line": q["line"], "under": q.get("under"), "line_age_s": q.get("age_s")}
            fanatics, conditions_on = True, True
            group = _group(rid, lead, True)
        elif state == "fails_fanatics" and fl.get("alt"):
            alt = fl["alt"]
            bet = {"book": alt["book"], "line": alt["line"], "under": alt["under"], "outlier": bool(alt.get("outlier")), "line_age_s": alt.get("age_s"), "seen_age_s": alt.get("seen_age_s")}
            conditions_on, group = True, _group(rid, lead, False)
        elif state == "fails_fanatics":
            watch_kind = "line_or_price_fails"
        elif state == "close":
            watch_kind = "getting_close"
        else:
            return None
    pts = hp + ap
    left = float((box_game or {}).get("clock_seconds") or 0)
    if bet and left > 0:
        mins = left / 60.0
        bet["gap_per_min"] = round((float(bet["line"]) - pts) / mins, 2)
        bet["need_per_min"] = BO.W_RATE_MIN if rid == "blowout_under_women" else BO.RATE_MIN
    if bet is not None:
        age = bet.get("line_age_s")
        bet["quote_time"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - float(age))) if age is not None else None
        bet["quote_age_known"] = age is not None
    record = _record(group) if group else None
    if conditions_on and group and bet is not None and bet["line_age_s"] is None:
        conditions_on, watch_kind = False, "quote_age_missing"   # the under-60-seconds condition cannot be shown, so it is not met: Watch only
    if conditions_on and group:
        if _rec(group)[0]["lo"] > 0:
            stage = "opportunity"
            watch_kind = None
        else:
            watch_kind = "unproven_record"
        if stage == "opportunity" and status[group]["state"] == "passed":
            stage = "place"
    paused = _paused_note(rid)
    if paused and stage in ("opportunity", "place"):
        stage, watch_kind = "watch", "paused"          # a paused rule is held at Watch whatever its record says; this can only lower a stage
    needs = _needs(group, stage, status, conditions_on) if group else None
    why_not_place = None
    if stage != "place":
        why_not_place = "forward_test_stopped" if (group and status[group]["state"] == "stopped") else "forward_test_not_passed"
    # No game, no reason if the box record is missing.
    reason = sport_reason(box_game or {}, line=(bet or {}).get("line"), periods=periods, lead=lead, leader=leader) if box_game else None
    check = "Check that your own screen shows the same line and price before you act. Display only: this file never places or sizes a bet."
    if fl.get("still_s"):
        check = f"The game clock has not moved for {fl['still_s']} s (a stoppage or a slow feed). " + check
    label = None if not bet else f"Under {float(bet['line']):g} at {int(bet['under']):+d} at {bet['book']}"
    game_key = f"{rule['sport']}|{date}|{_slug(game.get('away'))}@{_slug(game.get('home'))}"
    # The bet this rule is about: the full-game total, under. Two rules on the same bet share one bet_key; a spread on the same game would not.
    market, segment, side, player = "totals", "full", "under", None
    bet_key = f"{game_key}|{market}|{segment}|{side}|{player or ''}"
    return {
        "game_key": game_key, "bet_key": bet_key, "market": market, "segment": segment, "side": side, "player": player, "box_game_id": str(game.get("id")), "rule_id": rid, "sport": rule["sport"], "league": rule["league"],
        "stage": stage, "watch_kind": watch_kind, "state": state, "label": label, **({"paused_note": paused} if paused else {}),
        "away": game.get("away"), "home": game.get("home"), "away_pts": ap, "home_pts": hp, "clock": game.get("clock"), "lead": lead, "left_s": left,
        "bet": bet, "record": record, "evidence": "past_record", "sport_reason": reason, "needs": needs,
        "why_not_place": why_not_place, "plan_size_display_only": _rec(group)[0]["plan"] if group and stage != "watch" else None,
        "headline": (fl.get("title") or ""), "check": check, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
    }


def build(root: Path | str, now: float | None = None) -> dict[str, Any]:
    """The whole `rules.json` document for this moment, from the live box and lines files under `<root>/scenario/`. Pure reads."""
    now = time.time() if now is None else now
    status = forward_status(root)
    today = SL._central_day(now)                 # the SLATE day is Central, never UTC (UTC turns over at 6 PM CT)
    prior = {}
    for r in (_read(Path(root) / SUBDIR / FILENAME).get("rows") or []):
        if isinstance(r, dict) and str(r.get("game_key") or "").count("|") == 2:
            sp, d0, m0 = str(r["game_key"]).split("|")
            prior[(sp, m0)] = d0
    rows: list[dict[str, Any]] = []
    checked = 0
    for rule in RULES:
        cfg = SL.SLATES[rule["league"]]
        box = SL._load(root, cfg["box"])
        for g in SL.build(rule["league"], root, now).get("games") or []:
            if g.get("status") != "live":
                continue
            checked += 1
            # A game belongs to the Central day it started on, so a game still live after midnight keeps its key. No start on the
            # feed: the day the last file already gave this matchup, else today.
            date = (SL._central_day(g.get("start")) or prior.get((rule["sport"], f"{_slug(g.get('away'))}@{_slug(g.get('home'))}")) or today)
            row = row_for(rule, g, (box.get("games") or {}).get(str(g["id"])) or {}, now, status, date)
            if row:
                rows.append(row)
    prev = {(r.get("rule_id"), r.get("game_key")): r for r in (_read(Path(root) / SUBDIR / FILENAME).get("rows") or []) if isinstance(r, dict)}
    iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
    for r in rows:
        if not r.get("bet"):
            continue
        r["line_moves_note"] = MOVES_NOTE
        old = prev.get((r["rule_id"], r["game_key"])) or {}
        first = old.get("first_qualified_at") if old.get("bet") else None
        try:
            fresh_prev = first and now - calendar.timegm(time.strptime(old.get("updated_at"), "%Y-%m-%dT%H:%M:%SZ")) <= 3 * STALE_AFTER_S
        except (TypeError, ValueError):
            fresh_prev = False
        r["first_qualified_at"] = first if fresh_prev else iso(now)
        r["qualified_for_s"] = int(max(0, now - calendar.timegm(time.strptime(r["first_qualified_at"], "%Y-%m-%dT%H:%M:%SZ"))))
    order = {"place": 0, "opportunity": 1, "watch": 2}
    rows.sort(key=lambda r: (order[r["stage"]], r["left_s"]))
    counts = {s: sum(1 for r in rows if r["stage"] == s) for s in ("watch", "opportunity", "place")}
    stopped = any(v["state"] == "stopped" for v in status.values())
    code = "forward_test_stopped" if stopped else "forward_test_not_passed"
    return {
        "schema": SCHEMA, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "stale_after_s": STALE_AFTER_S, "stages": ["watch", "opportunity", "place"],
        "counts": {**counts, "games_checked": checked},
        "place_empty_because": None if counts["place"] else {"code": code, "text": REASON_TEXT[code]},
        "rules": [{"rule_id": r["rule_id"], "name": r["name"], "sport": r["sport"], "text": r["text"], "evidence": "past_record",
                   "forward_test": {g: status[g] for g in RECORDS if g.startswith("women" if "women" in r["rule_id"] else "men")}} for r in RULES],
        "rows": rows,
    }


def write(root: Path | str, doc: Mapping[str, Any]) -> Path:
    path = Path(root) / SUBDIR / FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, sort_keys=True, separators=(",", ":"), default=str)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path
