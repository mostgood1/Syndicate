"""Build syndicate/features/scenario/data/hockey_ot_extra_v1.json: the average goals overtime and the shootout add, by goal margin and regulation time left.
Every NHL game tied after 60 minutes adds exactly one goal to the total books settle on (an overtime goal, or the shootout winner's credited goal), so the
extra is P(tied at 60:00 | margin now, minutes left). Input: a JSON of {game_id: {goals: [[period, periodType, 'mm:ss', home?]...], hs, as_, last_period}} pulled from
api-web.nhle.com play-by-play (regular season, finished games). Empirical cells are shrunk toward a Skellam fit by n/(n+K)."""
import json, math, sys

K = 30
LEFT_EDGES = [0, 3, 6, 10, 15, 20, 30, 40, 50, 60]      # minutes left in regulation, bucket [lo, hi)


def skellam_tied(left, m, rate):
    """P(tied at end | home-minus-away = m now, `left` min to go), each side scoring rate/2 per minute... rate = total goals per minute."""
    lam = rate / 2 * left
    if lam <= 0:
        return 1.0 if m == 0 else 0.0
    k = -m                                              # trailing side must gain -m more than the other: net change = -m
    s = 0.0
    for a in range(0, 40):
        b = a + k
        if b < 0:
            continue
        s += math.exp(-2 * lam + (a + b) * math.log(lam) - math.lgamma(a + 1) - math.lgamma(b + 1))
    return s


def secs(t):
    mm, ss = t.split(":")
    return int(mm) * 60 + int(ss)


def main(src, out):
    games = json.load(open(src))
    cells = {}
    tot_goals = n_games = 0
    for g in games.values():
        reg = sorted((secs(t), h) for p, pt, t, h in ((a[0], a[1], a[2], a[3]) for a in g["goals"]) if pt == "REG" for t in [f"{(p - 1) * 20 + secs(t) // 60}:{secs(t) % 60:02d}"])
        end_tied = sum(1 if h else -1 for _, h in reg) == 0
        n_games += 1
        tot_goals += len(reg)
        for minute in range(0, 60):                     # a reading taken each minute
            t = minute * 60
            m = sum(1 if h else -1 for s, h in reg if s <= t)
            am = min(abs(m), 3)
            left = 60 - minute
            b = max(i for i, e in enumerate(LEFT_EDGES[:-1]) if e < left) if left > 0 else 0
            c = cells.setdefault((b, am), [0, 0])
            c[0] += 1
            c[1] += end_tied
    rate = tot_goals / n_games / 60
    table = {}
    for (b, am), (n, k) in sorted(cells.items()):
        mid = (LEFT_EDGES[b] + LEFT_EDGES[b + 1]) / 2
        prior = skellam_tied(mid, am, rate)
        p = (k + K * prior) / (n + K)
        table[f"{b},{am}"] = {"n": n, "raw": round(k / n, 4), "skellam": round(prior, 4), "p": round(p, 4)}
    json.dump({"version": 1, "games": n_games, "goals_per_game_regulation": round(tot_goals / n_games, 3), "left_edges_min": LEFT_EDGES, "margin_cap": 3, "shrink_k": K, "cells": table}, open(out, "w"), indent=1)
    print(n_games, "games", round(rate * 60, 3), "reg goals/game,", len(table), "cells")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
