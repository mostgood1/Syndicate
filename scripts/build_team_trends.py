#!/usr/bin/env python3
"""Daily team_trends_<sport>.json for the Syndicate page: records at the closing line, last five, averages, rest, pace,
and today's head-to-head and line movement. Free data only: ESPN scoreboards (scores), the fleet's book quote logs read
over the read-only login (lines), and the officials/drives tables already saved for pace.

  build_team_trends.py --sports nba,ncaab_men --out-dir DIR --work-dir DIR [--today YYYY-MM-DD] [--backfill-days N]
Steps, each resumable: (1) spine = completed games from ESPN scoreboards (1 request a day, pause 2 s), (2) closing-line
store = one pass over each quote file not yet final, (3) match lines to games by team name + start time, (4) build.
Only games BEFORE --today feed any record. A game whose line cannot be matched is left out of ats/ou, never guessed.
Spread convention: `spread` is the HOME line (negative = home favoured); `team_line` is the same line from the team's own side.
"""
import argparse, csv, gzip, unicodedata, json, os, re, statistics as st, subprocess, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={d}{extra}&limit=400"
CFG = {  # path, quote dir, season start (this season), prior season start, extra query
    "nba": ("basketball/nba", "nba_source", "2026-10-01", "2025-10-01", ""),
    "ncaab_men": ("basketball/mens-college-basketball", "ncaab_source", "2026-11-01", "2025-11-01", "&groups=50"),
    "ncaab_women": ("basketball/womens-college-basketball", "wncaab_source", "2026-11-01", "2025-11-01", "&groups=50"),
    "nhl": ("hockey/nhl", "nhl_source", "2026-10-01", "2025-10-01", ""),
    "nfl": ("football/nfl", "nfl_source", "2026-09-01", "2025-09-01", ""),
    "ncaaf": ("football/college-football", "ncaaf_source", "2026-08-20", "2025-08-20", "&groups=80"),
}
EXCHANGES = {"kalshi", "polymarket", "novig", "prophetx", "betfair_ex_eu", "betfair_ex_uk", "matchbook", "betopenly", "smarkets", "sporttrade"}
QUOTE_ROOT = "/home/mostgood/syndicate-prod/data"
MATCH_BAR = 0.90


def _raw_norm(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("&", "and")).strip()


_AL = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "team_aliases.json")))
_TOK = ({"st": "state"}, {"st": "saint"}, {"univ": "university"}, {"mt": "mount", "st": "state"})


def resolver(sport, espn_names):
    """name in a quote log -> normalised ESPN name, or the plain normalised name when nothing safe matches.
    Order: exact, reviewed alias (team_aliases.json), then 'St' read as State/Saint, 'Univ.' as University, 'Mt' as Mount --
    each only when the result is an EXACT ESPN name. Nothing fuzzy."""
    keys = {_raw_norm(n) for n in espn_names}
    alias = {_raw_norm(k): _raw_norm(v) for k, v in {**_AL["all"], **_AL.get(sport, {})}.items()}
    cache = {}

    def res(name):
        if name in cache:
            return cache[name]
        n = _raw_norm(name)
        out = n
        if n not in keys:
            if alias.get(n) in keys:
                out = alias[n]
            else:
                for rep in _TOK:
                    v = " ".join(rep.get(t, t) for t in n.split())
                    if v in keys:
                        out = v
                        break
        cache[name] = out
        return out
    return res


def central(dt_iso):
    return datetime.fromisoformat(dt_iso.replace("Z", "+00:00")).astimezone(CT).date()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-collector/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw)


# ---------------------------------------------------------------- spine
def parse_event(ev):
    c = (ev.get("competitions") or [{}])[0]
    sides = {x.get("homeAway"): x for x in c.get("competitors", [])}
    if "home" not in sides or "away" not in sides:
        return None
    def sc(x):
        try:
            return float(x.get("score"))
        except (TypeError, ValueError):
            return None
    return {"id": str(ev["id"]), "start": ev.get("date"), "stype": ((ev.get("season") or {}).get("type")), "completed": bool((ev.get("status") or {}).get("type", {}).get("completed")),
            "home_id": str(sides["home"]["team"]["id"]), "home": sides["home"]["team"].get("displayName"), "hs": sc(sides["home"]),
            "away_id": str(sides["away"]["team"]["id"]), "away": sides["away"]["team"].get("displayName"), "as": sc(sides["away"])}


