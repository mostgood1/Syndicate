"""Record live NBA data for the live-note test (read-only; nothing is written to the fleet or to any venue; no odds credits are used).

Every INTERVAL seconds (default 15) while any game is on:
  state   per live game: period, clock, score, status, and for every player minutes so far, personal fouls, ESPN's `active` flag and the starter flag
          (the five on the floor are rebuilt offline from the starters plus the substitution plays, see `plays`).
  plays   every NEW play of the game (substitutions, fouls with player, timeouts, ejections, injury exits ...) with `recv` = the time we received it and
          `wallclock` = ESPN's own time for the play; `delay_s` = recv minus the newest wallclock (feed delay), or "unmeasured" when a play has no wallclock.
  quotes  every CHANGED card of the fleet's in-play grid (read-only ssh cat): player props (player, stat, line, side, price, book, book_age_seconds, quote_seen_age_seconds,
          books_quoting, fair probability) and game total / spread / moneyline, with `captured` (our time) and `book_time` = captured minus book_age_seconds. The grid is
          the app's own feed: it updates more slowly than 15 s (its age field says by how much), so quotes are recorded at the app's real pace.
  freeze  once per game, at the first poll within 10 minutes of tip (or at start if later): the cheat sheet's prop rows for the game (pregame lines), ESPN's injury list,
          and the last-10 average minutes of the players (from stored box scores; there is no expected-minutes feed).
  final   once per game when it ends: the final box score.
Not available from free feeds: the book's own timestamp beyond the grid's age field, quotes from books the app does not receive, and an exact five-on-the-floor feed.

Usage: python record_live_nba.py OUT_DIR [interval_seconds] [stop_utc_iso]
       python record_live_nba.py OUT_DIR --replay ESPN_EVENT_ID     (replays a stored finished game through the same code, for testing)
"""
import glob, gzip, hashlib, json, os, subprocess, sys, time, urllib.request
from datetime import datetime, timedelta, timezone

DATA = "/home/mostgood/syndicate-prod/data"
GRID = DATA + "/nba_source/data/book_grid/book_grid_inplay_{d}.json"
SHEET = DATA + "/cheatsheets/nba/{d}.json"
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event="
BOXDIR = os.path.expanduser("~/espn_nba_box")


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-client/1.0"}), timeout=30))


def now():
    return datetime.now(timezone.utc)


def ssh_cat(path, timeout=60):
    r = subprocess.run(["ssh", "syndicate-ro", f"cat {path}"], capture_output=True, text=True, timeout=timeout)
    return r.stdout if r.returncode == 0 and len(r.stdout) > 100 else None


def player_rows(summary):
    out = []
    for team in (summary.get("boxscore") or {}).get("players") or []:
        keys = (team.get("statistics") or [{}])[0].get("keys") or []
        for a in (team.get("statistics") or [{}])[0].get("athletes") or []:
            st = dict(zip(keys, a.get("stats") or []))
            out.append({"team": (team.get("team") or {}).get("abbreviation"), "id": a["athlete"]["id"], "name": a["athlete"]["displayName"], "starter": bool(a.get("starter")),
                        "active": bool(a.get("active")), "dnp": bool(a.get("didNotPlay")), "min": st.get("minutes"), "pf": st.get("fouls"), "pts": st.get("points"), "ejected": bool(a.get("ejected"))})
    return out


def last10_minutes(ids_names):
    """Last-10 average minutes per player name from stored box scores (the newest 40 files)."""
    import csv
    files = sorted(glob.glob(BOXDIR + "/box_*.csv"))[-40:]
    hist = {}
    for f in files:
        for r in csv.DictReader(open(f)):
            try:
                if r.get("dnp") in ("0", "0.0", 0) and float(r["min"]) > 0:
                    hist.setdefault(r["player_name"], []).append(float(r["min"]))
            except (KeyError, ValueError):
                pass
    return {n: round(sum(v[-10:]) / len(v[-10:]), 1) for n, v in hist.items() if n in ids_names}


