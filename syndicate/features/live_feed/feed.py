"""Live game state from Kalshi's public live-data endpoint (txodds provider), with ESPN's scoreboard as automatic backup. No keys, no betting.

WHY. Measured 2026-12-26 on DEN@GS (NBA): Kalshi showed each score first (3 s after the provider's own stamp), ESPN's scoreboard 8 s behind Kalshi, ESPN's play-list
endpoint (what the box writers read) about 37 s behind the stamp, Polymarket's sports socket 16 s behind Kalshi. See scripts/live_line_alerts_study.py's sibling notes in the PR.

WHAT IT WRITES. `<data_root>/live/feed_<sport>.json`, replaced atomically on every change (so a reader never sees half a file):
  {"updated_at": epoch, "seq": int, "games": {"AWAY@HOME": {"away","home","away_pts","home_pts","period"(int; overtime is 5+),"clock","clock_s"(seconds left in the period),
     "possession"(opaque id),"poss_team"(abbreviation or null),"down","distance","yards_to_goal"(NFL, null otherwise or when unknown),"last_play",
     "status"("scheduled"|"inprogress"|"halftime"|"final"),"source": "kalshi"|"espn","provider_ts": epoch|null,"read_at": epoch}}}
Keys are ESPN-style abbreviations (JAX, WSH, LAR; GS, NY, NO, SA, UTAH).
`seq` goes up by one whenever any game changes, so a page can ask "anything newer than seq N?" and get a 304-style answer cheaply. `read_feed(sport)` reads it.

MERGE RULE, per game. Use Kalshi when its last successful read is under KALSHI_STALE_S old AND ESPN has not been ahead for AHEAD_READS consecutive ESPN reads
(ahead = ESPN's total points greater than Kalshi's, or ESPN says final while Kalshi does not; one read is not enough, because scores are corrected downward).
Otherwise use ESPN and say so in "source". Every disagreement (ESPN ahead, ESPN behind by more than 3 reads, a stale Kalshi) is printed once per change with
LIVE_FEED disagree. ESPN is read every 5 s; Kalshi every POLL_S per live game, round-robin so the TOTAL
stays under MAX_RPS requests a second. Any 429/5xx doubles the wait (max 60 s, honouring Retry-After); a 403 stops Kalshi use until the process restarts. After 5 errors in a row the source cools down (5 min, then one probe request; each failed probe doubles the wait, max 1 h) and the feed runs from ESPN. Every 429 is logged with its headers.

Nothing here runs unless the caller starts it (scripts/run_live_feed_writer.py) AND SYNDICATE_LIVE_FEED_WRITER=1.
"""
from __future__ import annotations

import collections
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
PATH = {"nfl": "football/nfl", "nba": "basketball/nba", "ncaamb": "basketball/mens-college-basketball",
        "ncaawb": "basketball/womens-college-basketball", "ncaaf": "football/college-football"}
ESPN_QUERY = {"ncaamb": "?groups=50&limit=400", "ncaawb": "?groups=50&limit=400", "ncaaf": "?groups=80&limit=300"}   # without groups ESPN lists only the top 25
MTYPE = {"nfl": "football_game", "nba": "basketball_game", "ncaamb": "basketball_game", "ncaawb": "basketball_game", "ncaaf": "football_game"}
LEAGUE = {"nfl": "NFL", "nba": "NBA", "ncaamb": "NCAAMB", "ncaawb": "NCAAWB", "ncaaf": "NCAAFB"}
COLLEGE = {"ncaamb", "ncaawb", "ncaaf"}      # no team-name table: the ESPN game and the Kalshi game are paired by the game id map's matcher, "certain" only
MAP_SPORT = {"ncaamb": "ncaab", "ncaawb": "wncaab", "ncaaf": "ncaaf"}    # the game id map's own sport names
UA = "syndicate-live-feed"
KALSHI_STALE_S = 20.0
POLL_S = 1.5          # per live game
MAX_RPS = 0.5         # all Kalshi requests together, every sport: ONE batch call covers every live game (up to 100)
ESPN_EVERY_S = 5.0
INTERVAL_RECOVER_S = 300.0   # no 429 for this long: the request interval halves back toward 1/MAX_RPS
MAX_INTERVAL_S = 8.0
HEARTBEAT_S = 5.0       # an unchanged feed is rewritten (same seq, new updated_at) this often, so readers can judge freshness
ESPN_IDLE_S = 60.0     # no game in progress: one scoreboard read a minute
ESPN_COLLEGE_S = 10.0  # a college scoreboard is about 45 KB compressed; read it less often
STOP_AFTER = 5          # consecutive errors of any kind before a source goes into cool-down
COOL_MIN_S = 300.0      # first cool-down; one probe request after it, and the wait doubles each time the probe fails
COOL_MAX_S = 3600.0
AHEAD_READS = 2     # consecutive ESPN reads with ESPN ahead before it replaces Kalshi (10 s)
NEWER_WINS = {"ncaamb"}   # men's college: Kalshi's provider is sometimes slower than ESPN (ESPN first on 18% of changes), so the newer score wins at once (1 read)
LIST_EVERY_S = 300   # a list call costs 10 tokens (x-ratelimit-cost) of the anonymous 600-token bucket the fleet's combo capture also drains


