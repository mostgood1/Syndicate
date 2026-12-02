"""Which football game situations explain whether a live MODEL != LINE flag beat the line? (todo #882)

Lane `live-edge-accuracy`. READ-ONLY, the football twin of `scripts/live_edge_context.py`: it reads graded
flags (`live_edge_accuracy.py --flags-out`) and ESPN's public play-by-play (`drives.previous[].plays`, cached
on disk once a game is complete), rebuilds the game situation AT EACH FLAG, and grades flags by feature
bucket with the tracker's statistics (hit - fair, 95% bootstrap over games). Betting change: no.

WHERE A FLAG SITS IN THE GAME. NCAAF ledger rows carry `state_period` / `state_clock_seconds` (the state the
model priced); the flag is placed at that game clock. NFL rows carry no state (measured 12-02: every NFL
row's state fields are None), so an NFL flag is placed by WALLCLOCK: the last play whose ESPN `wallclock` is
at or before the row's `live_state_as_of` (else `recorded_at`). The method used is recorded per flag
(`ctx_anchor`: clock | wallclock).

FEATURES, oriented to the flag (positive = the flag is WITH the condition):
  totals (+1 over, -1 under):
    scoring_pace_vs_line  (points so far / elapsed x 60 min) - line, signed
    plays_pace_dev        offensive plays per 60 min so far vs the league's mean, signed
    ypp_dev               yards per play so far (both teams) vs the league's mean, signed
    threat                the ball-carrier's field position now: 1 red zone (<= 20 yards to go), 0.5 in
                          range (21-40), 0 otherwise; signed by side (a drive near the end zone favours over)
  spreads / ML (the flagged team vs its opponent):
    margin_for_flag       the flagged team's current margin (game shape)
    has_ball              +1 the flagged team has the ball, -1 the opponent, 0 unknown
    threat                +threat if the flagged team has the ball, -threat if the opponent does
    ypp_diff              flagged team's yards per play - opponent's (efficiency so far)
    turnover_diff         opponent's turnovers - flagged team's (turnover luck so far)
  both:
    late_down             1 when the current play is 3rd or 4th down, else 0 (unsigned situation flag)

OUTPUT: the same markdown / json / per-flag jsonl as the basketball script.

    py -3 scripts/live_edge_context_football.py --flags <flags.jsonl> --cache-dir <cache> \\
        --md-out ctx_fb.md --json-out ctx_fb.json --context-out ctx_fb.jsonl
"""
from __future__ import annotations

import argparse
import bisect
import json
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import live_edge_accuracy as lea  # noqa: E402
from scripts.live_edge_context import bucketise, _clock_seconds  # noqa: E402

FOOTBALL = ("nfl", "ncaaf")
MAIN_FAMILIES = ("ml", "spread", "total")
PERIOD_S, PERIODS, OT_S = 900.0, 4, 900.0
TOTAL_FEATURES = ("scoring_pace_vs_line", "plays_pace_dev", "ypp_dev", "threat", "late_down")
SIDE_FEATURES = ("margin_for_flag", "has_ball", "threat", "ypp_diff", "turnover_diff", "late_down")


def elapsed_seconds(period: int, clock_left: float) -> float:
    if period <= PERIODS:
        return (period - 1) * PERIOD_S + (PERIOD_S - clock_left)
    return PERIODS * PERIOD_S + (period - PERIODS - 1) * OT_S + (OT_S - clock_left)


