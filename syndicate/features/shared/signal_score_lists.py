"""Signal-score LISTS: `top.json`, `games/<game key>.json` and `graded.json`, and what each bet still NEEDS to move up.

Lane `signal-scoring` (Bet scoring owner), 2026-12-26. Contract: `.syndicate/signal_score_file_contract_2026-12-26.md`.
Records only; nothing here places, sizes or holds a bet. Not a betting change. DEFAULT OFF (`SYNDICATE_SIGNAL_SCORE_LISTS`;
absent = off; it also needs the counts writer's own switch for the shared pass, see `signal_score_counts.refresh_counts`).

WHAT EACH BET CARRIES: `needs`, one entry per rule between it and the next stage, each `met | unmet | unknown` with the
number behind it. A page answers "what is closest to moving up?" by sorting on `unmet_for_opportunity`. Today every line is
`unmet` on "a proven signal" (the proven set is empty), so the rest of the list is what separates one line from another.

Opportunity needs: has_sim, cell_not_a_measured_loser, two_or_more_books, fresh_quote, proven_signal.
Place needs: opportunity, three_independent_families, mix_has_graded_record, price_gate (honest edge after fee >= 0),
no_same_game_contradiction. The last two cannot be read from a population record, so they are `unknown`, never `met`.

RANK IS A DISPLAY RANK, not a stage rule and not points: fewest unmet Opportunity needs, then most books quoting, then the
chance used (capped at 0.90, so a lopsided -10000 alt line does not sit on top of a real choice). Price earns nothing.

BOUNDED MEMORY: one streaming pass; per game only the best `GAME_CAP` raw records are kept, per cell only the best `TOP_N`.
"""

from __future__ import annotations

import heapq
import itertools
import json
import os
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from syndicate.features.shared import signal_score_counts as ssc

ENV_FLAG = "SYNDICATE_SIGNAL_SCORE_LISTS"
TOP_N = 10
PER_GAME_TOP = 3
GAME_CAP = 100  # contract allows 200; 100 keeps a full Saturday's files under ~25 MB (measured, see the PR)
RANK_CAP_P = 0.90
_KEEP = ("k", "sport", "kind", "gs", "mp", "fp", "bq", "vc", "ba", "px", "bk", "t", "ct", "ht", "at", "n2", "sim_info", "sport_reason")
_ON = frozenset({"1", "true", "on", "yes"})

_FAMILY = (("rebound", "rebounding"), ("assist", "assists"), ("point", "scoring"), ("total", "total"), ("spread", "spread"),
           ("h2h", "moneyline"), ("moneyline", "moneyline"), ("three", "threes"), ("pass", "passing"), ("rush", "rushing"),
           ("rec", "receiving"), ("goal", "scoring"), ("shot", "shots"), ("save", "saves"))


def lists_enabled() -> bool:
    return str(os.environ.get(ENV_FLAG) or "").strip().lower() in _ON


def _slug(value: Any) -> str:
    return "".join(c if c.isalnum() else "_" for c in str(value or "").lower()).strip("_")


def _family(market: str) -> str:
    m = str(market or "").lower()
    return next((f for k, f in _FAMILY if k in m), "other")


def _need(name: str, status: str, **detail: Any) -> dict[str, Any]:
    return {"need": name, "status": status, **detail}


EXTREME_PRICE = -1000  # a favourite this short is not a choice; it stays in the game file but never leads a top list