def game_sec(period, clock):
    """Game seconds elapsed from ESPN's period and displayClock (time left in the period)."""
    try:
        c = str(clock)
        left = float(c) if ":" not in c else int(c.split(":")[0]) * 60 + float(c.split(":")[1])
    except (ValueError, AttributeError):
        return None
    return (period - 1) * 720 + (720 - left) if period <= 4 else 2880 + (period - 5) * 300 + (300 - left)


class Derived:
    """Fouls, minutes and the five on the floor rebuilt from the plays (starters from the box, then substitutions), so a note is gradable
    even when ESPN's own box lags or has no live minutes/fouls."""
    NOT_PERSONAL = ("Technical Foul", "Double Technical Foul", "Free Throw - Technical")

    def __init__(self, starters):  # {team_id: [player ids]}
        self.on = {t: set(ids) for t, ids in starters.items()}
        self.since = {i: 0.0 for ids in starters.values() for i in ids}
        self.secs: dict[str, float] = {}
        self.pf: dict[str, int] = {}
        self.t = 0.0
        self.applied: set[str] = set()

    def apply(self, play):
        if play.get("id") in self.applied:
            return
        self.applied.add(play.get("id"))
        t = game_sec((play.get("period") or {}).get("number") or 1, (play.get("clock") or {}).get("displayValue"))
        if t is None:
            return
        self.t = max(self.t, t)
        ty = (play.get("type") or {}).get("text") or ""
        ids = [(x.get("athlete") or {}).get("id") for x in play.get("participants") or []]
        team = (play.get("team") or {}).get("id")
        if ty == "Substitution" and len(ids) >= 2 and ids[0] and ids[1]:
            enter, leave = ids[0], ids[1]
            if leave in self.since:
                self.secs[leave] = self.secs.get(leave, 0.0) + max(0.0, t - self.since.pop(leave))
            self.since[enter] = t
            if team in self.on:
                self.on[team].discard(leave); self.on[team].add(enter)
        elif "Foul" in ty and ty not in self.NOT_PERSONAL and ids and ids[0]:
            self.pf[ids[0]] = self.pf.get(ids[0], 0) + 1

    def minutes(self, pid, t=None):
        t = self.t if t is None else t
        return round((self.secs.get(pid, 0.0) + (max(0.0, t - self.since[pid]) if pid in self.since else 0.0)) / 60, 2)


