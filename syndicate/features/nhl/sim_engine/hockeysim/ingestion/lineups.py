"""Derive line combinations + starting goalie from recent-game TOI (owned port of vendor logic).

Ports ``nhl_betting/data/rosters.py`` ``infer_lines`` / ``project_toi`` (the TOI-ranking line model)
onto the NHL ``api-web`` boxscore feed. The api-web boxscore lacks per-player PP/PK TOI, so unit
assignment uses the overall-TOI ranking as a proxy (top skaters -> PP1/PP2, etc.); line slots and the
starter-goalie heuristic follow the vendor exactly.
"""
from __future__ import annotations

import datetime as _dt
from typing import Dict, List, Optional, Tuple

from . import nhl_html_toi
from .nhl_web import NhlWebIngestClient, season_code_for_date


_GOALIE_START_MIN = 30.0  # a goalie with 30+ minutes started (or played most of) the game


def _toi_to_min(value: object) -> float:
    s = str(value or "").strip()
    if ":" not in s:
        return 0.0
    mm, ss = s.split(":", 1)
    try:
        return int(mm) + int(ss) / 60.0
    except ValueError:
        return 0.0


def _canonical_pos(raw: object) -> str:
    token = str(raw or "").strip().upper()
    if token == "G":
        return "G"
    if token in ("D", "LD", "RD"):
        return "D"
    return "F"


def _abbr_of(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("default") or "").upper()
    return str(value or "").upper()


def _name_of(value: object) -> str:
    if isinstance(value, dict):
        return str(value.get("default") or "").strip()
    return str(value or "").strip()


def _season_of_game(game_id: object) -> str:
    """NHL game id YYYYTTNNNN -> season code YYYY(YYYY+1)."""
    s = str(game_id or "")
    if len(s) < 4 or not s[:4].isdigit():
        return ""
    start = int(s[:4])
    return f"{start}{start + 1}"


def build_team_usage(
    client: NhlWebIngestClient,
    team_abbr: str,
    *,
    date: str,
    n_games: int = 8,
    name_map: Optional[Dict[int, str]] = None,
) -> List[Dict]:
    """Aggregate a team's per-player recent-game TOI into usage rows.

    Returns ``[{player_id, full_name, position, games_played, toi_avg}]`` sorted by TOI desc.
    """
    season = season_code_for_date(date)
    game_ids = client.recent_finished_game_ids(team_abbr, season, before_date=date, n=n_games)
    acc: Dict[int, Dict] = {}
    team_last_game = ""
    played_on: Dict[str, set] = {}
    for gid in game_ids:
        box = client.boxscore(gid)
        if not box:
            continue
        game_date = str(box.get("gameDate") or "")[:10]
        pbg = box.get("playerByGameStats") or {}
        side = None
        if _abbr_of((box.get("homeTeam") or {}).get("abbrev")) == team_abbr.upper():
            side = "homeTeam"
        elif _abbr_of((box.get("awayTeam") or {}).get("abbrev")) == team_abbr.upper():
            side = "awayTeam"
        if side is None:
            continue
        team_last_game = max(team_last_game, game_date)
        team_stats = pbg.get(side) or {}
        for group in ("forwards", "defense", "goalies"):
            for p in team_stats.get(group) or []:
                pid = p.get("playerId")
                if pid is None:
                    continue
                pid = int(pid)
                pos = _canonical_pos(p.get("position") or ("G" if group == "goalies" else ("D" if group == "defense" else "F")))
                row = acc.setdefault(pid, {
                    "player_id": pid,
                    "full_name": (name_map or {}).get(pid) or _name_of(p.get("name")),
                    "position": pos,
                    "games_played": 0,
                    "toi_total": 0.0,
                })
                toi = _toi_to_min(p.get("toi"))
                if toi > 0:
                    played_on.setdefault(game_date, set()).add(pid)
                row["games_played"] += 1
                row["toi_total"] += toi
                if pos == "G" and toi >= _GOALIE_START_MIN:
                    row["starts"] = row.get("starts", 0) + 1
                    row["last_start_date"] = max(str(row.get("last_start_date") or ""), game_date)
    # Real power-play / penalty-kill minutes for the SAME window games (seasons the window touches).
    st_by_game: Dict[str, Dict[int, Tuple[float, float]]] = {}
    for season_code in sorted({_season_of_game(gid) for gid in game_ids} - {""}):
        try:
            # before_date lets the stats-report cache check it holds every finished game the window
            # could read (`nhl_web.STATS_CACHE_ENV`); the rows are the same either way.
            st_by_game.update(client.special_teams_toi(team_abbr.upper(), season_code, before_date=date))
        except Exception:  # noqa: BLE001 - enrichment; infer_lines falls back to the positional shape
            continue
    # The stats-REST report started answering 400 on ~2026-12-17 and `special_teams_toi` then returns {}.
    # With `SYNDICATE_NHL_HTML_TOI` on, a window game with no rows is read from the league's per-game Time On
    # Ice HTML report instead (same PP/SH seconds, proved exact on 271 stored rows). `[lane nhl-html-toi]`
    counts = getattr(client, "pp_toi_counts", None)
    use_html = nhl_html_toi.html_toi_enabled() and hasattr(client, "special_teams_toi_html")
    for gid in game_ids:
        if counts is not None:
            counts["window"] += 1
        if not st_by_game.get(str(gid)) and use_html:
            try:
                rows = client.special_teams_toi_html(str(gid))
            except Exception:  # noqa: BLE001 - enrichment; the positional shape is the fallback
                rows = {}
            if rows:
                st_by_game[str(gid)] = rows
                if counts is not None:
                    counts["html"] += 1
            elif counts is not None:
                counts["html_fail"] += 1
        if counts is not None and st_by_game.get(str(gid)):
            counts["covered"] += 1
    for gid in game_ids:
        for pid, (pp_sec, sh_sec) in (st_by_game.get(str(gid)) or {}).items():
            row = acc.get(int(pid))
            if row is not None:
                row["pp_toi_total"] = row.get("pp_toi_total", 0.0) + pp_sec / 60.0
                row["sh_toi_total"] = row.get("sh_toi_total", 0.0) + sh_sec / 60.0
    usage = []
    last_lineup = played_on.get(team_last_game, set())
    for row in acc.values():
        gp = max(1, row["games_played"])
        row["toi_avg"] = round(row["toi_total"] / gp, 3)
        row["team_last_game_date"] = team_last_game
        # Dressed in the team's MOST RECENT game: the strongest single predictor of playing tonight
        # (see `infer_lines`). Absent from a usage row -> treated as unknown (False for every row).
        row["played_last_game"] = int(row["player_id"]) in last_lineup
        usage.append(row)
    usage.sort(key=lambda r: r["toi_avg"], reverse=True)
    return usage


