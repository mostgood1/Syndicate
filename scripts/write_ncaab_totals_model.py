"""Writer for the men's NCAAB totals MODEL file the question engine reads: `<data root>/scenario/ncaab_totals_model.json` (rewritten rarely; the live state and book lines come from other files).
Offline / worker only (reads the 2025-26 ESPN play-by-play corpus; the web does no computation). Read only for everything else. Betting change no.
  python scripts/write_ncaab_totals_model.py --corpus <data root>/ncaab_source/data/pbp_corpus/pbp_corpus_2026.jsonl.gz [--out path]
Schema (v1), top level: v, updated, source, sport, sample_definition, contract (the field list: where each number comes from and whether it is tested), evidence (what the blind-bet tests found),
tables (points still to come from a given score and clock: first-half total, game total from the first half, game total from the second half; by margin band and conference flag; plus bonus splits)."""
from __future__ import annotations

import argparse
import gzip
import json
import os
import statistics as S
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

L_H1 = (18, 15, 12, 10, 8, 6, 4, 2)
L_H2 = (18, 15, 12, 10, 8, 7, 6, 5, 4, 3, 2, 1)
BANDS = (("0-2", 0, 2), ("3-5", 3, 5), ("6-9", 6, 9), ("10-14", 10, 14), ("15-19", 15, 19), ("20+", 20, 999))
FOUL = 519
MIN_N = 30


def q(sorted_vals, p):
    return sorted_vals[min(len(sorted_vals) - 1, int(p * len(sorted_vals)))]


def stats(rows):
    to_go = sorted(r[0] for r in rows)
    co = [r[1] for r in rows]
    n = len(rows)
    out = {"n": n, "mean": round(S.fmean(to_go), 2), "sd": round(S.pstdev(to_go), 2), "p10": q(to_go, .10), "p90": q(to_go, .90),
           "mean_clock_only": round(S.fmean(co), 2), "mean_minus_clock_only": round(S.fmean(r[0] - r[1] for r in rows), 2)}
    return out


def ols(rows):
    xs = [r[1] for r in rows]; ys = [r[0] for r in rows]
    mx, my = S.fmean(xs), S.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return None
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    res = [y - (a + b * x) for x, y in zip(xs, ys)]
    return {"intercept": round(a, 2), "slope_on_clock_only": round(b, 3), "resid_sd": round(S.pstdev(res), 2)}


def spot(plays, ix, period, left_s):
    """State just before the first play of `period` with clock <= left_s: (home, away, seconds_left, index) or None."""
    prev = None
    for i, p in enumerate(plays):
        if p[ix["period"]] != period:
            prev = p if p[ix["period"]] < period else prev
            continue
        if p[ix["clock"]] <= left_s:
            return None if prev is None or prev[ix["period"]] != period else (prev[ix["home"]], prev[ix["away"]], max(float(prev[ix["clock"]]), left_s), i)
        prev = p
    return None


def build(corpus):
    cells = defaultdict(list)       # (ctx, L, band|all|bonus..., conf) -> rows (to_go, clock_only)
    n_games = 0
    ot_extra = []
    for line in gzip.open(corpus, "rt"):
        d = json.loads(line)
        if d["phase"] not in ("regular", "conf_tournament") or not d["check"].get("pbp_final_matches"):
            continue
        key = "CONFT" if d["phase"] == "conf_tournament" else ("CONF" if d["conference_game"] else "NONCONF")
        pl = d["plays"]
        ix = {c: i for i, c in enumerate(d["plays_cols"])}
        p1 = [p for p in pl if p[ix["period"]] == 1]
        p2 = [p for p in pl if p[ix["period"]] == 2]
        if not p1 or not p2:
            continue
        h1_total = p1[-1][ix["home"]] + p1[-1][ix["away"]]
        reg_total = p2[-1][ix["home"]] + p2[-1][ix["away"]]
        final = d["home"]["score"] + d["away"]["score"]
        n_games += 1
        ot_extra.append(final - reg_total)
        for ctx, period, grid in (("h1_total", 1, L_H1), ("game_total_from_h1", 1, L_H1), ("game_total_from_h2", 2, L_H2)):
            for L in grid:
                st = spot(pl, ix, period, L * 60.0)
                if not st:
                    continue
                h, a, r, i = st
                so_far = h + a
                elapsed = (1200.0 if period == 1 else 2400.0) - r if period == 2 else 1200.0 - r
                if elapsed <= 0:
                    continue
                end_left = r if ctx == "h1_total" else (r + 1200.0 if period == 1 else r)
                target = h1_total if ctx == "h1_total" else final
                row = (target - so_far, so_far / elapsed * end_left)
                margin = abs(h - a)
                fouls = {"h": 0, "a": 0}
                for p in pl[:i]:
                    if p[ix["period"]] == period and p[ix["type"]] == FOUL and p[ix["team"]] in fouls:
                        fouls[p[ix["team"]]] += 1
                nb = (fouls["h"] >= 7) + (fouls["a"] >= 7)
                for ck in ("all", key):
                    cells[(ctx, L, "all", ck)].append(row)
                    for name, lo, hi in BANDS:
                        if lo <= margin <= hi:
                            cells[(ctx, L, name, ck)].append(row)
                            if period == 2 or ctx == "h1_total":
                                cells[(ctx, L, f"{name}|bonus_{nb}", ck)].append(row)
                    cells[(ctx, L, f"all|bonus_{nb}", ck)].append(row)
    tables = {}
    for (ctx, L, band, ck), rows in cells.items():
        if len(rows) < MIN_N:
            continue
        cell = stats(rows)
        if band == "all" and ck == "all":
            cell["pace_fit"] = ols(rows)
        tables.setdefault(ctx, {}).setdefault(f"{L}min_left", {}).setdefault(band, {})[ck] = cell
    return tables, n_games, S.fmean(ot_extra)


