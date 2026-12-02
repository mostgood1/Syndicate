"""Which in-game conditions explain whether a live MODEL != LINE flag beat the line? (todo #882, O3)

Lane `live-edge-accuracy`. READ-ONLY: reads graded flags from `scripts/live_edge_accuracy.py --flags-out`
and ESPN's public play-by-play (game summaries, cached on disk once a game is complete). Nothing here
prices or stakes anything. Betting change: no.

THE QUESTION. The tracker grades flags by sport, market, edge size and phase. The user's ideas for
what the model is missing are in-game: game shape, trends, momentum, pace, FG%, teams in the bonus,
players in foul trouble. None of these is in the live ledger. This script rebuilds each one AT THE
FLAG'S OWN GAME STATE (`state_period`, `state_clock_seconds`: the state the model priced) from the
play-by-play, then asks, per feature bucket: did the flagged side beat the book's fair more or less?

A feature that moves hit - fair is something the model mis-weighs relative to the market. A feature
that does not move it is already priced (or irrelevant). Neither is a reason to add a mechanism by
itself: a mechanism needs the engine's rates re-fit (`model_engine_standard.md`), and a move here
is a lead to pre-register, not a result.

FEATURES (basketball: nba, wnba, ncaab, wncaab), all from plays strictly before the flag's state:
  ORIENTED TO THE FLAG. Totals: +1 for an over, -1 for an under. Spreads / ML: the flagged team
  minus its opponent. So a positive value always means "the flag is WITH this condition".
  scoring_pace_vs_line   totals: (points so far / elapsed x regulation) - line, signed by side
  poss_pace_dev          totals: possessions per 40/48 so far vs the league's mean, signed
  efg_dev                totals: both teams' eFG so far vs the league mean, signed (hot shooting)
  efg_diff               spreads/ML: flagged team eFG - opponent eFG so far (shooting luck)
  ft_rate_diff           spreads/ML: flagged team FTA/FGA - opponent's
  in_bonus               totals: "<over|under> <teams in the bonus now, 0-2>" (categorical)
                         spreads/ML: flagged team in the bonus (1), opponent (-1), both / neither (0)
  foul_trouble_diff      spreads/ML: opponent's players in foul trouble - flagged team's
  run_2min               points in the last 120 s of game clock: totals both teams combined, signed
                         by side minus the regulation-rate expectation; spreads/ML flagged - opponent
  lead_changes           lead changes so far (game shape: a back-and-forth game), unsigned
  margin_for_flag        spreads/ML: the flagged team's current margin (game shape: chasing or leading)

TEAM FOULS AND BONUS follow each league's rule: NBA / WNBA / WNCAAB, the 5th team foul in a quarter
(2 in the last 2:00 of an NBA quarter is not modelled); NCAAB, the 7th foul in a half (1-and-1),
10th (double bonus). ESPN marks fouls as plays whose type text contains "Foul"; technicals are
excluded, offensive fouls are COUNTED (true in college, an overcount in the NBA) -- stated, not hidden.
FOUL TROUBLE: NBA 3+ in the first half / 4+ in Q3 / 5+ in Q4; WNBA and WNCAAB 2+ in Q1, 3+ in Q2,
4+ after; NCAAB 2+ in the first half, 4+ in the second.

OUTPUT: per sport x market (full game, main lines) x feature, the flags split into tertiles of the
feature (or by value for small integers), each with n, games and hit - fair with a 95% bootstrap CI
over games -- the same statistics as the tracker. Plus every flag with its features (--context-out).

    py -3 scripts/live_edge_context.py --flags C:\\tmp\\live_edge_accuracy\\flags_1117_1201.jsonl \\
        --cache-dir C:\\tmp\\live_edge_accuracy\\espn_cache --md-out ctx.md --context-out ctx.jsonl
"""
from __future__ import annotations

import argparse
import bisect
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import live_edge_accuracy as lea  # noqa: E402

BASKETBALL = ("nba", "wnba", "ncaab", "wncaab")
MAIN_FAMILIES = ("ml", "spread", "total")
RUN_WINDOW_S = 120.0

