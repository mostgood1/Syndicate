"""Owner Watch: one dashboard panel per owner area (`.syndicate/owners.md`), for the local dashboard hub.

Thread "Tailor ops dashboards for each owner" (2026-12-02; Amyn: the dashboard data must feed ALL project work, and
each owner lane should see the information it needs). READ-ONLY. It reads the fleet's data root over the WSL share,
plus `owners.md` / `lanes.md` from a checkout, and writes one self-contained HTML page. It prices, stakes and places
nothing, and nothing it writes is read by the fleet. Betting change: no.

WHAT EACH AREA GETS
  * Its owner lane, caretaker, open child lanes and the newest dated line of the owner block (from lanes.md).
  * Its FEEDS: every fleet artifact the area depends on, with age and a stale flag (`AREA_FEEDS`). Stale is judged
    against the feed's own cadence, and a sport out of season says so instead of going red.
  * Sport areas: a LIVE EDGE CONTEXT table per sport, built from the live game-line ledger
    (`<sport>_source/data/live_gameline_ledger/live_gameline_ledger_<slate>.jsonl`): score and clock, share of
    regulation played, game shape (margin), scoring pace against the model's and the book's live total, the
    model-vs-line gap on the current main ML / spread / total (and why a gap is withheld), and how many distinct
    MODEL != LINE flags the game has thrown today. A flag is the rail's rule: |model - no-vig fair| >= 3 pp on a quote
    no older than 120 s (`intelligence.html` `liveRowFreshEdge`), counted once per (segment, market, line, side) at
    its first sighting -- the same rule as `scripts/live_edge_accuracy.py`.
  * Basketball and college basketball also list FG%, fouls / bonus and foul trouble. No fleet artifact records those
    yet (the live re-sim reads them from play-by-play but does not persist them); the edge-accuracy thread is building
    that capture. Until a capture file exists the columns say "not captured", never a made-up number.
  * The nightly live accuracy per sport (`live_gameline_accuracy_<sport>.jsonl`: model vs market Brier, all rows and
    priceable only), and the newest MODEL != LINE edge-accuracy cells for the sport when that tracker's output is
    present (`EDGE_ACCURACY_INPUTS`).
  * Cheat sheets: the cross-sport tickets' last 7 graded days (units, W-L).

OWNER PANEL SLOTS (12-02, after four owners wrote panels into the running copy at once). Each owner area may
have ONE module of its own, `panels/<area>.py` beside this file (hyphens become underscores: `panels/live_rail.py`).
The builder imports it and appends its HTML to the area's section. The owner edits only that file, so owners never
clash with each other or with this builder. The contract:
  * `render(ctx, out_dir, ct_str) -> str` (an HTML fragment). `ctx` carries `root` (fleet data root), `now`,
    `out_dir`, `repo`, `lanes_md`, `scans`, `acc`, `edge`, `context`, `review` and the rest of `build()`'s dict.
    A module that takes `(data_root, now_utc)` instead is also accepted.
  * optional `FEEDS = [(label, glob, stale_hours_or_None), ...]`: added to the area's feed list (and so to the
    "needs attention" summary). A glob that starts with `{out_dir}` is read there, else under the data root.
  * optional `NEEDS = "..."`: replaces the area's one-line description.
  * A module that raises shows one red line in its section; the rest of the page still builds. Its time is logged.
  The older layout `<area>_panel.py` beside this file is still read when `panels/<area>.py` is absent.

LANES AND OWNERS are read from `origin/main` (git show, no fetch: other sessions fetch constantly) and fall back to
the checkout's files. The primary checkout ran 8+ commits behind on 12-02, which showed owners stale lines.

COST. The ledgers run to ~60 MB a day. They are read INCREMENTALLY: a per-sport cache in the output folder keeps the
byte offset and the per-game aggregates, so each run parses only the rows written since the last one. The first run
of a slate parses that day's file once (~30 s for all sports, measured 2026-12-02).

    py -3 scripts/owner_watch/build_owner_watch.py                       # defaults below
    py -3 scripts/owner_watch/build_owner_watch.py --data-root D:/copy --out-dir C:/tmp/ow --repo .
"""
from __future__ import annotations

import argparse
import datetime as dt
import functools
import glob
import html
import importlib.util
import inspect
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

DEFAULT_DATA_ROOT = "//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data"
DEFAULT_REPO = r"C:\Users\tempadmin\Coding\Syndicate"
DEFAULT_OUT_DIR = r"C:\SyndicateProd\owner_watch"
APP = "http://127.0.0.1:10000"

# The rail's flag rule (syndicate/templates/intelligence.html: LIVE_EDGE_MIN_PP, LIVE_EDGE_FRESH_QUOTE_SECONDS).
FLAG_MIN_EDGE_PP = 3.0
FLAG_MAX_QUOTE_AGE_S = 120.0
LIVE_STATE_FRESH_S = 15 * 60          # a game whose live state is newer than this is shown as LIVE
LIVE_ROW_STALE_S = 5 * 60             # a LIVE game whose newest ledger row is older than this is flagged STALE
GAMES_SHOWN = 10                      # rows beyond this (all not live) fold behind "show all"
SLATE_SHOWN_FOR_H = 36                # a ledger older than this is "no recent games", not a table
MAIN_MARKETS = ("h2h", "spreads", "totals")

# Regulation per sport: (periods, seconds per period). Used only to say how much of the game is played.
REGULATION = {
    "nba": (4, 720), "wnba": (4, 600), "ncaab": (2, 1200), "wncaab": (4, 600),
    "nfl": (4, 900), "ncaaf": (4, 900), "nhl": (3, 1200), "soccer": (2, 2700),
}
SPORT_LABEL = {"nba": "NBA", "wnba": "WNBA", "ncaab": "NCAAB", "wncaab": "WNCAAB", "nfl": "NFL", "ncaaf": "NCAAF",
               "nhl": "NHL", "soccer": "Soccer", "mlb": "MLB"}
AREA_SPORTS = {
    "mlb": ["mlb"], "basketball": ["nba", "wnba"], "college-basketball": ["ncaab", "wncaab"],
    "football": ["nfl", "ncaaf"], "nhl": ["nhl"], "soccer": ["soccer"],
}
# Areas whose live table carries the basketball context columns (FG%, fouls/bonus, foul trouble).
BASKETBALL_CONTEXT = {"basketball", "college-basketball"}
# Play-by-play context at each graded MODEL != LINE flag (the edge-accuracy thread's `scripts/live_edge_context.py`,
# landed 2026-12-02): per-flag rows (.jsonl) and feature x bucket cells (.json). Context fields are oriented to the
# flag (positive = with the flag). Totals: efg_dev, poss_pace_dev, scoring_pace_vs_line, in_bonus ("over 2").
# Spread / ML: efg_diff, ft_rate_diff, in_bonus (+1/-1/0), foul_trouble_diff, margin_for_flag. Both: run_2min,
# lead_changes. A field is absent when it could not be computed. It is a BACKFILL graded against finals, so a game
# shows context only once that run has covered its slate.
EDGE_CONTEXT_ROWS = r"{out_dir}\inputs\live_edge_context_latest.jsonl"
EDGE_CONTEXT_CELLS = r"{out_dir}\inputs\live_edge_context_latest.json"

# Where the MODEL != LINE edge-accuracy tracker's newest output is looked for, first hit wins.
EDGE_ACCURACY_INPUTS = [
    r"{out_dir}\inputs\live_edge_accuracy_latest.json",
    r"C:\tmp\live_edge_accuracy\out_*.json",
]

# What each owner needs, in a sentence, shown at the top of its panel.
AREA_NEEDS = {
    "mlb": "Season is over: watch the pregame pipeline stays quiet and the mirrors stay seeded for spring.",
    "basketball": "Live edge context for NBA/WNBA: game state and shape, pace vs the totals, where the model "
                  "disagrees with the line and why a gap is withheld; nightly live accuracy; edge-accuracy cells.",
    "college-basketball": "The same live edge context for NCAAB/WNCAAB, where the edge-accuracy tracker found the "
                          "largest late-game totals gaps; plus nightly live accuracy and its cells.",
    "football": "NFL/NCAAF live state, model-vs-line flags and withheld reasons (most segment lines are display "
                "only), plus the nightly accuracy.",
    "nhl": "NHL live model-vs-line on ML (spreads are display only), withheld reasons, nightly accuracy.",
    "soccer": "Soccer live lines (paper only), model-vs-line flags, nightly accuracy.",
    "board": "Board builder heartbeat, the suggested set and the intelligence state history.",
    "live-rail": "Is the rail right now (false / missed / held flags, quote age, board wall, drift), how the last "
                 "week ran, and which gap sizes the model can be trusted at per sport and market (the per-cell k).",
    "execution": "Money path now (armed, kill switch, unknown submits, unreconciled, rejects, late settlements), today's "
                 "funnel and venues, ROI / CLV / the scale-up gate, and what the owner owes by date. Full page: Portfolio Watch.",
    "decision-engine": "Engine Watch owner view: distance to the paper looks, engine feed ages, DecisionRecord agreement "
                       "and F1/F3 forks; gates and the fix queue.",
    "intelligence": "Intelligence state history freshness (the Ask/briefing snapshot path reads it).",
    "cheat-sheets": "Today's sheets built and locked on rules v9 per sport, last night's reconcile and graded share, each "
                    "featured section's season/7-day record and close verdict, beyond-noise flags; cross-sport tickets.",
    "evaluation": "Model scorecard, weekly backtests and every sport's nightly live accuracy.",
    "surfaces": "The pages people open: the board and home inputs must be fresh.",
    "fleet-ops": "Refresh status per day and the loops' heartbeats.",
    "ledger": "Open lanes per area and owner-block activity (from lanes.md).",
}

# The edge-accuracy thread's outputs, written to this page's own inputs\ folder (not the fleet). A pattern that
# starts with `{out_dir}` is read there instead of under the data root. Stale after 2 days: graded against finals,
# so a healthy run covers up to yesterday.
LOCAL_EDGE_FEEDS: list[tuple[str, str, float | None]] = [
    ("edge accuracy (graded flags)", "{out_dir}/inputs/live_edge_accuracy_latest.json", 48),
    ("play-by-play flag context", "{out_dir}/inputs/live_edge_context_latest.jsonl", 48),
]

# Fleet artifacts per area: (label, glob under the data root, stale after N hours or None = no clock).
# OWNER_WATCH_NO_GAME_DAY_CLOCK (default off; basketball owner spec 2026-12-10, applied by fleet-ops-owner as the
# owner-watch-dashboard lane's parent): a stale NBA feed gets 24 h of credit per Eastern date with no scheduled game.
NO_GAME_DAY_CLOCK_ENV = "OWNER_WATCH_NO_GAME_DAY_CLOCK"
FEED_SCHEDULES: dict[str, tuple[str, str]] = {
    "NBA live ledger": ("nba_source/data/processed/schedule_*.csv", "date_est"),
    "NBA live evidence": ("nba_source/data/processed/schedule_*.csv", "date_est"),
    "NBA nightly accuracy": ("nba_source/data/processed/schedule_*.csv", "date_est"),
}


