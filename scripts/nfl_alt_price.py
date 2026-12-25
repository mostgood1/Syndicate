"""Joint chance and lowest price worth taking for an NFL alternate-line ticket, from how past results landed from their main lines (scripts/nfl_alt_lines_model.py).
Legs: qb_under:L qb_over:L wr_under:L wr_over:L total_under:T total_over:T away_plus:X (away team +X) home_minus:X (home team -X) home_plus:X away_minus:X.
Player-yard chances are haircut 30% toward 50% (past-weeks check: 5-9 points overconfident). qb+wr legs in the same direction use rho 0.33 (both-under by symmetry, untested);
everything else is independent. Usage: python nfl_alt_price.py --qb-main 270.5 --wr-main 75.5 --total-main 47.75 --home-fav 3.2 [--boost 0.25] leg [leg ...]"""
import argparse
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.shared import most_likely as m  # noqa: E402

R = pickle.load(open(str(Path.home() / "ml_run/nfl_alt_resid.pkl"), "rb"))


def F(arr):
    r = np.sort(arr - np.median(arr))
    return lambda x: float(np.searchsorted(r, x, side="left")) / len(r)


Fp, Fr, Ft, Fm = F(R["pass"]), F(R["rec"]), F(R["tres"]), F(R["mres"])


def shr(p):
    return 0.5 + 0.7 * (p - 0.5)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qb-main", type=float, default=270.5); ap.add_argument("--wr-main", type=float, default=75.5)
    ap.add_argument("--total-main", type=float, default=47.75); ap.add_argument("--home-fav", type=float, default=3.2, help="home team favoured by this much (negative if underdog)")
    ap.add_argument("--boost", type=float, default=0.25); ap.add_argument("legs", nargs="+")
    a = ap.parse_args()
    chances, kinds = [], []
    for leg in a.legs:
        k, v = leg.split(":"); v = float(v)
        if k == "qb_under": p = shr(Fp((v - a.qb_main) / a.qb_main)); kd = ("qb", "under")
        elif k == "qb_over": p = shr(1 - Fp((v - a.qb_main) / a.qb_main)); kd = ("qb", "over")
        elif k == "wr_under": p = shr(Fr((v - a.wr_main) / a.wr_main)); kd = ("wr", "under")
        elif k == "wr_over": p = shr(1 - Fr((v - a.wr_main) / a.wr_main)); kd = ("wr", "over")
        elif k == "total_under": p = Ft(v - a.total_main); kd = ("tot", "under")
        elif k == "total_over": p = 1 - Ft(v - a.total_main); kd = ("tot", "over")
        elif k == "away_plus": p = Fm(v - a.home_fav); kd = ("side", "away")        # home margin < v
        elif k == "home_minus": p = 1 - Fm(v - a.home_fav); kd = ("side", "home")   # home margin > v
        elif k == "home_plus": p = 1 - Fm(-v - a.home_fav); kd = ("side", "home")   # home margin > -v
        elif k == "away_minus": p = Fm(-v - a.home_fav); kd = ("side", "away")      # home margin < -v
        else: raise SystemExit(f"unknown leg {leg}")
        chances.append(p); kinds.append(kd)
    q = 1.0
    used = set()
    i_qb = [i for i, k in enumerate(kinds) if k[0] == "qb"]
    i_wr = [i for i, k in enumerate(kinds) if k[0] == "wr"]
    for i in i_qb:
        for j in i_wr:
            if kinds[i][1] == kinds[j][1] and i not in used and j not in used:
                q *= m.joint_two(chances[i], chances[j], 0.33); used |= {i, j}
    for i, p in enumerate(chances):
        if i not in used:
            q *= p
    ind = float(np.prod(chances))
    am = m.decimal_to_american_str

    def need(x):
        return m.boost_break_even_decimal(x, a.boost)
    print("legs:", ", ".join(f"{l} {c:.0%}" for l, c in zip(a.legs, chances)))
    print(f"joint {q:.1%} (independent {ind:.1%}); fair before boost {am(1/q)}; LOWEST price worth taking BEFORE the boost {am(need(q))} (shown after the boost: {am(m.boosted_decimal(need(q), a.boost))}); with 2-pt margin {am(need(q-0.02))}; with 4-pt margin {am(need(q-0.04))}")


if __name__ == "__main__":
    main()