def enabled() -> bool:
    return os.environ.get("SYNDICATE_LIVE_FEED_WRITER", "").strip().lower() in ("1", "true", "on", "yes")


def collections_counter() -> collections.Counter:
    return collections.Counter()


def espn_url(sport: str) -> str:
    return ESPN.format(path=PATH[sport]) + ESPN_QUERY.get(sport, "")


_MAP_MOD: Any = False


def game_id_map_module() -> Any:
    """syndicate.features.shared.game_id_map (PR 492's matcher) once it is on this checkout; else the file named in SYNDICATE_GAME_ID_MAP_MODULE; else None (college stays off)."""
    global _MAP_MOD
    if _MAP_MOD is not False:
        return _MAP_MOD
    mod = None
    try:
        import importlib
        mod = importlib.import_module("syndicate.features.shared.game_id_map")
    except Exception:  # noqa: BLE001
        path = os.environ.get("SYNDICATE_GAME_ID_MAP_MODULE", "").strip()
        if path:
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("game_id_map_ext", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
            except Exception as exc:  # noqa: BLE001
                print(f"LIVE_FEED college_off could not load {path}: {type(exc).__name__}", flush=True)
                mod = None
    if mod is None:
        print("LIVE_FEED college_off no game id map matcher on this checkout (PR 492)", flush=True)
    _MAP_MOD = mod
    return mod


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


def norm_status(raw: Any) -> str:
    """Kalshi/ESPN status words -> scheduled | inprogress | halftime | final."""
    w = str(raw or "").strip().lower()
    if w in ("closed", "completed", "complete", "final", "finished", "post"):
        return "final"
    if w in ("halftime", "half", "end_of_half"):
        return "halftime"
    if w in ("", "scheduled", "created", "not_started", "pre", "pregame"):
        return "scheduled"
    return "inprogress"


def _int(x: Any) -> int | None:
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


def _yards_to_goal(side: str | None, poss: str | None, line: int | None) -> int | None:
    """Ball on `side`'s `line`-yard line (1-50). Yards to the goal the offence is driving at: 100 - line if it is on its own side, else line."""
    if line is None:
        return None
    if line == 50 or not side:
        return line if line == 50 else None
    if not poss:
        return None
    return 100 - line if side == poss else line


def _kalshi_state(sport: str, home: str, away: str, d: Mapping[str, Any], read_at: float, ids: Mapping[str, str] | None = None) -> dict | None:
    """`d` is one entry of /live_data/batch (or a single /live_data response): {"details": {...}} or {"live_data": {"details": {...}}}.
    `ids` maps Kalshi's team uuids (milestone details away_team_id / home_team_id) to abbreviations."""
    det = d.get("details") or (d.get("live_data") or {}).get("details") or {}
    if not det:
        return None
    ids = ids or {}
    clock = det.get("period_remaining_time") or det.get("clock")        # basketball | football
    lp = det.get("last_play")
    if isinstance(lp, dict):
        lp = lp.get("description")
    sit = det.get("situation") or {}
    poss_id = det.get("possession") or sit.get("possession_team_id")
    poss_team = {"home": home, "away": away}.get(poss_id) if poss_id in ("home", "away") else (ids.get(poss_id) if poss_id else None)    # basketball says home/away; football a team uuid
    side = ids.get(sit.get("side_team_id")) if sit.get("side_team_id") else None
    line = _int(sit.get("yardline"))
    status = norm_status(det.get("status"))
    if status != "inprogress":      # a scheduled or finished game carries default or stale down/distance; say null
        poss_team = poss_id = None
        sit = {}
        line = None
    return {"away": away, "home": home, "away_pts": det.get("away_points"), "home_pts": det.get("home_points"), "period": _int(det.get("period") or det.get("quarter")),
            "clock": clock, "clock_s": _seconds(clock), "possession": poss_id, "poss_team": poss_team, "last_play": lp, "status": status,
            "down": _int(sit.get("down")), "distance": _int(sit.get("yfd")), "yards_to_goal": _yards_to_goal(side, poss_team, line),
            "period_type": det.get("period_type"), "timeout": det.get("last_event_is_timeout"), "clock_as_of": det.get("last_event_created_ts") or det.get("last_updated_ts"),
            "source": "kalshi", "provider_ts": det.get("score_last_updated_ts") or det.get("last_updated_ts"), "read_at": read_at}


def _espn_states(sport: str, payload: Mapping[str, Any], read_at: float) -> dict[str, dict]:
    out = {}
    for e in payload.get("events", []) or []:
        try:
            comp = e["competitions"][0]
            c = {x["homeAway"]: x for x in comp["competitors"]}
            ab = (lambda x: str(x or "").strip().upper() or None) if sport in COLLEGE else (lambda x: _abbr(sport, x))
            home, away = ab(c["home"]["team"]["abbreviation"]), ab(c["away"]["team"]["abbreviation"])
            st = e["status"]
            state = st["type"]["state"]
            if not home or not away:
                continue
            sit = comp.get("situation") or {}
            lp = sit.get("lastPlay")
            poss_id = str(sit.get("possession") or "") or None
            poss_team = {str(c["home"].get("id")): home, str(c["away"].get("id")): away}.get(poss_id) if poss_id else None
            m = re.search(r"\bat ([A-Z]{2,5}) (\d+)\b", str(sit.get("downDistanceText") or sit.get("shortDownDistanceText") or ""))
            ytg = _yards_to_goal(ab(m.group(1)), poss_team, int(m.group(2))) if m else None
            name = str(st["type"].get("name") or "")
            out[f"{away}@{home}"] = {"away": away, "home": home, "away_pts": int(c["away"]["score"] or 0), "home_pts": int(c["home"]["score"] or 0),
                                     "period": _int(st.get("period")), "clock": st.get("displayClock"), "clock_s": _seconds(st.get("displayClock")),
                                     "possession": poss_id, "poss_team": poss_team, "last_play": lp.get("text") if isinstance(lp, dict) else None,
                                     "status": "halftime" if name == "STATUS_HALFTIME" else norm_status(state), "down": (_int(sit.get("down")) or None) if state == "in" else None,
                                     "distance": _int(sit.get("distance")) if state == "in" else None, "yards_to_goal": ytg if state == "in" else None,
                                     "period_type": None, "timeout": None, "clock_as_of": None, "espn_id": str(e.get("id") or ""),
                                     "source": "espn", "provider_ts": None, "read_at": read_at}
        except Exception:  # noqa: BLE001
            continue
    return out


def espn_spine(sport: str, payload: Mapping[str, Any], mod: Any) -> list[dict]:
    """ESPN scoreboard events in the game id map's own shape (see its espn_games), plus our abbreviations."""
    out = []
    for e in payload.get("events", []) or []:
        try:
            comp = (e.get("competitions") or [{}])[0]
            cs = {c.get("homeAway"): c.get("team", {}) for c in comp.get("competitors", [])}
            if "home" not in cs or "away" not in cs:
                continue
            out.append({"sport": MAP_SPORT[sport], "league": MAP_SPORT[sport], "espn_id": str(e.get("id")), "start": mod.parse_ts(e.get("date")),
                        "home": cs["home"].get("displayName", ""), "away": cs["away"].get("displayName", ""), "home_obj": cs["home"], "away_obj": cs["away"],
                        "status": ((e.get("status") or {}).get("type") or {}).get("name", ""),
                        "home_abbr": str(cs["home"].get("abbreviation") or "").upper(), "away_abbr": str(cs["away"].get("abbreviation") or "").upper()})
        except Exception:  # noqa: BLE001
            continue
    return out


def merge(kalshi: Mapping[str, Any] | None, espn: Mapping[str, Any] | None, now: float, ahead_reads: int = AHEAD_READS, need: int = AHEAD_READS) -> dict | None:
    """The merge rule for ONE game (see the module docstring). `ahead_reads` = consecutive ESPN reads in which ESPN was ahead of Kalshi."""
    if kalshi and now - float(kalshi.get("read_at") or 0) > KALSHI_STALE_S:
        kalshi = None
    if kalshi and espn and ahead_reads >= need:
        return espn
    return kalshi or espn


def espn_ahead(kalshi: Mapping[str, Any] | None, espn: Mapping[str, Any] | None) -> bool:
    if not kalshi or not espn:
        return False
    k_tot = (kalshi.get("away_pts") or 0) + (kalshi.get("home_pts") or 0)
    e_tot = (espn.get("away_pts") or 0) + (espn.get("home_pts") or 0)
    return e_tot > k_tot or (espn.get("status") == "final" and kalshi.get("status") != "final")


def write_feed(sport: str, root: Path, games: Mapping[str, Any], prev: Mapping[str, Any] | None) -> dict | None:
    """Atomic replace; returns the new document or None when nothing changed (no write)."""
    def core(g):  # what counts as a change
        return {k: v for k, v in g.items() if k not in ("read_at",)}
    prev_games = (prev or {}).get("games") or {}
    changed = {k: core(v) for k, v in games.items()} != {k: core(v) for k, v in prev_games.items()}
    now = time.time()
    if not changed and (not prev or now - float(prev.get("updated_at") or 0) < HEARTBEAT_S):
        return None
    # unchanged but HEARTBEAT_S old: rewrite with the same seq so a page can tell "nothing happened" from "the writer is dead"
    doc = {"updated_at": now, "seq": int((prev or {}).get("seq") or 0) + (1 if changed else 0), "games": dict(games)}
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


class KalshiShared:
    """Every Kalshi request of every sport goes through here, so the whole process stays under MAX_RPS and one error policy applies.

    A game list costs 10 tokens (x-ratelimit-cost) of the unsigned 600-token bucket; live data for up to 100 games is ONE batch request. Successful
    responses carry no x-ratelimit headers, so the only signal of a shortage is a 429. Never signs: it cannot touch the signed Read bucket or the Write bucket."""

    def __init__(self, http: Http, clock: Callable[[], float]):
        self.http, self.clock = http, clock
        self.want: dict[str, set] = {}               # sport -> live milestone ids
        self.list_cache: dict[str, tuple[float, list]] = {}
        self.interval = 1.0 / MAX_RPS                  # seconds between Kalshi requests; doubles (max 8 s) on every 429 and halves back after 5 clean minutes
        self.last_429 = 0.0
        self.need_list: dict[str, bool] = {}         # sport -> its game list is due (a list call goes before a batch poll, or a busy sport starves the others)
        self.results: dict[str, tuple[float, dict]] = {}   # milestone id -> (read_at, entry)
        self.next_call = 0.0
        self.wait_until = 0.0
        self.backoff = 0.0
        self.errors = 0
        self.cool = 0.0
        self.probing = False
        self.blocked = False

    def ready(self, now: float) -> bool:
        return not self.blocked and now >= self.wait_until and now >= self.next_call

    def run(self, now: float, fn: Callable[[], Any]) -> bool:
        if not self.ready(now):
            return False
        if self.interval > 1.0 / MAX_RPS and now - self.last_429 > INTERVAL_RECOVER_S:
            self.interval = max(1.0 / MAX_RPS, self.interval / 2)
            self.last_429 = now
        self.next_call = now + self.interval
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            self._bad(exc)
            return False
        self.errors, self.cool, self.probing, self.backoff = 0, 0.0, False, 0.0
        return True

    def poll(self, now: float) -> None:
        ids = sorted(set().union(*self.want.values()) if self.want else set())[:100]
        if not ids or not self.ready(now) or any(self.need_list.values()):
            return

        def go():
            d = self.http.get(f"{KALSHI}/live_data/batch?" + "&".join(f"milestone_ids={i}" for i in ids))
            for e in d.get("live_datas", []) or []:
                if e.get("milestone_id"):
                    self.results[e["milestone_id"]] = (now, e)
        self.run(now, go)

    def _bad(self, exc: Exception) -> None:
        self.errors += 1
        code = exc.code if isinstance(exc, urllib.error.HTTPError) else None
        if code == 429:   # keep the evidence: status and every header
            self.interval = min(MAX_INTERVAL_S, self.interval * 2)
            self.last_429 = self.clock()
            print(f"LIVE_FEED kalshi_429 t={self.clock():.0f} headers={dict(exc.headers or {})}", flush=True)
        if code == 403:
            self.blocked = True
            print("LIVE_FEED kalshi_blocked http=403", flush=True)
            return
        if self.errors >= STOP_AFTER or self.probing:
            self.cool = COOL_MIN_S if not self.cool else min(COOL_MAX_S, self.cool * 2)
            self.wait_until = self.clock() + self.cool
            self.probing, self.errors = True, 0
            print(f"LIVE_FEED kalshi_cooldown wait={self.cool:.0f}s last={type(exc).__name__} {code or ''}", flush=True)
            return
        if code == 429 or (code or 0) >= 500:
            try:
                ra = float(exc.headers.get("Retry-After")) if exc.headers and exc.headers.get("Retry-After") else 0.0
            except Exception:  # noqa: BLE001
                ra = 0.0
            self.backoff = min(60.0, max(ra, self.backoff * 2 or 2.0))
            print(f"LIVE_FEED kalshi_backoff http={code} wait={self.backoff}s", flush=True)
        else:
            self.backoff = min(60.0, self.backoff * 2 or 2.0)
        self.wait_until = self.clock() + self.backoff


class Writer:
    """One sport's loop state. `step(now)` makes no more than the shared Kalshi gate allows and returns whether it wrote."""

    def __init__(self, sport: str, root: Path, http: Http | None = None, clock: Callable[[], float] = time.time, shared: KalshiShared | None = None, record: Path | None = None):
        self.sport, self.root, self.http, self.clock = sport, root, http or Http(), clock
        self.record = record          # optional: append what was fetched and what was written (one row per change) to this jsonl file, so a test needs no second poller
        self._rec_last: dict[tuple, Any] = {}
        self.shared = shared or KalshiShared(self.http, clock)
        self.milestones: dict[str, tuple[str, str, str]] = {}    # milestone id -> (away, home, status)
        self.team_ids: dict[str, dict] = {}                      # milestone id -> {kalshi team uuid: abbreviation}
        self.kalshi: dict[str, dict] = {}
        self.espn: dict[str, dict] = {}
        self.doc: dict | None = read_feed(sport, root)
        self.next_list = 0.0
        self.next_espn = 0.0
        self.espn_errors = 0
        self.espn_cool = 0.0
        self.ahead: dict[str, int] = {}
        self.seen_disagree: dict[str, tuple] = {}
        self.spine: list[dict] = []        # college: this sport's ESPN scoreboard games, for the matcher

    def _rec(self, src: str, key: str, g: Mapping[str, Any], now: float, always: bool = False) -> None:
        if not self.record:
            return
        sig = (g.get("away_pts"), g.get("home_pts"), g.get("period"), g.get("clock"), g.get("status"), g.get("source"), g.get("down"), g.get("distance"), g.get("poss_team"))
        if not always and self._rec_last.get((src, key)) == sig:
            return
        self._rec_last[(src, key)] = sig
        try:
            with open(self.record, "a") as f:
                f.write(json.dumps({"t": now, "src": src, "sport": self.sport, "game": key, "score": f"{g.get('away_pts')}-{g.get('home_pts')}", "q": g.get("period"),
                                    "clock": g.get("clock"), "status": g.get("status"), "source": g.get("source"), "provider_ts": g.get("provider_ts"),
                                    "poss_team": g.get("poss_team"), "down": g.get("down"), "distance": g.get("distance"), "yards_to_goal": g.get("yards_to_goal"),
                                    "clock_s": g.get("clock_s"), "last_play": (str(g.get("last_play") or ""))[:60]}) + "\n")
        except OSError:
            pass

    @property
    def kalshi_blocked(self) -> bool:
        return self.shared.blocked

    @property
    def cool(self) -> float:
        return self.shared.cool

    @property
    def probing(self) -> bool:
        return self.shared.probing

    def _kalshi_games(self, now: float) -> list[dict]:
        """Kalshi's game milestones of this sport's type (games that started within the last 7 h or are still to come), cached 30 s across sports that share a type."""
        typ = MTYPE[self.sport]
        hit = self.shared.list_cache.get(typ)
        if hit and now - hit[0] < 30:
            return hit[1]
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 7 * 3600))
        rows, cursor = [], ""
        for _ in range(6):     # follow the cursor, the API caps a page at 200
            d = self.http.get(f"{KALSHI}/milestones?limit=200&type={typ}&minimum_start_date={start}" + (f"&cursor={cursor}" if cursor else ""))
            rows += d.get("milestones", []) or []
            cursor = d.get("cursor") or ""
            if not cursor or len(d.get("milestones") or []) < 200:
                break
        self.shared.list_cache[typ] = (now, rows)
        return rows

    def _refresh_list(self, now: float) -> None:
        rows = [m for m in self._kalshi_games(now) if (m.get("details") or {}).get("league") == LEAGUE[self.sport]]
        found, ids = {}, {}
        if self.sport in COLLEGE:
            found, ids = self._match_college(rows)
        else:
            for m in rows:
                det = m.get("details") or {}
                away, home = _title_teams(m.get("title", ""), self.sport)
                if away and home:
                    found[m["id"]] = (away, home, str(det.get("status") or ""))
                    ids[m["id"]] = {det.get("away_team_id"): away, det.get("home_team_id"): home}
        self.milestones = found
        self.team_ids = ids

    def _match_college(self, rows: list[dict]) -> tuple[dict, dict]:
        """Pair each Kalshi college game with an ESPN scoreboard game using the game id map's matcher; keep ONLY verdict 'certain'. Logs found and missed."""
        mod = game_id_map_module()
        if mod is None or not self.spine:
            return {}, {}
        items = []
        for m in rows:
            title, det = m.get("title") or "", m.get("details") or {}
            if " at " not in title and " vs " not in title:
                continue
            sep = " at " if " at " in title else " vs "
            a, h = title.split(sep, 1)
            if sep == " vs ":
                h, a = a, h
            items.append({"sport": MAP_SPORT[self.sport], "league": det.get("league") or "", "home": h.strip(), "away": a.strip(), "start": mod.parse_ts(m.get("start_date")),
                          "id": m["id"], "ticker": det.get("main_game_event_ticker") or "", "status": det.get("status") or "", "m": m})
        left, out = mod.attach(self.spine, items)
        found, ids, verdicts = {}, {}, collections_counter()
        for i, mt in out.items():
            verdicts[mt["verdict"]] += 1
            if mt["verdict"] != "certain":
                continue
            it, g = mt["item"], self.spine[i]
            det = it["m"].get("details") or {}
            away, home = g["away_abbr"], g["home_abbr"]
            if away and home:
                found[it["id"]] = (away, home, str(det.get("status") or ""))
                ids[it["id"]] = {det.get("away_team_id"): away, det.get("home_team_id"): home}
        live = lambda it: str(it["status"]).lower() in ("inprogress", "in_progress", "live")      # noqa: E731
        print(f"LIVE_FEED college_match sport={self.sport} kalshi_games={len(items)} matched_certain={sum(verdicts[k] for k in ('certain',))} "
              f"not_certain={sum(v for k, v in verdicts.items() if k != 'certain')} unmatched={len(left)} live_unmatched={[x['away'] + ' at ' + x['home'] for x in left if live(x)][:12]} "
              f"live_not_certain={[(mt['item']['away'] + ' at ' + mt['item']['home'], mt['verdict']) for mt in out.values() if mt['verdict'] != 'certain' and live(mt['item'])][:12]}", flush=True)
        return found, ids

    def live_ids(self) -> list[str]:
        out = []
        for i, (_, _, st) in self.milestones.items():
            if st in ("scheduled", "created", "not_started", "closed", "completed", "final", ""):
                continue
            got = self.shared.results.get(i)
            if got and norm_status((got[1].get("details") or {}).get("status")) == "final":     # the milestone's own status lags; live data says it ended
                continue
            out.append(i)
        return out

    def step(self, now: float | None = None) -> bool:
        now = self.clock() if now is None else now
        wrote = False
        sh = self.shared
        sh.want[self.sport] = set(self.live_ids())
        listable = self.sport not in COLLEGE or (bool(self.spine) and game_id_map_module() is not None)     # a college list needs the ESPN spine first
        sh.need_list[self.sport] = listable and now >= self.next_list
        if not listable:
            pass
        elif now >= self.next_list:
            if sh.run(now, lambda: self._refresh_list(now)):
                self.next_list = now + LIST_EVERY_S
        else:
            sh.poll(now)                         # one batch call for every sport's live games, at most every 1/MAX_RPS s
        for mid, (away, home, _) in self.milestones.items():
            got = sh.results.get(mid)
            if got:
                st = _kalshi_state(self.sport, home, away, got[1], got[0], self.team_ids.get(mid))
                if st:
                    self.kalshi[f"{away}@{home}"] = st
                    self._rec("kalshi", f"{away}@{home}", st, got[0])
        if now >= self.next_espn:
            try:
                payload = self.http.get(espn_url(self.sport))
                self.espn = _espn_states(self.sport, payload, now)
                if self.sport in COLLEGE and game_id_map_module() is not None:
                    self.spine = espn_spine(self.sport, payload, game_id_map_module())
                for key, e in self.espn.items():
                    if e["status"] in ("inprogress", "halftime") or self._rec_last.get(("espn", key), (None,) * 5)[4] in ("inprogress", "halftime"):
                        self._rec("espn", key, e, now, always=True)     # every raw scoreboard read of a live game, with its fetch time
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
            busy = bool(sh.want.get(self.sport)) or any(e["status"] == "inprogress" for e in self.espn.values())
            self.next_espn = now + (self.espn_cool or ((ESPN_COLLEGE_S if self.sport in COLLEGE else ESPN_EVERY_S) if busy else ESPN_IDLE_S) * (2 ** min(self.espn_errors, 4)))
        games = {}
        for key in set(self.kalshi) | set(self.espn):
            g = merge(self.kalshi.get(key), self.espn.get(key), now, self.ahead.get(key, 0), 1 if self.sport in NEWER_WINS else AHEAD_READS)
            if g and g.get("status") not in ("scheduled", "created", "not_started", "", None):
                games[key] = g
        doc = write_feed(self.sport, self.root, games, self.doc)
        if doc:
            self.doc, wrote = doc, True
            for key, g in games.items():
                self._rec("feed", key, g, now)
        return wrote