@functools.lru_cache(maxsize=8)
def _schedule_game_dates(root: str, pattern: str, col: str) -> frozenset[str] | None:
    import csv  # noqa: PLC0415
    dates: set[str] = set()
    files = glob.glob(f"{root}/{pattern}")
    if not files:
        return None
    try:
        for f in files:
            with open(f, encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    v = (row.get(col) or "")[:10]
                    if v:
                        dates.add(v)
    except (OSError, csv.Error):
        return None
    return frozenset(dates) if dates else None


def no_game_day_credit(st: dict[str, Any], label: str, root: str, now: float) -> dict[str, Any]:
    """Re-judge a stale feed with 24 h per no-game Eastern date. Pure; returns st or a copy."""
    if os.environ.get(NO_GAME_DAY_CLOCK_ENV, "").strip() != "1" or st.get("state") != "stale" or label not in FEED_SCHEDULES:
        return st
    clock, age_h = st.get("clock"), st.get("age_h")
    if clock is None or age_h is None:
        return st
    games = _schedule_game_dates(root, *FEED_SCHEDULES[label])
    if not games:
        return st  # unreadable schedule: no credit, the red stays
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    et = ZoneInfo("America/New_York")
    d = dt.datetime.fromtimestamp(now - age_h * 3600.0, et).date()
    today = dt.datetime.fromtimestamp(now, et).date()
    empty = 0
    while d < today:
        if d.isoformat() not in games:
            empty += 1
        d += dt.timedelta(days=1)
    if empty == 0 or age_h - 24.0 * empty > clock:
        return st
    return {**st, "state": "ok", "no_game_days": empty}


AREA_FEEDS: dict[str, list[tuple[str, str, float | None]]] = {
    "mlb": [("live ledger", "mlb_source/data/live_gameline_ledger/*.jsonl", None)],
    "basketball": [("NBA live ledger", "nba_source/data/live_gameline_ledger/*.jsonl", 30),
                   ("NBA live evidence", "live_evidence/nba/*", 30),
                   ("NBA nightly accuracy", "nba_source/data/live_gameline_accuracy/*.jsonl", 30),
                   ("WNBA live ledger", "wnba_source/data/live_gameline_ledger/*.jsonl", None)] + LOCAL_EDGE_FEEDS,
    "college-basketball": [("NCAAB live ledger", "ncaab_source/data/live_gameline_ledger/*.jsonl", 30),
                           ("NCAAB live evidence", "live_evidence/ncaab/*", 30),
                           ("NCAAB nightly accuracy", "ncaab_source/data/live_gameline_accuracy/*.jsonl", 30),
                           ("NCAAB scoreboard", "ncaab_source/data/scoreboard/*", 6),
                           ("WNCAAB live ledger", "wncaab_source/data/live_gameline_ledger/*.jsonl", 30)]
                          + LOCAL_EDGE_FEEDS,
    "football": [("NFL live ledger", "nfl_source/data/live_gameline_ledger/*.jsonl", 24 * 8),
                 ("NFL nightly accuracy", "nfl_source/data/live_gameline_accuracy/*.jsonl", 24 * 8),
                 ("NCAAF live ledger", "ncaaf_source/data/live_gameline_ledger/*.jsonl", 24 * 8)],
    "nhl": [("NHL live ledger", "nhl_source/data/live_gameline_ledger/*.jsonl", 30),
            ("NHL live evidence", "live_evidence/nhl/*", 30),
            ("NHL nightly accuracy", "nhl_source/data/live_gameline_accuracy/*.jsonl", 30)],
    "soccer": [("live ledger", "soccer_source/data/live_gameline_ledger/*.jsonl", 30),
               ("nightly accuracy", "soccer_source/data/live_gameline_accuracy/*.jsonl", 30),
               ("book quotes", "soccer_source/tracking/book_quotes/*.jsonl", 2),
               ("odds history", "soccer_source/tracking/odds_history/*", 6)],
    # board (owner board-memory-owner): the builder lock is a LEASE the board child takes once at start and
    # holds for its whole life (pipeline/board_build_process.py ~1093). Its age is the child's age, not a build's:
    # a healthy child held it 8.5 h on 12-04 (since 07:05Z) while builds landed every ~3.5 min, so no age clock
    # fits (1 h on 12-03, 2 h on 12-04 both alarmed). No clock: red only when the lock is missing. Build freshness
    # is the intelligence state history line (1 h). The suggested set is written once a day (07:15 CST): 26 h.
    "board": [("board builder lock", "reports/board_process/board_builder.lock", None),
              ("suggested set", "reports/suggested_set/suggested_set_latest.json", 26),
              ("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 1)],
    # live-rail (owner layer2-rail-monitor, 12-02): the rail serves every in-season sport, so every live ledger.
    "live-rail": [("Rail Watch page", "reports/rail_watch/index.html", 24),
                  ("NBA live ledger", "nba_source/data/live_gameline_ledger/*.jsonl", 30),
                  ("NCAAB live ledger", "ncaab_source/data/live_gameline_ledger/*.jsonl", 30),
                  ("WNCAAB live ledger", "wncaab_source/data/live_gameline_ledger/*.jsonl", 30),
                  ("NHL live ledger", "nhl_source/data/live_gameline_ledger/*.jsonl", 30),
                  ("NFL live ledger", "nfl_source/data/live_gameline_ledger/*.jsonl", 24 * 8),
                  ("NCAAF live ledger", "ncaaf_source/data/live_gameline_ledger/*.jsonl", 24 * 8),
                  ("Soccer live ledger (paper)", "soccer_source/data/live_gameline_ledger/*.jsonl", 30)]
                 + LOCAL_EDGE_FEEDS[:1],
    "execution": [("Portfolio Watch page", "reports/portfolio_watch/index.html", 1),
                  ("settlement inputs", "settlement_inputs/*", 24)],
    "decision-engine": [("Engine Watch page", "reports/engine_watch/index.html", 2),
                        ("staked-probability fits", "reports/staked_probability/*", None),
                        ("decision-policy paper bets", "reports/intelligence/decision_policy_paper/bets.jsonl", 6),
                        ("decision-policy paper grades", "reports/intelligence/decision_policy_paper/grades.json", 30),
                        ("decision-policy paper looks", "reports/intelligence/decision_policy_paper/looks.json", 30),
                        ("DecisionRecord agreement report",
                         "reports/intelligence/decision_records/*.agreement_report.json", 6),
                        ("Kalshi maker shadow runs", "reports/intelligence/kalshi_maker_shadow/runs.jsonl", 6)],
    "intelligence": [("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 1),
                     ("DecisionRecord agreement", "reports/intelligence/decision_records/*.agreement.jsonl", 6),
                     ("Layer 2 ledger picks", "reports/intelligence/layer2_ledger_picks/*", 6),
                     ("venue odds", "reports/intelligence/venue_odds/*", 2)],
    "cheat-sheets": [("cross-sport sheet", "cheatsheets_cross/*.json", 24),
                     ("graded days", "cheatsheets_cross/*.graded.json", 30),
                     ("daily review", "cheatsheets/reviews/latest.json", 30),
                     ("season scorecard", "cheatsheets/scorecard/latest.json", 30),
                     ("season record", "cheatsheets/record.json", 30)],
    "evaluation": [("model scorecard", "reports/model_scorecard/model_scorecard_simgap.json", 30),
                   ("weekly backtests", "reports/model_scorecard/weekly/*.json", 24 * 8)],
    "surfaces": [("suggested set", "reports/suggested_set/suggested_set_latest.json", 26),  # daily, 07:15 CST
                 ("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 1)],
    "fleet-ops": [("refresh status (per day)", "reports/refresh_status/*", 1),
                  ("odds events", "odds_events/*", 1)],
    "ledger": [],
}
# Hub tabs that already serve an area.
AREA_TABS = {"live-rail": ("rail", "Rail Watch"), "execution": ("portfolio", "Portfolio Watch"),
             "decision-engine": ("engine", "Engine Watch")}


# --------------------------------------------------------------------------------------------------- time helpers
def ct_offset(now_utc: dt.datetime) -> tuple[int, str]:
    """US Central without tzdata (the same rule as the hub): CDT from the 2nd Sunday of March to the 1st of Nov."""
    y = now_utc.year

    def nth_sunday(month: int, n: int) -> dt.datetime:
        d = dt.datetime(y, month, 1, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)

    dst = nth_sunday(3, 2) + dt.timedelta(hours=8) <= now_utc < nth_sunday(11, 1) + dt.timedelta(hours=7)
    return (-5, "CDT") if dst else (-6, "CST")


def ct_str(ts: float | dt.datetime | None, fmt: str = "%m-%d %I:%M %p") -> str:
    if ts is None:
        return "-"
    d = ts if isinstance(ts, dt.datetime) else dt.datetime.fromtimestamp(ts, dt.timezone.utc)
    if d.tzinfo is None:
        d = d.replace(tzinfo=dt.timezone.utc)
    off, name = ct_offset(d.astimezone(dt.timezone.utc))
    return (d.astimezone(dt.timezone.utc) + dt.timedelta(hours=off)).strftime(fmt) + " " + name


def parse_iso(s: Any) -> dt.datetime | None:
    if not s or not isinstance(s, str):
        return None
    s = s.strip().replace(" ", "T", 1).replace("Z", "+00:00")
    try:
        d = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def age_text(hours: float | None) -> str:
    if hours is None:
        return "missing"
    if hours < 1:
        return f"{int(hours * 60)} min"
    if hours < 48:
        return f"{hours:.1f} h"
    return f"{hours / 24:.0f} d"


# ------------------------------------------------------------------------------------------------- owners / lanes
def parse_owners(text: str) -> list[dict[str, str]]:
    """The `## Areas` table of owners.md. Columns: area | routes | paths | owner lane | caretaker | since."""
    rows = []
    for line in text.splitlines():
        if not line.startswith("| ") or line.startswith("| area ") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6:
            continue
        rows.append({"area": cells[0], "routes": cells[1], "paths": cells[2], "owner": cells[3],
                     "caretaker": cells[4], "since": cells[5]})
    return rows


LANE_HEAD = re.compile(r"^### (\S+) \u2014 (OPEN|CLOSED)\b")
# A dated bullet, top-level or nested, bold or not: `- STATUS 2026-10-21 ...`, `- **LOAN NOTE 2026-11-29 ...**`,
# `  - **RETURNED 2026-11-29 ...`, `- QUEUE 2026-11-29 (owed): ...`. The date must sit in the first 120 characters
# (a date deep in a sentence is a reference, not the line's own date). Fixed 12-02 after the cheat-sheets owner saw
# a 10-21 STATUS shown as newest: the old pattern matched only unbolded `- WORD yyyy-mm-dd` lines.
DATED_LINE = re.compile(r"^\s*- (.{0,110}?)\b(\d{4}-\d{2}-\d{2})\b(.*)$")
OWED_WORDS = re.compile(r"\b(OWED|QUEUE|DUE|NEXT|BLOCKED|LOAD YES|WAITING)\b", re.I)


def _clean(t: str) -> str:
    return re.sub(r"[*`]+", "", t).strip(" :-([")


def parse_lanes(text: str) -> dict[str, Any]:
    """OPEN lane blocks only: per lane its Area and its newest dated `- WORD yyyy-mm-dd` line."""
    lanes: dict[str, dict[str, Any]] = {}
    cur = None
    in_open = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_open = line.strip() == "## OPEN"
            cur = None
            continue
        if not in_open:
            continue
        m = LANE_HEAD.match(line)
        if m:
            cur = lanes.setdefault(m.group(1), {"status": m.group(2), "area": None, "last": None, "owed": []}) \
                if m.group(2) == "OPEN" else None
            continue
        if cur is None:
            continue
        if line.startswith("- Area:"):
            cur["area"] = line.split(":", 1)[1].strip().split()[0] if line.split(":", 1)[1].strip() else None
        dm = DATED_LINE.match(line)
        if dm:
            entry = (_clean(dm.group(1)) or "entry", dm.group(2), _clean(dm.group(3)))
            if cur["last"] is None or dm.group(2) >= cur["last"][1]:
                cur["last"] = entry
            if OWED_WORDS.search(dm.group(1) + " " + dm.group(3)[:200]):
                cur["owed"].append(entry)
    return lanes


# ----------------------------------------------------------------------------------------------------- feeds
_DIR_CACHE: dict[str, list[tuple[str, float]]] = {}


def _listing(d: str) -> list[tuple[str, float]]:
    """(name, mtime) of a directory, ONE scandir per directory per build. On Windows a DirEntry carries its mtime,
    so this costs one round trip over the WSL share instead of one per file (measured 12-02: per-file stats made
    the feed pass 15 s while the share was busy)."""
    if d not in _DIR_CACHE:
        out = []
        try:
            with os.scandir(d) as it:
                for de in it:
                    try:
                        out.append((de.name, de.stat().st_mtime))
                    except OSError:
                        pass
        except OSError:
            pass
        _DIR_CACHE[d] = out
    return _DIR_CACHE[d]


def feed_status(root: str, pattern: str, stale_h: float | None, now: float, out_dir: str = "") -> dict[str, Any]:
    full = pattern.format(out_dir=out_dir) if pattern.startswith("{out_dir}") else f"{root}/{pattern}"
    d, base = os.path.split(full.replace("\\", "/"))
    newest = None
    if glob.has_magic(d):
        cands = []
        for f in glob.glob(full):
            try:
                cands.append((f, os.path.getmtime(f)))
            except OSError:
                pass
    else:
        import fnmatch  # noqa: PLC0415
        cands = [(f"{d}/{n}", m) for n, m in _listing(d) if fnmatch.fnmatch(n, base)]
    for f, m in cands:
        if newest is None or m > newest[0]:
            newest = (m, f)
    if newest is None:
        return {"state": "missing", "age_h": None, "file": None}
    age_h = (now - newest[0]) / 3600.0
    state = "ok" if stale_h is None or age_h <= stale_h else "stale"
    return {"state": state, "age_h": age_h, "file": os.path.basename(newest[1]), "clock": stale_h}


# --------------------------------------------------------------------------------------------- live ledger scan
def newest_ledger(root: str, sport: str) -> str | None:
    files = sorted(glob.glob(f"{root}/{sport}_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl"))
    return files[-1] if files else None


def elapsed_fraction(sport: str, period: Any, clock_left: Any) -> float | None:
    reg = REGULATION.get(sport)
    if not reg or period is None or clock_left is None:
        return None
    try:
        p, c = int(period), float(clock_left)
    except (TypeError, ValueError):
        return None
    n, secs = reg
    if p > n:
        return 1.0
    return max(0.0, min(1.0, ((p - 1) * secs + (secs - c)) / (n * secs)))


def period_label(sport: str, period: Any, clock_left: Any) -> str:
    """P2 7:41; past regulation OT (OT2 ...); an NHL regular-season period 5 is the shootout (no clock)."""
    try:
        p = int(period)
    except (TypeError, ValueError):
        return ""
    n = REGULATION.get(sport, (99, 0))[0]
    clk = f" {int(clock_left) // 60}:{int(clock_left) % 60:02d}" if isinstance(clock_left, (int, float)) else ""
    if p <= n:
        return f"P{p}{clk}"
    if sport == "nhl" and p == n + 2:
        return "SO"
    k = p - n
    return ("OT" if k == 1 else f"OT{k}") + clk


def flag_side(row: dict[str, Any]) -> str | None:
    e = row.get("edge_pp")
    if not isinstance(e, (int, float)) or abs(e) < FLAG_MIN_EDGE_PP:
        return None
    qa = row.get("quote_age_seconds")
    if not isinstance(qa, (int, float)) or qa > FLAG_MAX_QUOTE_AGE_S:
        return None
    return "home" if e > 0 else "away"


def update_game(g: dict[str, Any], r: dict[str, Any]) -> None:
    rec = r.get("recorded_at") or ""
    g["home"], g["away"] = r.get("home_team") or g.get("home"), r.get("away_team") or g.get("away")
    if r.get("game_pk") is not None:
        g["game_pk"] = str(r.get("game_pk"))
    g["first"] = min(g.get("first") or rec, rec) if rec else g.get("first")
    if rec >= (g.get("last") or ""):
        g["last"] = rec
        # The NEWEST row's own game_state (None included): a game whose re-sim is refused (key_player_out,
        # uninformative_probability) keeps writing `game_state=live` rows with no live_state_as_of.
        g["last_row_game_state"] = r.get("game_state")
        for k in ("state_home_score", "state_away_score", "state_period", "state_clock_seconds", "game_state",
                  "live_state_as_of", "home_score", "away_score"):
            if r.get(k) is not None:
                g[k] = r[k]
    seg, mkt = r.get("segment"), r.get("market")
    if seg == "full" and mkt in MAIN_MARKETS:
        cur = g.setdefault("latest", {}).get(mkt)
        if cur is None or rec >= cur.get("rec", ""):
            g["latest"][mkt] = {"rec": rec, "line": r.get("line"), "model": r.get("model_home_win_prob"),
                                "fair": r.get("market_fair_prob"), "edge": r.get("edge_pp"),
                                "priceable": r.get("priceable"), "withheld": r.get("withheld_reason"),
                                "qa": r.get("quote_age_seconds"), "total": r.get("model_total_mean"),
                                "margin": r.get("model_margin_mean")}
        if mkt == "totals" and g.get("first_total_line") is None and r.get("line") is not None:
            g["first_total_line"] = r.get("line")
            g["first_model_total"] = r.get("model_total_mean")
            g["first_model_margin"] = r.get("model_margin_mean")
    side = flag_side(r)
    if side:
        key = f"{seg}|{mkt}|{r.get('line')}|{side}"
        seen = g.setdefault("flag_keys", [])
        if key not in seen:
            seen.append(key)
            fc = g.setdefault("flags", {})
            fc[mkt] = fc.get(mkt, 0) + 1
            if r.get("priceable") is True:
                g["flags_priceable"] = g.get("flags_priceable", 0) + 1
            else:
                wr = r.get("withheld_reason") or "not priceable"
                w = g.setdefault("flags_withheld", {})
                w[wr] = w.get(wr, 0) + 1


LEDGER_CACHE_VERSION = 3  # v3 (2026-12-06): last_row_game_state
SOCCER_FINALS_LOOKBACK_H = 36


def soccer_final_ids(root: str) -> set[str]:
    """ESPN event ids (the ledger's `game_pk`) whose live_state `match_box` record says final.

    Soccer ledger rows never carry `live_state_as_of`, so a finished match counted as LIVE (and then STALE) until
    its last row aged out: 3 false alarms in 2 days (12-05/06: Utrecht @ Ajax, Twente @ Go Ahead Eagles). Only
    live_state files written in the last 36 h are read (one small JSON per league). Never raises."""
    out: set[str] = set()
    cutoff = time.time() - SOCCER_FINALS_LOOKBACK_H * 3600
    for path in glob.glob(f"{root}/soccer_source/*/api/live_state/live_state_*.json"):
        try:
            if os.path.getmtime(path) < cutoff:
                continue
            boxes = json.loads(Path(path).read_text(encoding="utf-8")).get("match_box")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(boxes, dict):
            out |= {str(k) for k, v in boxes.items() if isinstance(v, dict) and v.get("final")}
    return out


@functools.lru_cache(maxsize=8)
def chip_final_matchups(slate: str) -> frozenset[tuple[str, str, str]]:
    """(sport, away name, home name), lower case, for every game the board's game chips call final on `slate`.

    12-06 (coordinator, from the dashboard auditor): BUF @ NE, CAR @ MIN, MIL @ UTA and NHL CHI @ STL (12-04) stayed
    LIVE after the final and then went STALE "no ledger row": the ledger stops at the final while the game's live state
    is still under 15 min old. The chips (`/api/board/game-chips?date=<slate>`, ~0.1 s, the board's own state) say
    final. One fetch per slate per build. On any failure: empty, so the alarm shows as before (never hidden on a
    guess)."""
    import urllib.request

    try:
        with urllib.request.urlopen(f"{APP}/api/board/game-chips?date={slate}", timeout=10) as r:
            chips = json.loads(r.read().decode("utf-8")).get("chips") or []
    except Exception:  # noqa: BLE001
        return frozenset()
    out = set()
    for c in chips:
        if not isinstance(c, dict) or c.get("state") != "final":
            continue
        away, home = c.get("away") or {}, c.get("home") or {}
        names = [str((t or {}).get("name") or "").strip().lower() for t in (away, home)]
        if all(names):
            out.add((str(c.get("sport") or "").lower(), names[0], names[1]))
    return frozenset(out)


def scan_sport(root: str, sport: str, cache_dir: Path) -> dict[str, Any]:
    """Incremental read of the newest ledger file. The cache keeps (file, offset, games)."""
    path = newest_ledger(root, sport)
    cache_path = cache_dir / f"ledger_{sport}.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if not path:
        return {"sport": sport, "file": None, "games": {}}
    mtime = os.path.getmtime(path)
    if (time.time() - mtime) / 3600 > SLATE_SHOWN_FOR_H and cache.get("file") != os.path.basename(path):
        # An old slate is shown as one line ("no live games since"), so its file is never parsed. Measured
        # 2026-12-02: a cold parse of the idle NCAAF ledger cost 49 s over a busy WSL share.
        return {"sport": sport, "file": os.path.basename(path), "games": {}, "mtime": mtime, "rows": 0}
    if cache.get("file") != os.path.basename(path) or cache.get("v") != LEDGER_CACHE_VERSION:
        # v2 (2026-12-06) keeps `game_pk`, which the soccer final check needs; an older cache is re-read once.
        cache = {"file": os.path.basename(path), "offset": 0, "games": {}, "rows": 0, "bad": 0,
                 "v": LEDGER_CACHE_VERSION}
    size = os.path.getsize(path)
    if size < cache.get("offset", 0):  # rewritten: start over
        cache.update(offset=0, games={}, rows=0, bad=0)
    if size > cache["offset"]:
        with open(path, "rb") as fh:
            fh.seek(cache["offset"])
            data = fh.read(size - cache["offset"])
        end = data.rfind(b"\n")
        if end >= 0:
            for raw in data[:end].splitlines():
                if not raw.strip():
                    continue
                try:
                    r = json.loads(raw)
                except ValueError:
                    cache["bad"] = cache.get("bad", 0) + 1
                    continue
                cache["rows"] = cache.get("rows", 0) + 1
                eid = r.get("event_id") or f"{r.get('away_team')}@{r.get('home_team')}"
                update_game(cache["games"].setdefault(eid, {}), r)
            cache["offset"] += end + 1
    cache["mtime"] = os.path.getmtime(path)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache), encoding="utf-8")
    os.replace(tmp, cache_path)
    cache["sport"] = sport
    return cache


def tail_jsonl(path: str, n: int, max_bytes: int = 400_000) -> list[dict[str, Any]]:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - max_bytes))
            lines = fh.read().splitlines()
    except OSError:
        return []
    if size > max_bytes:
        lines = lines[1:]
    out = []
    for raw in lines[-n:]:
        try:
            out.append(json.loads(raw))
        except ValueError:
            pass
    return out


def nightly_accuracy(root: str, sport: str, n: int = 7) -> list[dict[str, Any]]:
    """The newest capture of each of the last `n` slates. Every board build appends a capture of the current slate,
    so one slate can fill the file's tail (measured 2026-12-02: ~33 rows of 12-01 in the last 400 KB): widen the
    tail until n slates are seen."""
    path = f"{root}/{sport}_source/data/live_gameline_accuracy/live_gameline_accuracy_{sport}.jsonl"
    rows: dict[str, Any] = {}
    for max_bytes in (400_000, 2_000_000, 8_000_000, 64_000_000):
        rows = {}
        for r in tail_jsonl(path, 100_000, max_bytes):
            if r.get("date"):
                rows[r["date"]] = r  # the newest capture of a date wins
        try:
            whole = os.path.getsize(path) <= max_bytes
        except OSError:
            break
        if len(rows) >= n or whole:
            break
    return [rows[d] for d in sorted(rows)[-n:]][::-1]


def load_edge_accuracy(out_dir: Path) -> tuple[dict[str, Any] | None, str | None]:
    for pat in EDGE_ACCURACY_INPUTS:
        hits = sorted(glob.glob(pat.format(out_dir=str(out_dir))), key=os.path.getmtime)
        for p in reversed(hits):
            try:
                return json.loads(Path(p).read_text(encoding="utf-8")), p
            except (OSError, ValueError):
                continue
    return None, None


def load_edge_context(out_dir: Path, cache_dir: Path) -> tuple[dict[str, Any], dict[str, Any] | None, str | None]:
    """(newest captured flag per event_id, the cells report, the rows' slate range). The 55 MB rows file is reduced
    to one row per event and cached against its mtime, so it is parsed once per new capture."""
    rows_p = Path(EDGE_CONTEXT_ROWS.format(out_dir=str(out_dir)))
    cells_p = Path(EDGE_CONTEXT_CELLS.format(out_dir=str(out_dir)))
    cells = None
    try:
        cells = json.loads(cells_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    if not rows_p.exists():
        return {}, cells, None
    cache_p = cache_dir / "edge_context_by_event.json"
    mtime = rows_p.stat().st_mtime
    try:
        c = json.loads(cache_p.read_text(encoding="utf-8"))
        if c.get("mtime") == mtime:
            return c["events"], cells, c.get("span")
    except (OSError, ValueError, KeyError):
        pass
    events: dict[str, Any] = {}
    lo = hi = None
    with rows_p.open("rb") as fh:
        for raw in fh:
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            d = r.get("date")
            if d:
                lo = d if lo is None or d < lo else lo
                hi = d if hi is None or d > hi else hi
            eid = r.get("event_id")
            if not eid:
                continue
            cur = events.get(eid)
            if cur is None or (r.get("recorded_at") or "") >= (cur.get("recorded_at") or ""):
                events[eid] = {k: r.get(k) for k in ("recorded_at", "family", "side", "edge_pp", "phase", "efg_dev",
                                                     "efg_diff", "in_bonus", "foul_trouble_diff", "ft_rate_diff",
                                                     "run_2min", "hit") if r.get(k) is not None}
    span = f"{lo} to {hi}" if lo else None
    tmp = cache_p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"mtime": mtime, "events": events, "span": span}), encoding="utf-8")
    os.replace(tmp, cache_p)
    return events, cells, span


