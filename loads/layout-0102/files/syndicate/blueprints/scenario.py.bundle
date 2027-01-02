"""/scenario page and /api/scenario/ask. Reads only precomputed artifacts; no model call, no book call."""
from __future__ import annotations

import json
import re
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

scenario_bp = Blueprint("scenario", __name__)


def _is_dry() -> bool:
    """A request that says "dry": true (the day check's test tickets) is answered but never saved: no bet row, no recommendation record, no scenario-log line."""
    try:
        from flask import g, has_request_context
        return bool(has_request_context() and getattr(g, "ask_dry", False))
    except Exception:  # noqa: BLE001
        return False


def _log(entry: dict) -> None:
    if _is_dry():
        return
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        d = Path(data_root()) / "scenario"
        d.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with open(d / f"scenario_log_{day}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str, separators=(",", ":")) + "\n")
    except Exception as exc:  # noqa: BLE001 -- logging must never break an answer
        print(f"SCENARIO_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def _log_entry(qid: str, question: str, choice: dict, res: dict) -> dict:
    rec = res.get("recommendation") or {}
    sim = res.get("similar") or {}
    parsed = res.get("parsed") or {}
    return {
        "v": 1, "id": qid, "at": datetime.now(timezone.utc).isoformat(), "question": question, "choice": choice,
        "sport": res.get("sport"), "ok": res.get("ok"), "event_id": (res.get("game") or {}).get("event_id"),
        "home": (res.get("game") or {}).get("home"), "away": (res.get("game") or {}).get("away"),
        "market": parsed.get("market"), "period": parsed.get("period"), "line": parsed.get("line"),
        "side": rec.get("side"), "action": rec.get("action"), "price": rec.get("price"),
        "state": res.get("state_used"), "p_over": sim.get("p_over"), "n_eff": sim.get("effective_games"),
        "plain_p_over": sim.get("plain_p_over"), "points_in_window": sim.get("points_already_in_window"),
        "clarify": [c.get("field") for c in res.get("clarify") or []], "warnings": res.get("warnings"),
    }


@scenario_bp.route("/scenario")
def scenario_page():
    if talk_enabled():          # one page, one question box: the chat is on /ask, with the games list under it
        from flask import redirect
        qs = request.query_string.decode("utf-8", "ignore")
        return redirect("/ask" + (("?" + qs) if qs else ""), code=302)
    return render_template("scenario/scenario.html")


@scenario_bp.route("/api/scenario/examples")
def scenario_examples():
    from syndicate.features.scenario.answer import sample_questions
    return jsonify({"examples": sample_questions()})


@scenario_bp.route("/api/scenario/ask", methods=["POST"])
def scenario_ask():
    from syndicate.features.scenario.answer import answer
    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()[:500]
    if not question:
        return jsonify({"ok": False, "error": "question is required"}), 400
    choice = body.get("choice") if isinstance(body.get("choice"), dict) else {}
    sport = str(body.get("sport") or "nfl").lower()
    qid = uuid.uuid4().hex[:12]
    try:
        res = answer(question, sport=sport, choice=choice)
    except Exception as exc:  # noqa: BLE001
        print(f"SCENARIO_ANSWER_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": False, "error": "The scenario engine hit an error; nothing was priced."}), 500
    res["id"] = qid
    _log(_log_entry(qid, question, choice, res))
    return jsonify(res)


_SNAP: dict = {}


_BUILD_LOCK = threading.Lock()
_WEB_BUILT: dict = {}
WEB_BUILD_TTL = 15.0


def _web_build(sport: str) -> tuple[dict | None, float | None]:
    """No fresh worker snapshot: build the board here from the files the live app already writes (price grid, game-state
    record, schedule). ~30 ms and ~50 MB; one build per WEB_BUILD_TTL seconds however much traffic. Off: SYNDICATE_SCENARIO_WEB_BUILD=off."""
    if str(os.environ.get("SYNDICATE_SCENARIO_WEB_BUILD", "on")).strip().lower() in {"off", "0", "false", "no"}:
        return None, None
    hit = _WEB_BUILT.get(sport)
    if hit and time.time() - hit[0] < WEB_BUILD_TTL:
        return hit[1], time.time() - hit[0]
    if not _BUILD_LOCK.acquire(blocking=False):
        return (hit[1], time.time() - hit[0]) if hit else (None, None)
    try:
        from syndicate.features.scenario.board import build_board
        from syndicate.features.scenario.sources import live_sources
        board = build_board(live_sources(sport), sport)
        board["source"] = "live (built by the page)"
        if not board["games"]:
            return None, None
        _WEB_BUILT[sport] = (time.time(), board)
        return board, 0.0
    except Exception as exc:  # noqa: BLE001
        print(f"SCENARIO_WEB_BUILD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return None, None
    finally:
        _BUILD_LOCK.release()


def _snapshot(sport: str = "nfl") -> tuple[dict | None, float | None]:
    """The worker's snapshot if it is fresh (<90 s), else a page-side build. Returns (board, age_seconds)."""
    board, age = _worker_snapshot(sport)
    if board is not None and age is not None and age < 90:
        return board, age
    built, bage = _web_build(sport)
    if built is not None:
        return built, bage
    return board, age


def _worker_snapshot(sport: str = "nfl") -> tuple[dict | None, float | None]:
    """The worker's snapshot (small file), cached on mtime. Returns (board, age_seconds)."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        p = Path(data_root()) / "scenario" / f"snapshot_{sport}.json"
        st = p.stat()
        if st.st_size > 8_000_000:
            return None, None
        hit = _SNAP.get(str(p))
        if hit and hit[0] == st.st_mtime:
            return hit[1], max(0.0, time.time() - st.st_mtime)
        board = json.loads(p.read_text(encoding="utf-8"))
        _SNAP.clear(); _SNAP[str(p)] = (st.st_mtime, board)
        return board, max(0.0, time.time() - st.st_mtime)
    except FileNotFoundError:
        return None, None
    except Exception as exc:  # noqa: BLE001
        print(f"SCENARIO_SNAPSHOT_READ_FAILED {type(exc).__name__}: {exc}", flush=True)
        return None, None


_NO_SNAPSHOT = ("No scenario snapshot is available: the snapshot worker has not written one. "
                "Nothing is guessed or estimated in its place.")


def _summary(g: dict) -> dict:
    ok = [m for m in g.get("markets", []) if m.get("status") == "ok"]
    leans = [m for m in ok if str((m.get("recommendation") or {}).get("action", "")).startswith("LEAN")]
    top = ok[0] if ok else None
    u = g.get("state_used") or {}
    return {"event_id": g["event_id"], "home": g["home"], "away": g["away"], "status": g["status"], "commence": g.get("commence"),
            "home_pts": u.get("home_pts"), "away_pts": u.get("away_pts"), "clock": u.get("clock") if g["status"] == "live" else None,
            "possession": u.get("possession"), "down_distance": u.get("down_distance"),
            "markets": len(ok), "leans": len(leans), "top": top.get("headline") if top else None,
            "top_label": top.get("label") if top else None, "missing": g.get("missing"), "final": g.get("final")}


@scenario_bp.route("/api/scenario/board")
def scenario_board():
    sport = str(request.args.get("sport") or "nfl").lower()
    board, age = _snapshot(sport)
    if board is None:
        return jsonify({"ok": False, "missing": _NO_SNAPSHOT})
    return jsonify({"ok": True, "sport": sport, "age_seconds": round(age or 0, 1), "source": board.get("source"),
                    "built_at": board.get("built_at"), "stale": (age or 0) > 180,
                    "games": [_summary(g) for g in board.get("games", [])]})


@scenario_bp.route("/api/scenario/game/<event_id>")
def scenario_game(event_id: str):
    sport = str(request.args.get("sport") or "nfl").lower()
    board, age = _snapshot(sport)
    if board is None:
        return jsonify({"ok": False, "missing": _NO_SNAPSHOT})
    g = next((x for x in board.get("games", []) if x.get("event_id") == event_id), None)
    if g is None:
        return jsonify({"ok": False, "missing": "That game is not in the latest snapshot."}), 404
    return jsonify({"ok": True, "age_seconds": round(age or 0, 1), "stale": (age or 0) > 180, "source": board.get("source"), "game": g})


# ---- Ask the Syndicate front: one question box. Game/prop questions to the engine, parlay questions to the builder,
# everything else to today's Ask (the page then calls /api/syndicate/query). See features/scenario/front_router.py.
PARLAY_PAGE = "/most-likely"


def _board_games(sport: str) -> list[dict]:
    try:
        board, _age = _snapshot(sport)
        return list((board or {}).get("games") or [])
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_FRONT_BOARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return []


def _front_names(sport: str) -> list[str]:
    return sorted({n for g in _board_games(sport) for n in (g.get("home"), g.get("away")) if n})


def front_enabled() -> bool:
    """The old Ask bar uses the front router only when this is on (default off). The /ask page always does."""
    return str(os.environ.get("SYNDICATE_ASK_FRONT_ROUTER", "")).strip().lower() in {"1", "true", "yes", "on"}


def front_answer(question: str, context: dict | None = None, choice: dict | None = None) -> dict | None:
    """The engine's or the parlay link's answer, or None when today's Ask should answer."""
    from syndicate.features.scenario.answer import answer
    from syndicate.features.scenario.front_router import classify
    from syndicate.features.scenario.teams import find_teams
    r = classify(question, context, _front_names)
    if r["route"] == "ask":
        return None
    sport = r["sport"] or "nfl"
    if r["route"] == "nomatch":
        return {"ok": True, "route": "nomatch", "sport": sport,
                "text": f"No {sport.upper()} game matching that is on the board right now, so nothing was looked up. Pick a game below, or name the teams."}
    if r["route"] == "parlay":
        names = r["teams"]
        game = next((g for g in _board_games(sport) if g.get("home") in names or g.get("away") in names), None)
        if game is None or not _parlay_page_loaded():
            return None      # today's Ask answers; ask_route adds the builder link beside it only when the page exists
        link = PARLAY_PAGE + f"?sport={sport}&event_id={game['event_id']}"
        return {"ok": True, "route": "parlay", "sport": sport, "link": link,
                "text": f"Parlays are built on the parlay page; opening it with {game['away']} @ {game['home']} selected."}
    qid = uuid.uuid4().hex[:12]
    try:
        res = answer(question, sport=sport, choice=choice or {})
    except Exception as exc:  # noqa: BLE001
        print(f"SCENARIO_ANSWER_FAILED {type(exc).__name__}: {exc}", flush=True)
        return {"ok": False, "route": "engine", "error": "The scenario engine hit an error; nothing was priced."}
    res.update(id=qid, route="engine", sport=sport)
    _log(_log_entry(qid, question, choice or {}, res))
    return res


def _parlay_page_loaded() -> bool:
    """True only when this app really serves the parlay page, so a link is never dead."""
    try:
        from flask import current_app
        return any(r.rule == PARLAY_PAGE for r in current_app.url_map.iter_rules())
    except Exception:  # noqa: BLE001
        return False


def live_note_for(question: str, context: dict | None) -> dict | None:
    """A per-card Ask answer is from before kickoff. If that game has started, say so and point at the live page."""
    from syndicate.features.scenario.teams import find_teams
    text = " ".join(str((context or {}).get(k) or "") for k in ("matchup", "selection", "name")) + " " + str(question or "")
    for sport in ("nfl", "nba"):
        names = _front_names(sport)
        hit = {h[0] for h in find_teams(text, names, sport)} if names else set()
        for g in _board_games(sport):
            if g.get("status") == "live" and (g.get("home") in hit or g.get("away") in hit):
                return {"text": "This answer is from before kickoff; the game has started.", "link": f"/ask?sport={sport}#/g/{g['event_id']}"}
    return None


@scenario_bp.route("/ask")
def ask_page():
    return render_template("scenario/ask.html")


@scenario_bp.route("/api/ask/route", methods=["POST"])
def ask_route():
    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()[:500]
    if not question:
        return jsonify({"ok": False, "error": "question is required"}), 400
    ctx = body.get("context") if isinstance(body.get("context"), dict) else {}
    choice = body.get("choice") if isinstance(body.get("choice"), dict) else {}
    res = front_answer(question, ctx, choice)
    if res is not None:
        return jsonify(res)
    out = {"ok": True, "route": "ask"}
    from syndicate.features.scenario.front_router import classify
    if classify(question, ctx, _front_names)["route"] == "parlay" and _parlay_page_loaded():
        out["parlay_link"] = PARLAY_PAGE
    return jsonify(out)


# ---- ticket conversation (default off: SYNDICATE_ASK_TALK=on). NFL pregame first. State travels with the browser.
def talk_enabled() -> bool:
    """A data-root file `scenario/ask_talk.json` {"on": true} wins when present (no restart needed, off again by editing it); otherwise SYNDICATE_ASK_TALK=on. Default off."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        f = json.loads((Path(data_root()) / "scenario" / "ask_talk.json").read_text(encoding="utf-8"))
        if isinstance(f, dict) and "on" in f:
            return bool(f["on"])
    except Exception:  # noqa: BLE001
        pass
    return str(os.environ.get("SYNDICATE_ASK_TALK", "")).strip().lower() in {"1", "true", "yes", "on"}


def _candidates(sport: str) -> list[dict]:
    try:
        from syndicate.features.shared import most_likely as ml
        today = datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")
        for d in (today, (datetime.now(timezone.utc)).strftime("%Y-%m-%d")):
            c = ml._read_candidates(sport, d)
            if c:
                if sport == "nfl":      # anytime touchdown prices: their own small file, rows shaped like candidates
                    try:
                        from syndicate.features.scenario import saved_pulls as SP
                        c = list(c) + SP.load_anytime(sport, d)
                    except Exception as exc:  # noqa: BLE001
                        print(f"ASK_TALK_ANYTIME_FAILED {type(exc).__name__}: {exc}", flush=True)
                return c
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_TALK_CANDIDATES_FAILED {type(exc).__name__}: {exc}", flush=True)
    return []


def _log_miss(kind: str, text: str, state: dict | None, extra: dict | None = None) -> None:
    """Every message the conversation could not read, word for word, so we can see what is missing (and whether a model is ever worth adding)."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        d = Path(data_root()) / "scenario"
        d.mkdir(parents=True, exist_ok=True)
        rec = {"at": datetime.now(timezone.utc).isoformat(), "kind": kind, "text": text, "sport": (state or {}).get("sport"),
               "game": ((state or {}).get("game") or {}).get("event_id"), "legs": [l.get("player") or l.get("id") for l in ((state or {}).get("legs") or [])], **(extra or {})}
        with open(d / "ask_misses.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, default=str, separators=(",", ":")) + "\n")
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_MISS_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def _nba_talk(body: dict, text: str, tap: str | None, state: dict | None):
    from syndicate.features.scenario import live_nba_sources as NS
    from syndicate.features.scenario import live_nba_talk as NT
    events = NS.live_events()
    ev = (state or {}).get("game") if (state or {}).get("sport") == "nba" else None
    if ev:
        live = next((e for e in events if e["event_id"] == ev.get("event_id")), None)
        ev = live or ev
    w = NS.world_for(ev) if ev else None
    st = state if (state or {}).get("sport") == "nba" else None
    if tap == "follow":
        blocks, st2 = NT.follow(st or {}, w)
        return {"state": st2 or st, "blocks": blocks, "quiet": not blocks}, True
    intent = NT.understand(text, st or NT.new_state(), w, events)
    blocks, st2, ok = NT.reply(intent, st or NT.new_state(), w, events)
    if st2.get("game") is not None and w is None and st2.get("pending"):
        # a game was just chosen: answer the original message with its live numbers
        pend = st2.pop("pending")
        w2 = NS.world_for(st2["game"])
        intent2 = NT.understand(pend, st2, w2, events)
        if intent2["intent"] in ("open", "which_game", "unknown"):
            intent2 = {"intent": "build", "n": None, "target": None, "text": pend}
        blocks, st2, ok = NT.reply(intent2, st2, w2, events)
        w = w2
    if not ok:
        _log_miss("ask_talk_miss", text, st, {"intent": intent.get("intent")})
    if w is not None and w.get("feed_note") and blocks:      # fast score feed ahead of (or dropped back behind) the ESPN player box: say so under the answer
        blocks = list(blocks) + [{"type": "text", "text": w["feed_note"]}]
    if w is not None and st2.get("legs") and intent["intent"] in ("open", "build", "set_legs", "swap", "not_offered", "placed", "price"):
        tn = NT.ticket_numbers(st2["legs"], w, st2)
        _log({"v": 1, "kind": "ask_talk_nba", "at": datetime.now(timezone.utc).isoformat(), "text": text, "event": (st2.get("game") or {}).get("event_id"), "state": w["state"],
              "legs": [{"player": l["player"], "stat": l["stat"], "side": l["side"], "line": l["line"], "p": s["p"], "need": s["need"]} for l, s in zip(st2["legs"], tn["statuses"])],
              "joint": tn["joint"], "price": st2.get("price_seen"), "boosted": st2.get("price_boosted"), "box": w["has_box"]})
    _sync_ticket_log(st2)
    return {"state": st2, "blocks": blocks}, ok


def _sync_ticket_log(st: dict) -> None:
    if _is_dry():
        return
    _sync_ticket_log_now(st)


def _sync_ticket_log_now(st: dict) -> None:
    """Write what the person said they placed, cashed out or hedged to the one manual ledger, once each (the state carries what was already written). Off unless
    scenario/ask_log_bets.json; record only. Never raises."""
    if (st or {}).get("sport") in ("nfl_live", "nfl"):
        from syndicate.features.scenario import ask_log_nfl as ALN
        ALN.sync(st, _funnel_root())
        return
    try:
        from syndicate.features.shared import ask_bets as AB
        root = _funnel_root()
        pl = (st or {}).get("placed")
        if not pl or not AB.enabled(root) or not pl.get("stake") or not pl.get("dec") or not pl.get("ref"):
            return
        ev = (st.get("game") or {})
        legs = pl.get("legs") or []
        key = [pl.get("price"), pl.get("stake"), bool(pl.get("boosted"))]
        if pl.get("logged_key") != key:
            names = {"pts": "points", "reb": "rebounds", "ast": "assists"}
            sel = " + ".join(f"{l['player']} {l['side']} {l['line']:g} {names.get(l['stat'], l['stat'])}" for l in legs)
            AB.record_placed_ask(sport="nba", market="parlay" if len(legs) > 1 else "player_prop", selection=sel, price=pl["price"], stake=pl["stake"], book="other", ref=pl["ref"],
                                 game_key=str(ev.get("event_id") or "") or None, game_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"), boosted=bool(pl.get("boosted")),
                                 joint_p=pl.get("joint"), legs=[{"label": f"{l['player']} {l['side']} {l['line']:g} {names.get(l['stat'], l['stat'])}", "sport": "nba",
                                                                        "game_date": datetime.now(timezone.utc).strftime("%Y-%m-%d")} for l in legs])
            pl["logged_key"] = key
        for h in pl.get("hedges") or []:
            if not h.get("logged"):
                AB.record_hedge(ref=pl["ref"], n=h["n"], side=h["side"], line=h["line"], player=h.get("player"), stake=h["stake"], price=h["price"])
                h["logged"] = True
        ex = pl.get("exit")
        if ex and not pl.get("exit_logged"):
            AB.record_cashout(ref=pl["ref"], amount=ex["amount"])
            pl["exit_logged"] = True
    except Exception as exc:  # noqa: BLE001 -- the record must never break an answer
        print(f"ASK_TICKET_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def _nfl_box_games() -> list[dict]:
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        doc = json.loads((Path(data_root()) / "scenario" / "live_box_nfl.json").read_text(encoding="utf-8"))
        out = []
        from syndicate.features.scenario import live_feed_read as LF
        for eid, g in (doc.get("games") or {}).items():
            out.append(LF.overlay({**g, "event_id": eid}, "nfl", data_root()))
        return out
    except Exception:  # noqa: BLE001
        return []


def _log_recs(res: dict, offers: list[dict]) -> None:
    """Write the ticket the answer shows (once per distinct ticket) so recommendations can be graded. Off with the bet-saving switch. Never raises."""
    try:
        if _is_dry():
            return
        from syndicate.features.shared import ask_bets as AB
        from syndicate.features.shared.refresh_state_store import data_root
        root = data_root()
        if not AB.enabled(root) or not any(b.get("type") == "legs" for b in res.get("blocks") or []):
            return
        from syndicate.features.scenario import ask_recs as AR
        from syndicate.features.scenario import ticket_talk as T
        summ = T.ticket_summary(res["state"], offers)
        AR.record(root, res["state"], res["blocks"], summ.get("p_joint"), summ.get("book_n") or 0, extra=summ)
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_REC_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def _carry_pregame_to_live(state: dict | None) -> dict | None:
    """A ticket placed in the pregame chat survives kickoff: once its game is on the live box file (in progress or final), the chat continues in the live engine with the same
    legs, price, boost and stake, and the same row id (`ask_bets.ticket_ref`). Anything it cannot carry stays as it was. Never raises."""
    try:
        st = state or {}
        pl = st.get("placed")
        if st.get("sport") != "nfl" or not pl or not st.get("game") or not pl.get("legs") or not pl.get("price"):
            return state
        pg = st["game"]
        hn, an = (str(pg.get("home") or "").lower().strip(), str(pg.get("away") or "").lower().strip())
        g = next((x for x in _nfl_box_games() if x.get("state") in ("in", "post") and str(x.get("home") or "").lower().strip() == hn and str(x.get("away") or "").lower().strip() == an), None)
        if not g:
            return state
        from syndicate.features.scenario import ticket_talk as T
        legs = [l for l in pl["legs"] if l.get("kind") == "player"]
        if not legs or len(legs) != len(pl["legs"]):
            return state                                    # a spread or total leg has no live tracker: stay pregame rather than drop it
        text = ("I played " + ", ".join(T.leg_text(l) for l in legs) + f" at {T.fmt_price(pl['price'])}" + (" boosted" if pl.get("boosted") else "")
                + (f", ${pl['stake']:g}" if pl.get("stake") else ""))
        res, ok = _nfl_live_talk(g, text, None, None)
        st2 = res.get("state") or {}
        new = st2.get("placed")
        if not ok or not new or len(new.get("legs") or []) != len(legs):
            return state
        if pl.get("logged_key") and new.get("ref") == pl.get("ref"):
            new["logged_key"] = pl["logged_key"]
        st2["carried"] = True
        return st2
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_CARRY_FAILED {type(exc).__name__}: {exc}", flush=True)
        return state


def _nfl_live_game(text: str, state: dict | None) -> dict | None:
    """A game on the live NFL box-score file that is in progress and named in the text (or already in the conversation)."""
    games = [g for g in _nfl_box_games() if not g.get("final") and g.get("state") == "in"]
    if (state or {}).get("sport") == "nfl_live":
        eid = ((state or {}).get("game") or {}).get("event_id")
        return next((g for g in _nfl_box_games() if g["event_id"] == eid), None)
    t = " " + re.sub(r"[^a-z ]", " ", (text or "").lower()) + " "
    wants_props = bool(re.search(r"\b(live|in.?play|right now)\b", t)) and bool(re.search(r"\bprops?\b", t))
    for g in games:
        named = any((len(k.split()[-1]) >= 4 and f" {k.split()[-1]} " in t) for k in [re.sub(r"[^a-z ]", " ", str((p or {}).get("name") or "").lower()).strip() for p in (g.get("players") or [])] if k)
        if named and not any(f" {n.split()[-1].lower()} " in t for gg in games for n in (gg["home"], gg["away"]) if gg is not g):
            return g
    if wants_props and games and not any(f" {n.split()[-1].lower()} " in t for g in games for n in (g["home"], g["away"])):
        return games[0]
    for g in games:
        if all(f" {n.split()[-1].lower()} " in t for n in (g["home"], g["away"])) or (re.search(r"\b(live|in.?play|right now|pass catchers?)\b", t) and any(f" {n.split()[-1].lower()} " in t for n in (g["home"], g["away"]))):
            return g
    # a game that has just finished: answer "that game is final" and grade what was logged, not "not on the board"
    for g in (x for x in _nfl_box_games() if x.get("final") or x.get("state") == "post"):
        if all(f" {n.split()[-1].lower()} " in t for n in (g["home"], g["away"])):
            return g
    return None


def ncaab_enabled() -> bool:
    """Live college basketball totals in Ask. Default off: `scenario/ask_ncaab.json` {"on": true} wins when present, else SYNDICATE_ASK_NCAAB=on."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        f = json.loads((Path(data_root()) / "scenario" / "ask_ncaab.json").read_text(encoding="utf-8"))
        if isinstance(f, dict) and "on" in f:
            return bool(f["on"])
    except Exception:  # noqa: BLE001
        pass
    return str(os.environ.get("SYNDICATE_ASK_NCAAB", "")).strip().lower() in {"1", "true", "yes", "on"}


def wncaab_enabled() -> bool:
    """Live women's college totals in Ask: its own switch (`scenario/ask_wncaab.json` {"on": true}, else SYNDICATE_ASK_WNCAAB=on) beside the men's."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        f = json.loads((Path(data_root()) / "scenario" / "ask_wncaab.json").read_text(encoding="utf-8"))
        if isinstance(f, dict) and "on" in f:
            return bool(f["on"])
    except Exception:  # noqa: BLE001
        pass
    return str(os.environ.get("SYNDICATE_ASK_WNCAAB", "")).strip().lower() in {"1", "true", "yes", "on"}


def nba_totals_enabled() -> bool:
    """Live NBA game totals in Ask: its own switch (`scenario/ask_nba_totals.json` {"on": true}, else SYNDICATE_ASK_NBA_TOTALS=on). Default off."""
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        f = json.loads((Path(data_root()) / "scenario" / "ask_nba_totals.json").read_text(encoding="utf-8"))
        if isinstance(f, dict) and "on" in f:
            return bool(f["on"])
    except Exception:  # noqa: BLE001
        pass
    return str(os.environ.get("SYNDICATE_ASK_NBA_TOTALS", "")).strip().lower() in {"1", "true", "yes", "on"}


NBA_TOTAL_RE = re.compile(r"\b(?:total|totals|o/u)\b|\b(?:over|under)\s?(?:1[89]\d|2\d\d)(?:\.\d)?\b|what about this game", re.I)


def _nba_total_text(text: str | None, state: dict | None) -> bool:
    """A game-total question about an NBA game that is on now (not a player prop or a ticket)."""
    if (state or {}).get("sport") == "ncaab_live" and (state or {}).get("nba"):
        return True
    if not (text and NBA_TOTAL_RE.search(text)):
        return False
    from syndicate.features.scenario import ncaab_talk as NC
    live = [g for g in _nba_totals_box_games() if g.get("state") == "in" and not g.get("final")]
    return bool(NC.find_games(text, live))


def _nba_totals_box_games() -> list[dict]:
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        doc = json.loads((Path(data_root()) / "scenario" / "live_box_nba.json").read_text(encoding="utf-8"))
        return [{k: v for k, v in g.items() if k != "players"} | {"event_id": eid, "women": True, "nba": True, "updated": doc.get("updated")} for eid, g in (doc.get("games") or {}).items()]
    except Exception:  # noqa: BLE001
        return []


def _ncaab_box_games(women: bool = False) -> list[dict]:
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        doc = json.loads((Path(data_root()) / "scenario" / ("live_box_wncaab.json" if women else "live_box_ncaab.json")).read_text(encoding="utf-8"))
        return [{**g, "event_id": eid, **({"women": True} if women else {})} for eid, g in (doc.get("games") or {}).items()]
    except Exception:  # noqa: BLE001
        return []


def _college_game_named(text: str, state: dict | None) -> bool:
    """True when the text names BOTH teams of a game that is live on the men's or women's college box. Never raises."""
    try:
        if not (ncaab_enabled() or wncaab_enabled()):
            return False
        from syndicate.features.scenario import ncaab_talk as NC
        every = (_ncaab_box_games() if ncaab_enabled() else []) + (_ncaab_box_games(True) if wncaab_enabled() else [])
        return bool(NC.both_named(text, [g for g in every if g.get("state") == "in" and not g.get("final")]))
    except Exception:  # noqa: BLE001
        return False


def _ncaab_talk(text: str, state: dict | None):
    """A college total question on a game that is on now. Returns a response dict, or None when the message is not about a live college game."""
    from syndicate.features.scenario import ncaab_talk as NC
    from syndicate.features.scenario import ncaab_totals as NT
    every = (_ncaab_box_games() if ncaab_enabled() else []) + (_ncaab_box_games(True) if wncaab_enabled() else []) + (_nba_totals_box_games() if nba_totals_enabled() else [])
    games = [g for g in every if g.get("state") == "in" and not g.get("final")]
    open_id = ((state or {}).get("game") or {}).get("event_id") if (state or {}).get("sport") == "ncaab_live" else None
    g = next((x for x in every if x["event_id"] == open_id), None) if open_id else None
    if g is None and text:
        hits = NC.find_games(text, games)
        if len(hits) == 1:
            g = hits[0]
        elif len(hits) > 1:
            return {"state": state, "blocks": [{"type": "text", "text": "Which game?"}, {"type": "buttons", "items": [{"label": f"{x['away']} @ {x['home']}", "turn": f"{NC.nick(x['home'])} {NC.nick(x['away'])} what is the total"} for x in hits[:6]]}]}
        elif games and re.search(r"\b(college|ncaab|cbb|ncaa)\b", text.lower()) and re.search(r"\b(total|1h|first half|over|under)\b", text.lower()):
            return {"state": state, "blocks": [{"type": "text", "text": "Which college game?"}, {"type": "buttons", "items": [{"label": f"{x['away']} @ {x['home']}", "turn": f"{NC.nick(x['home'])} {NC.nick(x['away'])} what is the total"} for x in games[:6]]}]}
    if g is None:
        return None
    from syndicate.features.shared.refresh_state_store import data_root
    model = NT.load_model(data_root())
    return NC.reply(text, state, g, _live_total_lines(g["event_id"], "live_total_lines_nba.json" if g.get("nba") else ("live_total_lines_wncaab.json" if g.get("women") else "live_total_lines_ncaab.json")), model)


def _live_total_lines(event_id: str, file: str = "live_total_lines.json") -> dict:
    """Live first-half / game total lines for this event from the small file scripts/write_live_total_lines.py writes
    (<data root>/scenario/live_total_lines.json). Only entries marked fresh (a preferred book updated AFTER the last score or change of possession) are
    returned, each with its age in seconds; a stale or missing entry means no live line."""
    try:
        import json as _json
        from pathlib import Path as _P
        from syndicate.features.shared.refresh_state_store import data_root
        doc = _json.loads((_P(data_root()) / "scenario" / file).read_text(encoding="utf-8"))
        out = {}
        for k, v in ((doc.get("games") or {}).get(str(event_id)) or {}).items():
            if not v.get("fresh") or v.get("line") is None:
                continue
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(str(v["at"]).replace("Z", "+00:00"))).total_seconds() if v.get("at") else None
            now = datetime.now(timezone.utc)
            bks = []
            for b in v.get("books") or []:
                try:
                    row = {**b, "age_s": (now - datetime.fromisoformat(str(b["at"]).replace("Z", "+00:00"))).total_seconds()}
                    if b.get("seen"):       # when OUR pull last looked at this book's line (the writer reads it from the quote log's state file)
                        row["seen_age_s"] = (now - datetime.fromisoformat(str(b["seen"]).replace("Z", "+00:00"))).total_seconds()
                    bks.append(row)
                except Exception:  # noqa: BLE001
                    continue
            ent = {**v, "age_s": age, "books": bks}
            if v.get("seen"):
                try:
                    ent["seen_age_s"] = (datetime.now(timezone.utc) - datetime.fromisoformat(str(v["seen"]).replace("Z", "+00:00"))).total_seconds()
                except Exception:  # noqa: BLE001
                    pass
            out[k] = ent
        return out
    except Exception:  # noqa: BLE001
        return {}


def _live_alerts() -> list[dict]:
    """The small alerts file <data root>/scenario/live_alerts.json {"updated", "alerts": [{id, at, event_id, home, away, kind, market, text, ...}]} written by a script, never by web."""
    try:
        from pathlib import Path as _P
        from syndicate.features.shared.refresh_state_store import data_root
        doc = json.loads((_P(data_root()) / "scenario" / "live_alerts.json").read_text(encoding="utf-8"))
        return [a for a in (doc.get("alerts") or []) if isinstance(a, dict)][-50:]
    except Exception:  # noqa: BLE001
        return []


def _live_prop_prices(event_id: str) -> dict:
    """Live prop prices for this event from the same small file (`props` section, written by scripts/write_live_total_lines.py), each book quote with its age
    in seconds from the BOOK's own update time. Empty when the file or the game is not there."""
    try:
        from pathlib import Path as _P
        from syndicate.features.shared.refresh_state_store import data_root
        doc = json.loads((_P(data_root()) / "scenario" / "live_total_lines.json").read_text(encoding="utf-8"))
        now = datetime.now(timezone.utc)
        out = {}
        for k, rows in ((doc.get("props") or {}).get(str(event_id)) or {}).items():
            for r in rows:
                for sel in ("over", "under"):
                    for b in r.get(sel) or []:
                        b["age_s"] = (now - datetime.fromisoformat(str(b["at"]).replace("Z", "+00:00"))).total_seconds()
            out[k] = rows
        return out
    except Exception:  # noqa: BLE001
        return {}


def _nfl_game_total(game: dict) -> float | None:
    """The game's total from our own odds data (the board's candidates), or None when it is not there."""
    try:
        from syndicate.features.scenario import ticket_sources as S
        names = {str(game.get("home") or "").split()[-1].lower(), str(game.get("away") or "").split()[-1].lower()}
        g = next((x for x in S.games_from_board(_board_games("nfl")) if {x["home"].split()[-1].lower(), x["away"].split()[-1].lower()} == names), None)
        if not g and game.get("home") and game.get("away"):       # a game that has started can drop off the pregame board: the candidates still carry its total
            g = {"event_id": game.get("event_id"), "home": game["home"], "away": game["away"], "home_abbr": S.ABBR.get(game["home"]), "away_abbr": S.ABBR.get(game["away"])}
        if not g:
            return None
        t = S.story_for(g, S.offers_for(g, _candidates("nfl"))).get("game_total")
        return float(t) if t else None
    except Exception:  # noqa: BLE001
        return None


def _nfl_live_talk(game: dict, text: str, tap: str | None, state: dict | None):
    from syndicate.features.scenario import live_nfl_talk as NL
    st = state if (state or {}).get("sport") == "nfl_live" else None
    w = NL.world_from_box(game)
    w["event"]["feed_note"] = game.get("feed_note")
    ev = {"event_id": game["event_id"], "home": game["home"], "away": game["away"]}
    w["event"]["event_id"] = game["event_id"]
    w["event"]["game_total"] = _nfl_game_total(game)
    w["event"]["live_totals"] = _live_total_lines(game["event_id"])
    w["event"]["live_props"] = _live_prop_prices(game["event_id"])
    if tap == "follow":
        blocks, st2 = NL.follow(st or {}, w, None, _live_alerts())
        return {"state": st2 or st, "blocks": blocks, "quiet": not blocks}, True
    base = st or NL.new_state(ev)
    base["game"] = ev
    intent = NL.understand(text, base, w)
    blocks, st2, ok = NL.reply(intent, base, w)
    if not ok:
        _log_miss("ask_talk_miss", text, st, {"intent": intent.get("intent"), "sport": "nfl_live"})
    if st2.get("legs") and intent["intent"] in ("build", "open", "set_legs", "swap", "placed", "price"):
        tn = NL.numbers(st2["legs"], w)
        _log({"v": 1, "kind": "ask_talk_nfl_live", "at": datetime.now(timezone.utc).isoformat(), "text": text, "event": ev["event_id"], "state": w["state"],
              "legs": [{"player": l["player"], "stat": l["stat"], "side": l["side"], "line": l["line"], "p": s["p"]} for l, s in zip(st2["legs"], tn["statuses"])],
              "joint": tn["joint"], "indep": tn["indep"], "price": st2.get("price_seen"), "boosted": st2.get("price_boosted")})
    if game.get("feed_note") and blocks:       # score from the fast feed ahead of the ESPN player box, or a fall back behind it: say so under every answer
        blocks = list(blocks) + [{"type": "text", "text": game["feed_note"]}]
    _sync_ticket_log(st2)
    return {"state": st2, "blocks": blocks}, ok


def _is_nba_message(text: str, state: dict | None) -> bool:
    if (state or {}).get("sport") == "nba":
        return True
    try:
        from syndicate.features.scenario import live_nba_sources as NS
        from syndicate.features.scenario import live_nba_talk as NT
        return bool(text) and bool(NT.find_game(text, NS.live_events()))
    except Exception:  # noqa: BLE001
        return False


def _funnel_root():
    from syndicate.features.shared.refresh_state_store import data_root
    return Path(data_root())


@scenario_bp.route("/api/ask/slate")
def ask_slate():
    """Ask's opening list of today's games for a league (men's college first). Display only: two small files, no network. Off with the league's Ask switch."""
    league = str(request.args.get("league") or "ncaamb")
    if league not in ("ncaamb", "ncaaw", "nbalive", "nhllive", "ncaaflive") or not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False, "games": []})
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        return jsonify({"ok": True, "enabled": True, **SL.build(league, data_root())})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_SLATE_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False, "games": []})