def _ts(text: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def threat_of(yards_to_endzone: Any) -> float:
    y = lea._f(yards_to_endzone)
    if y is None:
        return 0.0
    return 1.0 if y <= 20 else 0.5 if y <= 40 else 0.0


def parse_plays(summary: Mapping[str, Any], home_id: str, away_id: str) -> list[dict[str, Any]]:
    """Every play of every drive, in game order: time, wallclock, offence, yards, turnover, end state."""
    out = []
    seq = 0
    for drive in ((summary.get("drives") or {}).get("previous") or []):
        for play in drive.get("plays") or []:
            seq += 1
            period = (play.get("period") or {}).get("number")
            clock = _clock_seconds((play.get("clock") or {}).get("displayValue"))
            if period is None or clock is None:
                continue
            start = play.get("start") or {}
            end = play.get("end") or {}
            offence_id = str(((start.get("team") or {}).get("id")) or "")
            offence = "home" if offence_id == home_id else "away" if offence_id == away_id else None
            end_id = str(((end.get("team") or {}).get("id")) or "")
            end_team = "home" if end_id == home_id else "away" if end_id == away_id else None
            text = str(((play.get("type") or {}).get("text")) or "").lower()
            scrimmage = offence is not None and not any(w in text for w in ("kickoff", "punt", "timeout", "end of",
                                                                            "extra point", "two-point", "penalty"))
            out.append({
                "t": elapsed_seconds(int(period), clock), "seq": seq, "wall": _ts(play.get("wallclock")),
                "offence": offence, "scrimmage": scrimmage,
                "yards": lea._f(play.get("statYardage")) or 0.0,
                "turnover": bool(play.get("isTurnover")),
                "home_score": play.get("homeScore"), "away_score": play.get("awayScore"),
                "end_team": end_team, "end_down": lea._f(end.get("down")),
                "end_yte": lea._f(end.get("yardsToEndzone")),
            })
    out.sort(key=lambda p: (p["t"], p["seq"]))
    return out


class FootballGame:
    def __init__(self, plays: list[dict[str, Any]]) -> None:
        self.plays = plays
        self.times = [p["t"] for p in plays]

    def index_at_clock(self, t: float) -> int:
        return bisect.bisect_right(self.times, t)

    def index_at_wall(self, wall: float) -> int:
        n = 0
        for i, p in enumerate(self.plays):
            if p["wall"] is not None and p["wall"] <= wall:
                n = i + 1
        return n

    def state(self, n: int) -> dict[str, Any]:
        plays = self.plays[:n]
        c = {s: defaultdict(float) for s in ("home", "away")}
        for p in plays:
            if p["scrimmage"]:
                c[p["offence"]]["plays"] += 1
                c[p["offence"]]["yards"] += p["yards"]
            if p["turnover"] and p["offence"]:
                c[p["offence"]]["turnovers"] += 1
        last = next((p for p in reversed(plays) if isinstance(p["home_score"], (int, float))), None)
        cur = plays[-1] if plays else None
        return {
            "elapsed": cur["t"] if cur else 0.0,
            "home_pts": float(last["home_score"]) if last else 0.0,
            "away_pts": float(last["away_score"]) if last else 0.0,
            "home": dict(c["home"]), "away": dict(c["away"]),
            "ball": cur["end_team"] if cur else None,
            "threat": threat_of(cur["end_yte"]) if cur else 0.0,
            "late_down": 1 if cur and cur["end_down"] in (3.0, 4.0) else 0,
        }


def league_means(games: list[FootballGame]) -> dict[str, float]:
    plays = yards = 0.0
    for g in games:
        s = g.state(len(g.plays))
        plays += s["home"].get("plays", 0) + s["away"].get("plays", 0)
        yards += s["home"].get("yards", 0) + s["away"].get("yards", 0)
    n = len(games)
    return {"plays_per_game": plays / n, "ypp": yards / plays} if n and plays else {}


def flag_features(flag: Mapping[str, Any], s: Mapping[str, Any], means: Mapping[str, float]) -> dict[str, Any]:
    out: dict[str, Any] = {"late_down": s["late_down"]}
    elapsed = max(s["elapsed"], 1.0)
    fam = lea._OUTCOME_FAMILY[flag["family"]]
    h, a = s["home"], s["away"]
    if fam == "total":
        sign = 1.0 if flag["side"] == "over" else -1.0
        if flag.get("line") is not None and s["elapsed"] >= 300:
            out["scoring_pace_vs_line"] = sign * ((s["home_pts"] + s["away_pts"]) / elapsed * 3600 - flag["line"])
        plays = h.get("plays", 0) + a.get("plays", 0)
        if means and s["elapsed"] >= 300:
            out["plays_pace_dev"] = sign * (plays / elapsed * 3600 - means["plays_per_game"])
        if means and plays >= 10:
            out["ypp_dev"] = sign * ((h.get("yards", 0) + a.get("yards", 0)) / plays - means["ypp"])
        out["threat"] = sign * s["threat"] if s["ball"] else 0.0
        return out
    me, opp = ("home", "away") if flag["side"] == "home" else ("away", "home")
    out["margin_for_flag"] = s[f"{me}_pts"] - s[f"{opp}_pts"]
    out["has_ball"] = 0 if s["ball"] is None else (1 if s["ball"] == me else -1)
    out["threat"] = out["has_ball"] * s["threat"]
    if s[me].get("plays", 0) >= 5 and s[opp].get("plays", 0) >= 5:
        out["ypp_diff"] = s[me]["yards"] / s[me]["plays"] - s[opp]["yards"] / s[opp]["plays"]
    out["turnover_diff"] = s[opp].get("turnovers", 0) - s[me].get("turnovers", 0)
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--flags", required=True)
    ap.add_argument("--cache-dir", default=None)
    ap.add_argument("--sports", default="ncaaf,nfl")
    ap.add_argument("--min-games", type=int, default=20)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--md-out", default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--context-out", default=None)
    args = ap.parse_args(argv)

    from syndicate.features.shared.population_outcomes_espn import EspnPopulationSettler

    sports = {s.strip() for s in args.sports.split(",") if s.strip()} & set(FOOTBALL)
    flags = [f for f in lea.read_jsonl(Path(args.flags))
             if f.get("sport") in sports and f.get("segment") == "full" and f.get("family") in MAIN_FAMILIES]
    settler = EspnPopulationSettler(cache_dir=args.cache_dir)
    games: dict[tuple[str, str], FootballGame | None] = {}
    misses: dict[str, int] = defaultdict(int)
    for f in flags:
        key = (f["sport"], f.get("espn_event_id") or "")
        if key in games:
            continue
        event, _ = settler._locate(f["sport"], {"home_team": f["home_team"], "away_team": f["away_team"],
                                                "commence_time": f["date"]})
        summary = settler._summary(f["sport"], event["event_id"]) if event else None
        if not isinstance(summary, Mapping) or not (summary.get("drives") or {}).get("previous"):
            games[key] = None
            misses["no_play_by_play" if event else "game_not_located"] += 1
            continue
        games[key] = FootballGame(parse_plays(summary, event["home"]["espn_team_id"], event["away"]["espn_team_id"]))
    means = {sp: league_means([g for (s, _), g in games.items() if s == sp and g is not None]) for sp in sports}
    print(f"[live_edge_context_football] games={len(games)} misses={dict(misses)} league={means}",
          file=sys.stderr, flush=True)

    enriched, anchors = [], defaultdict(int)
    for f in flags:
        g = games.get((f["sport"], f.get("espn_event_id") or ""))
        if g is None:
            continue
        if f.get("state_period") is not None and f.get("state_clock_seconds") is not None:
            n, anchor = g.index_at_clock(elapsed_seconds(int(f["state_period"]), float(f["state_clock_seconds"]))), "clock"
        else:
            wall = _ts(f.get("live_state_as_of")) or _ts(f.get("recorded_at"))
            if wall is None:
                anchors["no_anchor"] += 1
                continue
            n, anchor = g.index_at_wall(wall), "wallclock"
        anchors[anchor] += 1
        enriched.append({**f, "ctx_anchor": anchor, **flag_features(f, g.state(n), means.get(f["sport"], {}))})

    rng = random.Random(args.seed)
    report: dict[str, Any] = {}
    lines = ["# What explains a live football flag's result? (graded flags with play-by-play context)", "",
             f"Flags: {len(enriched):,} of {len(flags):,} (full game, main ML / spread / total). Anchors: "
             f"{dict(anchors)}. League means: {json.dumps({k: {m: round(v, 3) for m, v in d.items()} for k, d in means.items()})}. "
             f"Positive = the flag is WITH the condition. 95% CIs bootstrap over games; under {args.min_games} games UNMEASURED.",
             ""]
    for sport in sorted(sports):
        for fam in MAIN_FAMILIES:
            rows = [r for r in enriched if r["sport"] == sport and r["family"] == fam]
            if not rows:
                continue
            base = lea.summarise(rows, min_games=args.min_games, boot=args.boot, rng=rng)
            lines += [f"## {sport} {fam}: all {base['n']:,} flags / {base['games']} games, hit - fair "
                      f"{base.get('hit_minus_fair_pp', 0):+.1f} {base.get('hit_minus_fair_pp_ci', '')}", "",
                      "| feature | bucket | flags | games | hit - fair pp [95% CI] | hit - model pp |",
                      "|---|---|---|---|---|---|"]
            for feat in (TOTAL_FEATURES if fam == "total" else SIDE_FEATURES):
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
        Path(args.json_out).write_text(json.dumps({"league": means, "misses": misses, "anchors": anchors,
                                                   "report": report}, indent=1), encoding="utf-8")
    if args.context_out:
        with Path(args.context_out).open("w", encoding="utf-8") as handle:
            for r in enriched:
                handle.write(json.dumps(r) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
