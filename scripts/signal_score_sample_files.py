#!/usr/bin/env python3
"""Write a SAMPLE of the four signal_score files from one saved board day (read-only on the inputs).

Contract: `.syndicate/signal_score_file_contract_2026-12-26.md`. This is NOT the worker: it exists so the page that reads
the files can be built against real lines before the worker's top/game/graded writers exist. Every file says
`"sample": true`. Population records are the recorder's first sighting per line and phase; fields the record does not carry
are null, never invented. Usage: signal_score_sample_files.py --date 2026-12-19 --reports <root> --out <dir> [--map game_id_map.csv]"""
from __future__ import annotations

import argparse, csv, json, os, sys
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from syndicate.features.shared import signal_score_counts as ssc  # noqa: E402
from syndicate.features.shared.opportunity_population_ledger import parse_population_key  # noqa: E402

FAMILY = [("rebound", "rebounding"), ("assist", "assists"), ("point", "scoring"), ("total", "total"), ("spread", "spread"), ("h2h", "moneyline"), ("moneyline", "moneyline"), ("three", "threes"), ("pass", "passing"), ("rush", "rushing"), ("rec", "receiving"), ("goal", "scoring"), ("shot", "shots"), ("save", "saves")]


def slug(s):
    return "".join(c if c.isalnum() else "_" for c in str(s or "").lower()).strip("_")


def family(market):
    m = str(market or "").lower()
    return next((f for k, f in FAMILY if k in m), "other")


def load_map(path):
    out = {}
    if path and os.path.exists(path):
        for r in csv.DictReader(open(path, newline="")):
            if r.get("odds_event_id") and r.get("match_odds") == "certain":
                out[r["odds_event_id"]] = r
    return out