@scenario_bp.route("/api/ask/alerts")
def ask_alerts():
    """The blowout-under alerts the app fired by itself (default off: `scenario/blowout_alerts.json` {"on": true}). One small file read, nothing computed; display only."""
    try:
        from syndicate.features.scenario import blowout_alerts as BA
        from syndicate.features.shared.refresh_state_store import data_root
        return jsonify({"ok": True, **BA.current(data_root())})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_ALERTS_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "on": False, "alerts": []})


@scenario_bp.route("/api/ask/alerts/type", methods=["POST"])
def ask_alerts_type():
    """Turn one alert type on or off from the page: {"type": "gap_total", "on": true}; or set a league's gap: {"league": "ncaamb", "threshold": 7} (5, 7 or 10). Writes one small switch file (`scenario/alert_types.json`); changes nothing else. Display only."""
    try:
        from syndicate.features.scenario import blowout_alerts as BA
        from syndicate.features.shared.refresh_state_store import data_root
        b = request.get_json(silent=True) or {}
        if b.get("threshold") is not None:
            return jsonify({"ok": True, "types": BA.set_threshold(data_root(), str(b.get("league") or "")[:20], b.get("threshold"))})
        return jsonify({"ok": True, "types": BA.set_type(data_root(), str(b.get("type") or "")[:40], bool(b.get("on")))})
    except ValueError as exc:
        return jsonify({"ok": False, "why": str(exc)}), 400
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_ALERT_TYPE_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": False, "why": "could not save"}), 500