BONUS_INT = {1: "flag side", -1: "other side", 0: "neither"}


def context_cells(cx: dict[str, Any] | None) -> str:
    """FG% / bonus / foul trouble at the game's newest captured flag, oriented to that flag."""
    if not cx:
        return "<td class='mute' colspan='3'>no captured flag</td>"
    fam, side = cx.get("family"), cx.get("side")
    tip = (f"at the newest captured flag: {fam} {side} {fmt_num(cx.get('edge_pp'))} pp, {cx.get('phase')}, "
           f"{ct_str(parse_iso(cx.get('recorded_at')), '%m-%d %I:%M %p')}; positive = with the flag"
           + ("" if cx.get("hit") is None else f"; flag {'hit' if cx['hit'] else 'missed'}"))
    if "efg_diff" in cx:
        efg = f"{cx['efg_diff'] * 100:+.1f} eFG diff"
    elif "efg_dev" in cx:
        efg = f"{cx['efg_dev'] * 100:+.1f} eFG vs norm"
    else:
        efg = "-"
    b = cx.get("in_bonus")
    bonus = "-" if b is None else (b if isinstance(b, str) else BONUS_INT.get(b, str(b)))
    ft = cx.get("foul_trouble_diff")
    ft_txt = "-" if ft is None else f"{ft:+g}"
    lab = f"<div class='mute small'>{E(str(fam))} {E(str(side))}</div>"
    return (f"<td title='{E(tip)}'>{E(efg)}{lab}</td><td title='{E(tip)}'>{E(str(bonus))}</td>"
            f"<td title='{E(tip)}'>{E(ft_txt)}</td>")


