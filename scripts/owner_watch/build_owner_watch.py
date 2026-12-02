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

COST. The ledgers run to ~60 MB a day. They are read INCREMENTALLY: a per-sport cache in the output folder keeps the
byte offset and the per-game aggregates, so each run parses only the rows written since the last one. The first run
of a slate parses that day's file once (~30 s for all sports, measured 2026-12-02).

    py -3 scripts/owner_watch/build_owner_watch.py                       # defaults below
    py -3 scripts/owner_watch/build_owner_watch.py --data-root D:/copy --out-dir C:/tmp/ow --repo .
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import html
import json
import os
import re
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
    "live-rail": "Rail Watch (what the rail showed and how its flags graded) and the live feeds behind it.",
    "execution": "Portfolio Watch: the live book, P&L and the daily rollup.",
    "decision-engine": "Engine Watch: gates, reads and the fix queue; the staked-probability fits.",
    "intelligence": "Intelligence state history freshness (the Ask/briefing snapshot path reads it).",
    "cheat-sheets": "Cross-sport tickets: the last graded days' units and record, and the build freshness.",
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
               ("nightly accuracy", "soccer_source/data/live_gameline_accuracy/*.jsonl", 30)],
    "board": [("board builder lock", "reports/board_process/board_builder.lock", 1),
              ("suggested set", "reports/suggested_set/suggested_set_latest.json", 3),
              ("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 1)],
    "live-rail": [("Rail Watch page", "reports/rail_watch/index.html", 24),
                  ("NBA live ledger", "nba_source/data/live_gameline_ledger/*.jsonl", 30),
                  ("NCAAB live ledger", "ncaab_source/data/live_gameline_ledger/*.jsonl", 30)],
    "execution": [("Portfolio Watch page", "reports/portfolio_watch/index.html", 1),
                  ("settlement inputs", "settlement_inputs/*", 24)],
    "decision-engine": [("Engine Watch page", "reports/engine_watch/index.html", 2),
                        ("staked-probability fits", "reports/staked_probability/*", None)],
    "intelligence": [("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 1)],
    "cheat-sheets": [("cross-sport sheet", "cheatsheets_cross/*.json", 24),
                     ("graded days", "cheatsheets_cross/*.graded.json", 30)],
    "evaluation": [("model scorecard", "reports/model_scorecard/model_scorecard_simgap.json", 30),
                   ("weekly backtests", "reports/model_scorecard/weekly/*.json", 24 * 8)],
    "surfaces": [("suggested set", "reports/suggested_set/suggested_set_latest.json", 3),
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
DATED_LINE = re.compile(r"^- ([A-Z][A-Z /-]+?) (\d{4}-\d{2}-\d{2})\b(.*)$")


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
            cur = lanes.setdefault(m.group(1), {"status": m.group(2), "area": None, "last": None}) \
                if m.group(2) == "OPEN" else None
            continue
        if cur is None:
            continue
        if line.startswith("- Area:"):
            cur["area"] = line.split(":", 1)[1].strip().split()[0] if line.split(":", 1)[1].strip() else None
        dm = DATED_LINE.match(line)
        if dm and (cur["last"] is None or dm.group(2) >= cur["last"][1]):
            cur["last"] = (dm.group(1).strip(), dm.group(2), dm.group(3).strip(" :-"))
    return lanes


# ----------------------------------------------------------------------------------------------------- feeds
def feed_status(root: str, pattern: str, stale_h: float | None, now: float, out_dir: str = "") -> dict[str, Any]:
    files = glob.glob(pattern.format(out_dir=out_dir) if pattern.startswith("{out_dir}") else f"{root}/{pattern}")
    newest = None
    for f in files:
        try:
            m = os.path.getmtime(f)
        except OSError:
            continue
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
    g["first"] = min(g.get("first") or rec, rec) if rec else g.get("first")
    if rec >= (g.get("last") or ""):
        g["last"] = rec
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
    if cache.get("file") != os.path.basename(path):
        cache = {"file": os.path.basename(path), "offset": 0, "games": {}, "rows": 0, "bad": 0}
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
        games.append((not live, -(ls.timestamp() if ls else 0), eid, g, live, ls))
    games.sort()
    out, n_live, n_flags = [], 0, 0
    for _, _, eid, g, live, ls in games:
        n_live += live
        hs = g.get("state_home_score", g.get("home_score"))
        aw = g.get("state_away_score", g.get("away_score"))
        try:
            hs_i, aw_i = int(hs), int(aw)
        except (TypeError, ValueError):
            hs_i = aw_i = None
        frac = elapsed_fraction(sport, g.get("state_period"), g.get("state_clock_seconds"))
        per = g.get("state_period")
        clk = g.get("state_clock_seconds")
        clock = (f"P{per} {int(clk) // 60}:{int(clk) % 60:02d}" if per is not None and isinstance(clk, (int, float))
                 else (f"P{per}" if per is not None else ""))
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
        badge = "<span class='live'>LIVE</span> " if live else ""
        out.append(
            f"<tr><td>{badge}{E(str(g.get('away') or '?'))} <span class='mute'>@</span> {E(str(g.get('home') or '?'))}"
            f"<div class='mute small'>state {E(ct_str(ls, '%I:%M %p')) if ls else '-'}</div></td>"
            f"<td>{state}</td><td>{E(shape_txt)}</td><td>{pace}</td>"
            f"{edge_cell(lat.get('h2h'), 'h2h')}{edge_cell(lat.get('spreads'), 'spreads')}"
            f"{edge_cell(lat.get('totals'), 'totals')}{flag_txt}{ctx}</tr>")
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
    if not rows:
        return ""
    return (f"<h4>{E(SPORT_LABEL.get(sport, sport))} MODEL &ne; LINE edge accuracy <span class='mute'>"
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
"""


def render(ctx: dict[str, Any]) -> str:
    now = ctx["now"]
    secs, chips = [], []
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
        body = [f"<div class='head'><h2>{E(area)}</h2><span class='mute'>{owner_txt} &middot; "
                f"{len(kids)} open child lane{'s' if len(kids) != 1 else ''}"
                f"{': ' + E(', '.join(kids)) if kids else ''}</span><span>{links}</span></div>", last_txt,
                f"<p class='need'>{E(AREA_NEEDS.get(area, ''))}</p>"]
        if feed_li:
            body.append(f"<ul class='feeds'>{feed_li}</ul>")
        for sport in AREA_SPORTS.get(area, []):
            scan = ctx["scans"].get(sport)
            if scan is not None:
                body.append(live_table(area, sport, scan, now, ctx["root"], ctx["context"], ctx["context_span"]))
            body.append(edge_accuracy_table(sport, ctx["edge"], ctx["edge_src"]))
            if area in BASKETBALL_CONTEXT:
                body.append(context_feature_table(sport, ctx["context_cells"]))
            body.append(accuracy_table(sport, ctx["acc"].get(sport, [])))
        if area in ("evaluation",):
            for sport in ("nba", "ncaab", "wncaab", "nhl", "nfl", "soccer"):
                body.append(accuracy_table(sport, ctx["acc"].get(sport, [])[:3]))
        if area == "cheat-sheets":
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
                        f"written {E(ct_str(ctx['lanes_mtime']))}</span></h4><table class='narrow'><thead><tr>"
                        f"<th>area</th><th>open lanes</th></tr></thead><tbody>{rows}</tbody></table>")
        secs.append(f"<section id='area-{E(area)}'>{''.join(body)}</section>")
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'><meta http-equiv='refresh' content='300'>"
            f"<title>Owner Watch</title><style>{STYLE}</style></head><body><header><h1>Owner Watch</h1>"
            f"<div class='mute'>One panel per owner area (.syndicate/owners.md). Built {E(ct_str(now))} from the "
            f"fleet data root, read-only. Chips with a count have stale or missing feeds.</div>"
            f"<nav class='chips'>{''.join(chips)}</nav></header><main>{''.join(secs)}</main></body></html>\n")


# ------------------------------------------------------------------------------------------------------- main
def build(data_root: str, repo: Path, out_dir: Path) -> tuple[str, dict[str, Any]]:
    now = dt.datetime.now(dt.timezone.utc)
    cache_dir = out_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    owners_md = (repo / ".syndicate" / "owners.md").read_text(encoding="utf-8", errors="replace")
    lanes_path = repo / ".syndicate" / "lanes.md"
    lanes_md = lanes_path.read_text(encoding="utf-8", errors="replace")
    areas = parse_owners(owners_md)
    feeds = {}
    for a in areas:
        feeds[a["area"]] = [dict(label=label, **feed_status(data_root, pat, st, now.timestamp(), str(out_dir)))
                            for label, pat, st in AREA_FEEDS.get(a["area"], [])]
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
    edge, edge_src = load_edge_accuracy(out_dir)
    context, context_cells_, context_span = load_edge_context(out_dir, cache_dir)
    ctx = {"now": now, "areas": areas, "feeds": feeds, "lanes": parse_lanes(lanes_md),
           "lanes_mtime": lanes_path.stat().st_mtime, "scans": scans, "acc": acc, "root": data_root,
           "edge": edge, "edge_src": edge_src, "cheat": cheat_sheet_days(data_root),
           "context": context, "context_cells": context_cells_, "context_span": context_span}
    return render(ctx), {"timings": timings, "areas": len(areas), "edge_src": edge_src}


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", default=os.environ.get("OWNER_WATCH_DATA_ROOT", DEFAULT_DATA_ROOT))
    ap.add_argument("--repo", default=os.environ.get("OWNER_WATCH_REPO", DEFAULT_REPO))
    ap.add_argument("--out-dir", default=os.environ.get("OWNER_WATCH_OUT_DIR", DEFAULT_OUT_DIR))
    args = ap.parse_args(list(argv) if argv is not None else None)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = out_dir / "build.log"
    t = time.time()
    try:
        page, info = build(args.data_root, Path(args.repo), out_dir)
        tmp = out_dir / "index.html.tmp"
        tmp.write_text(page, encoding="utf-8")
        os.replace(tmp, out_dir / "index.html")
        msg, rc = f"ok {len(page)} bytes in {time.time() - t:.1f}s {json.dumps(info)}", 0
    except Exception as exc:  # noqa: BLE001 - a failed build must log, not kill the hub task
        msg, rc = f"FAILED {type(exc).__name__}: {exc}", 1
    try:
        lines = log.read_text(encoding="utf-8").splitlines()[-299:] if log.exists() else []
        lines.append(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}")
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
    print(msg, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