CONTRACT_FIELDS = [
    # name, source, status, note
    ("game_id (ESPN)", "live", "n/a", "key for every file"),
    ("period, seconds_left, home/away score, margin", "live", "n/a", "state of the game; refuse advice if older than about 60 s"),
    ("team_fouls_in_half, bonus (7+), double_bonus (10+), timeouts", "live", "tested (bonus effect)", "bonus adds about 1 point per close game over the clock alone (floor read, 6,269 games); NOT tested at prices (cells under 30 games)"),
    ("possessions_so_far, points_per_possession, tempo_vs_season", "live", "descriptive", "pace is carried in the tables through mean_clock_only and pace_fit"),
    ("books[].line, over, under, at (age)", "live", "n/a", "from live_total_lines.json; quote cadence for college first-half totals is about 225 s, full game about 92 s (12-08..12-21), so lines can be minutes old"),
    ("expected_points_left, sd, p10, p90, n", "model", "tested as a description of last season; NOT tested as a bet", "tables[ctx][Lmin_left][band][conf_flag]; use the nearest minute row and the margin band; n below 30 is withheld"),
    ("pace_fit (intercept, slope_on_clock_only, resid_sd)", "model", "descriptive", "to_go = intercept + slope * clock_only for the all-games cell; lets a fast or slow game move the number"),
    ("conf_flag (CONF, NONCONF, CONFT)", "model", "descriptive only", "close-game and blowout floors barely differ by conference; price results by conference cannot be read yet (13% of the priced window is conference)"),
    ("bonus_state (0, 1, 2 teams at 7+ fouls)", "model", "tested on the floor; not at prices", "bands like '3-5|bonus_2'; second half of the period only"),
    ("similar_games (up to 20)", "not provided", "not built", "needs a per-game index; will come as a separate file if wanted"),
    ("pregame: season and last-10 pace, ppg, first-half share, over rates", "not provided", "not built", "needs a 2026-27 team table; not in v1"),
    ("expected change in the fair total over 2 and 5 minutes", "not provided", "not built", "can be derived from consecutive minute rows (the 'mean' difference) but the tables only carry whole-minute steps"),
]

EVIDENCE = {
    "headline": "Blind bets on late-game college totals have not paid at real prices. The 20+ lead under is promising, not proven. Say 'Not proven yet' on every line.",
    "floor_2025_26": {"games": 6269, "note": "Last 5:00 of regulation scores +3.1 points over the clock alone in every kind of game (fouling and stopped clocks); the baseline is biased low, so that is not an edge.",
                      "margin_20_plus": "+0.6 over the clock vs +4.7 to +5.0 for margins 6-14: blowouts score about 4 fewer points than medium-margin games",
                      "both_in_bonus_close": "+3.9 [+3.4, +4.4] over 657 games vs +2.9 [+2.3, +3.5] over 451 with neither (about one point)"},
    "price_tests_12_08_to_12_21": {"source": "real DraftKings quotes, ROI after the vig, 12-08..12-21 (mostly non-conference), next quote about 55 s after our tick",
                                   "close_game_over_5:00": "FAILED: week 1 -23% (34 games), week 2 +3.5% (40 games)",
                                   "margin_6_14_over_5:00": "not supported (sign flips)",
                                   "margin_20_plus_under_5:00": "THIN, leaning right: +35% [+6, +62] over 33 games then +15% [-16, +45] over 32; pooled +25% over 65 games; not a pass (60-game floor not met in the confirm week)",
                                   "first_half_total_10:00": "no cell passes; the first-half line was unbiased (actual minus line -0.35 and +0.21 points)",
                                   "conference_and_bonus_cells": "too thin to read (conference 13% of the window; every bonus cell under 30 games)"},
    "forward_reads": {"probe_nights": "12-29, 12-30, 01-02 (per-book full-game prices every 30 s)", "forward_window": "games from 12-27 on, read once on or after 01-12; conference cells read only at 60 or more games"},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    tables, n, ot = build(a.corpus)
    doc = {"v": 1, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": "ESPN play-by-play 2025-26 men's D-I, regular season + conference tournaments (regulation points; game totals include overtime)",
           "sport": "ncaab",
           "sample_definition": {"games": n, "spot": "the state just before the first play of the period with the clock at or below the minute row", "to_go": "points still to come to the end of the first half (h1_total) or to the end of the game incl. overtime (game_total_*)",
                                 "clock_only": "points so far per second elapsed in that span times the seconds left to the target", "bonus_state": "number of teams with 7+ team fouls in the current half before the spot",
                                 "margin_band": "absolute score margin at the spot", "n_floor": MIN_N, "overtime_extra_points_per_game_mean": round(ot, 2)},
           "contract": {"model_file": "<data root>/scenario/ncaab_totals_model.json (this file, rewritten rarely)", "live_files": ["<data root>/scenario/live_total_lines.json (per-book lines, h1 and g, with age)", "live state + fouls: question-engine side (15 s)"],
                        "fields": [{"name": n_, "from": s, "status": st, "note": no} for n_, s, st, no in CONTRACT_FIELDS],
                        "freshness": "refuse advice when the live score or line is older than about 60 s; the fleet's own college state is about 2 minutes old, so use the faster feed for state"},
           "evidence": EVIDENCE, "tables": tables}
    out = Path(a.out) if a.out else None
    if out is None:
        from syndicate.features.shared.refresh_state_store import data_root
        out = Path(data_root()) / "scenario" / "ncaab_totals_model.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    print("wrote", out, os.path.getsize(out), "bytes;", n, "games")


if __name__ == "__main__":
    main()