@scenario_bp.route("/api/ask/push/subscribe", methods=["POST"])
def ask_push_subscribe():
    """A phone's Web Push subscription for the blowout alerts (default off: `scenario/push_alerts.json` {"on": true}). Stores the subscription; sends nothing."""
    try:
        from syndicate.features.scenario import webpush
        from syndicate.features.shared.refresh_state_store import data_root
        body = request.get_json(silent=True) or {}
        return jsonify(webpush.subscribe(data_root(), body if isinstance(body, dict) else {}, request.headers.get("User-Agent", "")))
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_PUSH_SUBSCRIBE_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": False, "why": "error"})


@scenario_bp.route("/api/ask/card")
def ask_card():
    """One live game's card for Ask's college panel: score, clock, Fanatics total, the books table per segment and a plain read. Display only: two small files, no network."""
    league = str(request.args.get("league") or "ncaamb")
    if league not in ("ncaamb", "ncaaw", "nbalive", "nhllive", "ncaaflive") or not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False})
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        screen = None
        if request.args.get("a") is not None and request.args.get("h") is not None and request.args.get("clock"):
            m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(request.args.get("clock")))
            if m and int(m.group(2)) < 60:
                screen = {"period": int(request.args.get("p")) if str(request.args.get("p")) in ("1", "2", "3", "4") else 1, "away_pts": max(0, min(250, int(float(request.args.get("a"))))), "home_pts": max(0, min(250, int(float(request.args.get("h"))))), "clock_seconds": float(int(m.group(1)) * 60 + int(m.group(2)))}
        eid = str(request.args.get("id") or "")
        return jsonify({"ok": True, "enabled": True, **_with_extras(SL.card(league, data_root(), eid, screen=screen), league, data_root(), eid)})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_CARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False})