def update_spine(sport, work, today, backfill_from, max_days, pause=2.0):
    path, _, s_this, s_prev, extra = CFG[sport]
    fp = os.path.join(work, "spine_%s.json" % sport)
    sp = json.load(open(fp)) if os.path.exists(fp) else {"games": {}, "done_through": None}
    start = date.fromisoformat(sp["done_through"]) - timedelta(days=2) if sp["done_through"] else date.fromisoformat(backfill_from or s_prev)
    end = today + timedelta(days=1)
    d, n, err = start, 0, None
    while d <= end and n < max_days:
        try:
            data = get(ESPN.format(path=path, d=d.strftime("%Y%m%d"), extra=extra))
        except urllib.error.HTTPError as e:
            err = "HTTP %s" % e.code
            if e.code in (403, 429):
                break
            d += timedelta(days=1)
            continue
        except Exception as e:  # noqa: BLE001
            err = repr(e)
            break
        for ev in data.get("events", []):
            g = parse_event(ev)
            if g:
                sp["games"][g["id"]] = g
        sp["done_through"] = d.isoformat()
        d += timedelta(days=1)
        n += 1
        time.sleep(pause)
    # restamp: games stored before season type was kept, in the first 35 days of a season window (preseason lives there)
    fixed = 0
    early = {}
    for g in sp["games"].values():
        if g.get("stype") is None and g.get("start"):
            day = g["start"][:10]
            for s0 in (s_prev, s_this):
                if date.fromisoformat(s0) <= date.fromisoformat(day) <= date.fromisoformat(s0) + timedelta(days=35):
                    early[day] = 1
    for day in sorted(early):
        if fixed >= max_days or (sp["done_through"] and day > sp["done_through"]):
            break
        try:
            data = get(ESPN.format(path=path, d=day.replace("-", ""), extra=extra))
        except Exception:  # noqa: BLE001
            break
        for ev in data.get("events", []):
            g = parse_event(ev)
            if g:
                sp["games"][g["id"]] = g
        fixed += 1
        time.sleep(pause)
    json.dump(sp, open(fp, "w"))
    return sp, err, d > end