def line_obj(rec, date, idmap):
    kp = parse_population_key(rec["k"])
    if not kp:
        return None
    phase = ssc._phase(rec)
    kind = ssc._kind(rec)
    ct = str(rec.get("ct") or "")
    game_key = f"{rec.get('sport')}|{ct[:10] or date}|{slug(rec.get('at'))}@{slug(rec.get('ht'))}"
    p_mkt = rec.get("fp") if (rec.get("bq") or 0) >= 2 else None
    mp = rec.get("mp")
    mrow = idmap.get(kp["event_id"])
    player = kp.get("player_name") or None
    label = " ".join(x for x in [player or (rec.get("ht") if kp["side"] in ("home", "") else rec.get("at")), kp["market"], kp["side"], "" if kp["line"] is None else f"{kp['line']:g}"] if x)
    return {
        "key": rec["k"], "event_id": kp["event_id"], "game_key": game_key, "box_game_id": (mrow or {}).get("espn_id") or None,
        "kalshi_milestone_id": (mrow or {}).get("kalshi_milestone_id") or None, "sport": rec.get("sport"), "phase": phase, "type": kind,
        "market": kp["market"], "stat": kp["market"], "player": player, "line": kp["line"], "side": kp["side"], "label": label,
        "graded_id": f"{rec.get('sport')}|{rec['k']}|{phase}",
        "stage": "all", "score": None if p_mkt is None else round(100 * p_mkt, 1), "uncertainty": None,
        "p_market": p_mkt, "p_use": p_mkt, "p_signals_only": None, "thresholds": {"opportunity": None, "place": None},
        "best_price": rec.get("px"), "best_book": rec.get("bk"), "book_updated_at": None, "book_updated_at_basis": "capture",
        "prices": [{"book": rec.get("bk"), "price": rec.get("px"), "updated_at": rec.get("t"), "updated_at_basis": "capture"}],
        "fee_net_ev_pct": rec.get("n2"), "honest_edge_pct": None, "worst_price_to_take": None, "price_gate": "unknown",
        "reason_code": "no_proven_signal", "reason_numbers": {"sim_p": mp, "market_p": p_mkt, "books_quoting": rec.get("bq")},
        "signals": [], "missing": [{"what": "a proven signal", "effect": "none can move the chance"}],
        "drop_if": [{"condition": "quote_older_than_s", "value": ssc.STALE_AFTER_S.get(phase, 1800)}], "disqualifiers": [],
        "live": None if phase != "live" else {"score_home": None, "score_away": None, "period": None, "clock": None, "possession": None, "as_of": None, "age_s": None, "source": "none"},
        "exit": {"even_out_price": None, "trigger": None},
        "prev_stage": None, "stage_changed_at": rec.get("t"), "correlation_group": f"{game_key}:{family(kp['market'])}",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", required=True); ap.add_argument("--reports", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--map", default=os.path.expanduser("~/funnel_tables/game_id_map.csv")); ap.add_argument("--games", type=int, default=3)
    a = ap.parse_args()
    idmap = load_map(a.map)
    seen, lines = set(), []
    recs = list(ssc.iter_day_records(a.date, reports_root=a.reports))
    for rec in recs:
        ident = (rec.get("sport"), ssc._phase(rec), rec.get("k"))
        if ident in seen or not rec.get("k"):
            continue
        seen.add(ident)
        o = line_obj(rec, a.date, idmap)
        if o:
            lines.append(o)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = {"schema": 1, "sample": True, "sample_day": a.date, "updated_at": now, "model_version": ssc.MODEL_VERSION}
    counts = ssc.build_counts(recs, now=datetime.now(timezone.utc)); counts.update({"sample": True, "sample_day": a.date})
    os.makedirs(os.path.join(a.out, "games"), exist_ok=True)
    json.dump(counts, open(os.path.join(a.out, "counts.json"), "w"), indent=1)
    by_cell, by_game = defaultdict(list), defaultdict(list)
    for o in lines:
        by_game[o["game_key"]].append(o)
        if o["p_use"] is not None and o["reason_numbers"]["sim_p"] is not None:
            by_cell[(o["sport"], o["phase"], o["type"])].append(o)
    rank = lambda o: -o["p_use"]
    lists = [{"sport": s, "phase": p, "type": t, "stage": "all", "rank_basis": "p_use (sample only: the page's real rank is chance minus its uncertainty)", "items": sorted(v, key=rank)[:10]} for (s, p, t), v in sorted(by_cell.items())]
    for stage in ("opportunity", "place"):
        code = "no_proven_signal" if stage == "opportunity" else "no_opportunity"
        lists.append({"sport": "all", "phase": "all", "type": "all", "stage": stage, "items": [], "empty_because": code, "empty_text": ssc.REASON_TEXT[code]})
    per_game = {g: sorted([o for o in v if o["p_use"] is not None], key=rank)[:3] for g, v in by_game.items()}
    json.dump({**meta, "lists": lists, "per_game": {g: v for g, v in per_game.items() if v}}, open(os.path.join(a.out, "top.json"), "w"), indent=1)
    biggest = sorted(by_game, key=lambda g: -len(by_game[g]))[: a.games]
    for g in biggest:
        v = sorted(by_game[g], key=lambda o: (o["p_use"] is None, -(o["p_use"] or 0)))
        json.dump({**meta, "game_key": g, "live": None, "lines": v[:200], "truncated": len(v) > 200, "total_lines": len(v),
                   "game_script": {"numbers": {"market_total": None, "market_spread": None, "sim_margin": None, "sim_total": None, "pace": None}, "codes": []}},
                  open(os.path.join(a.out, "games", slug(g) + ".json"), "w"), indent=1)
    json.dump({**meta, "stages": [{"stage": s, "population": p, "n": 0, "wins": 0, "losses": 0, "roi_pct": None, "ci_95": None, "n_games": 0} for s in ("opportunity", "place") for p in ("recommended", "logged", "logged_parlay")],
               "note": "no stage has a graded record yet (no proven signal; Ask grader not wired)"}, open(os.path.join(a.out, "graded.json"), "w"), indent=1)
    print(json.dumps({"lines": len(lines), "games": len(by_game), "sample_games": biggest, "ids_filled": sum(1 for o in lines if o["box_game_id"])}))


if __name__ == "__main__":
    main()