class Recorder:
    def __init__(self, out, fetch_sb=None, fetch_sum=None, fetch_grid=None, fetch_sheet=None):
        self.out = out
        self.fetch_sb = fetch_sb or (lambda: get(SB))
        self.fetch_sum = fetch_sum or (lambda eid: get(SUM + eid))
        self.fetch_grid = fetch_grid or self._grid
        self.fetch_sheet = fetch_sheet or self._sheet
        self.seen_plays: dict[str, set] = {}
        self.seen_cards: dict[str, str] = {}
        self.frozen: set[str] = set()
        self.finished: set[str] = set()
        self.derived: dict[str, Derived] = {}
        self.grid_mtime: dict[str, int] = {}
        self.grid_cache: dict[str, dict] = {}
        self.grid_cost: list[float] = []
        self.interval_mult = 1.0
        self.resume()

    def _grid(self):
        """Read the in-play grid only when its modified time changed (one cheap `stat` per poll, then one `cat`). Cost of each read is kept in grid_cost."""
        grids = {}
        for d in {(now() + timedelta(days=k)).strftime("%Y-%m-%d") for k in (-1, 0)}:
            path = GRID.format(d=d)
            r = subprocess.run(["ssh", "syndicate-ro", f"stat -c %Y {path}"], capture_output=True, text=True, timeout=20)
            mt = r.stdout.strip() if r.returncode == 0 else None
            if mt is None:
                continue
            if self.grid_mtime.get(d) != mt:
                t0 = time.time(); t = ssh_cat(path)
                if t:
                    self.grid_cache[d] = json.loads(t); self.grid_mtime[d] = mt; self.grid_cost.append(round(time.time() - t0, 2))
                    self.write({"k": "grid_read", "date": d, "bytes": len(t), "seconds": self.grid_cost[-1], "mtime": mt})
                    grids[d] = self.grid_cache[d]
        return grids  # only grids that CHANGED; unchanged ones were already recorded

    def health(self):
        """The app's own health check (same machine). If it slows, back off by itself: double the poll interval up to 8x; recover when it is quick again."""
        try:
            t0 = time.time(); urllib.request.urlopen("http://127.0.0.1:10000/healthz", timeout=5).read(); dt = time.time() - t0
        except Exception:
            dt = None
        if dt is None or dt > 1.0:
            self.interval_mult = min(8.0, self.interval_mult * 2)
        else:
            self.interval_mult = max(1.0, self.interval_mult / 2)
        return dt

    def _sheet(self):
        t = ssh_cat(SHEET.format(d=(now() - timedelta(hours=6)).strftime("%Y-%m-%d")), 90)
        return json.loads(t) if t else None

    def resume(self):
        """After a restart: continue the same day file, rebuild what was already seen from it, and write a marker with the gap."""
        last = None
        for day in sorted({(now() + timedelta(days=k)).strftime("%Y-%m-%d") for k in (-1, 0)}):
            f = f"{self.out}/live_nba_{day}.jsonl.gz"
            if not os.path.exists(f):
                continue
            try:
                for line in gzip.open(f, "rt"):
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    last = r.get("recv", last); g = r.get("game")
                    if r.get("k") == "plays":
                        self.seen_plays.setdefault(g, set()).update(p["id"] for p in r["plays"])
                    elif r.get("k") == "freeze":
                        self.frozen.add(g)
                    elif r.get("k") == "final":
                        self.finished.add(g)
            except (OSError, EOFError):
                pass  # a half-written last gzip member from a kill: keep what was read
        if last:
            self.write({"k": "resume", "last_recv_before_restart": last, "gap_s": round((now() - datetime.fromisoformat(last)).total_seconds(), 1),
                        "games_with_plays": sorted(self.seen_plays), "note": "derived minutes/fouls for games already under way restart from the plays recorded so far"})

    def write(self, rec):
        rec["recv"] = now().isoformat()
        with gzip.open(f"{self.out}/live_nba_{rec['recv'][:10]}.jsonl.gz", "ab") as f:
            f.write((json.dumps(rec, separators=(",", ":")) + "\n").encode())

    def poll(self):
        if self.fetch_grid == self._grid:
            self.health()
        try:
            sb = self.fetch_sb()
        except Exception as exc:
            self.write({"k": "error", "where": "scoreboard", "msg": f"{type(exc).__name__}: {exc}"[:160]}); return
        live = []
        for e in sb.get("events", []):
            st = e["status"]["type"]["state"]
            tip = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            eid = e["id"]
            if st == "pre" and eid not in self.frozen and (tip - now()) <= timedelta(minutes=10):
                self.freeze(e)
            if st == "in":
                if eid not in self.frozen:
                    self.freeze(e)
                live.append(e)
            elif st == "post" and eid in self.seen_plays and eid not in self.finished:
                self.final(e)
        for e in live:
            try:
                self.state_and_plays(e)
            except Exception as exc:
                self.write({"k": "error", "where": "game " + e["id"], "msg": f"{type(exc).__name__}: {exc}"[:160]})
        if live or self.seen_plays.keys() - self.finished:
            try:
                self.quotes(live)
            except Exception as exc:
                self.write({"k": "error", "where": "quotes", "msg": f"{type(exc).__name__}: {exc}"[:160]})
        return len(live)

    def state_and_plays(self, e):
        eid = e["id"]; s = self.fetch_sum(eid)
        comp = e["competitions"][0]; recv = now()
        rows = player_rows(s)
        tid = {t["team"]["abbreviation"]: t["team"]["id"] for t in (s.get("boxscore") or {}).get("players") or []}
        if eid not in self.derived:  # rebuild from ALL plays so far (also after a restart)
            starters = {}
            for r in rows:
                if r["starter"]:
                    starters.setdefault(tid.get(r["team"]), []).append(r["id"])
            self.derived[eid] = Derived(starters)
            for p in s.get("plays") or []:
                self.derived[eid].apply(p)
        dv = self.derived[eid]
        seen = self.seen_plays.setdefault(eid, set()); new = []
        for p in s.get("plays") or []:
            dv.apply(p)
            if p["id"] not in seen:
                seen.add(p["id"])
                new.append({"id": p["id"], "type": (p.get("type") or {}).get("text"), "text": p.get("text"), "period": (p.get("period") or {}).get("number"),
                            "clock": (p.get("clock") or {}).get("displayValue"), "team": (p.get("team") or {}).get("id"), "wallclock": p.get("wallclock"),
                            "athletes": [(x.get("athlete") or {}).get("id") for x in p.get("participants") or []], "score": [p.get("awayScore"), p.get("homeScore")]})
        t_now = game_sec(e["status"]["period"], e["status"]["displayClock"])
        for r in rows:
            r["d_min"] = dv.minutes(r["id"], t_now); r["d_pf"] = dv.pf.get(r["id"], 0); r["d_on"] = r["id"] in dv.since
        self.write({"k": "state", "game": eid, "name": e["shortName"], "period": e["status"]["period"], "clock": e["status"]["displayClock"], "game_sec": t_now,
                    "score": {c["homeAway"]: c["score"] for c in comp["competitors"]}, "players": rows,
                    "on_floor": {t: sorted(v) for t, v in dv.on.items()}})
        if new:
            wcs = [datetime.fromisoformat(p["wallclock"].replace("Z", "+00:00")) for p in new if p.get("wallclock")]
            delay = round((recv - max(wcs)).total_seconds(), 1) if wcs else "unmeasured"
            self.write({"k": "plays", "game": eid, "delay_s": delay, "plays": new})

    def quotes(self, live):
        grids = self.fetch_grid(); captured = now(); changed = []
        for d, g in (grids or {}).items():
            gen = g.get("grid_generated_at")
            for c in g.get("cards") or []:
                q = c.get("quote") or {}
                row = {"date": d, "event": c.get("event_id"), "kind": c.get("kind"), "market": c.get("market"), "segment": c.get("segment"), "player": c.get("player_name"),
                       "side": c.get("side"), "line": c.get("line"), "odds": c.get("odds"), "home": c.get("home_team"), "away": c.get("away_team"),
                       "book": q.get("bookmaker"), "book_age_s": q.get("book_age_seconds"), "seen_age_s": q.get("quote_seen_age_seconds"),
                       "books_quoting": q.get("books_quoting"), "fair": q.get("fair_probability"), "book_prices": q.get("book_prices")}
                book_time = (captured - timedelta(seconds=float(row["book_age_s"]))).isoformat() if isinstance(row["book_age_s"], (int, float)) else "unmeasured"
                sig = hashlib.sha1(json.dumps([row[k] for k in ("event", "market", "segment", "player", "side", "line", "odds", "book")] + [book_time[:16]]).encode()).hexdigest()[:16]
                key = sig[:0] + "|".join(str(row[k]) for k in ("event", "market", "segment", "player", "side", "book"))
                if self.seen_cards.get(key) != sig:
                    self.seen_cards[key] = sig; row["book_time"] = book_time; changed.append(row)
            self.write({"k": "grid_meta", "date": d, "grid_generated_at": gen, "written_at": g.get("written_at"), "max_price_age_seconds": g.get("max_price_age_seconds")}) if changed else None
        if changed:
            self.write({"k": "quotes", "captured": captured.isoformat(), "n": len(changed), "cards": changed})

    def freeze(self, e):
        eid = e["id"]; self.frozen.add(eid)
        s = self.fetch_sum(eid); rows = player_rows(s)
        sheet = None
        try:
            doc = self.fetch_sheet()
            teams = {c["team"]["displayName"] for c in e["competitions"][0]["competitors"]}
            keep = ("player", "team", "team_name", "market", "line", "side", "books_quoting", "book_prices", "injury", "commence_time")
            props = [{k: r.get(k) for k in keep} for r in (doc or {}).get("rows", []) if isinstance(r, dict) and r.get("team_name") in teams]
            sheet = {"generated_at": (doc or {}).get("generated_at"), "rows": props[:600]}
        except Exception as exc:
            sheet = {"error": f"{type(exc).__name__}: {exc}"[:120]}
        self.write({"k": "freeze", "game": eid, "name": e["shortName"], "tip": e["date"], "injuries": s.get("injuries"), "players": rows,
                    "last10_min": last10_minutes({r["name"] for r in rows}), "pregame_sheet": sheet,
                    "note": "expected minutes = last-10 average (no expected-minutes feed); pregame lines = cheat sheet at this time"})

    def final(self, e):
        eid = e["id"]; self.finished.add(eid)
        self.write({"k": "final", "game": eid, "name": e["shortName"], "players": player_rows(self.fetch_sum(eid)),
                    "score": {c["homeAway"]: c["score"] for c in e["competitions"][0]["competitors"]}})