@scenario_bp.route("/api/ask/card_bet")
def ask_card_bet():
    """The four labelled rows of a bet PREVIEW on the college card (chance range, what it needs, fair cash-out, hedge) plus detail lines. Nothing is saved or logged."""
    if request.args.get("league", "ncaamb") != "ncaamb" or not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False})
    try:
        from syndicate.features.scenario import ncaab_totals as NT
        from syndicate.features.scenario import slate_bet as SB
        from syndicate.features.shared.refresh_state_store import data_root
        eid = str(request.args.get("id") or "")
        g = next((x for x in _ncaab_box_games() if x["event_id"] == eid and x.get("state") == "in" and not x.get("final")), None)
        if g is None:
            return jsonify({"ok": True, "enabled": True, "available": False})
        seg = "h1" if request.args.get("seg") == "h1" else "g"
        side = "over" if request.args.get("side") == "over" else "under"
        line = float(request.args.get("line"))
        price = int(request.args.get("price")) if request.args.get("price") not in (None, "") else None
        stake = float(request.args.get("stake")) if request.args.get("stake") not in (None, "") else None
        lts = _live_total_lines(eid, "live_total_lines_ncaab.json")
        res = SB.rows(g, lts, NT.load_model(data_root()), seg, side, line, price, stake, time.time())
        return jsonify({"ok": True, "enabled": True, "available": True, **res})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_CARD_BET_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False})


