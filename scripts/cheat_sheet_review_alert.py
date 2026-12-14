"""Alert-only daily read of the cheat-sheet review (lane `cheat-sheets`, user 2026-12-14: credit-cut table).

Replaces the desktop task `cheat-sheet-review`, which spent a model run each day to read two files. This reads the
same files with no model: `<data root>/cheatsheets/reviews/latest.json` (review_cheat_sheets.py) and
`<data root>/cheatsheets/scorecard/latest.json` (cheat_sheet_scorecard.py), both written by the Windows task
`SyndicateCheatSheetsReconcile` (6:45 AM and 10:50 PM CT).

    python3 scripts/cheat_sheet_review_alert.py [--data-root DIR] [--no-email] [--now ISO]

ALERT-ONLY: an email goes out ONLY when something needs a look (a FAIL or WARN health line, a stale review or
scorecard, a record mismatch, or a FLAG). A healthy day sends nothing. Every run appends one line to
`<data root>/cheatsheets/reviews/alert_trend.jsonl` -- the dashboard panel reads that for the trend -- and writes
`alert_latest.json`. Nothing here changes a sheet, a threshold or a section; a flag is a proposal for a person.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

CT = ZoneInfo("America/Chicago")
SCORECARD_FRESH_AFTER_CT = dt.time(6, 45)   # the morning reconcile starts here; its scorecard lands within minutes


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _parse(stamp: Any) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)


def evaluate(review: dict[str, Any] | None, scorecard: dict[str, Any] | None, now: dt.datetime) -> dict[str, Any]:
    """The day's reading: `fail`, `warn`, `flags` lists plus the trend fields. Pure: no I/O."""
    now_ct = now.astimezone(CT)
    fail: list[str] = []
    warn: list[str] = []
    flags: list[str] = []
    out: dict[str, Any] = {"at": now.isoformat(), "date_ct": now_ct.date().isoformat()}

    if review is None:
        fail.append("review: latest.json missing or unreadable (check SyndicateCheatSheetsReconcile and "
                    "~/syndicate-prod/logs/cheat_sheets_reconcile.log)")
    else:
        out["review_date"] = review.get("date")
        out["scope"] = review.get("scope")
        if str(review.get("date")) != now_ct.date().isoformat():
            fail.append(f"STALE: the cheat-sheet review was last written for {review.get('date')}, not today "
                        f"({now_ct.date().isoformat()})")
        for line in review.get("health") or []:
            level = str(line.get("level") or "").lower()
            text = f"{line.get('check')}: {line.get('detail')}"
            if level == "fail":
                fail.append(text)
            elif level == "warn":
                warn.append(text)
        flags += [str(f) for f in (review.get("flags") or []) + (review.get("price_flags") or [])]
        sections = {}
        for key, sec in (review.get("trends") or {}).items():
            since = (sec or {}).get("since") or {}
            if (since.get("n") or 0) and not (sec or {}).get("retired"):
                sections[key] = {"n": since.get("n"), "units": since.get("units"), "roi_pct": since.get("roi_pct")}
        out["sections_since"] = sections

    if scorecard is None:
        warn.append("scorecard: latest.json missing or unreadable")
    else:
        generated = _parse(scorecard.get("generated_at"))
        floor = dt.datetime.combine(now_ct.date(), SCORECARD_FRESH_AFTER_CT, tzinfo=CT)
        if generated is None or generated.astimezone(CT) < floor:
            when = generated.astimezone(CT).strftime("%b %d %I:%M %p CT") if generated else "never"
            warn.append(f"scorecard STALE: last written {when}")
        check = scorecard.get("record_check") or {}
        out["record_check"] = {"checked": check.get("checked"), "matched": check.get("matched")}
        if check.get("mismatches"):
            fail.append(f"scorecard MISMATCH vs record.json: {check['mismatches'][0]}")
        versions = scorecard.get("versions") or []
        out["rules_versions"] = len(versions)

    out.update(fail=fail, warn=warn, flags=flags)
    out["needs_look"] = bool(fail or warn or flags)
    return out


def _last_trend_flags(path: Path) -> list[str]:
    try:
        last = path.read_text(encoding="utf-8").strip().splitlines()[-1]
        return [str(f) for f in json.loads(last).get("flag_texts") or []]
    except (OSError, IndexError, ValueError):
        return []


def message(reading: dict[str, Any]) -> dict[str, str]:
    lines = [f"Cheat-sheet review for {reading.get('review_date') or reading['date_ct']} "
             f"(scope {reading.get('scope') or '?'}): {len(reading['fail'])} FAIL, {len(reading['warn'])} WARN, "
             f"{len(reading['flags'])} FLAG ({len(reading.get('new_flags', reading['flags']))} new)."]
    lines += [f"FAIL: {t}" for t in reading["fail"]]
    lines += [f"WARN: {t}" for t in reading["warn"]]
    lines += [f"FLAG: {t}" for t in reading["flags"]]
    check = reading.get("record_check") or {}
    if check.get("checked") is not None:
        lines.append(f"Record check: {check.get('matched')} of {check.get('checked')} sport-days equal.")
    lines.append("A flag is a proposal for a person, not a decision. Full text: "
                 "~/syndicate-prod/data/cheatsheets/reviews/latest.md")
    head = reading["fail"][0] if reading["fail"] else (reading["warn"][0] if reading["warn"] else reading["flags"][0])
    return {"kind": "digest", "subject": f"cheat sheets: {head}"[:120], "body": "\n".join(lines)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-root", default=None)
    parser.add_argument("--no-email", action="store_true", help="read and record only; send nothing")
    parser.add_argument("--now", default=None, help="ISO time to treat as now (tests)")
    args = parser.parse_args(argv)

    from scripts import local_production as lp

    home = lp.default_home()
    settings = lp.Settings(home=home)
    root = Path(args.data_root).expanduser() if args.data_root else settings.data_root
    now = _parse(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    reviews = root / "cheatsheets" / "reviews"
    reading = evaluate(_load(reviews / "latest.json"), _load(root / "cheatsheets" / "scorecard" / "latest.json"), now)

    reviews.mkdir(parents=True, exist_ok=True)
    # A flag that stood on the last run is not news: email on FAIL/WARN, or a flag the last run did not carry.
    previous = _last_trend_flags(reviews / "alert_trend.jsonl")
    reading["new_flags"] = [f for f in reading["flags"] if f not in previous]
    reading["needs_look"] = bool(reading["fail"] or reading["warn"] or reading["new_flags"])
    (reviews / "alert_latest.json").write_text(json.dumps(reading, indent=2), encoding="utf-8")
    with (reviews / "alert_trend.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps({k: reading.get(k) for k in ("at", "date_ct", "review_date", "scope", "record_check",
                                                             "sections_since")}
                                | {"flag_texts": reading["flags"], "fail": len(reading["fail"]), "warn": len(reading["warn"]),
                                   "flags": len(reading["flags"])}) + "\n")

    sent: Any = "not needed"
    if reading["needs_look"] and not args.no_email:
        from scripts import alert_mailer

        summary = alert_mailer.deliver(settings, [message(reading)], now)
        sent = {"sent": len(summary.get("sent") or []), "queued": summary.get("queued"),
                "enabled": summary.get("enabled")}
    print(json.dumps({"fail": len(reading["fail"]), "warn": len(reading["warn"]), "flags": len(reading["flags"]),
                      "email": sent}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
