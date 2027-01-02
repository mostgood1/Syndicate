"""Pregame 'angle' features for an NFL game, computed as-of kickoff from the nflverse schedule table.

One function builds the same features for fitting (every historical game) and for tonight (one upcoming game), so the
model cannot see a feature at fit time that it will not have at use time. Every rolling quantity looks only at games BEFORE
the game in question. Target for fitting is final total minus the closing total line (the market's own number).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SHRINK_REF = 30.0     # referee: pseudo-games of zero effect
SHRINK_COACH = 20.0
SHRINK_TEAM = 12.0
TEAM_WINDOW = 16
HOLIDAYS = {(11, 4), (12, 25), (12, 24), (12, 26), (1, 1)}  # month, day buckets handled below


def _hour(t: str) -> float:
    try:
        h, m = str(t).split(":")[:2]
        return int(h) + int(m) / 60.0
    except Exception:  # noqa: BLE001
        return np.nan


def frame(sched: pd.DataFrame) -> pd.DataFrame:
    d = sched[sched["game_type"].isin(["REG"])].copy()
    d["gameday"] = pd.to_datetime(d["gameday"])
    d = d.sort_values(["gameday", "gametime", "game_id"], kind="stable").reset_index(drop=True)
    d["done"] = d["home_score"].notna() & d["away_score"].notna()
    d["fin_total"] = d["home_score"] + d["away_score"]
    d["resid"] = d["fin_total"] - d["total_line"]            # market residual: the thing the angles try to explain
    d["hour"] = d["gametime"].map(_hour)
    return d


def _asof_mean(keys, values, done_mask, shrink):
    """Expanding mean of `values` per key using only EARLIER rows (rows assumed in time order), shrunk to 0."""
    out = np.zeros(len(keys)); cnt = np.zeros(len(keys))
    s: dict = {}; n: dict = {}
    for i, k in enumerate(keys):
        if k is None or (isinstance(k, float) and np.isnan(k)):
            continue
        tot, c = s.get(k, 0.0), n.get(k, 0)
        out[i] = tot / (c + shrink); cnt[i] = c
        if done_mask[i] and not np.isnan(values[i]):
            s[k] = tot + values[i]; n[k] = c + 1
    return out, cnt


def _team_roll(d: pd.DataFrame, col_home: str, col_away: str, window: int):
    """Rolling per-team means (for, against) of points over the last `window` games, as-of each row."""
    hist: dict = {}
    for_h = np.full(len(d), np.nan); ag_h = np.full(len(d), np.nan); for_a = np.full(len(d), np.nan); ag_a = np.full(len(d), np.nan)
    ng_h = np.zeros(len(d)); ng_a = np.zeros(len(d))
    for i, r in enumerate(d.itertuples(index=False)):
        for team, fo, ag, ng in ((r.home_team, for_h, ag_h, ng_h), (r.away_team, for_a, ag_a, ng_a)):
            g = hist.get(team, [])[-window:]
            if g:
                fo[i] = np.mean([x[0] for x in g]); ag[i] = np.mean([x[1] for x in g]); ng[i] = len(g)
        if r.done:
            hist.setdefault(r.home_team, []).append((r.home_score, r.away_score, r.resid))
            hist.setdefault(r.away_team, []).append((r.away_score, r.home_score, r.resid))
    return for_h, ag_h, for_a, ag_a, ng_h, ng_a


def _team_resid(d: pd.DataFrame, window: int, shrink: float):
    hist: dict = {}
    rh = np.zeros(len(d)); ra = np.zeros(len(d))
    for i, r in enumerate(d.itertuples(index=False)):
        for team, arr in ((r.home_team, rh), (r.away_team, ra)):
            g = hist.get(team, [])[-window:]
            arr[i] = (sum(g) / (len(g) + shrink)) if g else 0.0
        if r.done and not np.isnan(r.resid):
            hist.setdefault(r.home_team, []).append(r.resid); hist.setdefault(r.away_team, []).append(r.resid)
    return rh, ra


def features(sched: pd.DataFrame) -> pd.DataFrame:
    d = frame(sched)
    done = d["done"].to_numpy()
    resid = d["resid"].to_numpy(dtype=float)
    f = pd.DataFrame(index=d.index)
    f["game_id"] = d["game_id"]; f["season"] = d["season"]; f["week"] = d["week"]; f["done"] = d["done"]
    f["total_line"] = d["total_line"]; f["resid"] = d["resid"]
    # --- setting
    f["night"] = (d["hour"] >= 19.0).astype(float)
    f["thursday"] = (d["weekday"] == "Thursday").astype(float)
    f["monday"] = (d["weekday"] == "Monday").astype(float)
    f["sunday_night"] = ((d["weekday"] == "Sunday") & (d["hour"] >= 19.5)).astype(float)
    m, dd = d["gameday"].dt.month, d["gameday"].dt.day
    f["holiday"] = (((m == 12) & dd.isin([24, 25, 26])) | ((m == 11) & (d["weekday"] == "Thursday") & (dd >= 22) & (dd <= 28))).astype(float)
    f["division"] = d["div_game"].fillna(0).astype(float)
    f["late_season"] = (d["week"] >= 14).astype(float)
    mr = np.minimum(d["home_rest"].fillna(7), d["away_rest"].fillna(7))
    f["short_rest"] = (mr <= 5).astype(float)
    f["off_bye"] = (np.maximum(d["home_rest"].fillna(7), d["away_rest"].fillna(7)) >= 10).astype(float)
    roof = d["roof"].fillna("outdoors")
    f["dome"] = roof.isin(["dome", "closed"]).astype(float)
    f["turf"] = (~d["surface"].fillna("grass").str.contains("grass")).astype(float)
    outdoor = 1.0 - f["dome"]
    f["wind"] = (d["wind"].fillna(0).clip(0, 30) * outdoor) / 10.0
    f["cold"] = ((35.0 - d["temp"].fillna(60).clip(0, 35)) * outdoor) / 10.0
    f["hot"] = (((d["temp"].fillna(60) - 85).clip(0, 20)) * outdoor) / 10.0
    # --- people
    ref_eff, ref_n = _asof_mean(d["referee"].tolist(), resid, done, SHRINK_REF)
    f["referee_tendency"] = ref_eff; f["_ref_n"] = ref_n
    hc_eff, hc_n = _asof_mean(d["home_coach"].tolist(), resid, done, SHRINK_COACH)
    ac_eff, ac_n = _asof_mean(d["away_coach"].tolist(), resid, done, SHRINK_COACH)
    f["coach_tendency"] = hc_eff + ac_eff; f["_coach_n"] = np.minimum(hc_n, ac_n)
    qb_h = d["home_qb_id"].tolist(); qb_a = d["away_qb_id"].tolist()
    last: dict = {}; qch = np.zeros(len(d)); qca = np.zeros(len(d))
    for i, r in enumerate(d.itertuples(index=False)):
        for team, qb, arr in ((r.home_team, qb_h[i], qch), (r.away_team, qb_a[i], qca)):
            prev = last.get(team)
            arr[i] = 1.0 if (prev is not None and isinstance(qb, str) and qb != prev) else 0.0
            if isinstance(qb, str):
                last[team] = qb
    f["qb_change"] = np.maximum(qch, qca)
    # --- the two teams
    fo_h, ag_h, fo_a, ag_a, ng_h, ng_a = _team_roll(d, "home_score", "away_score", TEAM_WINDOW)
    exp_total = (fo_h + ag_a + fo_a + ag_h) / 2.0
    f["teams_vs_line"] = np.where(np.isnan(exp_total), 0.0, exp_total - d["total_line"].to_numpy(dtype=float))
    f["_team_games"] = np.minimum(ng_h, ng_a)
    f["_home_for"], f["_home_against"], f["_away_for"], f["_away_against"] = fo_h, ag_h, fo_a, ag_a
    rh, ra = _team_resid(d, TEAM_WINDOW, SHRINK_TEAM)
    f["team_over_tendency"] = rh + ra
    f["spread_abs"] = d["spread_line"].abs().fillna(0.0) / 7.0
    f["line_level"] = (d["total_line"].fillna(44.0) - 44.0) / 5.0
    f["total_line"] = d["total_line"]
    for c in ("home_team", "away_team", "referee", "home_coach", "away_coach", "gameday", "weekday", "gametime", "roof", "surface", "temp", "wind"):
        f["_" + c] = d[c]
    return f


FEATURES = ["night", "thursday", "monday", "sunday_night", "holiday", "division", "late_season", "short_rest", "off_bye",
            "dome", "turf", "wind", "cold", "hot", "referee_tendency", "coach_tendency", "qb_change", "teams_vs_line",
            "team_over_tendency", "spread_abs", "line_level"]
GROUPS = {
    "setting": ["night", "thursday", "monday", "sunday_night", "holiday", "division", "late_season", "short_rest", "off_bye", "dome", "turf", "wind", "cold", "hot"],
    "people": ["referee_tendency", "coach_tendency", "qb_change"],
    "the_two_teams": ["teams_vs_line", "team_over_tendency"],
    "game_shape": ["spread_abs", "line_level"],
}
