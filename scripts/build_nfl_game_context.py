"""Build one NFL game-context row per game and team, back to 1999, with what was known before kickoff marked.

Offline apart from one optional download: it reads the nflverse schedule file from the history pack
(``scripts/collect_nflverse_history_pack.py``, ``schedules/schedules_games.csv.gz``), the nfldata opening lines
(``lines/initial_lines.csv.gz``, 2021 only), and per-season nflverse play-by-play for points by quarter. Play-by-play is
downloaded one season at a time (13-20 MB gz each, 2 s pause), reduced to four columns, and discarded; with
``--pbp-cache DIR`` the reduced files are kept so a rerun downloads nothing. No AI, no keys, off by default.

    ~/venv/bin/python scripts/build_nfl_game_context.py --pack-dir DIR --out-dir DIR2 [--pbp-cache DIR3]

Writes ``nfl_game_context.csv.gz`` (two rows per game: one for each team, ``is_home`` says which) and
``nfl_game_context_columns.json`` (every column with its ``knowable_when``).

Row groups (the JSON has the exact per-column label):
  keys        game_id, season, game_type, week, gameday, team, opponent, is_home
  slot        weekday, kickoff_et, slot (thursday_night, thanksgiving, christmas, sunday_early, sunday_late,
              sunday_night, monday_night, saturday, international_early, other), is_primetime, is_holiday,
              is_international, is_neutral_site         -- PREGAME (the schedule)
  rest/travel days_rest, opp_days_rest, travel_km (team's home base to the site), tz_shift_hours (approximate,
              longitude based), site_known             -- PREGAME (home-base distance, NOT the team's previous city)
  venue       roof, surface, stadium, div_game         -- PREGAME (a retractable roof's real state is known on game day)
  people      qb_name, opp_qb_name, coach, opp_coach, referee  -- PREGAME ONLY IF ANNOUNCED: the file records who
              started / officiated; a late QB change is not visible
  market      spread (team's own, negative = favourite), total_line, moneyline, implied_total, open_spread, open_total
              (open_* only for 2021, one book)         -- closing numbers = PREGAME at kickoff; opening = earlier in week
  weather     temp_actual, wind_actual                 -- ACTUAL weather, NOT a forecast (known after the game)
  outcome     pts_for, pts_against, q1..q4_for/_against, ot_for/_against, overtime, result_margin -- POST-GAME

Limits: travel and tz use the team's current home city (relocated franchises mapped: OAK->LV, SD->LAC, STL->LA),
so it is distance from home base, not from the previous game. Neutral sites use a small venue table; unknown ones
leave travel empty (``site_known`` = 0). Quarter points come from the last cumulative score seen in each quarter.
"""

from __future__ import annotations

import argparse
import gzip
import io
import json
import math
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

UA = "research-collector/1.0"
PBP_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{season}.csv.gz"

