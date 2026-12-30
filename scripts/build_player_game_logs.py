"""One tidy player game log per sport for the "sport reason" on a bet (default OFF).

WHY. `scripts/sport_reasons.py` needs a player's recent games (last-five minutes, points, rebounds, assists; NHL ice time and shots; NFL snap share, targets, carries). Measured on the fleet
disk 2026-12-30: NBA and NHL logs ALREADY exist and are current, college basketball boxes too, and only NFL is stale (the nflverse weekly stats file was written once on 2026-10-02
with weeks 1-3, and the snap counts were never saved). This script does not collect NBA, NHL or college: it RESHAPES the files the fleet already writes into one
format with one key, so a reader does not need five parsers. NFL is the one that downloads (two nflverse release files, one request each).

OUTPUT. `<data root>/player_logs/<sport>_player_games.csv`, sport in nba, nhl, nfl, ncaab, wncaab. One row per player per game, newest games last. Written whole to a temp file then renamed.
Common columns (first, same order everywhere):
    sport, game_date, player_key, player_id, player_name, team, opponent, home_away, game_id, source, source_asof
  game_date    the game's CENTRAL calendar day (the day the board and the bet use), ISO.
  player_key   the SAME `norm` as scripts/sport_reasons.py: accents folded, Jr/Sr/II/III/IV removed, lower-case, non-alphanumerics to one space. Join: player_key + game_date.
  source_asof  UTC time the SOURCE file was last written, so a reader can say how fresh the log is.
Then the sport's columns: nba minutes pts reb ast threes stl blk tov starter; nhl role position toi_minutes shots goals assists blocked saves shots_against;
nfl week position offense_snaps offense_pct targets receptions carries rec_yards rush_yards attempts pass_yards; ncaab/wncaab minutes pts reb ast threes stl blk tov starter.
LAST FIVE: a reader takes the five newest rows of one player_key with game_date before the bet's date.

KNOWN LIMITS, all stated in the rows rather than hidden:
  NHL names in the source are abbreviated ("B. Gallagher"), so player_key is "b gallagher"; player_id is the NHL id and is the safe join when the bet carries one. NHL power-play and
  short-handed time are NOT in the source (the separate NHL PP/SH job writes them only when switched on); nothing here guesses them.
  College rows carry numeric team and opponent ids (no names) and starter/dnp as the source has them; DNP rows are dropped (not a game played).
  NFL: snap rows and stat rows are joined on player_key + team + week; a player on a roster with snaps and no stats still gets a row (targets blank); unmatched counts are printed.

SWITCH. Off unless `<data root>/player_logs/switch.json` is {"on": true} or --force is given. Off: prints one line, writes nothing, exit 0.
Never run by the app. NBA/NHL/college read stored files only (no network). NFL downloads from nflverse's public release page (generic client name, 2 s apart) unless --nfl-stats-file
and --nfl-snaps-file are given.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

CENTRAL = ZoneInfo("America/Chicago")
UA = {"User-Agent": "research-collector/1.0"}
NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
SPORTS = ("nba", "nhl", "nfl", "ncaab", "wncaab")
COMMON = ["sport", "game_date", "player_key", "player_id", "player_name", "team", "opponent", "home_away", "game_id", "source", "source_asof"]
EXTRA = {
    "nba": ["minutes", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "starter"],
    "ncaab": ["minutes", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "starter"],
    "wncaab": ["minutes", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "starter"],
    "nhl": ["role", "position", "toi_minutes", "shots", "goals", "assists", "blocked", "saves", "shots_against"],
    "nfl": ["week", "position", "offense_snaps", "offense_pct", "targets", "receptions", "carries", "rec_yards", "rush_yards", "attempts", "pass_yards"],
}
SEASON_START = {"nba": "2026-10-01", "nhl": "2026-10-01", "ncaab": "2026-11-01", "wncaab": "2026-11-01", "nfl": "2026-09-01"}


def norm(name) -> str:
    """Identical to scripts/sport_reasons.py `norm`; a test keeps the two equal."""
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def asof(path: Path) -> str:
    return datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def central_day(ts) -> str | None:
    """A UTC instant ('2026-12-30T03:00:00Z') -> the Central calendar day ('2026-12-29'): a 7 PM Eastern puck drop is the previous day in Central once the instant is past 00:00Z."""
    try:
        t = pd.Timestamp(ts)
        if t.tzinfo is None:
            t = t.tz_localize("UTC")
        return t.tz_convert(CENTRAL).strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return None


def mmss(v) -> float | None:
    try:
        s = str(v)
        if ":" in s:
            m, sec = s.split(":", 1)
            return round(int(m) + int(sec) / 60.0, 2)
        return round(float(s), 2) if s.strip() else None
    except ValueError:
        return None


def _finish(df: pd.DataFrame, sport: str) -> pd.DataFrame:
    df = df.copy()
    df["sport"] = sport
    cols = COMMON + EXTRA[sport]
    for c in cols:
        if c not in df.columns:
            df[c] = None
    df = df[cols]
    return df.sort_values(["game_date", "game_id", "player_key"], kind="mergesort").reset_index(drop=True)


# ---------------------------------------------------------------------------------------------- readers (pure: path in, frame out)
def read_nba(root: Path, start: str) -> pd.DataFrame:
    p = root / "nba_source" / "data" / "processed" / "player_game_log_2026.csv"
    d = pd.read_csv(p, dtype={"game_id": str, "PLAYER_ID": str})
    d = d[d["date"] >= start]
    out = pd.DataFrame({"game_date": d["date"], "player_key": d["PLAYER_NAME"].map(norm), "player_id": d["PLAYER_ID"], "player_name": d["PLAYER_NAME"],
                        "team": d["TEAM_ABBREVIATION"], "opponent": d["opponent"], "home_away": d["home_away"], "game_id": d["game_id"], "source": "nba_source player_game_log_2026.csv (ESPN)",
                        "source_asof": asof(p), "minutes": d["MIN"], "pts": d["PTS"], "reb": d["REB"], "ast": d["AST"], "threes": d["FG3M"], "stl": d["STL"], "blk": d["BLK"], "tov": d["TOV"],
                        "starter": d["starter"]})
    return _finish(out, "nba")


def read_college(root: Path, sport: str, start: str) -> pd.DataFrame:
    p = root / f"{sport}_source" / "data" / "processed" / "player_game_box_2027.csv"
    d = pd.read_csv(p, dtype={"game_id": str, "athlete_id": str, "team_id": str, "opp_id": str})
    d = d[(d["date"] >= start) & (d["dnp"].fillna(0).astype(float) == 0)]
    out = pd.DataFrame({"game_date": d["date"], "player_key": d["player_name"].map(norm), "player_id": d["athlete_id"], "player_name": d["player_name"], "team": d["team_id"],
                        "opponent": d["opp_id"], "game_id": d["game_id"], "source": f"{sport}_source player_game_box_2027.csv (ESPN)", "source_asof": asof(p), "minutes": d["min"],
                        "pts": d["pts"], "reb": d["reb"], "ast": d["ast"], "threes": d["threes"], "stl": d["stl"], "blk": d["blk"], "tov": d["tov"], "starter": d["starter"]})
    return _finish(out, sport)


def _nhl_name(v) -> str:
    s = str(v)
    m = re.search(r"'default':\s*'((?:[^'\\]|\\.)*)'", s) or re.search(r'"default":\s*"((?:[^"\\]|\\.)*)"', s)
    return m.group(1).replace("\\'", "'") if m else s


def read_nhl(root: Path, start: str) -> pd.DataFrame:
    p = root / "nhl_source" / "source_artifacts" / "data" / "raw" / "player_game_stats.csv"
    d = pd.read_csv(p, dtype={"gamePk": str, "player_id": str})
    d["game_date"] = d["date"].map(central_day)
    d = d[d["game_date"] >= start].copy()
    d["name"] = d["player"].map(_nhl_name)
    teams = d.groupby("gamePk")["team"].agg(lambda s: sorted(set(s)))
    d["opponent"] = [next((t for t in teams.get(g, []) if t != me), None) for g, me in zip(d["gamePk"], d["team"])]
    out = pd.DataFrame({"game_date": d["game_date"], "player_key": d["name"].map(norm), "player_id": d["player_id"], "player_name": d["name"], "team": d["team"], "opponent": d["opponent"],
                        "game_id": d["gamePk"], "source": "nhl_source player_game_stats.csv (NHL web API)", "source_asof": asof(p), "role": d["role"], "position": d["primary_position"],
                        "toi_minutes": d["timeOnIce"].map(mmss), "shots": d["shots"], "goals": d["goals"], "assists": d["assists"], "blocked": d["blocked"], "saves": d["saves"],
                        "shots_against": d["shotsAgainst"]})
    return _finish(out, "nhl")


def _num(s):
    return pd.to_numeric(s, errors="coerce")


def join_nfl(stats: pd.DataFrame, snaps: pd.DataFrame, schedule: pd.DataFrame, stats_asof: str, snaps_asof: str) -> tuple[pd.DataFrame, dict]:
    """nflverse weekly stats + snap counts + schedule -> the common frame. Pure so a test can feed it small frames."""
    stats = stats[stats["season_type"].fillna("REG") == "REG"].copy() if "season_type" in stats.columns else stats.copy()
    stats["pkey"] = stats["player_display_name"].map(norm)
    snaps = snaps[snaps["game_type"].fillna("REG") == "REG"].copy() if "game_type" in snaps.columns else snaps.copy()
    snaps["pkey"] = snaps["player"].map(norm)
    sk = stats[["pkey", "team", "week", "player_id", "player_display_name", "position", "opponent_team", "targets", "receptions", "carries", "receiving_yards", "rushing_yards", "attempts",
                "passing_yards"]].rename(columns={"position": "position_s"})
    sn = snaps[["pkey", "team", "week", "player", "position", "offense_snaps", "offense_pct"]].rename(columns={"position": "position_n"})
    m = sk.merge(sn, on=["pkey", "team", "week"], how="outer", indicator=True)
    info = {"stat_rows": int(len(sk)), "snap_rows": int(len(sn)), "both": int((m["_merge"] == "both").sum()), "stats_only": int((m["_merge"] == "left_only").sum()),
            "snaps_only": int((m["_merge"] == "right_only").sum())}
    m = m[(m["_merge"] != "right_only") | (_num(m["offense_snaps"]).fillna(0) > 0)]
    sched = schedule.copy()
    sched["game_id"] = sched["game_id"].astype(str)
    gd = dict(zip(zip(sched["week"].astype(int), sched["home_team"]), sched["gameday"])) | dict(zip(zip(sched["week"].astype(int), sched["away_team"]), sched["gameday"]))
    gid = dict(zip(zip(sched["week"].astype(int), sched["home_team"]), sched["game_id"])) | dict(zip(zip(sched["week"].astype(int), sched["away_team"]), sched["game_id"]))
    opp, side = {}, {}
    for _, r in sched.iterrows():
        side[(int(r["week"]), r["home_team"])], side[(int(r["week"]), r["away_team"])] = "home", "away"
        opp[(int(r["week"]), r["home_team"])] = r["away_team"]
        opp[(int(r["week"]), r["away_team"])] = r["home_team"]
    wk = m["week"].astype(int)
    keys = list(zip(wk, m["team"]))
    out = pd.DataFrame({"game_date": [gd.get(k) for k in keys], "player_key": m["pkey"], "player_id": m["player_id"], "player_name": m["player_display_name"].fillna(m["player"]),
                        "team": m["team"], "opponent": [opp.get(k) or o for k, o in zip(keys, m["opponent_team"])], "home_away": [side.get(k) for k in keys], "game_id": [gid.get(k) for k in keys],
                        "source": "nflverse stats_player_week + snap_counts", "source_asof": min(stats_asof, snaps_asof), "week": wk, "position": m["position_s"].fillna(m["position_n"]),
                        "offense_snaps": m["offense_snaps"], "offense_pct": m["offense_pct"], "targets": m["targets"], "receptions": m["receptions"], "carries": m["carries"],
                        "rec_yards": m["receiving_yards"], "rush_yards": m["rushing_yards"], "attempts": m["attempts"], "pass_yards": m["passing_yards"]})
    out = out[out["game_date"].notna()]
    info["rows"] = int(len(out))
    return _finish(out, "nfl"), info


def _get_csv(url: str, tries: int = 3) -> pd.DataFrame:
    last = None
    for i in range(tries):
        try:
            time.sleep(2)
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90) as r:
                return pd.read_csv(io.BytesIO(r.read()), low_memory=False)
        except Exception as e:  # message may include the URL, which is public here; keep the type only anyway
            last = type(e).__name__
            time.sleep(3 * (i + 1))
    raise SystemExit(f"download failed ({last}): {url}")


def read_nfl(root: Path, season: int, stats_file: str | None, snaps_file: str | None, sched_file: str | None) -> tuple[pd.DataFrame, dict]:
    if stats_file:
        stats, sa = pd.read_csv(stats_file, low_memory=False), asof(Path(stats_file))
    else:
        stats, sa = _get_csv(f"{NFLVERSE}/stats_player/stats_player_week_{season}.csv"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if snaps_file:
        snaps, na = pd.read_csv(snaps_file, low_memory=False), asof(Path(snaps_file))
    else:
        snaps, na = _get_csv(f"{NFLVERSE}/snap_counts/snap_counts_{season}.csv"), datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sp = Path(sched_file) if sched_file else root / "nfl_source" / "tracking" / "nflverse" / "schedules_games.csv"
    sched = pd.read_csv(sp, low_memory=False)
    sched = sched[(sched["season"] == season) & (sched["game_type"] == "REG")]
    return join_nfl(stats, snaps, sched, sa, na)


# ---------------------------------------------------------------------------------------------- write
def write_atomic(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


def switch_on(root: Path) -> bool:
    try:
        return json.loads((root / "player_logs" / "switch.json").read_text(encoding="utf-8")).get("on") is True
    except (OSError, ValueError, AttributeError):
        return False


def run(root: Path, sports, force: bool = False, season: int = 2026, nfl_files: tuple = (None, None, None), starts: dict | None = None) -> dict:
    if not force and not switch_on(root):
        return {"written": False, "why": 'off: player_logs/switch.json is not {"on": true} and --force was not given'}
    starts = {**SEASON_START, **(starts or {})}
    res: dict = {"written": True, "sports": {}}
    for sp in sports:
        try:
            if sp == "nba":
                df = read_nba(root, starts[sp])
            elif sp == "nhl":
                df = read_nhl(root, starts[sp])
            elif sp in ("ncaab", "wncaab"):
                df = read_college(root, sp, starts[sp])
            elif sp == "nfl":
                df, info = read_nfl(root, season, *nfl_files)
                res.setdefault("nfl_join", info)
            else:
                continue
        except (OSError, KeyError, ValueError) as e:
            res["sports"][sp] = {"error": f"{type(e).__name__}: {e}"}
            continue
        write_atomic(df, root / "player_logs" / f"{sp}_player_games.csv")
        res["sports"][sp] = {"rows": int(len(df)), "games": int(df["game_id"].nunique()), "players": int(df["player_key"].nunique()),
                             "first": str(df["game_date"].min()), "last": str(df["game_date"].max())}
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT", "~/syndicate-prod/data"))
    ap.add_argument("--sports", default="nba,nhl,nfl,ncaab,wncaab")
    ap.add_argument("--force", action="store_true", help="run even without the switch file")
    ap.add_argument("--season", type=int, default=2026, help="NFL season year")
    ap.add_argument("--nfl-stats-file"); ap.add_argument("--nfl-snaps-file"); ap.add_argument("--nfl-schedule-file")
    a = ap.parse_args(argv)
    res = run(Path(a.data_root).expanduser(), [s for s in a.sports.split(",") if s in SPORTS], a.force, a.season, (a.nfl_stats_file, a.nfl_snaps_file, a.nfl_schedule_file))
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