@scenario_bp.route("/api/ask/board")
def ask_board():
    """Today's and tomorrow's games for one sport (NBA, NHL, college football, NFL, soccer) with the lines we already save, Fanatics first. Display only: one small file, no network."""
    league = str(request.args.get("league") or "")
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        if not ncaab_enabled() or league not in SL.BOARDS:
            return jsonify({"ok": True, "enabled": False, "games": []})
        return jsonify({"ok": True, "enabled": True, **SL.board(league, data_root())})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_BOARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False, "games": []})


def _with_extras(card, league, root, eid):
    """Add the team-trends facts and the game page's facts to a card (additive; a failure leaves the card as it was)."""
    try:
        from syndicate.features.scenario import card_extras as CX
        return CX.attach(card, league, root, eid)
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_CARD_EXTRAS_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
        return card


@scenario_bp.route("/api/ask/pregame_card")
def ask_pregame_card():
    """A college basketball game that has not started: our number first, then the books' number and the gap. Display only."""
    league = str(request.args.get("league") or "")
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        if not ncaab_enabled() or league not in ("ncaamb", "ncaaw"):
            return jsonify({"ok": True, "enabled": False})
        eid = str(request.args.get("id") or "")[:40]
        return jsonify({"ok": True, "enabled": True, **_with_extras(SL.pregame_card(league, data_root(), eid), league, data_root(), eid)})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_PREGAME_CARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False})


