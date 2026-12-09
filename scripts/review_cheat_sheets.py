"""The cheat sheets' daily review (lane `cheat-sheets`, user 2026-10-15: "consider any kind of monitoring/optimizations
that should happen via a daily skill run based on section trends").

Runs right after the reconcile (Windows task `SyndicateCheatSheetsReconcile`, 7:45 AM CT) and writes
`<data root>/cheatsheets/reviews/<date>.md|.json` plus `latest.md|.json`. The daily Claude task
`cheat-sheet-review` only READS `latest.md` and reports it. Nothing here changes a sheet, a threshold or a section.

  HEALTH   is the pipeline doing its job: the record is fresh; yesterday's sheets were reconciled; how much of each
           sheet the grader settled; whether the actual-stat tap still sees its targets; why bets went unsettled
           (a rise in "not in the box score" is a NAME-MATCHING gap, e.g. a nickname); faces and positions.
  TRENDS   each featured section's season and last-7-day record, and slices of its bets by price band, EV band and
           sport -- the slices are what turn "this section is losing" into a specific threshold to look at.

A trend is FLAGGED only with 30+ bets AND a z of 2+ on ROI (z = ROI / its standard error, from the win rate and the
average payout). Below that it is printed as a reading, never a flag: a day or a week of results is mostly noise.

FLAGS JUDGE THE RULES IN FORCE (2026-12-03, todo #862): a flag is computed on bets since `FLAG_FROM` (11-13: section
rules v2 and the picks' +250 cap, the same era as the scorecard's pre-registered decision cells), and never on a
section the rules in force no longer feature (`cs.RETIRED_SECTIONS`: marked "(retired MM-DD)", listed last, a reading).
The season line stays, as a reading. Measured 2026-12-03: 8 of 9 flags sat on retired sections, and the 9th (Price
plays at +200 or longer, 36-154) on prices the cap has excluded since 11-13 (since then 13-33 over 46, within noise).

  AGAINST THE PRICE (2026-11-13, lane cheat-sheet-section-optimization): W-L alone cannot say whether a section's
           SELECTION beats the price, and its close is no help when the close is the same consensus fair the section
           was selected on (Value read +2.8% at the close while its bets hit 4 pts BELOW that fair). So each section
           also gets: its excess over the fair it was shown with (hits minus `p_market`, in points), and its lift over
           MATCHED NON-MEMBERS -- graded rows of the same sheets the section did not feature, same sport, side, price
           band and fair method. Both carry a 95% interval from a bootstrap over GAMES (same-game props move
           together), and a section is called beating / trailing the price only when that interval excludes 0.
A flag is a PROPOSAL for a person to weigh: tighten that section's own entry rule, re-order sections, re-label. It
never removes a sport, a market or a market family -- accuracy ranks and stakes, it never hides (2026-10-05).

    python scripts/review_cheat_sheets.py --data-root ~/syndicate-prod/data
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared import cheat_sheet_record as csr  # noqa: E402
from syndicate.features.shared import cheat_sheets as cs  # noqa: E402
from syndicate.features.shared import play_cards as pc  # noqa: E402

MIN_BETS = 30          # below this a record is a reading, never a flag
FLAG_Z = 2.0           # |ROI / SE| needed to flag
STALE_HOURS = 26       # the record should be rebuilt every morning
MIN_GRADED_SHARE = 0.8
# SOCCER'S "NOT IN THE BOX SCORE" IS A BASE RATE, NOT A FAULT (2026-12-09, lane cheat-sheets). Soccer books price props
# for whole squads and ESPN's box lists the matchday roster only, so a player who is not in the squad has no stat line.
# Measured on the fleet's reconciled sheets 11-13..12-08: soccer p50 6.0% of props, p90 11.7%, max 13.9%; the >= 3 count
# fired on 16 of 19 soccer days, and every other sport sat at 0% on every day (NBA 25, NHL 24, NFL 13, NCAAF 14 days).
# On 12-05..12-07, 22 of 25 such soccer players were absent from a full matchday roster (real non-squad), 2 were spelling
# misses. So soccer warns only above its own p90; the other sports keep the >= 3 count.
NOT_IN_BOX_MIN = 3
NOT_IN_BOX_SHARE = {"soccer": 0.12}
RECENT_DAYS = 7
LABELS = dict(csr.FEATURED)
BOOT_RESAMPLES = 1000
BOOT_SEED = 20261113
MIN_CONTROLS = 10      # a member needs this many matched non-members in its stratum to count toward the lift
FLAG_FROM = "2026-11-13"   # flags judge bets from here on (= `cheat_sheet_scorecard.CLOSE_POOLED_FROM`, pinned by a test)


def central_today() -> str:
    return pc.central(datetime.now(timezone.utc)).date().isoformat()


def roi_z(w: int, l: int, units: float) -> float | None:
    """ROI over its standard error. Each bet returns +payout or -1; the variance comes from the win rate and the
    average payout of the wins (a flat-stake approximation, fine for a guard)."""
    n = w + l
    if n < 2 or w == 0 or l == 0:
        return None
    p = w / n
    avg_win = (units + l) / w                       # mean payout of a winning bet
    var = p * (1 - p) * (avg_win + 1) ** 2
    se = math.sqrt(var / n)
    return round((units / n) / se, 2) if se else None


def verdict(t: Mapping[str, Any]) -> str:
    n = t.get("n", 0)
    if n < MIN_BETS:
        return f"reading only ({n} bets, flags need {MIN_BETS})"
    z = roi_z(t.get("w", 0), t.get("l", 0), t.get("units", 0.0))
    if z is None:
        return "reading only (no spread to test)"
    if z <= -FLAG_Z:
        return f"FLAG: losing beyond noise (z {z})"
    if z >= FLAG_Z:
        return f"FLAG: winning beyond noise (z {z}) -- keep, do not size up on results alone"
    return f"within noise (z {z})"


def reading(t: Mapping[str, Any]) -> str:
    """The same call as `verdict`, never a flag: for a record outside what the flags judge."""
    return verdict(t).removeprefix("FLAG: ")


def _md(day: str) -> str:
    return day[5:]


def _band(value: float | None, edges: Iterable[tuple[float, str]], default: str) -> str:
    if value is None:
        return "unknown"
    for edge, label in edges:
        if value < edge:
            return label
    return default


def price_band(price: Any) -> str:
    try:
        p = float(price)
    except (TypeError, ValueError):
        return "unknown"
    return _band(p, ((-200, "big favourite (-200 or shorter)"), (-120, "favourite (-199..-121)"),
                     (101, "near even (-120..+100)"), (200, "dog (+101..+199)")), "long dog (+200 or longer)")


def ev_band(ev: Any) -> str:
    try:
        e = float(ev)
    except (TypeError, ValueError):
        return "no fair line"
    return _band(e, ((0, "EV < 0"), (2, "EV 0-2%"), (5, "EV 2-5%"), (10, "EV 5-10%")), "EV 10%+")


def featured_bets(sheet: Mapping[str, Any], reconciled: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every featured bet of one sheet with its section, sport, price, EV and graded result (per-bet, for slices)."""
    rows = list(sheet.get("rows") or [])
    props = reconciled.get("props") or {}
    rules = cs.sheet_rules(sheet)
    secs = cs.sections(rows, rules=rules)
    out = []
    pick_results = reconciled.get("picks") or {}
    for pk in sheet.get("picks") or []:                         # the Syndicate picks: the board's suggested opps
        res = cs.result_for(pk.get("price"), pick_results.get(cs.pick_result_key(pk)))
        if res is not None and res.get("y") in (0.0, 1.0):
            section = "price_plays" if (pk.get("label") or cs.pick_label(pk)) == cs.PRICE_PLAY_LABEL else "picks"
            out.append({"section": section, "sport": sheet.get("sport"), "date": sheet.get("date"), "price": pk.get("price"),
                        "ev": pk.get("ev_pct"), "y": res["y"], "units": res["units"] or 0.0,
                        "p_market": pk.get("p_market"), "event_id": pk.get("event_id"), "rules": rules})
    for key, _label in csr.FEATURED:
        if key in ("lines_value", "picks", "price_plays"):
            continue
        for i in secs.get(key) or []:
            r = rows[i]
            check = r.get("check") or {}
            res = cs.result_for(check.get("price"), props.get(cs.prop_result_key(r)))
            if res is None or res.get("y") not in (0.0, 1.0):
                continue
            out.append({"section": key, "sport": sheet.get("sport"), "date": sheet.get("date"), "price": check.get("price"),
                        "ev": check.get("ev_market"), "y": res["y"], "units": res["units"] or 0.0,
                        "p_market": check.get("p_market"), "event_id": r.get("event_id"), "rules": rules})
    return out