def _dress_score(r: Dict) -> float:
    """Total ice time over the window: how much a player actually PLAYED, not how long he played
    the games he was in. ``toi_total`` when the usage row carries it, else ``toi_avg * games``."""
    total = r.get("toi_total")
    if total is None:
        total = float(r.get("toi_avg") or 0.0) * float(r.get("games_played") or 0)
    return float(total or 0.0)


def infer_lines(usage: List[Dict], must_dress: Optional[set] = None) -> List[Dict]:
    """Assign line_slot (L1-L4 / D1-D3), pp_unit, pk_unit (vendor TOI model, two defects fixed).

    WHO DRESSES is chosen by TOTAL ice time over the window, then the dressed 12 F / 6 D are
    ordered into lines by AVERAGE ice time. Ranking everyone by the average let a player with one
    long game outrank an every-night regular: measured 2026-10-02 (lane nhl-player-props-projection,
    `scripts/backtest_nhl_props.py`), 10% of 2025-26 regular-season skaters who PLAYED had no slot
    -- and an unslotted skater gets zero ice time in the engine (`_line_order`), so he projected
    0.001 SOG against 0.86 actual; in preseason a prospect's single split-squad game pushed Adam
    Fox off the D pairs.

    SPECIAL-TEAMS UNITS HAVE A POSITIONAL SHAPE: PP = 3 F + 2 D, PK = 2 F + 2 D, from the dressed
    players. They used to be the top 5 / top 4 skaters by overall ice time -- mostly defensemen,
    since D log the most minutes -- and `engine.py` `_fill_unit` then topped each unit up from that
    same list, so PP1 carried 2-3 D and PK1 3-4. That was the D-heavy minutes (D1 30.4 simulated vs
    22.7 real) behind the D-over / F-under bias in every skater market. The api-web boxscore has no
    per-strength ice time, so the PK forwards are the next four after the PP1 forwards, not a
    measured penalty-kill role.
    """
    forwards = [r for r in usage if r["position"] == "F"]
    defense = [r for r in usage if r["position"] == "D"]
    for r in usage:
        r["line_slot"] = None
        r["pp_unit"] = None
        r["pk_unit"] = None

    forced = {int(p) for p in (must_dress or ())}

    def _dressed(rows: List[Dict], k: int) -> List[Dict]:
        # A player a sportsbook has posted a line on is dressed FIRST `[2026-10-03, lane
        # nhl-player-props-projection]`: early in a season the window is mostly last season's final
        # games, so a regular who missed some of them (Carlson 23.7 min avg) ranked out of the top 6 D
        # by total ice time and projected nothing. A posted line is the market saying he plays.
        # Then whoever played the team's MOST RECENT game `[2026-10-05, lane nhl-scratch-dilution]`:
        # ranking by total ice time alone kept an injured regular slotted -- over the 2025-26 backtest
        # 10.4% of slotted skaters did not play, and one who had missed the previous game sat 63% of the
        # time (76-87% after 2-4 misses), 60% of all non-players; one who played it sat 4.6%.
        ranked = sorted(rows, key=lambda r: (int(r["player_id"]) in forced, bool(r.get("played_last_game")),
                                             _dress_score(r), float(r.get("toi_avg") or 0.0)), reverse=True)
        picked = ranked[:k]
        return sorted(picked, key=lambda r: float(r.get("toi_avg") or 0.0), reverse=True)

    dressed_f = _dressed(forwards, 12)
    dressed_d = _dressed(defense, 6)
    for idx, r in enumerate(dressed_f):
        r["line_slot"] = ("L1", "L2", "L3", "L4")[idx // 3]
    for idx, r in enumerate(dressed_d):
        r["line_slot"] = ("D1", "D2", "D3")[idx // 2]

    dressed = dressed_f + dressed_d
    # REAL special-teams units when the window carries PP/SH minutes `[2026-10-04, lane
    # nhl-pp-units-real-toi]`: PP1 = the 5 dressed skaters with the most power-play minutes, in
    # whatever F/D mix the team really uses; PK1 = top 4 by short-handed minutes. On 10-04 the largest
    # NHL SOG edges tracked the unit, not the player -- Brady Tkachuk sat on PP2 by total-TOI rank.
    if any(float(r.get("pp_toi_total") or 0.0) > 0 for r in dressed):
        by_pp = sorted(dressed, key=lambda r: float(r.get("pp_toi_total") or 0.0), reverse=True)
        for unit, members in ((1, by_pp[0:5]), (2, by_pp[5:10])):
            for r in members:
                r["pp_unit"] = unit
    else:
        for unit, (fs, ds) in enumerate(((dressed_f[0:3], dressed_d[0:2]), (dressed_f[3:6], dressed_d[2:4])), start=1):
            for r in fs + ds:
                r["pp_unit"] = unit
    if any(float(r.get("sh_toi_total") or 0.0) > 0 for r in dressed):
        by_sh = sorted(dressed, key=lambda r: float(r.get("sh_toi_total") or 0.0), reverse=True)
        for unit, members in ((1, by_sh[0:4]), (2, by_sh[4:8])):
            for r in members:
                r["pk_unit"] = unit
    else:
        for unit, (fs, ds) in enumerate(((dressed_f[3:5], dressed_d[0:2]), (dressed_f[5:7], dressed_d[2:4])), start=1):
            for r in fs + ds:
                r["pk_unit"] = unit
    return usage


def _starter_goalie_id(usage: List[Dict], date: Optional[str]) -> Optional[int]:
    """Most STARTS in the window (ties -> most recent start), swapped on the 2nd of a back-to-back.

    The old rule was the highest AVERAGE goalie TOI, and a backup's one full start averages the same
    ~60 minutes as the starter's every start -- measured over 2025-26 team-games (lane
    nhl-player-props-projection, `C:/tmp/nhlprops/goalie_rules.py`): 49.0% right in the regular
    season, 76.2% in the playoffs. Most starts alone: 54.6%; plus the back-to-back swap (the
    goalie who started yesterday rarely starts today): 63.0% / 89.0%. Longer windows or recency
    weights moved it by under 1.5 points, so the plain rule ships.
    """
    goalies = [r for r in usage if r["position"] == "G"]
    if not goalies:
        return None
    ranked = sorted(
        goalies,
        key=lambda r: (int(r.get("starts") or 0), str(r.get("last_start_date") or ""), float(r.get("toi_avg") or 0.0)),
        reverse=True,
    )
    pick = ranked[0]
    if date and len(ranked) > 1:
        try:
            yesterday = (_dt.date.fromisoformat(str(date)[:10]) - _dt.timedelta(days=1)).isoformat()
        except ValueError:
            yesterday = ""
        last_game = str(pick.get("team_last_game_date") or "")
        if yesterday and last_game == yesterday and str(pick.get("last_start_date") or "") == yesterday:
            pick = ranked[1]
    return pick["player_id"]


# Shrinkage strength, in teammate goals, for `attach_assist_share`: noise variance p(1-p)/n against the
# between-player variance of A/(onGF-G) among skaters with >= 40 teammate goals in 2024-25 (F sd 0.106,
# D sd 0.091 observed; ~0.09 / ~0.07 after removing binomial noise) -> k = p(1-p)/var_true.
ASSIST_SHARE_K = {"F": 30.0, "D": 40.0}
# A previous season's games count at this weight: still informative early in a season, but a summer of
# roster change means it should not outvote this season's.
ASSIST_SHARE_PRIOR_SEASON_WEIGHT = 0.5


def attach_assist_share(usage: List[Dict], seasons: List[Tuple[Dict, float]], date: Optional[str]) -> List[Dict]:
    """Set ``assist_share`` = assists per teammate goal while on ice, AS OF ``date`` (games strictly
    before it), shrunk to the position prior `state.ASSIST_SHARE_PRIOR`.

    ``seasons`` is ``[(onice_goals_report, weight), ...]`` from `NhlWebIngestClient.onice_goals`. The
    engine credits assists by this when `SimConfig.assist_attribution == "onice_share"`
    `[2026-10-05, lane nhl-elite-assists]`. With no report at all the column is None, never the prior,
    so an outage reads as missing in the input checklist rather than as a populated neutral value.
    """
    from ..state import ASSIST_SHARE_PRIOR

    if not any(rep for rep, _w in seasons):
        for r in usage:
            r["assist_share"] = None
        return usage
    tot: Dict[int, List[float]] = {}
    for rep, weight in seasons:
        for _gid, (gdate, players) in (rep or {}).items():
            if date and gdate and gdate >= str(date)[:10]:
                continue
            for pid, (tg, a) in players.items():
                acc = tot.setdefault(int(pid), [0.0, 0.0])
                acc[0] += weight * a
                acc[1] += weight * tg
    for r in usage:
        if r.get("position") not in ("F", "D"):
            r["assist_share"] = None
            continue
        pos = r["position"]
        a, tg = tot.get(int(r["player_id"]), (0.0, 0.0))
        k = ASSIST_SHARE_K[pos]
        r["assist_share"] = round((a + k * ASSIST_SHARE_PRIOR[pos]) / (tg + k), 4)
    return usage


def project_lineup(usage: List[Dict], date: Optional[str] = None) -> List[Dict]:
    """Add proj_toi (recent avg) and flag the starter goalie (see `_starter_goalie_id`)."""
    starter_id = _starter_goalie_id(usage, date)
    for r in usage:
        r["proj_toi"] = round(float(r.get("toi_avg") or 0.0), 3)
        # EVEN-STRENGTH minutes per game: total minus the real PP/SH minutes, when the window has them.
        # The engine weights EV line rotation by this; total TOI double-counted the PP minutes the PP
        # units already receive (measured 2026-10-05: L1 simulated 21.56 min vs 19.39 real, L4 9.35
        # vs 11.10) `[lane nhl-ev-rotation]`.
        gp = max(1, int(r.get("games_played") or 0))
        if "pp_toi_total" in r or "sh_toi_total" in r:
            st_avg = (float(r.get("pp_toi_total") or 0.0) + float(r.get("sh_toi_total") or 0.0)) / gp
            r["proj_ev_toi"] = round(max(0.0, r["proj_toi"] - st_avg), 3)
            # POWER-PLAY minutes per game `[2026-10-05, lane nhl-elite-pp-onice]`: the engine draws its PP
            # skaters by these when SimConfig.pp_usage == "minutes" (fixed PP1/PP2 units gave PP1 members
            # 0.903 of PP time against a real 0.632).
            r["proj_pp_toi"] = round(float(r.get("pp_toi_total") or 0.0) / gp, 3)
            # SHORTHANDED minutes per game `[2026-10-07, lane nhl-pk-units]`: PK skaters are drawn by these when
            # SimConfig.pk_usage == "minutes" (fixed PK1/PK2 units gave PK1 ~0.88 of PK time against ~0.6 real).
            r["proj_sh_toi"] = round(float(r.get("sh_toi_total") or 0.0) / gp, 3)
        else:
            r["proj_ev_toi"] = None
            r["proj_pp_toi"] = None
            r["proj_sh_toi"] = None
        r["is_starter_goalie"] = (r["position"] == "G" and r["player_id"] == starter_id)
    return usage
