"""Weekly ratings artifact for the display-only UEFA projections (lane uefa-display-sims).

Puts every club in this season's UCL / UEL / UECL on one (A, D) scale and writes
`<source-root>/uefa_model/ratings_<as_of>.json` plus `ratings_latest.json`, which
`scripts/build_uefa_projections.py` reads. Nothing that prices or bets reads either file.

The model is the October registration's (todo #699; `.syndicate/findings_2026-10-16_uefa_outscope_ratings.md`),
run through the same audited research code (`fit_uefa_outscope_ratings._build`), with two production choices:
  * in-scope clubs use production's CURRENT domestic rating (`build_soccer_artifacts._load_team_ratings`, the
    exact call the domestic sims use), mapped onto the cross-league scale by a CONST fit on every cross-league
    UEFA match the fleet's disk can rate;
  * out-of-scope clubs use the FITTED arm (club deviation + association effect + out-of-scope mean) with the
    snapshot's registered taus (club 10, association 2) and the registered 365-day half-life.

Inputs under the root (written by `scripts/fetch_uefa_history.py --out-root <root>/uefa` and
`scripts/fit_uefa_league_offsets.py pull --root <root>`): `uefa/<comp>/history/uefa_results_*.csv`, `raw/`,
`domestic_rows.json`, `uefa_flags.json`. The research code reads production's history from `<root>/prod_history`;
here that read is pointed straight at the source root instead (no symlink: `<root>` lives INSIDE the source root on
the fleet, and a link back to its own parent is a loop for any walker -- the backup, the mirror, an rglob).

    python scripts/build_uefa_ratings.py --root ~/syndicate-prod/data/soccer_source/uefa_model \
        --source-root ~/syndicate-prod/data/soccer_source [--as-of 2026-12-08] [--holdout-from 2026-07-01]

Run at Idle / `nice -n 19`: the fleet shares the machine.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT, ROOT / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import numpy as np  # noqa: E402

import fit_uefa_offsets_prod_ratings as prod  # noqa: E402
import fit_uefa_outscope_ratings as research  # noqa: E402
from syndicate.features.soccer import uefa_league_offsets as ulo  # noqa: E402
from syndicate.features.soccer import uefa_outscope_ratings as uor  # noqa: E402
from syndicate.features.soccer.features.team_names import match_team_name  # noqa: E402
from syndicate.features.soccer.uefa_projections import RATINGS_LATEST  # noqa: E402

#: The 2026-10-16 snapshot's selected taus (findings s4: tau_club 10, tau_k 2). Fixed, not re-selected weekly.
TAU_CLUB = 10.0
TAU_ASSOC = 2.0


def _load_build_module():
    spec = importlib.util.spec_from_file_location("build_soccer_artifacts_for_uefa", ROOT / "scripts" / "build_soccer_artifacts.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, indent=1, default=float), encoding="utf-8")
    os.replace(tmp, path)


def _point_prod_history_at(source_root: Path) -> None:
    """`fit_uefa_offsets_prod_ratings._build` reads `ProdRatingIndex(root / "prod_history")`; read the source root."""
    original = prod.ProdRatingIndex
    if getattr(original, "_uefa_source_root", None) is not None:
        return

    def _index(_ignored_path, *a, **kw):
        return original(source_root, *a, **kw)

    _index._uefa_source_root = source_root  # type: ignore[attr-defined]
    prod.ProdRatingIndex = _index


def _ll(fit, matches) -> float:
    return float(np.mean([uor.score_match(fit, m)["log_loss"] for m in matches])) if matches else float("nan")


def holdout(pending, cross, assoc, cutoff: date, as_of: date) -> dict:
    """Fit on matches before `cutoff`, score the OOS-involving matches from `cutoff` to `as_of`."""
    const = ulo.fit_cross_league([m for m in cross if prod_day(m) < cutoff], with_offset=True)
    ms = [p.materialise(const) for p in pending]
    train = [m for m in ms if m.day < cutoff]
    test = [m for m in ms if cutoff <= m.day < as_of and not m.extra_time]
    w = uor.recency_weights([m.day for m in train], cutoff, uor.HALF_LIFE_DAYS)
    fits = {
        "fitted": uor.fit_outscope(train, assoc, mode=uor.MODE_FITTED, weights=w, tau_club=TAU_CLUB, tau_assoc=TAU_ASSOC),
        "prior": uor.fit_outscope(train, assoc, mode=uor.MODE_PRIOR, weights=w, tau_assoc=TAU_ASSOC),
        "promoted": uor.fit_outscope(train, assoc, mode=uor.MODE_FIXED, weights=w,
                                     fixed=(const.beta * uor.PROMOTED_RATING, const.beta * uor.PROMOTED_RATING)),
    }
    out = {"cutoff": cutoff.isoformat(), "n_train": len(train), "n_test": len(test), "const_beta": const.beta,
           "log_loss": {k: _ll(f, test) for k, f in fits.items()}}
    if test:
        d = [uor.score_match(fits["fitted"], m)["log_loss"] - uor.score_match(fits["promoted"], m)["log_loss"] for m in test]
        out["fitted_minus_promoted"] = ulo.paired_bootstrap_ci(d)
        d2 = [uor.score_match(fits["fitted"], m)["log_loss"] - uor.score_match(fits["prior"], m)["log_loss"] for m in test]
        out["fitted_minus_prior"] = ulo.paired_bootstrap_ci(d2)
    return out


_CROSS_DAYS: dict[str, date] = {}


def prod_day(m) -> date:
    return _CROSS_DAYS[m.event_id]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", required=True)
    ap.add_argument("--source-root", required=True)
    ap.add_argument("--as-of", default=date.today().isoformat())
    ap.add_argument("--holdout-from", default="2026-07-01")
    args = ap.parse_args(argv)
    root, source_root = Path(args.root).expanduser(), Path(args.source_root).expanduser()
    as_of = date.fromisoformat(args.as_of)
    _point_prod_history_at(source_root)

    placed, flags = prod._placed(root)
    pending, cross, assoc, skipped, appearances, names = research._build(root)
    _, days, _, _, _ = prod._build(root, use_aliases=True)
    _CROSS_DAYS.update(days)
    pending = [p for p in pending if p.day < as_of]
    cross = [m for m in cross if days[m.event_id] < as_of]
    print(f"[uefa_ratings] INPUTS oos_matches={len(pending)} cross_matches={len(cross)} skipped={dict(skipped)}", flush=True)

    check = holdout(pending, cross, assoc, date.fromisoformat(args.holdout_from), as_of)
    print(f"[uefa_ratings] HOLDOUT {json.dumps(check, default=float)}", flush=True)

    const = ulo.fit_cross_league(cross, with_offset=True)
    ms = [p.materialise(const) for p in pending]
    w = uor.recency_weights([m.day for m in ms], as_of, uor.HALF_LIFE_DAYS)
    fit = uor.fit_outscope(ms, assoc, mode=uor.MODE_FITTED, weights=w, tau_club=TAU_CLUB, tau_assoc=TAU_ASSOC)
    print(f"[uefa_ratings] FIT beta={const.beta:.3f} offsets={ {k: round(v, 3) for k, v in const.offsets.items()} } "
          f"mu={fit.mu:.3f} eta={fit.eta:.3f} g=({fit.g_A:.3f},{fit.g_D:.3f}) n={fit.n_matches}", flush=True)

    # Every club in this season's (and last season's) UEFA rows, current classification.
    current_season = max(int(r["season"]) for r in placed)
    build = _load_build_module()
    tables: dict[str, dict] = {}
    clubs: dict[str, dict] = {}
    kinds = Counter()
    for row in sorted(placed, key=lambda r: r["date"]):
        season = int(row["season"])
        if season < current_season - 1:
            continue
        for side in ("home", "away"):
            tid, name, lg = str(row[f"{side}_team_id"]), row[f"{side}_team"], row[f"{side}_league"] or ""
            entry = clubs.setdefault(tid, {"team_id": tid, "name": name, "aliases": set(), "league": "", "season": season})
            entry["aliases"].add(name)
            if season >= entry["season"]:
                entry["season"], entry["name"], entry["league"] = season, name, lg
    out_clubs = []
    for tid, entry in clubs.items():
        lg = entry["league"]
        rec = {"team_id": tid, "name": entry["name"], "aliases": sorted(entry["aliases"] - {entry["name"]}),
               "league": lg, "season": entry["season"]}
        rating = None
        if lg in const.offsets:
            if lg not in tables:
                try:
                    tables[lg] = build._load_team_ratings(lg, source_root, as_of.isoformat())
                except SystemExit as exc:
                    print(f"[uefa_ratings] DOMESTIC_RATINGS_MISSING league={lg} {exc}", flush=True)
                    tables[lg] = {}
            table = tables[lg]
            alias = prod.ALIASES.get((lg, entry["name"]))
            prod_name = alias if alias in table else match_team_name(entry["name"], list(table))
            rating = table.get(prod_name) if prod_name else None
            if rating is not None:
                A, D = uor.effective_in_scope(float(rating["attack_rating"]), float(rating["defense_rating"]), lg, const)
                rec.update({"kind": "in_scope", "A": A, "D": D, "production_name": prod_name,
                            "attack_rating": float(rating["attack_rating"]), "defense_rating": float(rating["defense_rating"])})
        if rating is None:
            A, D = fit.oos_rating(tid)
            se = fit.club_se.get(tid)
            rec.update({"kind": "out_of_scope" if tid in fit.club else ("in_scope_unrated" if lg else "out_of_scope_prior"),
                        "A": A, "D": D, "association": assoc.get(tid) or "",
                        "A_se": se[0] if se else None, "D_se": se[1] if se else None})
        kinds[rec["kind"]] += 1
        out_clubs.append(rec)
    out_clubs.sort(key=lambda r: -(r["A"] + r["D"]))
    payload = {
        "as_of": as_of.isoformat(), "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": "uefa_outscope_fitted + const cross-league offsets (todo #699 registration)",
        "mu": fit.mu, "eta": fit.eta, "beta": const.beta, "offsets": const.offsets,
        "prior": {"A": fit.g_A, "D": fit.g_D}, "tau": {"club": TAU_CLUB, "assoc": TAU_ASSOC},
        "half_life_days": uor.HALF_LIFE_DAYS, "n_oos_matches": fit.n_matches, "n_cross_matches": const.n_matches,
        "kinds": dict(kinds), "holdout": check, "clubs": out_clubs,
    }
    _write_json(root / f"ratings_{as_of.isoformat()}.json", payload)
    _write_json(root / RATINGS_LATEST, payload)
    print(f"[uefa_ratings] WROTE clubs={len(out_clubs)} kinds={dict(kinds)} path={root / RATINGS_LATEST}", flush=True)
    for r in out_clubs[:12]:
        print(f"[uefa_ratings] TOP {r['name']:<28} {r['kind']:<18} {r['league'] or r.get('association',''):<18} "
              f"A={r['A']:+.2f} D={r['D']:+.2f}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