def sheet_population(sheet: Mapping[str, Any], reconciled: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Every graded PRIMARY featurable row of one sheet -- the pool a section chose from -- with its stratum and the
    sections that featured it, under the rules the sheet was built with."""
    rows = list(sheet.get("rows") or [])
    props = reconciled.get("props") or {}
    rules = cs.sheet_rules(sheet)
    member: dict[int, set[str]] = defaultdict(set)
    for key, ids in cs.sections(rows, rules=rules).items():
        if key in LABELS:
            for i in ids:
                member[i].add(key)
    out = []
    for i in sorted(cs.primary_lines(rows, rules=rules)):
        r, check = rows[i], rows[i].get("check") or {}
        p = check.get("p_market")
        res = cs.result_for(check.get("price"), props.get(cs.prop_result_key(r)))
        if res is None or res.get("y") not in (0.0, 1.0) or not isinstance(p, (int, float)):
            continue
        side = "over" if str(r.get("side") or "").lower() in ("over", "yes") else "under"
        stratum = (sheet.get("sport"), side, price_band(check.get("price")), check.get("verdict") == "one_sided_fair")
        out.append({"stratum": stratum, "event_id": r.get("event_id"), "ex": res["y"] - float(p),
                    "sections": member.get(i, set())})
    return out


def _boot_ci(groups: list[list[float]], *, seed: int = BOOT_SEED,
             resamples: int = BOOT_RESAMPLES) -> tuple[float, float] | None:
    """95% interval of the mean, resampling whole GAMES (each inner list is one game's values)."""
    import random

    groups = [g for g in groups if g]
    if len(groups) < 2:
        return None
    rng = random.Random(seed)
    sums = [(sum(g), len(g)) for g in groups]
    means = []
    for _ in range(resamples):
        total = count = 0
        for _g in range(len(sums)):
            t, c = sums[rng.randrange(len(sums))]
            total += t
            count += c
        means.append(total / count)
    means.sort()
    return means[int(0.025 * resamples)], means[int(0.975 * resamples) - 1]


def _by_game(items: Iterable[tuple[Any, float]]) -> list[list[float]]:
    games: dict[Any, list[float]] = defaultdict(list)
    for game, value in items:
        games[game].append(value)
    return list(games.values())


def _reading(values: list[tuple[Any, float]]) -> dict[str, Any] | None:
    if not values:
        return None
    mean = sum(v for _g, v in values) / len(values)
    ci = _boot_ci(_by_game(values))
    out: dict[str, Any] = {"pts": round(100 * mean, 1), "n": len(values), "games": len({g for g, _v in values})}
    if ci:
        out["ci"] = [round(100 * ci[0], 1), round(100 * ci[1], 1)]
        out["call"] = "beats" if ci[0] > 0 else "trails" if ci[1] < 0 else "not separable from"
    return out


def against_the_price(bets: list[dict[str, Any]], population: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per section: excess over the fair it was shown with, and lift over matched non-members (both in points)."""
    out: dict[str, dict[str, Any]] = {}
    by_section: dict[str, list[dict]] = defaultdict(list)
    for b in bets:
        if isinstance(b.get("p_market"), (int, float)):
            by_section[b["section"]].append(b)
    strata: dict[Any, list[dict]] = defaultdict(list)
    for r in population:
        strata[r["stratum"]].append(r)
    for key, rows in by_section.items():
        entry = {"excess": _reading([(b.get("event_id"), b["y"] - float(b["p_market"])) for b in rows])}
        lifts = []
        control_mean: dict[Any, float | None] = {}
        for r in population:
            if key not in r["sections"]:
                continue
            if r["stratum"] not in control_mean:
                ctrl = [c["ex"] for c in strata[r["stratum"]] if key not in c["sections"]]
                control_mean[r["stratum"]] = sum(ctrl) / len(ctrl) if len(ctrl) >= MIN_CONTROLS else None
            mean = control_mean[r["stratum"]]
            if mean is not None:
                lifts.append((r["event_id"], r["ex"] - mean))
        entry["lift"] = _reading(lifts)
        out[key] = entry
    return out


def _tally(bets: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    t = {"w": 0, "l": 0, "units": 0.0}
    for b in bets:
        if b["y"] == 1:
            t["w"] += 1
            t["units"] += b["units"]
        else:
            t["l"] += 1
            t["units"] -= 1.0
    return csr.finish(t)


def load_days(sheets_dir: Path) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    out = []
    for rec_path in sorted(sheets_dir.glob("*/*.reconciled.json")):
        day = rec_path.name[: -len(".reconciled.json")]
        try:
            out.append((json.loads(rec_path.with_name(f"{day}.json").read_text(encoding="utf-8")),
                        json.loads(rec_path.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return out


def health(sheets_dir: Path, days: list[tuple[dict, dict]], record: Mapping[str, Any] | None, *, today: str,
           now: datetime, log_tail: str) -> list[dict[str, Any]]:
    """[{level: ok|warn|fail, check, detail}] -- the pipeline's own state, before any trend is read."""
    checks: list[dict[str, Any]] = []

    def add(level: str, check: str, detail: str) -> None:
        checks.append({"level": level, "check": check, "detail": detail})

    if record is None:
        add("fail", "season record", "record.json is missing")
    else:
        age = (now - datetime.fromisoformat(record["generated_at"])).total_seconds() / 3600
        add("ok" if age <= STALE_HOURS else "fail", "season record", f"rebuilt {age:.1f} h ago")
    yesterday = (datetime.fromisoformat(today) - timedelta(days=1)).date().isoformat()
    published = {p.parent.name: p for p in sheets_dir.glob(f"*/{yesterday}.json")}
    reconciled = {s.get("sport"): (s, r) for s, r in days if s.get("date") == yesterday}
    for sport in sorted(published):
        try:
            sheet = json.loads(published[sport].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            add("fail", f"{sport} {yesterday}", "sheet unreadable")
            continue
        if not (sheet.get("rows") or sheet.get("game_lines")):
            continue
        if sport not in reconciled:
            add("fail", f"{sport} {yesterday} reconcile", "published but not reconciled")
            continue
        c = reconciled[sport][1].get("counts") or {}
        share = c.get("props_graded", 0) / c["props"] if c.get("props") else 1.0
        add("ok" if share >= MIN_GRADED_SHARE else "warn", f"{sport} {yesterday} graded",
            f"{c.get('props_graded', 0)} of {c.get('props', 0)} props ({100 * share:.0f}%)")
        valued = c.get("props_valued", 0)
        if c.get("props_graded") and valued < 0.9 * c["props_graded"] and sport != "soccer":
            add("warn", f"{sport} {yesterday} actual stats", f"values on {valued} of {c['props_graded']} graded props -- "
                "a settler may have moved under the tap")
        void = defaultdict(int)
        for reason in (reconciled[sport][1].get("void") or {}).values():
            void[cs.void_label(reason)] += 1
        not_in_box = void.get("Not in the box score", 0)
        share_floor = NOT_IN_BOX_SHARE.get(sport)
        if not_in_box >= NOT_IN_BOX_MIN and (share_floor is None or not_in_box > share_floor * (c.get("props") or 0)):
            # NOT "usually a nickname or spelling" (2026-10-21): on the NCAAF 10-20 sheet all 9 such bets (4 players) were
            # on their team's ESPN roster and absent from the box -- no stat line, so a DNP void cannot be told from a
            # zero. Check the spelling only when a player IS in the box under another name.
            add("warn", f"{sport} {yesterday} not in the box score", f"{void['Not in the box score']} bets 'not in the box "
                "score' -- the player has no stat line (did not play, or played without one); a spelling mismatch is the "
                "rarer cause")
        rows = sheet.get("rows") or []
        faced = sum(1 for r in rows if r.get("headshot_url"))
        if rows and faced < 0.8 * len(rows) and sport != "soccer":
            add("warn", f"{sport} {yesterday} faces", f"{faced} of {len(rows)} rows have a photo")
    if "MISSING" in log_tail:
        add("fail", "actual-stat tap", "the last reconcile logged value hooks MISSING")
    if "pull failed" in log_tail:
        add("fail", "grader pull", "the last reconcile logged a failed pull")
    return checks


def trends(bets: list[dict[str, Any]], *, today: str, flag_from: str = FLAG_FROM) -> dict[str, Any]:
    """Per section: the season (a reading), the record since `flag_from` and its slices (what the flags judge), the
    last 7 days and the record by rules version. A retired section's every call is a reading, and it is listed last."""
    recent_from = (datetime.fromisoformat(today) - timedelta(days=RECENT_DAYS)).date().isoformat()
    by_section: dict[str, list[dict]] = defaultdict(list)
    for b in bets:
        by_section[b["section"]].append(b)
    out = {}
    for key, rows in by_section.items():
        retired = cs.RETIRED_SECTIONS.get(key)
        judge = reading if retired else verdict
        judged = [b for b in rows if b["date"] >= flag_from]
        season = _tally(rows)
        since = _tally(judged)
        recent = _tally([b for b in rows if b["date"] >= recent_from])
        slices = {}
        for name, fn in (("price", lambda b: price_band(b["price"])), ("ev", lambda b: ev_band(b["ev"])),
                         ("sport", lambda b: b["sport"])):
            groups: dict[str, list[dict]] = defaultdict(list)
            for b in judged:
                groups[fn(b)].append(b)
            slices[name] = {g: dict(_tally(v), verdict=judge(_tally(v))) for g, v in sorted(groups.items())}
        # The record under each section-rules version the bets' sheets were built with (todo #862). The season line
        # mixes days built under retired rules, so it cannot say whether the rules in force now are working: measured
        # 2026-11-27, Consistency read season -0.5% while its v3 days were -4.5% and its v4 days -19.9%.
        by_rules: dict[int, list[dict]] = defaultdict(list)
        for b in rows:
            by_rules[int(b.get("rules") or 1)].append(b)
        out[key] = {"label": LABELS.get(key, key), "retired": retired,
                    "season": dict(season, verdict=reading(season)),
                    "since": dict(since, verdict=judge(since), first=flag_from),
                    "last_7_days": dict(recent, verdict=reading(recent)), "slices": slices,
                    "by_rules": {f"v{v}": dict(_tally(b), verdict=reading(_tally(b)), first=min(x["date"] for x in b))
                                 for v, b in sorted(by_rules.items())}}
    return dict(sorted(out.items(), key=lambda kv: kv[1]["retired"] is not None))   # stable: featured first


def price_flags(review: Mapping[str, Any]) -> list[str]:
    """A section still featured whose excess over its fair, or lift over matched non-members, has a 95% interval that
    excludes 0. A retired section's interval is a reading (it is printed under its trend), never a flag."""
    out = []
    for key, p in (review.get("against_price") or {}).items():
        if key in cs.RETIRED_SECTIONS:
            continue
        label = LABELS.get(key, key)
        for name, what in (("excess", "its own fair"), ("lift", "matched non-members")):
            r = p.get(name) or {}
            if r.get("call") in ("beats", "trails") and r.get("n", 0) >= MIN_BETS:
                out.append(f"{label} {r['call']} {what}: {r['pts']:+.1f} pts [{r['ci'][0]:+.1f}, {r['ci'][1]:+.1f}] "
                           f"over {r['n']} bets / {r['games']} games")
    return out


def render(review: Mapping[str, Any]) -> str:
    def rec(t: Mapping[str, Any]) -> str:
        roi = "–" if t.get("roi_pct") is None else f"{t['roi_pct']:+.1f}%"
        return f"{t['w']}-{t['l']} ({t['n']} bets) {t['units']:+.2f}u ROI {roi}"

    lines = [f"# Cheat-sheet review {review['date']} (scope: {review['scope']}, generated {review['generated_ct']})", "",
             "## Health", ""]
    for c in review["health"]:
        lines.append(f"- [{c['level'].upper()}] {c['check']}: {c['detail']}")
    lines += ["", "## Section trends", ""]
    if not review["trends"]:
        lines.append("- no graded featured bets in this scope yet")
    def price_text(r: Mapping[str, Any] | None) -> str:
        if not r:
            return "–"
        ci = f" [{r['ci'][0]:+.1f}, {r['ci'][1]:+.1f}]" if r.get("ci") else ""
        return f"{r['pts']:+.1f} pts{ci} ({r['n']} bets, {r['games']} games)"

    since = _md(review.get("flag_from") or FLAG_FROM)
    if review["trends"]:
        lines.append(f"Flags judge each section the rules in force still feature, on its bets since {since}; the season "
                     f"line is a reading.")
        lines.append("")
    shown_retired = False
    for key, t in review["trends"].items():
        if t.get("retired") and not shown_retired:
            lines += ["", "Retired sections (the rules in force no longer feature them: a reading, never a flag):", ""]
            shown_retired = True
        tag = f" (retired {_md(t['retired'])})" if t.get("retired") else ""
        s = t.get("since") or {}
        lines.append(f"- **{t['label']}**{tag} since {since} {rec(s)} -- {s.get('verdict')}; season {rec(t['season'])} "
                     f"-- {t['season']['verdict']}; last {RECENT_DAYS} days {rec(t['last_7_days'])}")
        if len(t.get("by_rules") or {}) > 1:
            lines.append("  - by section rules: " + "; ".join(f"{v} (from {r['first']}) {rec(r)}"
                                                              for v, r in t["by_rules"].items()))
        p = (review.get("against_price") or {}).get(key)
        if p:
            lines.append(f"  - against the price since {since}: vs its fair {price_text(p.get('excess'))}; "
                         f"vs matched non-members {price_text(p.get('lift'))}")
        for name, groups in t["slices"].items():
            flagged = [f"{g}: {rec(v)} -- {v['verdict']}" for g, v in groups.items() if v["verdict"].startswith("FLAG")]
            for f in flagged:
                lines.append(f"  - {name} slice since {since} {f}")
    lines += ["", "## Flags", ""]
    flags = review["flags"]
    lines += [f"- {f}" for f in flags] if flags else [f"- none: nothing featured is beyond noise since {since} (30+ bets "
                                                      f"and |z| >= 2 needed)"]
    against = review.get("price_flags") or []
    lines += ["", "## Against the price (95% intervals by game)", ""]
    lines += [f"- {f}" for f in against] if against else [f"- no featured section's interval excludes 0 since {since}: none "
                                                          f"is shown to beat or trail the price"]
    lines += ["", "A flag is a proposal for a person: tighten that section's own entry rule, re-order, or re-label. "
              "Never remove a sport, a market or a market family."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT"))
    ap.add_argument("--log", default=None, help="the reconcile log to scan (default <data root>/../logs/cheat_sheets_reconcile.log)")
    ap.add_argument("--mirror", default=None, help="also write latest.md / latest.json here (the daily Claude task reads "
                                                   "this copy with the Read tool alone, so it needs no shell command)")
    args = ap.parse_args(argv)
    if not args.data_root:
        print("REFUSING: no --data-root", flush=True)
        return 2
    root = Path(os.path.expanduser(args.data_root))
    sheets_dir = root / "cheatsheets"
    now = datetime.now(timezone.utc)
    today = central_today()
    try:
        record = json.loads((sheets_dir / "record.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = None
    log_path = Path(args.log) if args.log else root.parent / "logs" / "cheat_sheets_reconcile.log"
    try:
        text = log_path.read_text(encoding="utf-8", errors="replace")
        log_tail = text[text.rfind("RECONCILE_RUN"):] if "RECONCILE_RUN" in text else ""   # the LAST run only
    except OSError:
        log_tail = ""
    days = load_days(sheets_dir)
    official = [(s, r) for s, r in days if str(s.get("date")) >= pc.OFFICIAL_START]
    scope = "official" if official else "beta"
    bets = [b for s, r in (official or days) for b in featured_bets(s, r)]
    # Against the price judges the same era as the flags: the bets, and the pool they were chosen from, since FLAG_FROM.
    population = [p for s, r in (official or days) if str(s.get("date")) >= FLAG_FROM for p in sheet_population(s, r)]
    review = {"date": today, "scope": scope, "generated_at": now.isoformat(timespec="seconds"),
              "generated_ct": pc.central(now).strftime("%b %d %I:%M %p CT"), "flag_from": FLAG_FROM,
              "health": health(sheets_dir, days, record, today=today, now=now, log_tail=log_tail),
              "trends": trends(bets, today=today),
              "against_price": against_the_price([b for b in bets if b["date"] >= FLAG_FROM], population)}
    flags = [f"{t['label']}: since {_md(FLAG_FROM)} {t['since']['verdict']}" for t in review["trends"].values()
             if t["since"]["verdict"].startswith("FLAG")]
    flags += [f"{t['label']} / {name} {g}: {v['verdict']}" for t in review["trends"].values()
              for name, groups in t["slices"].items() for g, v in groups.items() if v["verdict"].startswith("FLAG")]
    review["flags"] = flags
    review["price_flags"] = price_flags(review)
    out_dir = sheets_dir / "reviews"
    out_dir.mkdir(parents=True, exist_ok=True)
    text = render(review)
    for name, body in ((f"{today}.md", text), ("latest.md", text), (f"{today}.json", json.dumps(review, indent=1)),
                       ("latest.json", json.dumps(review, indent=1))):
        (out_dir / name).write_text(body, encoding="utf-8")
    if args.mirror:
        mirror = Path(os.path.expanduser(args.mirror))
        mirror.mkdir(parents=True, exist_ok=True)
        (mirror / "latest.md").write_text(text, encoding="utf-8")
        (mirror / "latest.json").write_text(json.dumps(review, indent=1), encoding="utf-8")
    worst = "fail" if any(c["level"] == "fail" for c in review["health"]) else "warn" if any(c["level"] == "warn" for c in review["health"]) else "ok"
    print(f"REVIEW date={today} scope={scope} health={worst} flags={len(flags)} bets={len(bets)} -> {out_dir / 'latest.md'}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