TOTAL_FEATURES = ("scoring_pace_vs_line", "poss_pace_dev", "efg_dev", "in_bonus", "run_2min", "lead_changes")
SIDE_FEATURES = ("margin_for_flag", "efg_diff", "ft_rate_diff", "in_bonus", "foul_trouble_diff", "run_2min",
                 "lead_changes")


def _clock_seconds(text: Any) -> float | None:
    text = str(text or "").strip()
    if not text:
        return None
    try:
        if ":" in text:
            mins, secs = text.split(":", 1)
            return int(mins) * 60 + float(secs)
        return float(text)
    except ValueError:
        return None


def _period_lengths(sport: str) -> tuple[int, float, float]:
    """(regulation periods, regulation period seconds, overtime seconds)."""
    periods, length = lea._REGULATION[sport]
    return periods, length, 300.0


def elapsed_seconds(sport: str, period: float, clock_left: float) -> float:
    periods, length, ot = _period_lengths(sport)
    period = int(period)
    if period <= periods:
        return (period - 1) * length + (length - clock_left)
    return periods * length + (period - periods - 1) * ot + (ot - clock_left)


def bonus_threshold(sport: str) -> int:
    return 7 if sport == "ncaab" else 5


def foul_period_key(sport: str, period: int) -> int:
    """The unit team fouls reset over: NCAAB the half (OT carries the second half), else the quarter (OT ~ Q4)."""
    periods = lea._REGULATION[sport][0]
    if sport == "ncaab":
        return min(period, 2)
    return min(period, periods) if period <= periods else periods


def trouble_threshold(sport: str, period: int) -> int:
    if sport == "nba":
        return 3 if period <= 2 else (4 if period == 3 else 5)
    if sport == "ncaab":
        return 2 if period <= 1 else 4
    return 2 if period <= 1 else (3 if period == 2 else 4)  # wnba, wncaab: four 10-minute quarters


def parse_plays(sport: str, summary: Mapping[str, Any], home_id: str, away_id: str) -> list[dict[str, Any]]:
    """The summary's plays as {t (elapsed s), period, team ('home'|'away'|None), kind fields}, by time."""
    out = []
    for play in summary.get("plays") or []:
        if not isinstance(play, Mapping):
            continue
        period = ((play.get("period") or {}).get("number"))
        clock = _clock_seconds((play.get("clock") or {}).get("displayValue"))
        if period is None or clock is None:
            continue
        team_id = str(((play.get("team") or {}).get("id")) or "")
        team = "home" if team_id == home_id else "away" if team_id == away_id else None
        text = str(((play.get("type") or {}).get("text")) or "")
        low = text.lower()
        pts_att = play.get("pointsAttempted") or 0
        shooting = bool(play.get("shootingPlay"))
        participants = play.get("participants") or []
        athlete = str(((participants[0] or {}).get("athlete") or {}).get("id") or "") if participants else ""
        out.append({
            "t": elapsed_seconds(sport, period, clock),
            "period": int(period),
            "team": team,
            "home_score": play.get("homeScore"),
            "away_score": play.get("awayScore"),
            "fga": shooting and pts_att in (2, 3),
            "fgm": shooting and pts_att in (2, 3) and bool(play.get("scoringPlay")),
            "three_a": shooting and pts_att == 3,
            "three_m": shooting and pts_att == 3 and bool(play.get("scoringPlay")),
            "fta": shooting and pts_att == 1,
            "oreb": "offensive rebound" in low,
            "tov": "turnover" in low or low in ("lost ball", "bad pass"),
            "foul": "foul" in low and "technical" not in low,
            "fouler": athlete if ("foul" in low and "technical" not in low) else "",
        })
    out.sort(key=lambda p: p["t"])
    return out