def deadman(root: Path, now: float | None = None, max_age_s: float = 60.0) -> list[dict]:
    """Findings for a monitor (empty = healthy). Read-only: the writer's heartbeat file and the feed files, no network.

    - writer_dead (fail): no heartbeat file, or it is older than max_age_s. The writer rewrites it every 10 s; a killed supervisor leaves it stale too.
    - feed_stale (warn): the heartbeat is fresh but a feed file with a game in progress has not been rewritten for 3 heartbeat intervals (the writer rewrites an unchanged feed every HEARTBEAT_S).
    - kalshi_cooldown (warn): the writer is up but Kalshi is in cool-down (the feed is on ESPN)."""
    now = time.time() if now is None else now
    out: list[dict] = []
    hb_path = root / "live" / "writer_heartbeat.json"
    try:
        hb = json.loads(hb_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return [{"finding": "writer_dead", "severity": "fail", "message": f"no live feed writer heartbeat at {hb_path}"}]
    age = now - float(hb.get("at") or 0)
    if age > max_age_s:
        return [{"finding": "writer_dead", "severity": "fail", "message": f"live feed writer heartbeat is {age:.0f}s old (pid {hb.get('pid')}, started {hb.get('started_at')})"}]
    if float(hb.get("kalshi_cooldown_s") or 0) > 0:
        out.append({"finding": "kalshi_cooldown", "severity": "warn", "message": f"Kalshi is in a {hb['kalshi_cooldown_s']:.0f}s cool-down; the live feed is running from ESPN"})
    for sport in hb.get("sports") or []:
        doc = read_feed(sport, root)
        if not doc:
            continue
        live = [k for k, g in (doc.get("games") or {}).items() if g.get("status") in ("inprogress", "halftime")]
        if live and now - float(doc.get("updated_at") or 0) > 3 * HEARTBEAT_S + 10:
            out.append({"finding": f"feed_stale:{sport}", "severity": "warn", "message": f"{sport} feed has {len(live)} game(s) in progress but was last written {now - float(doc.get('updated_at') or 0):.0f}s ago"})
    return out