@scenario_bp.route("/api/ask/board_card")
def ask_board_card():
    """One board game with every book's moneyline, spread and total (Fanatics first). Display only."""
    league = str(request.args.get("league") or "")
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        if not ncaab_enabled() or league not in SL.BOARDS:
            return jsonify({"ok": True, "enabled": False})
        eid = str(request.args.get("id") or "")[:40]
        return jsonify({"ok": True, "enabled": True, **_with_extras(SL.board_card(league, data_root(), eid), league, data_root(), eid)})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_BOARD_CARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "available": False})


@scenario_bp.route("/api/ask/board_tabs")
def ask_board_tabs():
    """The sport tabs for the opening list: how many games each sport has on the board (men's and women's college keep their own lists). Display only."""
    try:
        from syndicate.features.scenario import slate as SL
        from syndicate.features.shared.refresh_state_store import data_root
        if not ncaab_enabled():
            return jsonify({"ok": True, "enabled": False, "tabs": {}})
        return jsonify({"ok": True, "enabled": True, "tabs": SL.board_tabs(data_root())})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_BOARD_TABS_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "tabs": {}})


@scenario_bp.route("/api/ask/card_bet/save", methods=["POST"])
def ask_card_bet_save():
    """The person taps Save on a college total bet: one row in Ask's own ledger, record only. Off unless scenario/ask_log_bets.json {"on": true}. Nothing is placed."""
    if not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False})
    try:
        from syndicate.features.scenario import college_bets as CB
        from syndicate.features.shared.refresh_state_store import data_root
        b = request.get_json(silent=True) or {}
        r = CB.save(data_root(), eid=str(b.get("id") or "")[:40], seg=str(b.get("seg") or "g"), side=str(b.get("side") or ""), line=b.get("line"), price=b.get("price"),
                    stake=b.get("stake"), book=b.get("book") or "other", away=b.get("away"), home=b.get("home"), boosted=bool(b.get("boosted")))
        return jsonify({"ok": True, "enabled": True, "saved": True, **r})
    except ValueError as exc:
        return jsonify({"ok": True, "enabled": True, "saved": False, "why": str(exc)})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_CARD_BET_SAVE_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "saved": False, "why": "could not save"})