# ---------------------------------------------------------------- closing lines
def read_quote_file(sport_dir, day):
    base = "%s/%s/tracking/book_quotes/%s.jsonl" % (QUOTE_ROOT, sport_dir, day)
    for cmd in ("cat %s" % base, "zcat %s.gz" % base):
        p = subprocess.Popen(["ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1 << 20)
        first = p.stdout.readline()
        if first:
            yield first
            for line in p.stdout:
                yield line
            p.wait()
            return
        p.wait()


MAX_QUOTE_AGE_MIN = 120         # the log is change-only, so a quiet feed means an unmoved line; measured vs ESPN's DraftKings close: 30-120 min quiet still agrees (25/25 spreads), over 120 min does not (19/25)
OUTLIER = {'spread': 2.5, 'total': 4.0}   # Fanatics this far from the middle of the books loses to the middle
PRICE_LO, PRICE_HI, MAX_HOLD = -150, 125, 1.10   # main line only: both sides near even, sane overround


def _implied(p):
    return 100.0 / (p + 100.0) if p > 0 else -p / (-p + 100.0)


def fold_quotes(lines, events, sport=None):
    """events: event_id -> {commence, home, away, hb, books:{book:{sp_open,sp_close,..., sp_close_t, sp_close_p}}}
    A quote counts only if it is stamped at or before the scheduled tip the log first showed, is a main line (both sides
    priced near even, overround <= 10%), and the row pair is complete. The close is the latest such quote per book.
    ev['hb'] = the latest captured_at of any pregame row of the event (how fresh the feed was at tip)."""
    pend = {}
    for line in lines:
        if '"kind":"game"' not in line or '"segment":"full"' not in line:
            continue
        if '"market":"spreads"' in line:
            key, slot = "sp", {"home": "a", "away": "b"}
        elif '"market":"totals"' in line:
            key, slot = "to", {"over": "a", "under": "b"}
        else:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        book, ln, pr = r.get("bookmaker"), r.get("line"), r.get("price")
        sl = slot.get(r.get("selection"))
        if ln is None or pr is None or not book or not sl or book in EXCHANGES:
            continue
        ev = events.setdefault(r["event_id"], {"commence": r["commence_time"], "home": r["home_team"], "away": r["away_team"], "books": {}, "hb": ""})
        t = r.get("captured_at") or ""
        cm = (ev["commence"] or "")[:19].replace("Z", "")
        if t[:19] > cm:
            continue                      # stamped after the tip: in-play, never a close
        if t > ev["hb"]:
            ev["hb"] = t
        k = (r["event_id"], book, key, t)
        slot_d = pend.setdefault(k, {})
        if sl == "a":
            slot_d["pa"] = pr
            slot_d["line"] = ln
        else:
            slot_d["pb"] = pr
        if "pa" in slot_d and "pb" in slot_d:
            pa, pb, ln = slot_d["pa"], slot_d["pb"], slot_d["line"]
            del pend[k]
            if sport == "nhl" and key == "sp":
                main = abs(ln) == 1.5 and _implied(pa) + _implied(pb) <= MAX_HOLD   # the puck line is always 1.5, at lopsided prices
            else:
                main = PRICE_LO <= pa <= PRICE_HI and PRICE_LO <= pb <= PRICE_HI and _implied(pa) + _implied(pb) <= MAX_HOLD
            if not main:
                continue                  # alternate or stale-juice line, not the main line
            b = ev["books"].setdefault(book, {})
            if not b.get(key + "_open_t") or t < b[key + "_open_t"]:
                b[key + "_open"], b[key + "_open_t"] = ln, t
            if not b.get(key + "_close_t") or t >= b[key + "_close_t"]:
                b[key + "_close"], b[key + "_close_t"] = ln, t
                b[key + "_close_p"] = [pa, pb]


def update_lines(sport, work, today, backfill_from, max_files):
    sport_dir = CFG[sport][1]
    fp = os.path.join(work, "lines2_%s.json" % sport)
    store = json.load(open(fp)) if os.path.exists(fp) else {"events": {}, "final_days": []}
    done, n = set(store["final_days"]), 0
    day = date.fromisoformat(backfill_from or CFG[sport][2])
    first_seen = None
    while day <= today + timedelta(days=3) and n < max_files:
        ds = day.isoformat()
        final = day < today - timedelta(days=2)
        if ds not in done:
            ev = {}
            fold_quotes(read_quote_file(sport_dir, ds), ev, sport)
            if ev:
                store["events"].update({k: dict(v, file_day=ds) for k, v in ev.items()})
            if final:
                done.add(ds)
            n += 1
        day += timedelta(days=1)
    store["final_days"] = sorted(done)
    json.dump(store, open(fp, "w"))
    return store


def _stale(ev):
    """True when the tip has passed and the feed had not logged this event within MAX_QUOTE_AGE_MIN before it."""
    try:
        cm = datetime.fromisoformat(ev["commence"].replace("Z", "+00:00"))
        if cm > datetime.now(timezone.utc):
            return False
        hb = datetime.fromisoformat(ev.get("hb") or "")
    except (TypeError, ValueError):
        return True
    return (cm - hb).total_seconds() > MAX_QUOTE_AGE_MIN * 60


def lines_for(ev):
    """Per-game line summary from one event: fanatics and median-of-books, open/close. Main-line, pre-tip quotes only;
    a game whose feed went quiet more than 30 minutes before the tip gets no close at all."""
    books = {} if _stale(ev) else ev["books"]
    out = {}
    def med(key):
        vals = [(b[key], name) for name, b in books.items() if b.get(key) is not None]
        if len(vals) < 3:
            return None
        vals.sort()
        return vals[len(vals) // 2][0], len(vals)
    fa = books.get("fanatics", {})
    for key, nm in (("sp", "spread"), ("to", "total")):
        rec = {}
        for tag in ("open", "close"):
            if fa.get("%s_%s" % (key, tag)) is not None:
                rec.setdefault("fanatics", {})[tag] = fa["%s_%s" % (key, tag)]
            m = med("%s_%s" % (key, tag))
            if m:
                rec.setdefault("middle_book", {})[tag] = m[0]
                rec["middle_book"]["n_books"] = m[1]
        out[nm] = rec
    if fa:
        out["fanatics_as_of"] = max([fa.get("sp_close_t") or "", fa.get("to_close_t") or ""])
    out["as_of"] = max([b.get("sp_close_t") or "" for b in books.values()] + [b.get("to_close_t") or "" for b in books.values()] + [""])
    return out


def _flip(ev):
    """The quote log listed the two teams the other way round from ESPN: swap them and turn the home spread into ESPN's home spread."""
    out = json.loads(json.dumps(ev))
    out["home"], out["away"] = ev["away"], ev["home"]
    for b in out["books"].values():
        for k in list(b):
            if k.startswith("sp_") and not k.endswith("_t") and not k.endswith("_p") and b[k] is not None:
                b[k] = -b[k]
    out["flipped"] = True
    return out


def match_lines(sport, spine_games, store):
    res = resolver(sport, {g[k] for g in spine_games.values() for k in ("home", "away")})
    idx = {}
    for eid, ev in store["events"].items():
        idx.setdefault((res(ev["home"]), res(ev["away"])), []).append((eid, ev, False))
        idx.setdefault((res(ev["away"]), res(ev["home"])), []).append((eid, ev, True))
    matched, used = {}, set()
    for gid, g in spine_games.items():
        best = None
        for eid, ev, flip in idx.get((res(g["home"]), res(g["away"])), []):
            try:
                dt = abs((datetime.fromisoformat(ev["commence"].replace("Z", "+00:00")) - datetime.fromisoformat(g["start"].replace("Z", "+00:00"))).total_seconds())
            except (TypeError, ValueError):
                continue
            if dt <= 6 * 3600 and (best is None or dt < best[0]):
                best = (dt, eid, ev, flip)
        if best:
            matched[gid] = _flip(best[2]) if best[3] else best[2]
            used.add(best[1])
    unmatched = [ev for eid, ev in store["events"].items() if eid not in used]
    return matched, unmatched


# ---------------------------------------------------------------- pace adapters (whatever is saved; absent -> no pace)
def pace_by_game(sport, work_dirs, games):
    """-> (unit, {game_id: {team_id: value}}) or (None, {})"""
    out = {}
    if sport in ("nba", "ncaab_men", "ncaab_women"):
        name = {"nba": "nba", "ncaab_men": "mens", "ncaab_women": "womens"}[sport]
        for wd in work_dirs:
            p = os.path.join(wd, "officials_games_%s.csv" % name)
            if os.path.exists(p):
                for r in csv.DictReader(open(p, newline="")):
                    try:
                        v = float(r["poss_est"])
                    except (TypeError, ValueError):
                        continue
                    out[r["game_id"]] = {r["home_id"]: v, r["away_id"]: v}
                break
        return ("possessions/game", out) if out else (None, {})
    if sport in ("nfl", "ncaaf"):
        for wd in work_dirs:
            if not os.path.isdir(wd):
                continue
            for p in sorted(os.listdir(wd)):
                if p.startswith("drives_%s_" % sport) and p.endswith(".json.gz"):
                    for dr in json.load(gzip.open(os.path.join(wd, p), "rt")):
                        g = games.get(str(dr["gameId"]))
                        if not g or dr.get("isHomeOffense") is None:
                            continue
                        tid = g["home_id"] if dr["isHomeOffense"] else g["away_id"]
                        out.setdefault(str(dr["gameId"]), {}).setdefault(tid, 0)
                        out[str(dr["gameId"])][tid] += dr.get("plays") or 0
        return ("plays/game", out) if out else (None, {})
    return None, {}


# ---------------------------------------------------------------- build
def build(sport, work, out_dir, today, pace_dirs):
    path, qdir, s_this, s_prev, _ = CFG[sport]
    sp = json.load(open(os.path.join(work, "spine_%s.json" % sport)))
    store = json.load(open(os.path.join(work, "lines2_%s.json" % sport)))
    games = sp["games"]
    matched, unmatched = match_lines(sport, games, store)   # against ALL ESPN games, so a priced preseason game is not a name failure
    games = {k: g for k, g in games.items() if g.get("stype") != 1}
    played = [g for g in games.values() if g["completed"] and g["hs"] is not None and g["as"] is not None and g.get("stype") != 1]
    for g in played:
        g["day"] = central(g["start"])
    before = sorted((g for g in played if g["day"] < today), key=lambda g: g["start"])
    this_season = [g for g in before if g["day"] >= date.fromisoformat(s_this)]
    first_quote = min((e["file_day"] for e in store["events"].values()), default=None)
    priced_window = [g for g in before if first_quote and g["day"] >= date.fromisoformat(first_quote)]
    # match quality: priced events (commence already past) that found an ESPN game, and the reverse
    past_events = [e for e in store["events"].values() if e["commence"] < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")]
    ev_unmatched = [e for e in unmatched if e["commence"] < datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") and e["commence"][:10] >= (first_quote or "9999")]
    n_ev = max(len(past_events), 1)
    match_rate = 1 - len(ev_unmatched) / n_ev if past_events else None
    unit, pace = pace_by_game(sport, pace_dirs, games)

    dk_fp = os.path.join(work, "dk_%s.json" % sport)
    dk = json.load(open(dk_fp)) if os.path.exists(dk_fp) else {}   # ESPN game summaries' DraftKings close, last resort (collect_espn_dk_close.py)

    def line_of(g):
        m = matched.get(g["id"])
        L = lines_for(m) if m else {"spread": {}, "total": {}}
        out, srcs = {}, set()
        for nm in ("spread", "total"):
            f = L[nm].get("fanatics", {}).get("close"); mid = L[nm].get("middle_book", {}).get("close")
            thr = float("inf") if (sport == "nhl" and nm == "spread") else OUTLIER[nm]   # the puck line is always 1.5: a gap of 3 means books disagree on the favourite, not an outlier
            if f is not None and not (mid is not None and abs(f - mid) > thr):
                out[nm] = f; srcs.add("fanatics_close")
            elif mid is not None:
                out[nm] = mid; srcs.add("middle_book_close" if f is None else "middle_book_close (Fanatics outlier)")
            else:
                d = dk.get(g["id"]) or {}
                v = d.get("spread" if nm == "spread" else "total") if d.get("ok") else None
                if v is not None:
                    out[nm] = v; srcs.add("espn_draftkings_close")
        if out:
            return {"spread": out.get("spread"), "total": out.get("total"), "src": "+".join(sorted(srcs))}
        return None

    teams = {}
    def T(tid, name):
        return teams.setdefault(tid, {"name": name, "_g": []})
    for g in before:
        for me, opp, home in ((g["home_id"], g["away_id"], True), (g["away_id"], g["home_id"], False)):
            t = T(me, g["home"] if home else g["away"])
            pf, pa = (g["hs"], g["as"]) if home else (g["as"], g["hs"])
            ln = line_of(g)
            rec = {"date": g["day"].isoformat(), "opp_id": opp, "opp": g["away"] if home else g["home"], "home": home,
                   "pf": pf, "pa": pa, "_id": g["id"], "_season": g["day"] >= date.fromisoformat(s_this)}
            if ln:
                if ln["spread"] is not None:
                    rec["spread"] = ln["spread"]
                    rec["team_line"] = ln["spread"] if home else -ln["spread"]
                    margin_home = g["hs"] - g["as"]
                    r = margin_home + ln["spread"]
                    rec["ats"] = "P" if r == 0 else ("W" if (r > 0) == home else "L")
                if ln["total"] is not None:
                    rec["total"] = ln["total"]
                    tot = g["hs"] + g["as"]
                    rec["ou"] = "P" if tot == ln["total"] else ("O" if tot > ln["total"] else "U")
                rec["line_source"] = ln["src"]
            t["_g"].append(rec)
    out_teams = {}
    for tid, t in teams.items():
        gs = [r for r in t["_g"] if r["_season"]]
        if not gs:
            continue
        o = {"name": t["name"], "n_games": len(gs)}
        ats = [r for r in gs if "ats" in r]
        if ats:
            o["ats"] = {"w": sum(r["ats"] == "W" for r in ats), "l": sum(r["ats"] == "L" for r in ats), "p": sum(r["ats"] == "P" for r in ats), "n": len(ats),
                        "n_by_source": {s: sum(r["line_source"] == s for r in ats) for s in {r["line_source"] for r in ats}}}
        ou = [r for r in gs if "ou" in r]
        if ou:
            o["ou"] = {"o": sum(r["ou"] == "O" for r in ou), "u": sum(r["ou"] == "U" for r in ou), "p": sum(r["ou"] == "P" for r in ou), "n": len(ou),
                       "n_by_source": {s: sum(r["line_source"] == s for r in ou) for s in {r["line_source"] for r in ou}}}
        o["last5"] = [{k: v for k, v in r.items() if not k.startswith("_")} for r in reversed(gs[-5:])]
        def avg(rows):
            return {"n": len(rows), "scored": round(st.mean(r["pf"] for r in rows), 2), "allowed": round(st.mean(r["pa"] for r in rows), 2)} if rows else None
        a = avg(gs)
        a["home"], a["away"] = avg([r for r in gs if r["home"]]), avg([r for r in gs if not r["home"]])
        o["avg"] = {k: v for k, v in a.items() if v}
        last = date.fromisoformat(gs[-1]["date"])
        o["rest"] = {"last_game_date": last.isoformat(), "days_rest": (today - last).days - 1,
                     "games_last7": sum(1 for r in t["_g"] if 0 < (today - date.fromisoformat(r["date"])).days <= 7)}
        o["rest"]["back_to_back"] = o["rest"]["days_rest"] == 0
        pv = [pace[r["_id"]][tid] for r in gs if r["_id"] in pace and tid in pace[r["_id"]]]
        if pv:
            o["pace"] = {"value": round(st.mean(pv), 1), "n": len(pv), "unit": unit}
        out_teams[tid] = o

    # today's games
    now = datetime.now(timezone.utc)
    todays = []
    for g in sorted(games.values(), key=lambda g: g["start"]):
        if g["completed"]:
            continue
        s = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
        if not (now - timedelta(hours=4) <= s <= now + timedelta(hours=30)):
            continue
        d = {"date": central(g["start"]).isoformat(), "start_utc": g["start"], "espn_event_id": g["id"], "home_id": g["home_id"], "away_id": g["away_id"],
             "home": g["home"], "away": g["away"]}
        h2h = {}
        for label, lo, hi in (("this_season", date.fromisoformat(s_this), today), ("last_season", date.fromisoformat(s_prev), date.fromisoformat(s_this))):
            rows = []
            for p in before:
                if {p["home_id"], p["away_id"]} == {g["home_id"], g["away_id"]} and lo <= p["day"] < hi:
                    r = {"date": p["day"].isoformat(), "home_id": p["home_id"], "away_id": p["away_id"], "pf_home": p["hs"], "pf_away": p["as"],
                         "winner_id": p["home_id"] if p["hs"] > p["as"] else (p["away_id"] if p["as"] > p["hs"] else None)}
                    if r["winner_id"] is None:
                        del r["winner_id"]
                    ln = line_of(p)
                    if ln:
                        if ln["spread"] is not None:
                            r["spread"] = ln["spread"]
                        if ln["total"] is not None:
                            r["total"] = ln["total"]
                    rows.append(r)
            if rows:
                h2h[label] = rows
        if h2h:
            d["h2h"] = h2h
        m = matched.get(g["id"])
        if m:
            L = lines_for(m)
            lines = {}
            for src in ("fanatics", "middle_book"):
                blk = {}
                for nm in ("spread", "total"):
                    v = L[nm].get(src, {})
                    o_, n_ = v.get("open"), v.get("close")
                    if o_ is not None and n_ is not None:
                        blk[nm] = {"open": o_, "now": n_, "move": round(n_ - o_, 2)}
                if blk:
                    blk["as_of"] = L.get("fanatics_as_of") if src == "fanatics" and L.get("fanatics_as_of") else L.get("as_of")
                    if src == "middle_book":
                        blk["n_books"] = max(L[nm].get("middle_book", {}).get("n_books", 0) for nm in ("spread", "total"))
                    lines[src] = blk
            if lines:
                d["lines"] = lines
        todays.append(d)

    cov = {"spine_games_before_today": len(before), "spine_games_with_a_line": sum(1 for g in before if g["id"] in matched), "season_games_with_a_close": sum(1 for g in before if g["day"] >= date.fromisoformat(s_this) and line_of(g)), "season_games": sum(1 for g in before if g["day"] >= date.fromisoformat(s_this)),
           "first_quote_day": first_quote, "priced_events_past": len(past_events), "priced_events_unmatched": len(ev_unmatched),
           "match_rate": None if match_rate is None else round(match_rate, 3), "bar": MATCH_BAR,
           "unmatched_sample": sorted({"%s @ %s" % (e["away"], e["home"]) for e in ev_unmatched})[:10]}
    doc = {"sport": sport, "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "games_before": today.isoformat(),
           "spread_convention": "spread is the HOME line (negative = home favoured); team_line is the same line from that team's own side",
           "built_ok": bool(before) and match_rate is not None and match_rate >= MATCH_BAR,
           "built_ok_rule": "true when the spine loaded and at least %d%% of priced events already played matched an ESPN game by name and start time" % int(MATCH_BAR * 100),
           "format_notes": {"ats.w/l/p": "this team's own record against the spread: W = this team covered",
                            "ou.o/u/p": "games that went over / under the total (same for both teams in a game)",
                            "days_rest": "full days off since the last game: 0 = played yesterday (back-to-back), 1 = one day off",
                            "back_to_back": "true when days_rest is 0",
                            "games_last7": "games played in the 7 days before today",
                            "h2h": "each row is one past game between the two teams with home_id, away_id, both scores and winner_id (absent on a tie); no win/loss count is given, so it cannot be read from a side",
                            "last5": "newest first; spread = home line, team_line = the same line from this team's own side",
                            "line_source": "fanatics_close; or middle_book_close = the median of at least 3 books' closing lines when Fanatics has none or is more than 2.5 (spread) / 4 (total) from it. Only main-line quotes stamped before the tip count, and a game whose feed logged nothing in the 2 hours before the tip has no close of its own; it then takes ESPN's DraftKings close (espn_draftkings_close) when that was pulled, else no line."},
           "coverage": cov, "teams": out_teams, "today": todays}
    os.makedirs(out_dir, exist_ok=True)
    tmp = os.path.join(out_dir, ".team_trends_%s.json.tmp" % sport)
    json.dump(doc, open(tmp, "w"), separators=(",", ":"))
    os.replace(tmp, os.path.join(out_dir, "team_trends_%s.json" % sport))
    return doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sports", default=",".join(CFG))
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--today")
    ap.add_argument("--backfill-from")
    ap.add_argument("--max-days", type=int, default=12, help="scoreboard days fetched per sport per run")
    ap.add_argument("--max-files", type=int, default=8, help="quote files read per sport per run")
    ap.add_argument("--pace-dirs", default=os.path.expanduser("~/espn_summaries/officials") + ":" + os.path.expanduser("~/espn_summaries"))
    a = ap.parse_args()
    today = date.fromisoformat(a.today) if a.today else datetime.now(CT).date()
    os.makedirs(a.work_dir, exist_ok=True)
    for sport in [s for s in a.sports.split(",") if s in CFG]:
        sp, err, caught = update_spine(sport, a.work_dir, today, a.backfill_from, a.max_days)
        update_lines(sport, a.work_dir, today, a.backfill_from, a.max_files)
        if sp["done_through"] is None:
            print(sport, "spine empty", err, flush=True)
            continue
        doc = build(sport, a.work_dir, a.out_dir, today, a.pace_dirs.split(":"))
        print(sport, "spine_caught_up", caught, "err", err, "teams", len(doc["teams"]), "today", len(doc["today"]), "match", doc["coverage"]["match_rate"],
              "ok", doc["built_ok"], flush=True)


if __name__ == "__main__":
    main()