def context_feature_table(sport: str, cells: dict[str, Any] | None) -> str:
    rep_ = (cells or {}).get("report") or {}
    shown, quiet = [], 0
    for key, c in sorted(rep_.items()):
        parts = key.split("|")
        if len(parts) != 4 or parts[0] != sport or c.get("status") != "MEASURED":
            continue
        ci = c.get("hit_minus_fair_pp_ci") or [None, None]
        lo, hi = ci[0], ci[1]
        if not (isinstance(lo, (int, float)) and isinstance(hi, (int, float)) and (lo > 0 or hi < 0)):
            quiet += 1
            continue
        cls = "good" if lo > 0 else "bad"
        shown.append(f"<tr><td>{E(parts[1])}</td><td>{E(parts[2])}</td><td>{E(parts[3])}</td><td>{c.get('n')}</td>"
                     f"<td>{c.get('games')}</td><td class='{cls}'>{fmt_num(c.get('hit_minus_fair_pp'))} "
                     f"<span class='mute'>[{fmt_num(lo)}, {fmt_num(hi)}]</span></td></tr>")
    if not shown and not quiet:
        return ""
    body = (f"<table class='narrow'><thead><tr><th>market</th><th>feature</th><th>bucket</th><th>flags</th>"
            f"<th>games</th><th>hit minus fair, pp [95% CI]</th></tr></thead><tbody>{''.join(shown)}</tbody></table>"
            if shown else "")
    return (f"<h4>{E(SPORT_LABEL.get(sport, sport))} flags by game context <span class='mute'>cells whose interval "
            f"excludes zero; {quiet} more measured cells show no difference</span></h4><div class='scroll'>{body}</div>"
            "<p class='note'>From the play-by-play capture at each graded flag (features oriented to the flag). "
            "Leads to test, not proven edges.</p>")


def intelligence_history(root: str, n_files: int = 2) -> list[dict[str, Any]]:
    """Every intelligence-state snapshot in the newest `n_files` daily history files (small: ~18 KB a day)."""
    out = []
    for p in sorted(glob.glob(f"{root}/reports/intelligence/intelligence_state_history_*.jsonl"))[-n_files:]:
        try:
            with open(p, "rb") as fh:
                for raw in fh:
                    try:
                        out.append(json.loads(raw))
                    except ValueError:
                        pass
        except OSError:
            pass
    out.sort(key=lambda r: r.get("updated_at") or r.get("last_updated") or "")
    return out


def intelligence_panel(hist: list[dict[str, Any]], now: dt.datetime) -> str:
    if not hist:
        return "<p class='mute'>No intelligence state history on the fleet.</p>"
    last = hist[-1]
    upd = parse_iso(last.get("updated_at") or last.get("last_updated"))
    age_min = (now - upd).total_seconds() / 60 if upd else None
    gaps = []
    for a, b in zip(hist, hist[1:]):
        ta, tb = parse_iso(a.get("updated_at")), parse_iso(b.get("updated_at"))
        if ta and tb:
            gaps.append((tb - ta).total_seconds() / 60)
    recent = [g for g in gaps[-24:]]
    gap_txt = (f"median {sorted(recent)[len(recent) // 2]:.0f} min, longest {max(recent):.0f} min over the last "
               f"{len(recent)} refreshes") if recent else "one snapshot only"
    counts = [r.get("candidate_count") for r in hist[-24:] if isinstance(r.get("candidate_count"), int)]
    names: dict[str, int] = {}
    for nme in last.get("top_opportunity_names") or []:
        if nme in ("Over", "Under"):
            continue
        names[nme] = names.get(nme, 0) + 1
    top = sorted(names.items(), key=lambda x: -x[1])[:12]
    by_day: dict[str, list[int]] = {}
    for r in hist:
        if isinstance(r.get("candidate_count"), int):
            by_day.setdefault(str(r.get("selected_date")), []).append(r["candidate_count"])
    day_rows = "".join(f"<tr><td>{E(d)}</td><td>{len(v)}</td><td>{min(v)}</td><td>{max(v)}</td><td>{v[-1]}</td></tr>"
                       for d, v in sorted(by_day.items())[-4:])
    cls = "bad" if age_min is None or age_min > 30 else ""
    return (f"<h4>Intelligence state <span class='mute'>the snapshot the board and Ask read</span></h4>"
            f"<p>Last refresh <b class='{cls}'>{E(ct_str(upd))}</b> ({age_text(age_min / 60) if age_min is not None else '-'} "
            f"ago) for slate {E(str(last.get('selected_date')))}, {last.get('candidate_count')} candidates "
            f"(last 24 refreshes: {min(counts) if counts else '-'} to {max(counts) if counts else '-'}). "
            f"Refresh cadence: {gap_txt}.</p>"
            "<table class='narrow'><thead><tr><th>slate</th><th>snapshots</th><th>min candidates</th>"
            f"<th>max</th><th>latest</th></tr></thead><tbody>{day_rows}</tbody></table>"
            "<h4>Most-repeated names in the top opportunities <span class='mute'>latest snapshot, sides "
            "(Over / Under) left out</span></h4><p>" + ", ".join(f"{E(k)} &times;{v}" for k, v in top) + "</p>")