def _ts(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def age_now(rec: Mapping[str, Any], now: float | None) -> float | None:
    """The quote's age NOW: the age at first sighting (`ba`) plus the time since that sighting (`t`). Records are first sightings, so judged
    against the sighting alone a week-old quote looks fresh (the 2026-12-26 sample led with such rows). `now=None` keeps the sighting-time age."""
    age = rec.get("ba")
    if now is None or age is None:
        return age
    seen = _ts(rec.get("t"))
    return age if seen is None else age + max(0.0, now - seen)


def needs_for(rec: Mapping[str, Any], phase: str, *, proven: bool = False, now: float | None = None, current_state: Any = None) -> dict[str, Any]:
    """The rules between this line and the next two stages. `unknown` is never counted as met."""
    bq = rec.get("bq")
    age = age_now(rec, now)
    limit = ssc.STALE_AFTER_S.get(phase, 1800)
    opp = [
        _need("has_sim", "met" if rec.get("mp") is not None else "unmet", sim_p=rec.get("mp")),
        _need("cell_not_a_measured_loser", "unmet" if str(rec.get("vc") or "").lower() == ssc.LOSES else "met", verdict=rec.get("vc")),
        _need("two_or_more_books", "met" if (bq or 0) >= 2 else "unmet", books=bq),
        _need("fresh_quote", "unknown" if age is None else ("met" if age <= limit else "unmet"), age_s=age, limit_s=limit),
        _need("proven_signal", "met" if proven else "unmet", detail="no signal has beaten the market's own chance on unseen games"),
    ]
    info = rec.get("sim_info")
    if info:      # a chance borrowed from the live ledger must be current: its game state recent and the score unmoved since
        from syndicate.features.shared import live_college_chance as lcc

        status, detail = lcc.sim_current(info, now, current_state)
        opp.insert(1, _need("sim_current", status, **detail))
    place = [
        _need("opportunity", "unmet"),
        _need("three_independent_families", "unmet"),
        _need("mix_has_graded_record", "unmet"),
        _need("price_gate", "unknown", fee_net_ev_pct=rec.get("n2")),
        _need("no_same_game_contradiction", "unknown"),
    ]
    return {"opportunity": opp, "place": place, "unmet_for_opportunity": sum(1 for n in opp if n["status"] == "unmet")}


def line_object(rec: Mapping[str, Any], date: str, idmap: Mapping[str, Mapping[str, str]] | None = None, *, proven: bool = False, now: float | None = None, current_state: Any = None) -> dict[str, Any] | None:
    from syndicate.features.shared.opportunity_population_ledger import parse_population_key

    kp = parse_population_key(str(rec.get("k") or ""))
    if not kp:
        return None
    phase = ssc._phase(rec)
    ct = str(rec.get("ct") or "")
    game_key = f"{rec.get('sport')}|{ct[:10] or date}|{_slug(rec.get('at'))}@{_slug(rec.get('ht'))}"
    p_mkt = rec.get("fp") if (rec.get("bq") or 0) >= 2 else None
    row = (idmap or {}).get(kp["event_id"]) or {}
    player = kp.get("player_name") or None
    side_team = rec.get("ht") if kp["side"] == "home" else (rec.get("at") if kp["side"] == "away" else None)
    label = " ".join(str(x) for x in (player or side_team, kp["market"], kp["side"], "" if kp["line"] is None else f"{kp['line']:g}") if x)
    needs = needs_for(rec, phase, proven=proven, now=now, current_state=current_state)
    info = rec.get("sim_info")
    return {
        "key": rec["k"], "event_id": kp["event_id"], "game_key": game_key, "box_game_id": row.get("espn_id") or None,
        "kalshi_milestone_id": row.get("kalshi_milestone_id") or None, "sport": rec.get("sport"), "phase": phase, "type": ssc._kind(rec),
        "market": kp["market"], "stat": kp["market"], "player": player, "line": kp["line"], "side": kp["side"], "label": label,
        "graded_id": f"{rec.get('sport')}|{rec['k']}|{phase}",
        "stage": "all", "score": None if p_mkt is None else round(100 * p_mkt, 1), "uncertainty": None,
        "p_market": p_mkt, "p_use": p_mkt, "p_signals_only": None, "thresholds": {"opportunity": None, "place": None},
        "best_price": rec.get("px"), "best_book": rec.get("bk"), "book_updated_at": None, "book_updated_at_basis": "capture",
        "prices": [{"book": rec.get("bk"), "price": rec.get("px"), "updated_at": rec.get("t"), "updated_at_basis": "capture"}],
        "fee_net_ev_pct": rec.get("n2"), "honest_edge_pct": None, "worst_price_to_take": None, "price_gate": "unknown",
        "reason_code": "no_proven_signal" if not proven else "fewer_than_3_families",
        "reason_numbers": {"sim_p": rec.get("mp"), "market_p": p_mkt, "books_quoting": rec.get("bq")},
        "signals": [], "needs": needs, "unmet_for_opportunity": needs["unmet_for_opportunity"],
        "missing": [{"what": n["need"], "effect": "blocks Opportunity"} for n in needs["opportunity"] if n["status"] == "unmet"],
        "drop_if": [{"condition": "quote_older_than_s", "value": ssc.STALE_AFTER_S.get(phase, 1800)}], "disqualifiers": [],
        "live": None if phase != "live" else ({"score_home": info["state"]["home"], "score_away": info["state"]["away"], "period": info["state"]["period"], "clock": info["state"]["clock_s"],
                                               "possession": None, "as_of": info["sim_at"], "age_s": None, "source": info["source"]} if info else
                                              {"score_home": None, "score_away": None, "period": None, "clock": None, "possession": None, "as_of": None, "age_s": None, "source": "none"}),
        "sim_at": info["sim_at"] if info else None, "quote_at": (info or {}).get("quote_at") or _quote_at(rec), "sim_source": info["source"] if info else None,
        "exit": {"even_out_price": None, "trigger": None},
        "prev_stage": None, "stage_changed_at": rec.get("t"),
        "correlation_group": f"{game_key}:{_family(kp['market'])}",
        "sport_reason": rec.get("sport_reason"),
    }


def _quote_at(rec: Mapping[str, Any]) -> str | None:
    """When the quote last moved: the sighting time minus the quote's age at that sighting."""
    seen, age = _ts(rec.get("t")), rec.get("ba")
    if seen is None or age is None:
        return None
    return datetime.fromtimestamp(seen - float(age), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rank_key(rec: Mapping[str, Any], phase: str, now: float | None = None) -> tuple:
    """Smaller sorts first. Display rank only (see the module docstring)."""
    n = needs_for(rec, phase, now=now)["unmet_for_opportunity"]
    p = rec.get("fp") if (rec.get("bq") or 0) >= 2 else None
    return (n, -(rec.get("bq") or 0), -(min(p, RANK_CAP_P) if p is not None else -1.0))


class ListsBuilder:
    """One streaming pass: feed every record, then `.files()`."""

    def __init__(self, date: str, *, idmap: Mapping[str, Mapping[str, str]] | None = None, proven: bool = False, now: float | None = None,
                 live_chance: Any = None, current_state: Any = None, reasons: Any = None):
        """`reasons` (college_reasons.lookup) attaches `sport_reason` to college game lines; a line with no real reason ranks after those with one (display order only). `now` (epoch seconds) judges every quote's freshness against the present and keeps stale or -1000-or-shorter lines out of the top lists
        (game files keep them, flagged). `now=None` is the old behaviour: age as it was at the first sighting."""
        self.date, self.idmap, self.proven, self.now = date, idmap or {}, proven, now
        self.reasons = reasons
        self.live_chance, self.current_state = live_chance, current_state  # live_college_chance.lookup_from / (event_id) -> {home, away}
        self._seen: set[tuple[str, str, str]] = set()
        self._n = itertools.count()
        self._cell: dict[tuple[str, str, str], list] = defaultdict(list)
        self._game: dict[str, list] = defaultdict(list)
        self.lines = 0

    def add(self, rec: Mapping[str, Any]) -> None:
        k, sport = str(rec.get("k") or ""), str(rec.get("sport") or "").strip().lower()
        if not k or not sport:
            return
        phase = ssc._phase(rec)
        ident = (sport, phase, k)
        if ident in self._seen:
            return
        self._seen.add(ident)
        self.lines += 1
        if self.live_chance is not None and phase == "live" and rec.get("mp") is None:
            hit = self.live_chance(rec)
            if hit:
                rec = {**rec, "mp": hit["p"], "sim_info": hit}
        rk = rank_key(rec, phase, self.now)
        if self.reasons is not None:
            try:
                sr = self.reasons(rec)
            except Exception:
                sr = None
            if sr is not None:
                rec = {**rec, "sport_reason": sr}
                rk = (rk[0], 0 if sr.get("real") else 1, *rk[1:])    # fewest unmet needs first, then a real sport reason, then books and chance
            elif rec.get("sport") in ("ncaab", "wncaab", "nba", "nhl", "nfl"):
                rk = (rk[0], 1, *rk[1:])
            else:
                rk = (rk[0], 0, *rk[1:])
        in_game_file = (rec.get("bq") or 0) >= 2
        item = (tuple(-x for x in rk), next(self._n), phase, {f: rec.get(f) for f in _KEEP})  # max-heap on the negated rank: the worst is popped
        targets = [] if self._not_top(rec, phase) else [(self._cell[(sport, phase, ssc._kind(rec))], TOP_N)]
        if in_game_file:
            targets.append((self._game[self._gk(rec, sport)], GAME_CAP))
        for heap, cap in targets:
            if len(heap) < cap:
                heapq.heappush(heap, item)
            elif item[0] > heap[0][0]:
                heapq.heapreplace(heap, item)

    def _not_top(self, rec: Mapping[str, Any], phase: str) -> bool:
        """Only with `now`: a quote already older than its phase's limit, or a price of -1000 or shorter, never leads a top list."""
        if self.now is None:
            return False
        age = age_now(rec, self.now)
        px = rec.get("px")
        return (age is not None and age > ssc.STALE_AFTER_S.get(phase, 1800)) or (px is not None and px <= EXTREME_PRICE)

    def _state_for(self, rec: Mapping[str, Any]) -> Any:
        if self.current_state is None or not rec.get("sim_info"):
            return None
        from syndicate.features.shared.opportunity_population_ledger import parse_population_key

        try:
            return self.current_state(parse_population_key(str(rec.get("k") or "")).get("event_id"))
        except Exception:
            return None

    def _gk(self, rec: Mapping[str, Any], sport: str) -> str:
        return f"{sport}|{str(rec.get('ct') or '')[:10] or self.date}|{_slug(rec.get('at'))}@{_slug(rec.get('ht'))}"

    def _objs(self, heap: list, cap: int) -> list[dict[str, Any]]:
        out = []
        for item in sorted(heap, key=lambda it: it[0], reverse=True)[:cap]:
            o = line_object(item[3], self.date, self.idmap, proven=self.proven, now=self.now, current_state=self._state_for(item[3]))
            if o:
                out.append(o)
        return out

    def files(self, now: datetime | None = None, graded: Mapping[str, Any] | None = None) -> dict[str, Any]:
        stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        meta = {"schema": ssc.SCHEMA, "updated_at": stamp, "model_version": ssc.MODEL_VERSION, "stale_after_s": dict(ssc.STALE_AFTER_S)}
        lists = [{"sport": s, "phase": p, "type": t, "stage": "all", "rank_basis": "fewest unmet Opportunity needs, then most books, then chance used (capped 0.90)",
                  "items": self._objs(h, TOP_N)} for (s, p, t), h in sorted(self._cell.items())]
        for stage, code in (("opportunity", "no_proven_signal"), ("place", "no_opportunity")):
            lists.append({"sport": "all", "phase": "all", "type": "all", "stage": stage, "items": [], "empty_because": code, "empty_text": ssc.REASON_TEXT[code]})
        per_game = {}
        games = {}
        for gk, heap in self._game.items():
            objs = self._objs(heap, GAME_CAP)
            if objs:
                per_game[gk] = objs[:PER_GAME_TOP]
                games[gk] = {**meta, "game_key": gk, "live": None, "lines": objs, "truncated": len(heap) >= GAME_CAP, "total_lines": len(heap),
                             "game_script": {"numbers": {"market_total": None, "market_spread": None, "sim_margin": None, "sim_total": None, "pace": None}, "codes": []}}
        return {"top": {**meta, "lists": lists, "per_game": per_game}, "games": games,
                "graded": {**meta, **(graded or default_graded())}}


def default_graded() -> dict[str, Any]:
    stages = [{"stage": s, "population": p, "n": 0, "wins": 0, "losses": 0, "roi_pct": None, "ci_95": None, "n_games": 0}
              for s in ("opportunity", "place") for p in ("recommended", "logged", "logged_parlay")]
    return {"stages": stages, "note": "no stage has a graded record yet (no proven signal)"}


def graded_with_asks(*, ledger_path: Any = None) -> dict[str, Any]:
    """Default graded body with Ask's logged singles and parlays filled from the manual ledger (counts, hit rates, ROI only)."""
    body = default_graded()
    try:
        from syndicate.features.shared import ask_parlay_grade as apg

        body["asks"] = apg.summarize(apg.ask_records(ledger_path=ledger_path), apg.slip_resolver())
    except Exception as exc:
        body["asks"] = {"error": f"{type(exc).__name__}"}
    return body


def write_json(path: Path, doc: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(doc, handle, sort_keys=True, separators=(",", ":"), default=str)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def write_files(files: Mapping[str, Any], root: Path | str) -> dict[str, int]:
    base = Path(root) / ssc.SUBDIR
    write_json(base / "top.json", files["top"])
    write_json(base / "graded.json", files["graded"])
    keep = set()
    for gk, doc in files["games"].items():
        name = _slug(gk) + ".json"
        keep.add(name)
        write_json(base / "games" / name, doc)
    removed = 0
    folder = base / "games"
    if folder.exists():  # a game that left the board leaves the folder, so it never shows a stale file
        for p in folder.glob("*.json"):
            if p.name not in keep:
                p.unlink(missing_ok=True)
                removed += 1
    return {"games_written": len(keep), "games_removed": removed}


def load_game_id_map(path: str | None = None) -> dict[str, dict[str, str]]:
    """`game_id_map.csv` (missing-data thread): only rows whose odds match is `certain`, keyed by odds event id. Missing file = {}."""
    import csv

    path = path or os.environ.get("SYNDICATE_GAME_ID_MAP") or ""
    out: dict[str, dict[str, str]] = {}
    try:
        if path and os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as fh:
                for r in csv.DictReader(fh):
                    if r.get("odds_event_id") and r.get("match_odds") == "certain":
                        out[r["odds_event_id"]] = r
    except Exception:
        return {}
    return out