@scenario_bp.route("/api/ask/placed", methods=["POST"])
def ask_placed():
    """'I placed a bet' for every sport and game state, from typed fields or one sentence (see features/scenario/placed.py). Record only: nothing is placed. Same switch as the other Ask saves."""
    if not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False})
    try:
        from syndicate.features.scenario import placed as PL
        from syndicate.features.shared.refresh_state_store import data_root
        r = PL.place(data_root(), request.get_json(silent=True) or {})
        return jsonify({"ok": True, "enabled": True, **r})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_PLACED_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "saved": False, "why": "could not save"})


@scenario_bp.route("/api/ask/placed/result", methods=["POST"])
def ask_placed_result():
    """The person marks a saved bet won, lost, push, void or open. A mark on our own record only."""
    if not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False})
    try:
        from syndicate.features.scenario import placed as PL
        from syndicate.features.shared import ask_bets as AB
        from syndicate.features.shared.refresh_state_store import data_root
        b = request.get_json(silent=True) or {}
        if not AB.enabled(data_root()):
            return jsonify({"ok": True, "enabled": True, "saved": False, "why": "saving bets is off"})
        return jsonify({"ok": True, "enabled": True, **PL.set_result(data_root(), b.get("id"), b.get("result"))})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_PLACED_RESULT_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "saved": False, "why": "could not save"})


@scenario_bp.route("/api/ask/college_bets")
def ask_college_bets():
    """The college totals bets saved from the card, newest first, with the result when it can be graded. Read-only."""
    if not ncaab_enabled():
        return jsonify({"ok": True, "enabled": False, "bets": []})
    try:
        from syndicate.features.scenario import college_bets as CB
        from syndicate.features.shared import ask_bets as AB
        from syndicate.features.shared.refresh_state_store import data_root
        return jsonify({"ok": True, "enabled": True, "saving": AB.enabled(data_root()), "save_any_game": CB.CAPABILITIES["save_any_game"], "can_save": CB.CAPABILITIES, "bets": CB.listing(data_root())})
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_COLLEGE_BETS_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": True, "enabled": True, "saving": False, "bets": []})


@scenario_bp.route("/api/ask/funnel")
def ask_funnel():
    """The betting funnel at the front of Ask, read from the shared scored list's small files. Display only; off unless scenario/ask_funnel.json {"on": true}."""
    from syndicate.features.scenario import funnel as F
    root = _funnel_root()
    if not F.enabled(root):
        return jsonify({"ok": True, "enabled": False})
    a = request.args
    res = F.overview(root, a.get("sport") or None, a.get("phase") or None, a.get("type") or None)
    resp = jsonify({**res, "enabled": True})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@scenario_bp.route("/api/ask/funnel/list")
def ask_funnel_list():
    """More rows of one funnel stage (offset, limit up to 50; sport, type game|prop, phase pregame|live). The default /api/ask/funnel response is unchanged."""
    from syndicate.features.scenario import funnel as F
    root = _funnel_root()
    if not F.enabled(root):
        return jsonify({"ok": True, "enabled": False})
    a = request.args

    def num(k, d):
        try:
            return int(a.get(k))
        except (TypeError, ValueError):
            return d
    res = F.page(root, str(a.get("stage") or "all"), a.get("sport") or None, a.get("phase") or None, a.get("type") or None, num("offset", 0), num("limit", F.TOP_N))
    resp = jsonify({**res, "enabled": True})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@scenario_bp.route("/api/ask/leads")