class GameState:
    """Cumulative counters along one game's plays, queried at a flag's elapsed time."""

    def __init__(self, sport: str, plays: list[dict[str, Any]]) -> None:
        self.sport = sport
        self.plays = plays
        self.times = [p["t"] for p in plays]

    def before(self, t: float) -> list[dict[str, Any]]:
        return self.plays[:bisect.bisect_right(self.times, t)]

    def features(self, t: float, period: int) -> dict[str, Any]:
        plays = self.before(t)
        sport = self.sport
        c: dict[str, dict[str, float]] = {s: defaultdict(float) for s in ("home", "away")}
        fouls_unit: dict[str, int] = {"home": 0, "away": 0}
        pf: dict[str, dict[str, int]] = {"home": defaultdict(int), "away": defaultdict(int)}
        unit = foul_period_key(sport, period)
        lead_changes, last_leader = 0, None
        for p in plays:
            team = p["team"]
            hs, as_ = p["home_score"], p["away_score"]
            if isinstance(hs, (int, float)) and isinstance(as_, (int, float)) and hs != as_:
                leader = "home" if hs > as_ else "away"
                if last_leader and leader != last_leader:
                    lead_changes += 1
                last_leader = leader
            if team is None:
                continue
            for k in ("fga", "fgm", "three_a", "three_m", "fta", "oreb", "tov"):
                if p[k]:
                    c[team][k] += 1
            if p["foul"]:
                if foul_period_key(sport, p["period"]) == unit:
                    fouls_unit[team] += 1
                if p["fouler"]:
                    pf[team][p["fouler"]] += 1
        last = next((p for p in reversed(plays) if isinstance(p["home_score"], (int, float))), None)
        hs = float(last["home_score"]) if last else 0.0
        as_ = float(last["away_score"]) if last else 0.0
        window = [p for p in plays if p["t"] > t - RUN_WINDOW_S]
        start = next((p for p in reversed(self.before(t - RUN_WINDOW_S))
                      if isinstance(p["home_score"], (int, float))), None)
        run_home = hs - (float(start["home_score"]) if start else 0.0) if window else 0.0
        run_away = as_ - (float(start["away_score"]) if start else 0.0) if window else 0.0
        threshold = bonus_threshold(sport)
        trouble = trouble_threshold(sport, period)
        return {
            "elapsed": t,
            "home_pts": hs, "away_pts": as_,
            "home": dict(c["home"]), "away": dict(c["away"]),
            # a team is IN THE BONUS when its OPPONENT has reached the threshold this foul period
            "home_in_bonus": fouls_unit["away"] >= threshold,
            "away_in_bonus": fouls_unit["home"] >= threshold,
            "home_trouble": sum(1 for n in pf["home"].values() if n >= trouble),
            "away_trouble": sum(1 for n in pf["away"].values() if n >= trouble),
            "run_home": run_home, "run_away": run_away,
            "lead_changes": lead_changes,
        }


def _efg(team: Mapping[str, float]) -> float | None:
    fga = team.get("fga", 0.0)
    return None if fga < 5 else (team.get("fgm", 0.0) + 0.5 * team.get("three_m", 0.0)) / fga


def _poss(team: Mapping[str, float]) -> float:
    return team.get("fga", 0.0) + 0.44 * team.get("fta", 0.0) - team.get("oreb", 0.0) + team.get("tov", 0.0)


def league_means(states: Iterable[tuple[str, GameState]]) -> dict[str, dict[str, float]]:
    """Per sport: eFG and possessions per regulation game, from every game's full play log."""
    acc: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for sport, gs in states:
        if not gs.plays:
            continue
        periods, length, _ = _period_lengths(sport)
        reg = periods * length
        f = gs.features(reg - 0.001, periods)
        for side in ("home", "away"):
            team = f[side]
            acc[sport]["fga"] += team.get("fga", 0.0)
            acc[sport]["efg_num"] += team.get("fgm", 0.0) + 0.5 * team.get("three_m", 0.0)
            acc[sport]["poss"] += _poss(team)
        acc[sport]["games"] += 1
    out = {}
    for sport, a in acc.items():
        if a["fga"] and a["games"]:
            out[sport] = {"efg": a["efg_num"] / a["fga"], "poss_per_game": a["poss"] / a["games"] / 2.0}
    return out


