"""Live game state from Kalshi's public live-data endpoint (txodds provider), with ESPN's scoreboard as automatic backup. No keys, no betting.

WHY. Measured 2026-12-26 on DEN@GS (NBA): Kalshi showed each score first (3 s after the provider's own stamp), ESPN's scoreboard 8 s behind Kalshi, ESPN's play-list
endpoint (what the box writers read) about 37 s behind the stamp, Polymarket's sports socket 16 s behind Kalshi. See scripts/live_line_alerts_study.py's sibling notes in the PR.

WHAT IT WRITES. `<data_root>/live/feed_<sport>.json`, replaced atomically on every change (so a reader never sees half a file):
  {"updated_at": epoch, "seq": int, "games": {"AWAY@HOME": {"away","home","away_pts","home_pts","period","clock","clock_s","possession","last_play","status",
     "source": "kalshi"|"espn","provider_ts": epoch|null,"read_at": epoch}}}
`seq` goes up by one whenever any game changes, so a page can ask "anything newer than seq N?" and get a 304-style answer cheaply. `read_feed(sport)` reads it.

MERGE RULE, per game. Use Kalshi when its last successful read is under KALSHI_STALE_S old AND ESPN has not been ahead for AHEAD_READS consecutive ESPN reads
(ahead = ESPN's total points greater than Kalshi's, or ESPN says final while Kalshi does not; one read is not enough, because scores are corrected downward).
Otherwise use ESPN and say so in "source". Every disagreement (ESPN ahead, ESPN behind by more than 3 reads, a stale Kalshi) is printed once per change with
LIVE_FEED disagree. ESPN is read every 5 s; Kalshi every POLL_S per live game, round-robin so the TOTAL
stays under MAX_RPS requests a second. Any 429/5xx doubles the wait (max 60 s, honouring Retry-After); a 403 stops Kalshi use until the process restarts. After 5 errors in a row the source cools down (5 min, then one probe request; each failed probe doubles the wait, max 1 h) and the feed runs from ESPN. Every 429 is logged with its headers.

Nothing here runs unless the caller starts it (scripts/run_live_feed_writer.py) AND SYNDICATE_LIVE_FEED_WRITER=1.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

from syndicate.features.shared.quote_game_clock import NBA_NICK, NFL_NICK, _abbr, _seconds

KALSHI = "https://api.elections.kalshi.com/trade-api/v2"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard"
PATH = {"nfl": "football/nfl", "nba": "basketball/nba"}
MTYPE = {"nfl": "football_game", "nba": "basketball_game"}
LEAGUE = {"nfl": "NFL", "nba": "NBA"}
UA = "syndicate-live-feed"
KALSHI_STALE_S = 20.0
POLL_S = 1.5          # per live game
MAX_RPS = 1.0         # all Kalshi requests together
ESPN_EVERY_S = 5.0
STOP_AFTER = 5          # consecutive errors of any kind before a source goes into cool-down
COOL_MIN_S = 300.0      # first cool-down; one probe request after it, and the wait doubles each time the probe fails
COOL_MAX_S = 3600.0
AHEAD_READS = 2     # consecutive ESPN reads with ESPN ahead before it replaces Kalshi (10 s)
LIST_EVERY_S = 300   # a list call costs 10 tokens (x-ratelimit-cost) of the anonymous 600-token bucket the fleet's combo capture also drains


def enabled() -> bool:
    return os.environ.get("SYNDICATE_LIVE_FEED_WRITER", "").strip().lower() in ("1", "true", "on", "yes")


class Http:
    """One GET with a user agent; raises urllib.error.HTTPError on a bad status. Replaceable in tests."""

    def get(self, url: str, timeout: float = 8.0) -> Any:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 -- fixed https hosts
            return json.load(r)


def _title_teams(title: str, sport: str) -> tuple[str | None, str | None]:
    """'DEN Nuggets at GS Warriors' -> ('DEN', 'GS') through the nickname table (the abbreviation Kalshi prints is not always ESPN's)."""
    m = re.match(r"^(.+?) at (.+)$", title or "")
    if not m:
        return None, None
    table = NFL_NICK if sport == "nfl" else NBA_NICK

    def one(s: str) -> str | None:
        words = re.sub(r"[^A-Za-z0-9 ]", "", s).lower().split()
        for w in reversed(words):
            if w in table:
                return table[w]
        return _abbr(sport, words[0].upper() if words else "")
    return one(m.group(1)), one(m.group(2))


def _kalshi_state(sport: str, home: str, away: str, d: Mapping[str, Any], read_at: float) -> dict | None:
    det = (d.get("live_data") or {}).get("details") or {}
    if not det:
        return None
    status = str(det.get("status") or "")
    clock = det.get("period_remaining_time")
    poss = det.get("possession")
    return {"away": away, "home": home, "away_pts": det.get("away_points"), "home_pts": det.get("home_points"), "period": det.get("period"),
            "clock": clock, "clock_s": _seconds(clock), "possession": poss, "last_play": det.get("last_play"), "status": status,
            "source": "kalshi", "provider_ts": det.get("score_last_updated_ts"), "read_at": read_at}


def _espn_states(sport: str, payload: Mapping[str, Any], read_at: float) -> dict[str, dict]:
    out = {}
    for e in payload.get("events", []) or []:
        try:
            comp = e["competitions"][0]
            c = {x["homeAway"]: x for x in comp["competitors"]}
            home, away = _abbr(sport, c["home"]["team"]["abbreviation"]), _abbr(sport, c["away"]["team"]["abbreviation"])
            st = e["status"]
            state = st["type"]["state"]
            if not home or not away:
                continue
            out[f"{away}@{home}"] = {"away": away, "home": home, "away_pts": int(c["away"]["score"] or 0), "home_pts": int(c["home"]["score"] or 0),
                                     "period": st.get("period"), "clock": st.get("displayClock"), "clock_s": _seconds(st.get("displayClock")),
                                     "possession": (comp.get("situation") or {}).get("possession"), "last_play": (comp.get("situation") or {}).get("lastPlay", {}).get("text") if isinstance((comp.get("situation") or {}).get("lastPlay"), dict) else None,
                                     "status": {"in": "inprogress", "post": "closed", "pre": "scheduled"}.get(state, state), "source": "espn", "provider_ts": None, "read_at": read_at}
        except Exception:  # noqa: BLE001
            continue
    return out


def merge(kalshi: Mapping[str, Any] | None, espn: Mapping[str, Any] | None, now: float, ahead_reads: int = AHEAD_READS) -> dict | None:
    """The merge rule for ONE game (see the module docstring). `ahead_reads` = consecutive ESPN reads in which ESPN was ahead of Kalshi."""
    if kalshi and now - float(kalshi.get("read_at") or 0) > KALSHI_STALE_S:
        kalshi = None
    if kalshi and espn and ahead_reads >= AHEAD_READS:
        return espn
    return kalshi or espn


def espn_ahead(kalshi: Mapping[str, Any] | None, espn: Mapping[str, Any] | None) -> bool:
    if not kalshi or not espn:
        return False
    k_tot = (kalshi.get("away_pts") or 0) + (kalshi.get("home_pts") or 0)
    e_tot = (espn.get("away_pts") or 0) + (espn.get("home_pts") or 0)
    return e_tot > k_tot or (espn.get("status") == "closed" and kalshi.get("status") != "closed")


def write_feed(sport: str, root: Path, games: Mapping[str, Any], prev: Mapping[str, Any] | None) -> dict | None:
    """Atomic replace; returns the new document or None when nothing changed (no write)."""
    def core(g):  # what counts as a change
        return {k: v for k, v in g.items() if k not in ("read_at",)}
    prev_games = (prev or {}).get("games") or {}
    changed = {k: core(v) for k, v in games.items()} != {k: core(v) for k, v in prev_games.items()}
    if not changed:
        return None
    doc = {"updated_at": time.time(), "seq": int((prev or {}).get("seq") or 0) + 1, "games": dict(games)}
    path = root / "live" / f"feed_{sport}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, path)
    return doc


def read_feed(sport: str, root: Path | None = None) -> dict | None:
    """What a page reads. None when there is no file. Cheap: one small file."""
    try:
        if root is None:
            from syndicate.features.shared.refresh_state_store import data_root
            root = data_root()
        return json.loads((root / "live" / f"feed_{sport}.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


class Writer:
    """One sport's loop state. `step(now)` does at most one network call per Kalshi slot and returns whether it wrote."""

    def __init__(self, sport: str, root: Path, http: Http | None = None, clock: Callable[[], float] = time.time):
        self.sport, self.root, self.http, self.clock = sport, root, http or Http(), clock
        self.milestones: dict[str, tuple[str, str, str]] = {}    # milestone id -> (away, home, status)
        self.kalshi: dict[str, dict] = {}
        self.espn: dict[str, dict] = {}
        self.doc: dict | None = read_feed(sport, root)
        self.next_list = 0.0
        self.next_espn = 0.0
        self.next_kalshi = 0.0
        self.rr = 0
        self.wait_until = 0.0
        self.backoff = 0.0
        self.kalshi_blocked = False
        self.errors = 0          # consecutive Kalshi errors of any kind
        self.cool = 0.0          # current Kalshi cool-down (0 = none)
        self.probing = False     # the next Kalshi request after a cool-down is a single probe
        self.espn_errors = 0
        self.espn_cool = 0.0
        self.ahead: dict[str, int] = {}
        self.seen_disagree: dict[str, tuple] = {}

    def _bad(self, exc: Exception) -> None:
        self.errors += 1
        if isinstance(exc, urllib.error.HTTPError) and exc.code == 429:   # keep the evidence: status and every header
            print(f"LIVE_FEED kalshi_429 sport={self.sport} t={self.clock():.0f} headers={dict(exc.headers or {})}", flush=True)
        if self.errors >= STOP_AFTER or self.probing:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 403:
                pass                                             # handled below: 403 stops for good
            else:
                self.cool = COOL_MIN_S if not self.cool else min(COOL_MAX_S, self.cool * 2)
                self.wait_until = self.clock() + self.cool
                self.probing, self.errors = True, 0
                print(f"LIVE_FEED kalshi_cooldown sport={self.sport} wait={self.cool:.0f}s last={type(exc).__name__} {getattr(exc, 'code', '')}", flush=True)
                return
        if isinstance(exc, urllib.error.HTTPError):
            if exc.code == 403:
                self.kalshi_blocked = True
                print(f"LIVE_FEED kalshi_blocked sport={self.sport} http=403", flush=True)
                return
            if exc.code == 429 or exc.code >= 500:
                try:
                    ra = float(exc.headers.get("Retry-After")) if exc.headers and exc.headers.get("Retry-After") else 0.0
                except Exception:  # noqa: BLE001
                    ra = 0.0
                self.backoff = min(60.0, max(ra, self.backoff * 2 or 2.0))
                self.wait_until = self.clock() + self.backoff
                print(f"LIVE_FEED kalshi_backoff sport={self.sport} http={exc.code} wait={self.backoff}s", flush=True)
                return
        self.backoff = min(60.0, self.backoff * 2 or 2.0)
        self.wait_until = self.clock() + self.backoff

    def _refresh_list(self, now: float) -> None:
        # games that started within the last 7 h (an NFL game runs about 3.5 h) or start in the next 2 h; follow the cursor, the API caps a page at 200
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 7 * 3600))
        found, cursor = {}, ""
        for _ in range(6):
            d = self.http.get(f"{KALSHI}/milestones?limit=200&type={MTYPE[self.sport]}&minimum_start_date={start}" + (f"&cursor={cursor}" if cursor else ""))
            for m in d.get("milestones", []):
                det = m.get("details") or {}
                if det.get("league") != LEAGUE[self.sport]:
                    continue
                away, home = _title_teams(m.get("title", ""), self.sport)
                if away and home:
                    found[m["id"]] = (away, home, str(det.get("status") or ""))
            cursor = d.get("cursor") or ""
            if not cursor or len(d.get("milestones") or []) < 200:
                break
        self.milestones = found

    def live_ids(self) -> list[str]:
        return [i for i, (_, _, st) in self.milestones.items() if st not in ("scheduled", "created", "not_started", "closed", "completed", "final", "")]

    def step(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        wrote = False
        if not self.kalshi_blocked and now >= self.wait_until:
            try:
                if now >= self.next_list:
                    self._refresh_list(now)
                    self.next_list = now + LIST_EVERY_S
                    self.next_kalshi = now + 1.0 / MAX_RPS
                elif now >= self.next_kalshi and self.live_ids():
                    ids = self.live_ids()
                    mid = ids[self.rr % len(ids)]
                    self.rr += 1
                    away, home, _ = self.milestones[mid]
                    d = self.http.get(f"{KALSHI}/live_data/milestone/{mid}")
                    st = _kalshi_state(self.sport, home, away, d, now)
                    if st:
                        self.kalshi[f"{away}@{home}"] = st
                    self.next_kalshi = now + max(1.0 / MAX_RPS, POLL_S / len(ids))
                    self.backoff = 0.0
                    self.errors, self.cool, self.probing = 0, 0.0, False    # only a live-data success clears the count
            except Exception as exc:  # noqa: BLE001
                self._bad(exc)
        if now >= self.next_espn:
            try:
                self.espn = _espn_states(self.sport, self.http.get(ESPN.format(path=PATH[self.sport])), now)
                for key, e in self.espn.items():   # count consecutive ESPN reads with ESPN ahead
                    k = self.kalshi.get(key)
                    self.ahead[key] = self.ahead.get(key, 0) + 1 if espn_ahead(k, e) else 0
                    if k and (k["away_pts"], k["home_pts"]) != (e["away_pts"], e["home_pts"]):
                        sig = (k["away_pts"], k["home_pts"], e["away_pts"], e["home_pts"])
                        if self.seen_disagree.get(key) != sig:
                            self.seen_disagree[key] = sig
                            print(f"LIVE_FEED disagree sport={self.sport} game={key} kalshi={sig[0]}-{sig[1]} espn={sig[2]}-{sig[3]} espn_ahead_reads={self.ahead[key]}", flush=True)
                self.espn_errors, self.espn_cool = 0, 0.0
            except Exception as exc:  # noqa: BLE001
                self.espn_errors += 1
                print(f"LIVE_FEED espn_failed sport={self.sport} {type(exc).__name__} {getattr(exc, 'code', '')} n={self.espn_errors}", flush=True)
                if self.espn_errors >= STOP_AFTER:
                    self.espn_cool = COOL_MIN_S if not self.espn_cool else min(COOL_MAX_S, self.espn_cool * 2)
                    self.espn_errors = STOP_AFTER - 1          # one probe after the cool-down; a failure doubles it
                    print(f"LIVE_FEED espn_cooldown sport={self.sport} wait={self.espn_cool:.0f}s", flush=True)
            self.next_espn = now + (self.espn_cool or ESPN_EVERY_S * (2 ** min(self.espn_errors, 4)))
        games = {}
        for key in set(self.kalshi) | set(self.espn):
            g = merge(self.kalshi.get(key), self.espn.get(key), now, self.ahead.get(key, 0))
            if g and g.get("status") not in ("scheduled", "created", "not_started", "", None):
                games[key] = g
        doc = write_feed(self.sport, self.root, games, self.doc)
        if doc:
            self.doc, wrote = doc, True
        return wrote