HOME_BASE = {  # team -> (lat, lon)
    "ARI": (33.53, -112.26), "ATL": (33.76, -84.40), "BAL": (39.28, -76.62), "BUF": (42.77, -78.79),
    "CAR": (35.23, -80.85), "CHI": (41.86, -87.62), "CIN": (39.10, -84.52), "CLE": (41.51, -81.70),
    "DAL": (32.75, -97.09), "DEN": (39.74, -105.02), "DET": (42.34, -83.05), "GB": (44.50, -88.06),
    "HOU": (29.68, -95.41), "IND": (39.76, -86.16), "JAX": (30.32, -81.64), "KC": (39.05, -94.48),
    "LA": (33.95, -118.34), "LAC": (33.95, -118.34), "LV": (36.09, -115.18), "MIA": (25.96, -80.24),
    "MIN": (44.97, -93.26), "NE": (42.09, -71.26), "NO": (29.95, -90.08), "NYG": (40.81, -74.07),
    "NYJ": (40.81, -74.07), "PHI": (39.90, -75.17), "PIT": (40.45, -80.02), "SEA": (47.60, -122.33),
    "SF": (37.40, -121.97), "TB": (27.98, -82.50), "TEN": (36.17, -86.77), "WAS": (38.91, -76.86),
}
HOME_BASE.update({"OAK": HOME_BASE["LV"], "SD": HOME_BASE["LAC"], "STL": HOME_BASE["LA"]})
# neutral sites seen in the schedule (substring of the stadium name -> (lat, lon)); anything else = unknown
NEUTRAL = {
    "Wembley": (51.556, -0.280), "Tottenham": (51.604, -0.066), "Twickenham": (51.456, -0.341),
    "Maracana": (-22.912, -43.230), "Stade de France": (48.924, 2.360), "Bernabeu": (40.453, -3.688),
    "Bayern": (48.219, 11.625), "Allianz": (48.219, 11.625), "Deutsche Bank": (50.069, 8.645),
    "Banorte": (19.303, -99.150), "Azteca": (19.303, -99.150), "Rogers Centre": (43.641, -79.389),
    "Corinthians": (-23.545, -46.474), "Croke": (53.360, -6.251), "Melbourne": (-37.820, 144.983),
    "Estadio Azteca": (19.303, -99.150), "Mercedes-Benz Stadium": (33.755, -84.401),
}
HOLIDAYS_NOTE = "thanksgiving = Thursday Nov 22-28; christmas = Dec 24-26 game dates"


def km(a, b) -> float:
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def slot_of(row) -> tuple[str, int, int]:
    """(slot, is_primetime, is_holiday) from the schedule's weekday and ET kickoff."""
    wd = str(row.weekday)
    gd = str(row.gameday)
    hh = 13
    if isinstance(row.gametime, str) and ":" in row.gametime:
        hh = int(row.gametime.split(":")[0]) + int(row.gametime.split(":")[1]) / 60
    month, day = int(gd[5:7]), int(gd[8:10])
    holiday = int((wd == "Thursday" and month == 11 and 22 <= day <= 28) or (month == 12 and 24 <= day <= 26))
    if wd == "Thursday" and month == 11 and 22 <= day <= 28:
        slot = "thanksgiving"
    elif month == 12 and 24 <= day <= 26 and wd not in ("Sunday",):
        slot = "christmas"
    elif wd == "Thursday":
        slot = "thursday_night" if hh >= 19 else "thursday_other"
    elif wd == "Monday":
        slot = "monday_night" if hh >= 19 else "monday_other"
    elif wd == "Saturday":
        slot = "saturday"
    elif wd == "Sunday":
        slot = "international_early" if hh < 11 else "sunday_early" if hh < 14.5 else "sunday_late" if hh < 19 else "sunday_night"
    else:
        slot = "other"
    prime = int(slot in ("thursday_night", "monday_night", "sunday_night", "thanksgiving") or
                (slot in ("christmas", "saturday") and hh >= 19))
    return slot, prime, holiday