def flag_features(flag: Mapping[str, Any], f: Mapping[str, Any], means: Mapping[str, float]) -> dict[str, Any]:
    sport = flag["sport"]
    periods, length, _ = _period_lengths(sport)
    reg = periods * length
    elapsed = max(f["elapsed"], 1.0)
    fam = lea._OUTCOME_FAMILY[flag["family"]]
    out: dict[str, Any] = {"lead_changes": f["lead_changes"]}
    home, away = f["home"], f["away"]
    if fam == "total":
        sign = 1.0 if flag["side"] == "over" else -1.0
        total = f["home_pts"] + f["away_pts"]
        line = flag.get("line")
        if line is not None and f["elapsed"] >= 120:
            out["scoring_pace_vs_line"] = sign * (total / elapsed * reg - line)
        if f["elapsed"] >= 120 and means:
            poss = (_poss(home) + _poss(away)) / 2.0 / elapsed * reg
            out["poss_pace_dev"] = sign * (poss - means["poss_per_game"])
        both = {k: home.get(k, 0.0) + away.get(k, 0.0) for k in ("fga", "fgm", "three_m")}
        e = _efg(both)
        if e is not None and means:
            out["efg_dev"] = sign * (e - means["efg"])
        # Categorical, not signed: a signed 0 split "-0" (unders) from "0" (overs) and hid the side.
        out["in_bonus"] = f'{flag["side"]} {int(f["home_in_bonus"]) + int(f["away_in_bonus"])}'

        expected = total / elapsed * RUN_WINDOW_S if f["elapsed"] >= 300 else None
        if expected is not None:
            out["run_2min"] = sign * (f["run_home"] + f["run_away"] - expected)
        return out
    me, opp = ("home", "away") if flag["side"] == "home" else ("away", "home")
    out["margin_for_flag"] = f[f"{me}_pts"] - f[f"{opp}_pts"]
    e_me, e_opp = _efg(f[me]), _efg(f[opp])
    if e_me is not None and e_opp is not None:
        out["efg_diff"] = e_me - e_opp
    if f[me].get("fga", 0.0) >= 5 and f[opp].get("fga", 0.0) >= 5:
        out["ft_rate_diff"] = f[me].get("fta", 0.0) / f[me]["fga"] - f[opp].get("fta", 0.0) / f[opp]["fga"]
    out["in_bonus"] = int(f[f"{me}_in_bonus"]) - int(f[f"{opp}_in_bonus"])
    out["foul_trouble_diff"] = f[f"{opp}_trouble"] - f[f"{me}_trouble"]
    out["run_2min"] = f[f"run_{me}"] - f[f"run_{opp}"]
    return out