def load_review(root: str) -> dict[str, Any] | None:
    try:
        return json.loads(Path(f"{root}/cheatsheets/reviews/latest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _rec(x: dict[str, Any] | None) -> str:
    if not x:
        return "<td class='mute'>-</td>"
    u = x.get("units") or 0
    v = str(x.get("verdict") or "")
    cls = "bad" if "losing beyond" in v else ("good" if "winning beyond" in v else "")
    return (f"<td class='{cls}' title='{E(v)}'>{x.get('w')}-{x.get('l')} <b>{u:+.1f}u</b> "
            f"<span class='mute'>{fmt_num(x.get('roi_pct'))}%</span></td>")


def cheat_review_panel(review: dict[str, Any] | None) -> str:
    if not review:
        return "<p class='mute'>No cheat-sheet daily review on the fleet.</p>"
    health = "".join(f"<li><span class='dot {'ok' if h.get('level') == 'ok' else 'stale'}'></span>"
                     f"{E(str(h.get('check')))} <span class='mute'>{E(str(h.get('detail')))}</span></li>"
                     for h in review.get("health") or [])
    trends = review.get("trends") or {}
    sports = sorted({sp for t in trends.values() for sp in ((t.get("slices") or {}).get("sport") or {})})
    rows = []
    for key, t in trends.items():
        sl = (t.get("slices") or {}).get("sport") or {}
        rows.append(f"<tr><td>{E(str(t.get('label') or key))}</td>{_rec(t.get('season'))}{_rec(t.get('last_7_days'))}"
                    + "".join(_rec(sl.get(sp)) for sp in sports) + "</tr>")
    flags = "".join(f"<li>{E(f)}</li>" for f in (review.get("flags") or []) + (review.get("price_flags") or []))
    return (f"<h4>Daily review <span class='mute'>{E(str(review.get('generated_ct') or review.get('date')))}"
            "</span></h4>"
            f"<ul class='feeds'>{health}</ul>"
            "<h4>Sections: season, last 7 days, and season by sport <span class='mute'>W-L, units at 1u, ROI; red / "
            "green = beyond noise (hover for the verdict)</span></h4><div class='scroll'><table><thead><tr>"
            "<th>section</th><th>season</th><th>last 7 days</th>"
            + "".join(f"<th>{E(SPORT_LABEL.get(sp, sp))}</th>" for sp in sports)
            + f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            + (f"<h4>Flags</h4><ul class='flags'>{flags}</ul>" if flags else ""))


def cheat_sport_line(sport: str, review: dict[str, Any] | None) -> str:
    """For a sport owner: every cheat-sheet section's season record in this sport, on one line."""
    if not review:
        return ""
    bits = []
    for key, t in (review.get("trends") or {}).items():
        x = ((t.get("slices") or {}).get("sport") or {}).get(sport)
        if not x:
            continue
        v = str(x.get("verdict") or "")
        cls = "bad" if "losing beyond" in v else ("good" if "winning beyond" in v else "")
        bits.append(f"<span class='{cls}' title='{E(v)}'>{E(str(t.get('label') or key))} {x.get('w')}-{x.get('l')} "
                    f"{(x.get('units') or 0):+.1f}u</span>")
    if not bits:
        return ""
    return (f"<p class='small'><b>{E(SPORT_LABEL.get(sport, sport))} cheat sheets, season:</b> "
            + " &middot; ".join(bits) + "</p>")


@functools.lru_cache(maxsize=4)
def suggested_set_panel(root: str) -> str:
    try:
        d = json.loads(Path(f"{root}/reports/suggested_set/suggested_set_latest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "<p class='mute'>No suggested-set file.</p>"
    rows = d.get("rows") or []
    g = (d.get("grading") or {}).get("counts") or {}
    reasons = (d.get("grading") or {}).get("ungraded_reasons") or {}
    latest = max((r.get("day") or "" for r in rows), default="")
    wanted = [r for r in rows if r.get("day") == latest and r.get("scope") in ("all", "sport") and r.get("window") == "28d"]
    wanted.sort(key=lambda r: (r.get("scope") != "all", -(r.get("bets") or 0)))
    body = "".join(
        f"<tr><td>{E(str(r.get('sport')))}</td><td>{r.get('bets'):,}</td><td>{r.get('games')}</td>"
        f"<td class='{'good' if (r.get('roi_ci95_lo_pct') or 0) > 0 else 'bad' if (r.get('roi_ci95_hi_pct') or 0) < 0 else ''}'>"
        f"{fmt_num(r.get('roi_pct'))}% <span class='mute'>[{fmt_num(r.get('roi_ci95_lo_pct'))}, "
        f"{fmt_num(r.get('roi_ci95_hi_pct'))}]</span></td><td>{fmt_num(r.get('market_ev_pct'))}%</td></tr>"
        for r in wanted[:12])
    top_reasons = ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(reasons.items(), key=lambda x: -x[1])[:5])
    return (f"<h4>Suggested by the board, last 28 days to {E(latest)} <span class='mute'>graded "
            f"{g.get('graded_total', 0):,}, pending {g.get('pending', 0):,}; top ungraded reasons: {E(top_reasons)}"
            "</span></h4><table class='narrow'><thead><tr><th>sport</th><th>bets</th><th>games</th>"
            f"<th>ROI [95% CI over games]</th><th>market EV</th></tr></thead><tbody>{body}</tbody></table>")


@functools.lru_cache(maxsize=4)
def scorecard_panel(root: str) -> str:
    p = f"{root}/reports/model_scorecard/model_scorecard_simgap.json"
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "<p class='mute'>No model scorecard.</p>"
    w = d.get("window") or {}
    cov = d.get("coverage") or {}
    cells = (d.get("betting") or {}).get("cell") or []
    sig = [c for c in cells if c.get("signal")]
    rows = "".join(f"<tr><td>{E(SPORT_LABEL.get(sp, sp))}</td><td>{c.get('games')}</td><td>{c.get('dates')}</td>"
                   f"<td>{(c.get('bets') or 0):,}</td><td>{(c.get('sim_rows') or 0):,}</td>"
                   f"<td>{sum(1 for x in sig if x.get('sport') == sp)}</td></tr>" for sp, c in sorted(cov.items()))
    sig_rows = "".join(
        f"<tr><td>{E(str(c.get('key')))}</td><td>{c.get('bets')}</td><td>{c.get('games')}</td>"
        f"<td>{fmt_num((c.get('roi') or 0) * 100)}%</td><td>{fmt_num((c.get('roi_minus_ev') or 0) * 100)}</td></tr>"
        for c in sorted(sig, key=lambda c: -(c.get("bets") or 0))[:15])
    return (f"<h4>Model scorecard coverage <span class='mute'>{E(str(w.get('from')))} to {E(str(w.get('to')))}, "
            f"{w.get('games')} games; {len(sig)} of {len(cells)} betting cells carry a signal</span></h4>"
            "<table class='narrow'><thead><tr><th>sport</th><th>games</th><th>dates</th><th>graded bets</th>"
            f"<th>sim rows</th><th>signal cells</th></tr></thead><tbody>{rows}</tbody></table>"
            + (f"<h4>Signal cells <span class='mute'>largest first</span></h4><div class='scroll'><table class='narrow'>"
               "<thead><tr><th>cell</th><th>bets</th><th>games</th><th>ROI</th><th>ROI minus EV, pp</th></tr></thead>"
               f"<tbody>{sig_rows}</tbody></table></div>" if sig_rows else ""))


def edge_size_table(sport: str, data: dict[str, Any] | None) -> str:
    """Calibration by gap size: hit minus model per market x edge bucket (negative = over-confident). The live-rail
    finding of 12-02: calibrated at 3-5 pp, the shortfall grows with the gap (selection), so per-cell k is the fix."""
    rep_ = ((data or {}).get("report") or {}).get("sport_market_edge") or {}
    grid: dict[str, dict[str, Any]] = {}
    buckets: list[str] = []
    for key, c in rep_.items():
        parts = [x.strip() for x in key.split("|")]
        if len(parts) != 4 or parts[0] != sport or parts[2] != "full":
            continue
        grid.setdefault(parts[1], {})[parts[3]] = c
        if parts[3] not in buckets:
            buckets.append(parts[3])
    if not grid:
        return ""
    order = [b for b in ("3-5pp", "5-8pp", "8-12pp", "12pp+") if b in buckets] + [b for b in buckets if b not in
                                                                               ("3-5pp", "5-8pp", "8-12pp", "12pp+")]
    rows = []
    for mkt in sorted(grid):
        tds = []
        for b in order:
            c = grid[mkt].get(b)
            if not c or c.get("status") != "MEASURED":
                tds.append("<td class='mute'>-</td>")
                continue
            v = c.get("hit_minus_model_pp")
            ci = c.get("hit_minus_model_pp_ci") or [None, None]
            cls = "bad" if isinstance(ci[1], (int, float)) and ci[1] < 0 else ""
            tds.append(f"<td class='{cls}' title='{c.get('n')} flags, {c.get('games')} games; CI [{fmt_num(ci[0])}, "
                       f"{fmt_num(ci[1])}]'>{fmt_num(v)}</td>")
        rows.append(f"<tr><td>{E(mkt)}</td>{''.join(tds)}</tr>")
    return (f"<h4>{E(SPORT_LABEL.get(sport, sport))} calibration by gap size <span class='mute'>hit rate minus the "
            "model's probability, pp; red = over-confident beyond noise</span></h4><table class='narrow'><thead><tr>"
            "<th>market</th>" + "".join(f"<th>{E(b)}</th>" for b in order) + f"</tr></thead><tbody>{''.join(rows)}"
            "</tbody></table>")


def attention_items(ctx: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(level, area, text), worst first: live staleness, then missing / stale feeds, then review warnings."""
    items: list[tuple[str, str, str]] = []
    for area, sports in AREA_SPORTS.items():
        for sp in sports:
            st = (ctx["scans"].get(sp) or {}).get("_stale_games") or []
            if st:
                items.append(("bad", area, f"{SPORT_LABEL.get(sp, sp)}: {len(st)} live game(s) with no ledger row "
                                             f"for over {LIVE_ROW_STALE_S // 60} min: " + "; ".join(st[:4])))
    for area, feeds in ctx["feeds"].items():
        for f in feeds:
            if f["state"] == "missing":
                items.append(("bad", area, f"{f['label']}: missing"))
            elif f["state"] == "stale":
                items.append(("warn", area, f"{f['label']}: {age_text(f['age_h'])} old (clock {age_text(f['clock'])})"))
    for h in (ctx.get("review") or {}).get("health") or []:
        if h.get("level") != "ok":
            items.append(("warn", "cheat-sheets", f"{h.get('check')}: {h.get('detail')}"))
    items.sort(key=lambda x: x[0] != "bad")
    return items


def _panel_path(here: Path, area: str) -> Path | None:
    slug = area.replace("-", "_")
    for cand in (here / "panels" / f"{slug}.py", here / f"{slug}_panel.py"):
        if cand.exists():
            return cand
    return None


def load_panels(here: Path, areas: Iterable[str]) -> dict[str, Any]:
    """{area: module} for every owner panel module found; a module that fails to import maps to the exception."""
    mods: dict[str, Any] = {}
    if str(here) not in sys.path:  # owner modules import their own siblings (e.g. mlb_panel -> mlb_panel_impl)
        sys.path.insert(0, str(here))
    for area in areas:
        path = _panel_path(here, area)
        if path is None:
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"owner_panel_{area.replace('-', '_')}", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.__owner_watch_path__ = str(path)
            mods[area] = mod
        except Exception as exc:  # noqa: BLE001 - one owner's broken file must not break the page
            mods[area] = exc
    return mods


def render_panel(area: str, mod: Any, ctx: dict[str, Any]) -> str:
    memo = ctx.setdefault("panel_html", {})  # render() runs twice per build (see build()); panels run once
    if area not in memo:
        memo[area] = _render_panel(area, mod, ctx)
    return memo[area]


def _render_panel(area: str, mod: Any, ctx: dict[str, Any]) -> str:
    if isinstance(mod, Exception):
        return f"<p class='bad'>{E(area)} panel did not load: {E(type(mod).__name__)}: {E(str(mod)[:200])}</p>"
    t = time.time()
    try:
        params = list(inspect.signature(mod.render).parameters)
        if params[:2] == ["data_root", "now_utc"] or (params and params[0] == "data_root"):
            out = mod.render(ctx["root"], ctx["now"])
        else:
            out = mod.render(ctx, Path(ctx["out_dir"]), ct_str)
    except Exception as exc:  # noqa: BLE001
        out = f"<p class='bad'>{E(area)} panel failed: {E(type(exc).__name__)}: {E(str(exc)[:200])}</p>"
    ctx.setdefault("panel_seconds", {})[area] = round(time.time() - t, 2)
    return f"<div class='ownerpanel' data-file='{E(os.path.basename(getattr(mod, '__owner_watch_path__', '')))}'>{out}</div>"


def git_show(repo: Path, rel: str) -> str | None:
    """`origin/main:<rel>` without fetching (other sessions fetch constantly); None when git or the ref fails."""
    try:
        r = subprocess.run(["git", "-C", str(repo), "show", f"origin/main:{rel}"], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 and r.stdout else None


def cheat_sheet_days(root: str, n: int = 7) -> list[dict[str, Any]]:
    out = []
    for p in sorted(glob.glob(f"{root}/cheatsheets_cross/*.graded.json"))[-n:][::-1]:
        try:
            d = json.loads(Path(p).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        t = list((d.get("tickets") or {}).values())
        won = sum(1 for x in t if x.get("status") == "won")
        lost = sum(1 for x in t if x.get("status") == "lost")
        units = sum(float(x.get("units") or 0) for x in t if x.get("status") in ("won", "lost"))
        out.append({"date": d.get("date") or os.path.basename(p)[:10], "won": won, "lost": lost,
                    "other": len(t) - won - lost, "units": units})
    return out


# ----------------------------------------------------------------------------------------------------- render
E = html.escape


def fmt_num(x: Any, nd: int = 1) -> str:
    return f"{x:.{nd}f}" if isinstance(x, (int, float)) else "-"


def edge_cell(m: dict[str, Any] | None, mkt: str) -> str:
    if not m:
        return '<td class="mute">-</td>'
    e = m.get("edge")
    line = m.get("line")
    lab = "" if mkt == "h2h" or line is None else f"{line:g} "
    if not isinstance(e, (int, float)):
        why = m.get("withheld") or "no model price"
        return f'<td class="mute" title="{E(why)}">{E(lab)}<span class="why">{E(short_reason(why))}</span></td>'
    side = ("home" if e > 0 else "away") if mkt != "totals" else ("over" if e > 0 else "under")
    flagged = abs(e) >= FLAG_MIN_EDGE_PP and isinstance(m.get("qa"), (int, float)) and m["qa"] <= FLAG_MAX_QUOTE_AGE_S
    cls = "flag" if flagged else "mute"
    if flagged and m.get("priceable") is not True:
        cls = "flagw"
    tip = (f"model {fmt_num((m.get('model') or 0) * 100)}% vs fair {fmt_num((m.get('fair') or 0) * 100)}% "
           f"({'home/over' if True else ''} side frame); quote {fmt_num(m.get('qa'), 0)} s old; "
           f"{'priceable' if m.get('priceable') else 'withheld: ' + str(m.get('withheld'))}")
    w = "" if m.get("priceable") else f' <span class="why">{E(short_reason(m.get("withheld")))}</span>'
    return f'<td class="{cls}" title="{E(tip)}">{E(lab)}{e:+.1f} {side}{w}</td>'


REASON_SHORT = {
    "prob_interval_swamps_edge": "noise > gap", "segment_pricing_disabled": "segment off",
    "live_resim_published_no_distribution_for_this_market": "no dist", "no_two_sided_market_price": "one-sided",
    "segment_is_not_full_game": "segment", "live_margin_published_for_display_only": "display only",
    "model_projected_final_below_points_scored": "proj < scored",
}


def short_reason(r: Any) -> str:
    if not r:
        return ""
    return REASON_SHORT.get(str(r), str(r).replace("_", " ")[:18])


def game_rows(area: str, sport: str, scan: dict[str, Any], now: dt.datetime, pbp: bool,
              context: dict[str, Any] | None = None) -> tuple[str, int, int]:
    games = []
    for eid, g in (scan.get("games") or {}).items():
        ls = parse_iso(g.get("live_state_as_of")) or parse_iso(g.get("last"))
        live = ls is not None and (now - ls).total_seconds() <= LIVE_STATE_FRESH_S
        if not live and g.get("last_row_game_state") == "live":
            # Re-sim refused (12-06: WSH @ TEN after a key player went out): the model state froze, but the game is
            # still being written as live. Live by its newest row; the state time shown stays the frozen one.
            last_row = parse_iso(g.get("last"))
            live = last_row is not None and (now - last_row).total_seconds() <= LIVE_STATE_FRESH_S
        if live and sport == "soccer" and g.get("game_pk") in (scan.get("_finals") or ()):
            live = False  # final per the live_state match_box: not live, so never STALE
        if live and (sport, str(g.get("away") or "").strip().lower(),
                     str(g.get("home") or "").strip().lower()) in (scan.get("_chip_finals") or ()):
            live = False  # final per the board's game chips: not live, so never STALE
        games.append((not live, -(ls.timestamp() if ls else 0), eid, g, live, ls))
    games.sort()
    out, n_live, n_flags = [], 0, 0
    stale_games = []
    for i, (_, _, eid, g, live, ls) in enumerate(games):
        n_live += live
        last_row = parse_iso(g.get("last"))
        row_age = (now - last_row).total_seconds() if last_row else None
        stale = bool(live and row_age is not None and row_age > LIVE_ROW_STALE_S)
        if stale:
            stale_games.append(f"{g.get('away')} @ {g.get('home')} ({int(row_age // 60)} min)")
        hs = g.get("state_home_score", g.get("home_score"))
        aw = g.get("state_away_score", g.get("away_score"))
        try:
            hs_i, aw_i = int(hs), int(aw)
        except (TypeError, ValueError):
            hs_i = aw_i = None
        frac = elapsed_fraction(sport, g.get("state_period"), g.get("state_clock_seconds"))
        per = g.get("state_period")
        clk = g.get("state_clock_seconds")
        clock = period_label(sport, per, clk)
        state = (f"{E(str(aw))}-{E(str(hs))} <span class='mute'>{E(clock)}"
                 f"{' &middot; ' + format(frac * 100, '.0f') + '%' if frac is not None else ''}</span>")
        if hs_i is not None:
            margin = hs_i - aw_i
            shape = ("blowout" if abs(margin) >= 13 else "close" if abs(margin) <= 5 else "two-score"
                     if sport in ("nfl", "ncaaf") and abs(margin) <= 16 else "lead")
            if sport in ("nhl", "soccer"):
                shape = "level" if margin == 0 else ("one goal" if abs(margin) == 1 else "multi-goal")
            shape_txt = f"{margin:+d} {shape}"
        else:
            shape_txt = "-"
        lat = g.get("latest") or {}
        tot = lat.get("totals") or {}
        pace = "-"
        if hs_i is not None and frac and frac >= 0.08 and sport not in ("nhl", "soccer"):
            proj = (hs_i + aw_i) / frac
            line = tot.get("line")
            pace = (f"{proj:.0f} <span class='mute'>model {fmt_num(tot.get('total'), 0)}"
                    f" / line {fmt_num(line, 1)}</span>")
        flags = g.get("flags") or {}
        nf = sum(flags.values())
        n_flags += nf
        fw = g.get("flags_withheld") or {}
        ftip = ", ".join(f"{k}: {v}" for k, v in sorted(flags.items())) + (
            " | withheld: " + ", ".join(f"{short_reason(k)} {v}" for k, v in sorted(fw.items())) if fw else "")
        flag_txt = (f"<td title='{E(ftip)}'>{nf}<span class='mute'> ({g.get('flags_priceable', 0)} priceable)</span></td>"
                    if nf else "<td class='mute'>0</td>")
        ctx = context_cells((context or {}).get(eid)) if pbp else ""
        badge = ("<span class='live'>LIVE</span> " if live else "") + (
            f"<span class='stale' title='newest ledger row {int(row_age // 60)} min old'>STALE</span> " if stale else "")
        more = "" if live or i < GAMES_SHOWN else " class='more'"
        out.append(
            f"<tr{more}><td>{badge}{E(str(g.get('away') or '?'))} <span class='mute'>@</span> {E(str(g.get('home') or '?'))}"
            f"<div class='mute small'>state {E(ct_str(ls, '%I:%M %p')) if ls else '-'}</div></td>"
            f"<td>{state}</td><td>{E(shape_txt)}</td><td>{pace}</td>"
            f"{edge_cell(lat.get('h2h'), 'h2h')}{edge_cell(lat.get('spreads'), 'spreads')}"
            f"{edge_cell(lat.get('totals'), 'totals')}{flag_txt}{ctx}</tr>")
    scan["_stale_games"] = stale_games
    return "".join(out), n_live, n_flags


def live_table(area: str, sport: str, scan: dict[str, Any], now: dt.datetime, root: str,
               context: dict[str, Any] | None = None, span: str | None = None) -> str:
    lab = SPORT_LABEL.get(sport, sport)
    if not scan.get("file"):
        return f"<h4>{E(lab)} live edge context</h4><p class='mute'>No live ledger on the fleet.</p>"
    age_h = (now.timestamp() - scan.get("mtime", 0)) / 3600
    slate = scan["file"].replace("live_gameline_ledger_", "").replace(".jsonl", "")
    if age_h > SLATE_SHOWN_FOR_H:
        return (f"<h4>{E(lab)} live edge context</h4><p class='mute'>No live games since the {E(slate)} slate "
                f"(ledger last written {age_text(age_h)} ago).</p>")
    pbp = area in BASKETBALL_CONTEXT
    if sport == "soccer":
        scan["_finals"] = soccer_final_ids(root)
    scan["_chip_finals"] = chip_final_matchups(slate)
    rows, n_live, n_flags = game_rows(area, sport, scan, now, pbp, context)
    ctx_head = "<th>FG% (eFG)</th><th>in bonus</th><th>foul trouble</th>" if pbp else ""
    pbp_note = ""
    if pbp:
        pbp_note = ("<p class='note'>FG% / bonus / foul trouble come from the play-by-play capture at the game's "
                    "newest graded flag, oriented to that flag (+ = in its favour; hover for the flag). The capture "
                    "is a graded backfill" + (f" covering {E(span)}" if span else " (no capture file yet)")
                    + ", so a game on a slate it has not reached says \"no captured flag\".</p>")
    return (f"<h4>{E(lab)} live edge context <span class='mute'>slate {E(slate)} &middot; "
            f"{len(scan.get('games') or {})} games, {n_live} live now, {n_flags} flags today &middot; "
            f"{scan.get('rows', 0):,} ledger rows read</span></h4>"
            "<div class='scroll'><table><thead><tr><th>game</th><th>last state seen (away-home, clock, % played)</th><th>shape</th>"
            "<th>pace (proj. total)</th><th>ML gap</th><th>spread gap</th><th>total gap</th><th>flags today</th>"
            f"{ctx_head}</tr></thead><tbody>{rows}</tbody></table></div>"
            + (f"<button class='toggle' onclick=\"this.parentNode.classList.toggle('showall');"
               f"this.textContent=this.parentNode.classList.contains('showall')?'show fewer':'show all "
               f"{len(scan.get('games') or {})} games'\">show all {len(scan.get('games') or {})} games</button>"
               if len(scan.get("games") or {}) > GAMES_SHOWN else "") +
            "<p class='note'>Gap = model minus the book's no-vig fair, in points, on the current main line "
            "(home side for ML and spread, over for totals; the label names the side it favours). "
            "<span class='flag'>Green</span> is a flag the rail would show (&ge; 3 pp, quote &le; 120 s) that is "
            "priceable; <span class='flagw'>amber</span> is a flag withheld from pricing, with the reason. "
            "Spread lines are in the ledger frame (home covers when home minus away exceeds the line). "
            "Pace = points so far divided by the share of regulation played. A game drops its LIVE badge 15 min "
            "after its last live state, so after the slate the row is the last state seen, not the final.</p>" + pbp_note)


def accuracy_table(sport: str, rows: list[dict[str, Any]]) -> str:
    lab = SPORT_LABEL.get(sport, sport)
    if not rows:
        return f"<p class='mute'>{E(lab)}: no nightly live accuracy rows.</p>"
    body = []
    for r in rows:
        a, p = r.get("all_records") or {}, r.get("priceable_only") or {}

        def d(x: dict[str, Any]) -> str:
            v = x.get("model_minus_market_brier")
            n = (x.get("model") or {}).get("n")
            if not isinstance(v, (int, float)):
                return "<td class='mute'>-</td>"
            return f"<td class='{'good' if v < 0 else 'bad'}'>{v:+.4f} <span class='mute'>n {n}</span></td>"

        body.append(f"<tr><td>{E(str(r.get('date')))}</td><td>{r.get('games_with_outcome', '-')}</td>{d(a)}{d(p)}</tr>")
    return (f"<h4>{E(lab)} nightly live accuracy <span class='mute'>model minus market Brier, "
            "negative = model better</span></h4><table class='narrow'><thead><tr><th>slate</th><th>games</th>"
            f"<th>all rows</th><th>priceable only</th></tr></thead><tbody>{''.join(body)}</tbody></table>")


def edge_accuracy_table(sport: str, data: dict[str, Any] | None, src: str | None) -> str:
    if not data:
        return ""
    rep = data.get("report") or {}
    meta = data.get("meta") or {}
    rows = []
    # rail_shown (added 12-02 by the tracker): "<sport> | market | segment | shown|not_shown" -- flags the rail
    # page actually showed vs priced but not shown.
    for group in ("sport_market", "rail_shown", "sport_market_phase"):
        for key, c in sorted((rep.get(group) or {}).items()):
            if not key.startswith(sport + " |"):
                continue
            if c.get("status") != "MEASURED":
                continue
            ci = c.get("hit_minus_fair_pp_ci") or [None, None]
            hm = c.get("hit_minus_fair_pp")
            cls = "good" if isinstance(ci[0], (int, float)) and ci[0] > 0 else (
                "bad" if isinstance(ci[1], (int, float)) and ci[1] < 0 else "")
            rows.append(f"<tr><td>{E(key[len(sport) + 3:])}</td><td>{c.get('n')}</td><td>{c.get('games')}</td>"
                        f"<td class='{cls}'>{fmt_num(hm)} <span class='mute'>[{fmt_num(ci[0])}, {fmt_num(ci[1])}]"
                        f"</span></td><td>{fmt_num(c.get('hit_minus_model_pp'))}</td><td>{E(str(c.get('verdict', '')))}"
                        "</td></tr>")
    ref = ((meta.get("refusals") or {}).get(sport) or {})
    ref_txt = ""
    if ref:
        tot = sum(v for v in ref.values() if isinstance(v, (int, float)))
        ref_txt = ("<p class='note'>Rows by outcome: " + ", ".join(
            f"{E(k.replace('_', ' '))} {v:,} ({v / tot * 100:.0f}%)" for k, v in sorted(ref.items(), key=lambda x: -x[1])
            if isinstance(v, (int, float))) + "</p>") if tot else ""
    if not rows:
        why = ("no soccer final-score source yet" if sport == "soccer" else
               "no graded cells for this sport in the tracker's newest run")
        return (f"<h4>{E(SPORT_LABEL.get(sport, sport))} MODEL &ne; LINE edge accuracy</h4>"
                f"<p class='mute'>Not graded: {E(why)}.</p>" + ref_txt)
    return ref_txt + (f"<h4>{E(SPORT_LABEL.get(sport, sport))} MODEL &ne; LINE edge accuracy <span class='mute'>"
            f"{E(str(meta.get('start')))} to {E(str(meta.get('end')))}, flags graded against finals "
            f"&middot; {E(os.path.basename(src or ''))}</span></h4><div class='scroll'><table class='narrow'><thead><tr>"
            "<th>market | segment [| shown on rail or phase]</th><th>flags</th><th>games</th><th>hit minus fair, pp [95% CI]</th>"
            f"<th>hit minus model, pp</th><th>verdict</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            "<p class='note'>A cell is a lead, not a proven edge: many cells are read at once. Green means the "
            "whole interval is above the fair price.</p>")


STYLE = """
:root{--bg:#f6f5f1;--card:#fff;--ink:#1c1b19;--mute:#6b6862;--line:#e2dfd8;--good:#1f7a4d;--bad:#b3412e;
--warn:#a86b00;--accent:#2f6f5e;--flagbg:#e3f3ea;--warnbg:#fbf0d9}
@media (prefers-color-scheme:dark){:root{--bg:#151514;--card:#1e1e1c;--ink:#ecebe7;--mute:#a19e97;--line:#33322f;
--good:#6cc59a;--bad:#e8806c;--warn:#e0b050;--accent:#6cc2a8;--flagbg:#1d3a2c;--warnbg:#3b3018}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{padding:14px 20px;border-bottom:1px solid var(--line);background:var(--card)}
h1{font-size:18px;margin:0 0 4px}h2{font-size:16px;margin:0}h4{font-size:14px;margin:18px 0 6px}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.chips a{padding:3px 10px;border:1px solid var(--line);border-radius:999px;color:var(--ink);text-decoration:none;
font-size:13px}.chips a.warn{border-color:var(--warn);color:var(--warn)}
main{padding:16px 20px;display:grid;gap:16px}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;scroll-margin-top:8px}
section:target{outline:2px solid var(--accent)}
.head{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:baseline}
.mute{color:var(--mute)}.small{font-size:12px}.note{color:var(--mute);font-size:12px;margin:6px 0 0}
.need{margin:6px 0 4px}
table{border-collapse:collapse;width:100%;font-size:13px}table.narrow{width:auto}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);vertical-align:top;white-space:nowrap}
th{color:var(--mute);font-weight:500}.scroll{overflow-x:auto}
td.flag,span.flag{background:var(--flagbg);color:var(--good)}td.flagw,span.flagw{background:var(--warnbg);color:var(--warn)}
.good{color:var(--good)}.bad{color:var(--bad)}.why{font-size:11px;color:var(--mute)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
.dot.ok{background:var(--good)}.dot.stale{background:var(--warn)}.dot.missing{background:var(--bad)}
.live{font-size:11px;font-weight:600;color:#fff;background:var(--bad);border-radius:4px;padding:0 4px}
ul.feeds{list-style:none;padding:0;margin:4px 0;columns:2 340px}ul.feeds li{break-inside:avoid;padding:1px 0}
a{color:var(--accent)}
.stale{font-size:11px;font-weight:600;color:#fff;background:var(--warn);border-radius:4px;padding:0 4px}
tr.more{display:none}.showall tr.more{display:table-row}
button.toggle{font:inherit;font-size:12px;margin-top:6px;padding:3px 10px;border:1px solid var(--line);border-radius:6px;
background:transparent;color:var(--accent);cursor:pointer}
.attn{margin-top:10px;padding:8px 12px;border:1px solid var(--warn);border-radius:8px;background:var(--warnbg)}
.attn ul{margin:4px 0 0;padding-left:18px}
.owed{margin:6px 0;padding:6px 10px;border-left:3px solid var(--accent);background:var(--bg);font-size:13px}
.owed ul{margin:2px 0 0;padding-left:18px}.attn li.bad{color:var(--bad)}.allok{margin:10px 0 0;color:var(--good)}
ul.flags{margin:4px 0;padding-left:18px;font-size:13px}
"""


def render(ctx: dict[str, Any]) -> str:
    now = ctx["now"]
    secs, chips = [], []
    att = ctx.get("attention") or []
    for a in ctx["areas"]:
        area = a["area"]
        feeds = ctx["feeds"].get(area, [])
        bad = [f for f in feeds if f["state"] != "ok"]
        chips.append(f'<a href="#area-{E(area)}" class="{"warn" if bad else ""}">{E(area)}'
                     f'{" &middot; " + str(len(bad)) if bad else ""}</a>')
        lane = ctx["lanes"].get(a["owner"]) if a["owner"] not in ("-", "") else None
        kids = sorted(n for n, l in ctx["lanes"].items() if l.get("area") == area and n != a["owner"])
        owner_txt = (f"owner lane <b>{E(a['owner'])}</b>" if a["owner"] not in ("-", "")
                     else f"no owner lane yet, caretaker <b>{E(a['caretaker'])}</b>")
        last = (lane or {}).get("last")
        last_txt = (f"<div class='mute small'>newest owner-block line: {E(last[0])} {E(last[1])} "
                    f"{E(last[2][:160])}{'&hellip;' if len(last[2]) > 160 else ''}</div>") if last else ""
        routes = [r.strip(" `") for r in a["routes"].split(";") if r.strip(" `-")]
        links = " ".join(f'<a href="{APP}{E(r)}">{E(r)}</a>' for r in routes if not r.startswith("/api"))
        if area in AREA_TABS:
            k, t = AREA_TABS[area]
            links += f' &middot; hub tab <a href="#" onclick="try{{parent.show(\'{k}\')}}catch(e){{}};return false">{E(t)}</a>'
        feed_li = "".join(
            f"<li><span class='dot {f['state']}'></span>{E(f['label'])} <span class='mute'>{age_text(f['age_h'])}"
            f"{' (stale: clock ' + age_text(f['clock']) + ')' if f['state'] == 'stale' else ''}</span></li>"
            for f in feeds)
        owed = sorted((lane or {}).get("owed") or [], key=lambda x: x[1], reverse=True)[:3]
        owed_txt = ("<div class='owed'><b>Owed / queued</b> <span class='mute'>(owner-block lines naming OWED, QUEUE, "
                    "DUE, NEXT, BLOCKED, WAITING or LOAD YES, newest first)</span><ul>"
                    + "".join(f"<li>{E(o[1])} <b>{E(o[0][:40])}</b> {E(o[2][:220])}{'&hellip;' if len(o[2]) > 220 else ''}"
                              "</li>" for o in owed) + "</ul></div>") if owed else ""
        body = [f"<div class='head'><h2>{E(area)}</h2><span class='mute'>{owner_txt} &middot; "
                f"{len(kids)} open child lane{'s' if len(kids) != 1 else ''}"
                f"{': ' + E(', '.join(kids)) if kids else ''}</span><span>{links}</span></div>", last_txt, owed_txt,
                f"<p class='need'>{E(getattr(ctx['panels'].get(area), 'NEEDS', None) or AREA_NEEDS.get(area, ''))}</p>"]
        if feed_li:
            body.append(f"<ul class='feeds'>{feed_li}</ul>")
        for sport in AREA_SPORTS.get(area, []):
            scan = ctx["scans"].get(sport)
            if scan is not None:
                body.append(live_table(area, sport, scan, now, ctx["root"], ctx["context"], ctx["context_span"]))
            body.append(cheat_sport_line(sport, ctx.get("review")))
            body.append(edge_size_table(sport, ctx["edge"]))
            body.append(edge_accuracy_table(sport, ctx["edge"], ctx["edge_src"]))
            if area in BASKETBALL_CONTEXT:
                body.append(context_feature_table(sport, ctx["context_cells"]))
            body.append(accuracy_table(sport, ctx["acc"].get(sport, [])))
        if area in ("intelligence", "surfaces", "board"):
            body.append(intelligence_panel(ctx.get("intel") or [], now))
        if area in ("board", "surfaces", "evaluation"):
            body.append(suggested_set_panel(ctx["root"]))
        if area == "live-rail":
            for sport in ("nba", "ncaab", "wncaab", "nfl", "nhl"):
                body.append(edge_size_table(sport, ctx["edge"]))
        if area in ("evaluation",):
            body.append(scorecard_panel(ctx["root"]))
            for sport in ("nba", "ncaab", "wncaab", "nhl", "nfl", "soccer"):
                body.append(accuracy_table(sport, ctx["acc"].get(sport, [])[:3]))
        if area == "cheat-sheets":
            body.append(cheat_review_panel(ctx.get("review")))
            rows = "".join(f"<tr><td>{E(str(d['date']))}</td><td>{d['won']}-{d['lost']}"
                           f"{'-' + str(d['other']) if d['other'] else ''}</td>"
                           f"<td class='{'good' if d['units'] > 0 else 'bad'}'>{d['units']:+.2f}</td></tr>"
                           for d in ctx["cheat"])
            tot = sum(d["units"] for d in ctx["cheat"])
            body.append("<h4>Cross-sport tickets, last graded days <span class='mute'>W-L(-other), units at 1u "
                        f"stake; {len(ctx['cheat'])} days {tot:+.2f}u</span></h4><table class='narrow'><thead><tr>"
                        f"<th>slate</th><th>record</th><th>units</th></tr></thead><tbody>{rows}</tbody></table>")
        if area == "ledger":
            per = {}
            for n, l in ctx["lanes"].items():
                per[l.get("area") or "(no area)"] = per.get(l.get("area") or "(no area)", 0) + 1
            rows = "".join(f"<tr><td>{E(k)}</td><td>{v}</td></tr>" for k, v in sorted(per.items(), key=lambda x: -x[1]))
            body.append(f"<h4>Open lanes per area <span class='mute'>{len(ctx['lanes'])} open, from lanes.md "
                        f"read from {E(ctx.get('lanes_src', 'checkout'))}</span></h4><table class='narrow'><thead><tr>"
                        f"<th>area</th><th>open lanes</th></tr></thead><tbody>{rows}</tbody></table>")
        if area in ctx["panels"]:
            body.append(render_panel(area, ctx["panels"][area], ctx))
        n_att = sum(1 for it in att if it[1] == area)
        if n_att:
            chips[-1] = chips[-1].replace(f"#area-{E(area)}\" class=\"\"", f"#area-{E(area)}\" class=\"warn\"")
        secs.append(f"<section id='area-{E(area)}'>{''.join(body)}</section>")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'><meta http-equiv='refresh' content='300'>"
            f"<title>Owner Watch</title><style>{STYLE}</style></head><body><header><h1>Owner Watch</h1>"
            f"<div class='mute'>One panel per owner area (.syndicate/owners.md). Built {E(ct_str(now))} from the "
            f"fleet data root, read-only. Chips with a count have stale or missing feeds.</div>"
            f"<nav class='chips'>{''.join(chips)}</nav>{attention_html(att)}</header><main>{''.join(secs)}</main>"
            "</body></html>\n")


def attention_html(att: list[tuple[str, str, str]]) -> str:
    if not att:
        return "<p class='allok'>Nothing needs attention: every feed is inside its clock and no live game is stale.</p>"
    li = "".join(f"<li class='{lv}'><a href='#area-{E(a)}'>{E(a)}</a> {E(t)}</li>" for lv, a, t in att[:14])
    more = f"<li class='mute'>and {len(att) - 14} more</li>" if len(att) > 14 else ""
    return f"<div class='attn'><b>Needs attention ({len(att)})</b><ul>{li}{more}</ul></div>"


# ------------------------------------------------------------------------------------------------------- main
def build(data_root: str, repo: Path, out_dir: Path) -> tuple[str, dict[str, Any]]:
    now = dt.datetime.now(dt.timezone.utc)
    _DIR_CACHE.clear()
    suggested_set_panel.cache_clear()
    scorecard_panel.cache_clear()
    cache_dir = out_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    stage: dict[str, float] = {}
    t0 = time.time()
    lanes_path = repo / ".syndicate" / "lanes.md"
    owners_md = git_show(repo, ".syndicate/owners.md")
    lanes_md = git_show(repo, ".syndicate/lanes.md")
    lanes_src = "origin/main"
    if owners_md is None or lanes_md is None:
        # newline="" + CRLF->LF, as scripts/ledger_io.read_ledger does: a bare CR in a ledger line is not a
        # line break (tests/test_ledger_writers_byte_safe.py). This file is installed standalone, so no import.
        def _read_md(path: Path) -> str:
            with open(path, encoding="utf-8", errors="replace", newline="") as fh:
                return fh.read().replace("\r\n", "\n")

        owners_md = _read_md(repo / ".syndicate" / "owners.md")
        lanes_md = _read_md(lanes_path)
        lanes_src = "checkout"
    areas = parse_owners(owners_md)
    panels = load_panels(Path(__file__).resolve().parent, [a["area"] for a in areas])
    stage["ledger_md"] = round(time.time() - t0, 2)
    t0 = time.time()
    feeds = {}
    for a in areas:
        extra = getattr(panels.get(a["area"]), "FEEDS", None) or []
        feeds[a["area"]] = [dict(label=label, **no_game_day_credit(feed_status(data_root, pat, st, now.timestamp(), str(out_dir)),
                                                               label, data_root, now.timestamp()))
                            for label, pat, st in list(AREA_FEEDS.get(a["area"], [])) + list(extra)]
    stage["feeds"] = round(time.time() - t0, 2)
    scans, acc, timings = {}, {}, {}
    for sports in AREA_SPORTS.values():
        for sp in sports:
            t = time.time()
            try:
                scans[sp] = scan_sport(data_root, sp, cache_dir)
            except OSError as exc:
                scans[sp] = {"sport": sp, "file": None, "games": {}, "error": str(exc)}
            acc[sp] = nightly_accuracy(data_root, sp)
            timings[sp] = round(time.time() - t, 2)
    t0 = time.time()
    edge, edge_src = load_edge_accuracy(out_dir)
    context, context_cells_, context_span = load_edge_context(out_dir, cache_dir)
    ctx = {"now": now, "areas": areas, "feeds": feeds, "lanes": parse_lanes(lanes_md),
           "lanes_mtime": lanes_path.stat().st_mtime, "scans": scans, "acc": acc, "root": data_root,
           "edge": edge, "edge_src": edge_src, "cheat": cheat_sheet_days(data_root),
           "context": context, "context_cells": context_cells_, "context_span": context_span,
           "review": load_review(data_root), "intel": intelligence_history(data_root),
           "out_dir": str(out_dir), "repo": str(repo), "lanes_md": lanes_md, "lanes_src": lanes_src, "panels": panels}
    stage["inputs"] = round(time.time() - t0, 2)
    t0 = time.time()
    # Render the sport tables once first: game_rows records each sport's stale live games, which the attention
    # summary at the top reads. The second render carries the summary.
    render(ctx)
    ctx["attention"] = attention_items(ctx)
    page = render(ctx)
    stage["render"] = round(time.time() - t0, 2)
    return page, {"timings": timings, "stages": stage, "panels": ctx.get("panel_seconds", {}), "areas": len(areas),
                  "lanes": lanes_src, "edge_src": edge_src}


def write_fleet_copy(page: str, data_root: str, *, retry_wait_s: float = 2.0) -> str:
    """Atomic copy onto the fleet data root, `reports/owner_watch/index.html`: the web app's `/ops/dashboards`
    Owners tab serves that file (2026-12-03, the app is the one place to look; same pattern as engine_watch).
    Best effort: a failed copy is logged and never fails the local build. Returns "ok", "ok(retry)" or the error.

    One retry (12-04): at 10:13 CST the copy over \\wsl.localhost failed with a bare `FAILED(PermissionError)`
    under host paging, and the next run copied fine. The error now names the step and the message, and the tmp
    file is removed on failure."""
    target = Path(data_root) / "reports" / "owner_watch" / "index.html"
    tmp = target.with_name("index.html.tmp")
    first = ""
    for attempt in (1, 2):
        step = "mkdir"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            step = "write_tmp"
            with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(page)
            step = "replace"
            os.replace(tmp, target)
            return "ok" if attempt == 1 else f"ok(retry after {first})"
        except OSError as exc:
            err = f"{type(exc).__name__}@{step}: {str(exc)[:200]}"
            try:
                tmp.unlink()
            except OSError:
                pass
            if attempt == 2:
                return f"FAILED({err}; first: {first})" if first and first != err else f"FAILED({err})"
            first = err
            time.sleep(retry_wait_s)
    return "FAILED(unreachable)"


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", default=os.environ.get("OWNER_WATCH_DATA_ROOT", DEFAULT_DATA_ROOT))
    ap.add_argument("--repo", default=os.environ.get("OWNER_WATCH_REPO", DEFAULT_REPO))
    ap.add_argument("--out-dir", default=os.environ.get("OWNER_WATCH_OUT_DIR", DEFAULT_OUT_DIR))
    args = ap.parse_args(list(argv) if argv is not None else None)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "build.log"
    lock = out_dir / "build.lock"
    try:  # one build at a time; a lock older than 10 min is a dead build's and is taken over
        if lock.exists() and time.time() - lock.stat().st_mtime < 600:
            print("skip: another build holds build.lock", flush=True)
            return 0
        lock.write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        pass
    t = time.time()
    try:
        page, info = build(args.data_root, Path(args.repo), out_dir)
        tmp = out_dir / "index.html.tmp"
        tmp.write_text(page, encoding="utf-8")
        os.replace(tmp, out_dir / "index.html")
        fleet = write_fleet_copy(page, args.data_root)
        msg, rc = f"ok {len(page)} bytes in {time.time() - t:.1f}s fleet_copy={fleet} {json.dumps(info)}", 0
    except Exception as exc:  # noqa: BLE001 - a failed build must log, not kill the hub task
        msg, rc = f"FAILED {type(exc).__name__}: {exc}", 1
    try:
        lines = log.read_text(encoding="utf-8").splitlines()[-299:] if log.exists() else []
        lines.append(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}")
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
    try:
        lock.unlink()
    except OSError:
        pass
    print(msg, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