def ask_leads():
    """What the sport threads are testing: `scenario/leads.json` (schema lead_cards_v1) as written, for the desk's "What we're learning" box and its one-line game fits.
    Read-only, one small file; a missing, broken or other-schema file answers an empty list, so the desk simply shows nothing."""
    import json
    try:
        doc = json.loads((_funnel_root() / "scenario" / "leads.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        doc = None
    if not (isinstance(doc, dict) and doc.get("schema") == "lead_cards_v1" and isinstance(doc.get("leads"), list)):
        doc = {"schema": None, "leads": []}
    resp = jsonify(doc)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@scenario_bp.route("/api/ask/funnel/rules")
def ask_funnel_rules():
    """The decision engine's rules file (signal_score/rules.json) as written, for the desk. Read-only; behind the funnel's own switch."""
    from syndicate.features.scenario import funnel as F
    root = _funnel_root()
    if not F.enabled(root):
        return jsonify({"ok": True, "enabled": False})
    resp = jsonify({**F.rules(root), "enabled": True})
    resp.headers["Cache-Control"] = "no-store"
    return resp


@scenario_bp.route("/api/ask/funnel/bet")
def ask_funnel_bet():
    """One bet from the list as chat bubbles: reason, signals, what is missing, what would drop it, best price with its age, exit plan."""
    from syndicate.features.scenario import funnel as F
    root = _funnel_root()
    if not F.enabled(root):
        return jsonify({"ok": True, "enabled": False})
    line = F.find_line(root, str(request.args.get("key") or "")[:300], str(request.args.get("game_key") or "")[:200] or None)
    if line is None:
        return jsonify({"ok": True, "enabled": True, "blocks": [{"type": "text", "text": "That bet is no longer on the scored list."}]})
    if request.args.get("why") == "place":
        return jsonify({"ok": True, "enabled": True, "blocks": F.why_not_place(line)})
    ov = F.overview(root)
    return jsonify({"ok": True, "enabled": True, "blocks": F.bet_blocks(line, unproven=bool(ov.get("unproven", True)))})


@scenario_bp.route("/api/ask/funnel/stages", methods=["POST"])
def ask_funnel_stages():
    """The current stage of each bet the page is watching: [{key, game_key}] -> {key: {stage, stage_changed_at}}. Reads the same small files."""
    from syndicate.features.scenario import funnel as F
    root = _funnel_root()
    if not F.enabled(root):
        return jsonify({"ok": True, "enabled": False})
    out = {}
    for it in (request.get_json(silent=True) or {}).get("watch", [])[:20]:
        ln = F.find_line(root, str(it.get("key") or "")[:300], str(it.get("game_key") or "")[:200] or None)
        if ln:
            out[it["key"]] = {"stage": ln.get("stage"), "stage_changed_at": ln.get("stage_changed_at"), "label": F.plain_label(ln)}
    return jsonify({"ok": True, "enabled": True, "stages": out})


@scenario_bp.route("/api/ask/funnel/log", methods=["POST"])
def ask_funnel_log():
    """The person says they placed this bet: write it to the one manual ledger (id ask:<ref>) with its line key. Record only; off unless scenario/ask_log_bets.json."""
    from syndicate.features.scenario import funnel as F
    from syndicate.features.shared import ask_bets as AB
    root = _funnel_root()
    if not (F.enabled(root) and AB.enabled(root)):
        return jsonify({"ok": True, "enabled": False})
    b = request.get_json(silent=True) or {}
    ln = F.find_line(root, str(b.get("key") or "")[:300], str(b.get("game_key") or "")[:200] or None)
    if ln is None:
        return jsonify({"ok": True, "enabled": True, "blocks": [{"type": "text", "text": "That bet is no longer on the scored list, so I can't log it against a line."}]})
    gk = str(ln.get("game_key") or "")
    try:
        AB.record_placed_ask(sport=ln.get("sport") or "", market=ln.get("market") or "", selection=F.plain_label(ln), price=b.get("price"), stake=b.get("stake"),
                             book=b.get("book") or ln.get("best_book") or "other", ref=str(b.get("ref") or "")[:40] or None, line_key=ln.get("key"), game_key=gk or None,
                             game_date=gk.split("|")[1] if gk.count("|") >= 1 else None, stage=ln.get("stage"), score=ln.get("score"),
                             p_use=ln.get("p_use") if ln.get("p_use") is not None else ln.get("p_market"))
    except ValueError as exc:
        return jsonify({"ok": True, "enabled": True, "blocks": [{"type": "text", "text": f"I did not log it: {exc}."}]})
    return jsonify({"ok": True, "enabled": True, "blocks": [{"type": "text", "text": f"Logged: {F.plain_label(ln)} at {F.price_text(int(float(b.get('price'))))}, ${float(b['stake']):g}. It is on the {F.STAGE_NAME.get(ln.get('stage'), ln.get('stage'))} list now, and I will tell you here if that changes. Logging does not change what the app bets."}]})


def _other_sport_text(text: str, state: dict | None, nfl_games: list[dict]) -> str | None:
    """The non-NFL sport a message is about, so the NFL ticket path never answers it (2026-12-28: a Cavaliers-Celtics question got the Lions-Giants ticket)."""
    if not text or (state or {}).get("sport") in ("nfl", "nfl_live") or (state or {}).get("legs") or (state or {}).get("placed"):
        return None
    try:
        from syndicate.features.scenario import sport_guard as SG
        from syndicate.features.scenario import ticket_talk as T
        named = any(n in text.lower() for g in nfl_games for n in (g["home"].split()[-1].lower(), g["away"].split()[-1].lower())) or SG.names_nfl(text) or T.game_from_players(text, nfl_games) is not None
        return SG.other_sport(text, _basketball_names(), nfl_named=named)
    except Exception as exc:  # noqa: BLE001 -- a guard must never break an answer
        print(f"ASK_SPORT_GUARD_FAILED {type(exc).__name__}: {exc}", flush=True)
        return None


def _basketball_names() -> dict[str, list[str]]:
    """Team names of today's college and NBA games from the small basketball lines file, when it exists (the guard also knows the 30 NBA nicknames)."""
    try:
        from syndicate.features.scenario import basketball_lines as BL
        return BL.team_names(_funnel_root())
    except Exception:  # noqa: BLE001
        return {}


def _other_sport_message(sport: str) -> str:
    return (f"That looks like a {sport} question, and I can only build NFL tickets here today, so I won't answer it with an NFL game. "
            f"For {sport} ask the main Ask the Syndicate on the home page, or tap an NFL game.")


@scenario_bp.route("/api/ask/talk", methods=["POST"])
def ask_talk():
    if not talk_enabled():
        return jsonify({"ok": True, "enabled": False, "blocks": [{"type": "fallthrough"}]})
    from syndicate.features.scenario import ticket_sources as S
    from syndicate.features.scenario import ticket_talk as T
    body = request.get_json(silent=True) or {}
    from flask import g as _g
    _g.ask_dry = bool(body.get("dry"))
    text = str(body.get("text") or "").strip()[:400]
    tap = body.get("tap") if isinstance(body.get("tap"), str) else None
    state = body.get("state") if isinstance(body.get("state"), dict) else None
    if tap == "ping":
        return jsonify({"ok": True, "enabled": True, "state": state, "blocks": [{"type": "fallthrough"}]})
    if text and not tap and not (state or {}).get("legs") and not (state or {}).get("placed"):
        try:
            from syndicate.features.scenario import funnel as FN
            fb = FN.answer(_funnel_root(), text)
        except Exception as exc:  # noqa: BLE001
            print(f"ASK_FUNNEL_ANSWER_FAILED {type(exc).__name__}: {exc}", flush=True)
            fb = None
        if fb:
            return jsonify({"ok": True, "enabled": True, "state": state, "blocks": fb})
    state = _carry_pregame_to_live(state)
    college_named = bool(text) and not tap and _college_game_named(text, state)       # both teams of a live college game named: beats a pro nickname match
    if not college_named and ((state or {}).get("sport") == "nfl_live" or (text and (state or {}).get("sport") != "nba" and not _is_nba_message(text, state) and _nfl_live_game(text, state))):
        g = _nfl_live_game(text, state)
        if g:
            try:
                res, ok = _nfl_live_talk(g, text, tap, state)
            except Exception as exc:  # noqa: BLE001
                print(f"ASK_TALK_NFL_LIVE_FAILED {type(exc).__name__}: {exc}", flush=True)
                _log_miss("ask_talk_error", text, state, {"error": f"{type(exc).__name__}: {exc}", "sport": "nfl_live"})
                return jsonify({"ok": False, "error": "The live conversation hit an error; nothing was priced."}), 500
            return jsonify({"ok": True, "enabled": True, **res})
    if ncaab_enabled() and not tap and ((state or {}).get("sport") == "ncaab_live" or college_named or (text and (state or {}).get("sport") not in ("nba", "nfl_live") and not _is_nba_message(text, state))):
        try:
            res = _ncaab_talk(text, state)
        except Exception as exc:  # noqa: BLE001
            print(f"ASK_TALK_NCAAB_FAILED {type(exc).__name__}: {exc}", flush=True)
            _log_miss("ask_talk_error", text, state, {"error": f"{type(exc).__name__}: {exc}", "sport": "ncaab_live"})
            return jsonify({"ok": False, "error": "The college conversation hit an error; nothing was priced."}), 500
        if res is not None:
            return jsonify({"ok": True, "enabled": True, **res})
    if nba_totals_enabled() and not tap and _nba_total_text(text, state):
        try:
            res = _ncaab_talk(text, state)
        except Exception as exc:  # noqa: BLE001
            print(f"ASK_TALK_NBA_TOTALS_FAILED {type(exc).__name__}: {exc}", flush=True)
            _log_miss("ask_talk_error", text, state, {"error": f"{type(exc).__name__}: {exc}", "sport": "nba_totals"})
            return jsonify({"ok": False, "error": "The NBA totals conversation hit an error; nothing was priced."}), 500
        if res is not None:
            return jsonify({"ok": True, "enabled": True, **res})
    if _is_nba_message(text, state) or (state or {}).get("sport") == "nba":
        try:
            res, ok = _nba_talk(body, text, tap, state)
        except Exception as exc:  # noqa: BLE001
            print(f"ASK_TALK_NBA_FAILED {type(exc).__name__}: {exc}", flush=True)
            _log_miss("ask_talk_error", text, state, {"error": f"{type(exc).__name__}: {exc}"})
            return jsonify({"ok": False, "error": "The live conversation hit an error; nothing was priced."}), 500
        return jsonify({"ok": True, "enabled": True, **res})
    cands = _candidates("nfl")
    games = S.merge_games(S.games_from_board(_board_games("nfl")), S.games_from_candidates(cands))
    other = _other_sport_text(text, state, games)
    if other and not tap:
        return jsonify({"ok": True, "enabled": True, "state": state, "blocks": [{"type": "text", "text": _other_sport_message(other)}]})
    game = (state or {}).get("game") or next((g for g in games if g["event_id"] in text), None)
    offers = S.offers_for(game, cands) if game else []
    if not game and text:
        game = T.pick_game(text, games, None)
        offers = S.offers_for(game, cands) if game else []
    try:
        res = T.talk(text, state, offers, S.story_for(game, offers) if game else {}, games, tap=tap, leg=body.get("leg") if isinstance(body.get("leg"), dict) else None)
    except Exception as exc:  # noqa: BLE001
        print(f"ASK_TALK_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": False, "error": "The ticket conversation hit an error; nothing was priced."}), 500
    if res["blocks"] and res["blocks"][0].get("type") == "fallthrough" and text:
        _log_miss("ask_talk_fallthrough", text, state)
    _sync_ticket_log(res["state"])
    _log_recs(res, offers)
    _log({"v": 1, "kind": "ask_talk", "at": datetime.now(timezone.utc).isoformat(), "text": text, "tap": tap, "legs": [l.get("id") for l in (res["state"].get("legs") or [])],
          "price_seen": res["state"].get("price_seen"), "game": (res["state"].get("game") or {}).get("event_id")})
    return jsonify({"ok": True, "enabled": True, **res})