def bucketise(rows: list[dict[str, Any]], feature: str) -> dict[str, list[dict[str, Any]]]:
    present = [r for r in rows if r.get(feature) is not None]
    if not present:
        return {}
    if isinstance(present[0][feature], str):
        by: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in present:
            by[str(r[feature])].append(r)
        return dict(by)
    vals = sorted(r[feature] for r in present)
    distinct = sorted(set(vals))
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if len(distinct) <= 5:
        for r in rows:
            if r.get(feature) is not None:
                groups[f"={r[feature]:g}"].append(r)
        return dict(groups)
    lo, hi = vals[len(vals) // 3], vals[2 * len(vals) // 3]
    for r in rows:
        v = r.get(feature)
        if v is None:
            continue
        name = (f"low (<{lo:.3g})" if v < lo else f"high (>={hi:.3g})" if v >= hi else f"mid [{lo:.3g}, {hi:.3g})")
        groups[name].append(r)
    return dict(groups)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--flags", required=True, help="graded flags from live_edge_accuracy.py --flags-out")
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--sports", default="nba,ncaab,wncaab")
    ap.add_argument("--min-games", type=int, default=20)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--md-out", default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--context-out", default=None)
    args = ap.parse_args(argv)

    from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

    sports = {s.strip() for s in args.sports.split(",") if s.strip()} & set(BASKETBALL)
    flags = [f for f in lea.read_jsonl(Path(args.flags))
             if f.get("sport") in sports and f.get("segment") == "full" and f.get("family") in MAIN_FAMILIES
             and f.get("state_period") is not None and f.get("state_clock_seconds") is not None]
    settler = EspnPopulationSettler(cache_dir=args.cache_dir)
    games: dict[tuple[str, str], GameState | None] = {}
    misses: dict[str, int] = defaultdict(int)
    for f in flags:
        key = (f["sport"], f.get("espn_event_id") or "")
        if key in games:
            continue
        event, _ = settler._locate(f["sport"], {"home_team": f["home_team"], "away_team": f["away_team"],
                                                "commence_time": f["date"]})
        if event is None:
            games[key] = None
            misses["game_not_located"] += 1
            continue
        summary = settler._summary(f["sport"], event["event_id"])
        if not isinstance(summary, Mapping) or not summary.get("plays"):
            games[key] = None
            misses["no_play_by_play"] += 1
            continue
        plays = parse_plays(f["sport"], summary, event["home"]["espn_team_id"], event["away"]["espn_team_id"])
        games[key] = GameState(f["sport"], plays)
        if len(games) % 50 == 0:
            print(f"[live_edge_context] games read {len(games)}", file=sys.stderr, flush=True)
    means = league_means((k[0], g) for k, g in games.items() if g is not None)
    print(f"[live_edge_context] games={len(games)} misses={dict(misses)} league={means}", file=sys.stderr, flush=True)

    enriched = []
    for f in flags:
        gs = games.get((f["sport"], f.get("espn_event_id") or ""))
        if gs is None:
            continue
        period = int(f["state_period"])
        t = elapsed_seconds(f["sport"], period, float(f["state_clock_seconds"]))
        state = gs.features(t, period)
        enriched.append({**f, **flag_features(f, state, means.get(f["sport"], {}))})

    rng = random.Random(args.seed)
    report: dict[str, Any] = {}
    lines = [f"# What explains a live flag's result? (graded flags with play-by-play context)", "",
             f"Flags: {len(enriched):,} of {len(flags):,} (full game, main ML / spread / total, basketball). "
             f"League means from the same games: {json.dumps({k: {m: round(v, 3) for m, v in d.items()} for k, d in means.items()})}. "
             f"Positive feature values mean the flag is WITH the condition (see the script's docstring). "
             f"95% CIs bootstrap over games; under {args.min_games} games UNMEASURED.", ""]
    for sport in sorted(sports):
        for fam in MAIN_FAMILIES:
            rows = [r for r in enriched if r["sport"] == sport and r["family"] == fam]
            if not rows:
                continue
            feats = TOTAL_FEATURES if fam == "total" else SIDE_FEATURES
            base = lea.summarise(rows, min_games=args.min_games, boot=args.boot, rng=rng)
            lines += [f"## {sport} {fam}: all {base['n']:,} flags / {base['games']} games, hit - fair "
                      f"{base.get('hit_minus_fair_pp', 0):+.1f} {base.get('hit_minus_fair_pp_ci', '')}", "",
                      "| feature | bucket | flags | games | hit - fair pp [95% CI] | hit - model pp |",
                      "|---|---|---|---|---|---|"]
            for feat in feats:
                for bucket, grp in sorted(bucketise(rows, feat).items()):
                    s = lea.summarise(grp, min_games=args.min_games, boot=args.boot, rng=rng)
                    report[f"{sport}|{fam}|{feat}|{bucket}"] = s
                    ci = s.get("hit_minus_fair_pp_ci")
                    cell = f"{s['hit_minus_fair_pp']:+.1f}" + (f" [{ci[0]:+.1f}, {ci[1]:+.1f}]" if ci else " (thin)")
                    lines.append(f"| {feat} | {bucket} | {s['n']} | {s['games']} | {cell} | {s['hit_minus_model_pp']:+.1f} |")
            lines.append("")
    md = "\n".join(lines) + "\n"
    print(md)
    if args.md_out:
        Path(args.md_out).write_text(md, encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps({"league": means, "misses": misses, "report": report}, indent=1),
                                       encoding="utf-8")
    if args.context_out:
        with Path(args.context_out).open("w", encoding="utf-8") as handle:
            for r in enriched:
                handle.write(json.dumps(r) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