def replay(out, event_id):
    """Replay a finished game through the same code: reveal plays in 60-second steps of their own wallclock, with the final box. Tests plumbing only."""
    full = get(SUM + event_id)
    plays = [p for p in full.get("plays") or [] if p.get("wallclock")]
    t0 = datetime.fromisoformat(plays[0]["wallclock"].replace("Z", "+00:00")); t1 = datetime.fromisoformat(plays[-1]["wallclock"].replace("Z", "+00:00"))
    cur = {"t": t0}
    def sb():
        shown = [p for p in plays if datetime.fromisoformat(p["wallclock"].replace("Z", "+00:00")) <= cur["t"]]
        last = shown[-1] if shown else plays[0]
        state = "post" if cur["t"] >= t1 else "in"
        hdr = full["header"]["competitions"][0]
        comp = [{"homeAway": c["homeAway"], "score": str(last["homeScore"] if c["homeAway"] == "home" else last["awayScore"]), "team": {"displayName": c["team"]["displayName"]}} for c in hdr["competitors"]]
        return {"events": [{"id": event_id, "shortName": "REPLAY", "date": plays[0]["wallclock"], "status": {"type": {"state": state}, "period": last["period"]["number"], "displayClock": last["clock"]["displayValue"]},
                            "competitions": [{"competitors": comp}]}]}
    def sm(_):
        shown = [p for p in plays if datetime.fromisoformat(p["wallclock"].replace("Z", "+00:00")) <= cur["t"]]
        return dict(full, plays=shown)
    rec = Recorder(out, fetch_sb=sb, fetch_sum=sm, fetch_grid=lambda: {}, fetch_sheet=lambda: None)
    n = 0
    while cur["t"] <= t1 + timedelta(seconds=60):
        rec.poll(); cur["t"] += timedelta(seconds=60); n += 1
    print("replayed polls:", n)


def main():
    out = sys.argv[1]
    if len(sys.argv) > 3 and sys.argv[2] == "--replay":
        return replay(out, sys.argv[3])
    iv = float(sys.argv[2]) if len(sys.argv) > 2 else 15
    stop = datetime.fromisoformat(sys.argv[3]) if len(sys.argv) > 3 else None
    rec = Recorder(out)
    while stop is None or now() < stop:
        t0 = time.time(); rec.poll()
        time.sleep(max(1, iv * rec.interval_mult - (time.time() - t0)))


if __name__ == "__main__":
    main()