def quarter_points(pbp_dir: Path, seasons: list[int], pause: float) -> pd.DataFrame:
    """game_id, qtr -> last cumulative home/away score seen in that quarter."""
    frames = []
    for s in seasons:
        cache = pbp_dir / f"qtr_scores_{s}.csv.gz"
        if cache.is_file():
            frames.append(pd.read_csv(cache, dtype={"game_id": str}))
            continue
        time.sleep(pause)
        req = urllib.request.Request(PBP_URL.format(season=s), headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as exc:
            print(f"[skip] pbp {s}: HTTP {exc.code}", flush=True)
            continue
        df = pd.read_csv(io.BytesIO(raw), compression="gzip", usecols=["game_id", "qtr", "total_home_score", "total_away_score"],
                         dtype={"game_id": str}, low_memory=False)
        del raw
        g = df.dropna(subset=["qtr"]).groupby(["game_id", "qtr"], as_index=False)[["total_home_score", "total_away_score"]].max()
        g["season"] = s
        pbp_dir.mkdir(parents=True, exist_ok=True)
        g.to_csv(cache, index=False, compression="gzip")
        frames.append(g)
        print(f"[pbp] {s} games={g.game_id.nunique()}", flush=True)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["game_id", "qtr", "total_home_score", "total_away_score"])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--pbp-cache", type=Path, default=None)
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--min-season", type=int, default=1999)
    args = ap.parse_args()

    sched = pd.read_csv(args.pack_dir / "schedules" / "schedules_games.csv.gz", low_memory=False)
    sched = sched[sched.season >= args.min_season].copy()
    seasons = sorted(sched.season.unique())
    cache = args.pbp_cache or (args.out_dir / "pbp_cache")
    qs = quarter_points(cache, [int(s) for s in seasons], args.pause)
    open_lines = pd.DataFrame()
    il = args.pack_dir / "lines" / "initial_lines.csv.gz"
    if il.is_file():
        open_lines = pd.read_csv(il)

    # points by quarter, per game, home and away
    qmap: dict[str, dict[int, tuple[float, float]]] = {}
    for r in qs.itertuples():
        qmap.setdefault(str(r.game_id), {})[int(r.qtr)] = (r.total_home_score, r.total_away_score)

    def q_points(gid: str, home: bool) -> dict:
        d = qmap.get(gid)
        out = {}
        if not d:
            return {f"q{i}_for": None for i in range(1, 5)} | {f"q{i}_against": None for i in range(1, 5)} | {"ot_for": None, "ot_against": None}
        # nflverse game_id in pbp is the same 'YYYY_WW_AWAY_HOME' string as the schedule
        prev_f = prev_a = 0.0
        for i in range(1, 5):
            if i in d:
                cf, ca = (d[i][0], d[i][1]) if home else (d[i][1], d[i][0])
                out[f"q{i}_for"], out[f"q{i}_against"] = cf - prev_f, ca - prev_a
                prev_f, prev_a = cf, ca
            else:
                out[f"q{i}_for"] = out[f"q{i}_against"] = None
        ot = [q for q in d if q >= 5]
        if ot:
            cf, ca = (d[max(ot)][0], d[max(ot)][1]) if home else (d[max(ot)][1], d[max(ot)][0])
            out["ot_for"], out["ot_against"] = cf - prev_f, ca - prev_a
        else:
            out["ot_for"] = out["ot_against"] = 0.0
        return out

    open_by_game: dict[tuple[str, str, str], float] = {}
    for r in open_lines.itertuples():
        open_by_game[(r.about, r.type, r.side)] = r.line

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = []
    for g in sched.itertuples():
        slot, prime, holiday = slot_of(g)
        neutral = int(g.location == "Neutral")
        stadium = str(g.stadium or "")
        site = HOME_BASE.get(g.home_team)
        site_known = 1
        if neutral:
            site = next((c for k, c in NEUTRAL.items() if k.lower() in stadium.lower()), None)
            site_known = int(site is not None)
        intl = int(neutral and site is not None and not (24 < site[0] < 50 and -125 < site[1] < -66))
        for is_home in (1, 0):
            team, opp = (g.home_team, g.away_team) if is_home else (g.away_team, g.home_team)
            base = HOME_BASE.get(team)
            if site and base:
                dist = round(km(base, site), 1)
                tz = int(round((site[1] - base[1]) / 15.0))
            else:
                dist = tz = None
            # schedule spread_line is from the HOME side: positive = home favoured. A team's own spread is negative
            # when it is the favourite.
            spread = None if pd.isna(g.spread_line) else (-g.spread_line if is_home else g.spread_line)
            ml = g.home_moneyline if is_home else g.away_moneyline
            total = g.total_line
            implied = None
            if not pd.isna(total) and not pd.isna(g.spread_line):
                fav_margin = g.spread_line if is_home else -g.spread_line  # team's expected margin
                implied = round(total / 2 + fav_margin / 2, 2)
            gid = str(g.game_id)
            pts_for, pts_ag = (g.home_score, g.away_score) if is_home else (g.away_score, g.home_score)
            row = {
                "collected_at": stamp, "game_id": gid, "season": g.season, "game_type": g.game_type, "week": g.week,
                "gameday": g.gameday, "team": team, "opponent": opp, "is_home": is_home,
                "weekday": g.weekday, "kickoff_et": g.gametime if isinstance(g.gametime, str) else "",
                "slot": slot, "is_primetime": prime, "is_holiday": holiday, "is_international": intl,
                "is_neutral_site": neutral,
                "days_rest": g.home_rest if is_home else g.away_rest, "opp_days_rest": g.away_rest if is_home else g.home_rest,
                "travel_km": dist, "tz_shift_hours": tz, "site_known": site_known,
                "roof": g.roof, "surface": g.surface, "stadium": stadium, "div_game": g.div_game,
                "qb_name": g.home_qb_name if is_home else g.away_qb_name,
                "opp_qb_name": g.away_qb_name if is_home else g.home_qb_name,
                "coach": g.home_coach if is_home else g.away_coach, "opp_coach": g.away_coach if is_home else g.home_coach,
                "referee": g.referee,
                "spread": spread, "total_line": total, "moneyline": ml, "implied_total": implied,
                "open_spread": None, "open_total": None,
                "temp_actual": g.temp, "wind_actual": g.wind,
                "pts_for": pts_for, "pts_against": pts_ag, "overtime": g.overtime,
                "result_margin": None if pd.isna(pts_for) or pd.isna(pts_ag) else pts_for - pts_ag,
            }
            row.update(q_points(gid, bool(is_home)))
            osp = open_by_game.get((gid, "SPREAD", team))
            if osp is not None:
                row["open_spread"] = osp
            ot_ = open_by_game.get((gid, "TOTAL", "Over"))
            row["open_total"] = ot_
            rows.append(row)

    out = pd.DataFrame(rows)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out.to_csv(args.out_dir / "nfl_game_context.csv.gz", index=False, compression="gzip")
    knowable = {c: "keys" for c in ["game_id", "season", "game_type", "week", "gameday", "team", "opponent", "is_home"]}
    knowable.update({c: "pregame" for c in ["weekday", "kickoff_et", "slot", "is_primetime", "is_holiday", "is_international",
                                            "is_neutral_site", "days_rest", "opp_days_rest", "travel_km", "tz_shift_hours",
                                            "site_known", "surface", "stadium", "div_game", "total_line", "spread", "moneyline",
                                            "implied_total"]})
    knowable.update({"roof": "pregame_retractable_roof_state_known_on_game_day",
                     "qb_name": "pregame_if_announced", "opp_qb_name": "pregame_if_announced",
                     "coach": "pregame", "opp_coach": "pregame", "referee": "pregame_if_announced",
                     "open_spread": "opening_sample_2021_only", "open_total": "opening_sample_2021_only",
                     "temp_actual": "actual_weather_not_forecast", "wind_actual": "actual_weather_not_forecast",
                     "collected_at": "metadata"})
    for c in out.columns:
        knowable.setdefault(c, "post_game")
    knowable["note_market"] = "spread/total_line/moneyline are the schedule file's closing-type numbers (final at kickoff)"
    (args.out_dir / "nfl_game_context_columns.json").write_text(json.dumps(
        {"columns": list(out.columns), "knowable_when": knowable, "holidays": HOLIDAYS_NOTE,
         "rows": len(out), "seasons": [int(seasons[0]), int(seasons[-1])]}, indent=1))
    print(f"rows={len(out)} games={len(out) // 2} seasons={int(seasons[0])}-{int(seasons[-1])} "
          f"with_quarters={int(out.q1_for.notna().sum())} -> {args.out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
