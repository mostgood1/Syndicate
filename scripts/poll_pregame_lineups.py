"""Record, with the time we first saw each fact, who is listed, starting, active or inactive before NBA and NFL games.

RECORD-ONLY and OFF BY DEFAULT: nothing here touches the live app, bets or prices. Free public sources only, no key, no account,
no AI. Run it from cron every 5 minutes; it exits at once unless a game is inside its window:

    NBA  from 60 minutes before tip to 10 minutes after      NFL  from 100 minutes before kickoff to 10 minutes after

Per game and poll it asks ESPN for: the summary (its game-day injury list and, once ESPN fills it, the box-score roster with
starter and did-not-play flags) and the core-API roster of each team (active / starter / didNotPlay flags). For NBA it also reads the
league's official injury report PDF (second source, published hourly at :30; the newest file for today is read, parsed with the
standard library plus pypdf, only rows for today's games kept). The NBA.com live-data CDN answered 403 to this client on 2026-12-26,
so it is NOT used and nothing works around that. For NFL there is no second free source that was tested; the three ESPN reads are
the same vendor, and rows say which endpoint they came from.

Rows go to <out-dir>/<sport>/lineups_<YYYY-MM-DD>.csv, one row per CHANGE of a (game, source, team, player) tuple, with
first_seen_at (our clock when the value first appeared, not ESPN's) and minutes_to_tip. poll_log.csv records every poll and source
(ok, rows seen, rows written, http status) so "nothing found" is distinguishable from "not asked". Pulls are paced (2 s) and the script
stops a source at once on 403 or 429 for that run. Memory is a few tens of MB; about 3 requests per game per poll.

    ~/venv/bin/python scripts/poll_pregame_lineups.py --out-dir DIR [--sports nba,nfl] [--dry-run] [--now ISO] [--simulate-event ID --sport nba]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SITE = "https://site.api.espn.com/apis/site/v2/sports"
CORE = "https://sports.core.api.espn.com/v2/sports"
PATHS = {"nba": ("basketball/nba", "basketball/leagues/nba"), "nfl": ("football/nfl", "football/leagues/nfl")}
WINDOW = {"nba": (60, 10), "nfl": (100, 10)}  # minutes before tip/kick, minutes after
UA = "research-collector/1.0"
COLUMNS = ["first_seen_at", "sport", "game_id", "tip_utc", "minutes_to_tip", "team_abbr", "source", "player_id", "player_name", "kind", "status", "detail", "report_time"]
LOG_COLUMNS = ["captured_at", "sport", "game_id", "source", "ok", "rows_seen", "rows_written", "note"]
NBA_TEAMS = ["Atlanta Hawks", "Boston Celtics", "Brooklyn Nets", "Charlotte Hornets", "Chicago Bulls", "Cleveland Cavaliers", "Dallas Mavericks", "Denver Nuggets",
             "Detroit Pistons", "Golden State Warriors", "Houston Rockets", "Indiana Pacers", "Los Angeles Clippers", "LA Clippers", "Los Angeles Lakers", "Memphis Grizzlies",
             "Miami Heat", "Milwaukee Bucks", "Minnesota Timberwolves", "New Orleans Pelicans", "New York Knicks", "Oklahoma City Thunder", "Orlando Magic",
             "Philadelphia 76ers", "Phoenix Suns", "Portland Trail Blazers", "Sacramento Kings", "San Antonio Spurs", "Toronto Raptors", "Utah Jazz", "Washington Wizards"]
STATUSES = {"Out", "Available", "Questionable", "Probable", "Doubtful"}


class Refused(Exception):
    pass


def http_get(url: str, pause: float, binary: bool = False):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 429):
            raise Refused(f"HTTP {exc.code}") from exc
        raise
    finally:
        time.sleep(pause)
    return body if binary else json.loads(body)


# ---------- NBA official injury report (second source) ----------
def parse_nba_report(tokens: list[str]) -> list[dict]:
    """tokens: the PDF text split on whitespace, page headers already removed. Returns rows (matchup, team, player, status, reason, game_time)."""
    team_tokens = sorted((t.split() for t in NBA_TEAMS), key=len, reverse=True)
    rows, i, n = [], 0, len(tokens)
    cur = {"date": None, "time": None, "matchup": None, "team": None}

    def team_at(j: int):
        for tt in team_tokens:
            if tokens[j:j + len(tt)] == tt:
                return " ".join(tt), len(tt)
        return None, 0

    while i < n:
        tok = tokens[i]
        if re.fullmatch(r"\d{2}/\d{2}/\d{4}", tok):
            cur["date"], i = tok, i + 1
            continue
        if re.fullmatch(r"\d{2}:\d{2}", tok) and i + 1 < n and tokens[i + 1] == "(ET)":
            cur["time"], i = tok, i + 2
            continue
        if re.fullmatch(r"[A-Z]{2,3}@[A-Z]{2,3}", tok):
            cur["matchup"], i = tok, i + 1
            continue
        name, ln = team_at(i)
        if name:
            cur["team"], i = name, i + ln
            continue
        if tok == "NOT" and tokens[i:i + 3] == ["NOT", "YET", "SUBMITTED"]:
            rows.append({**cur, "player": "", "status": "NOT YET SUBMITTED", "reason": ""})
            i += 3
            continue
        if tok.endswith(","):
            j = i
            while j < n and tokens[j] not in STATUSES:
                j += 1
                if j - i > 6:
                    break
            if j < n and tokens[j] in STATUSES:
                player = " ".join(tokens[i:j])
                k = j + 1
                reason = []
                while k < n:
                    t2 = tokens[k]
                    if t2.endswith(",") or re.fullmatch(r"\d{2}/\d{2}/\d{4}", t2) or re.fullmatch(r"[A-Z]{2,3}@[A-Z]{2,3}", t2):
                        break
                    if re.fullmatch(r"\d{2}:\d{2}", t2) and k + 1 < n and tokens[k + 1] == "(ET)":
                        break
                    if team_at(k)[0]:
                        break
                    reason.append(t2)
                    k += 1
                rows.append({**cur, "player": player, "status": tokens[j], "reason": " ".join(reason)})
                i = k
                continue
        i += 1
    return rows


def pdf_tokens(data: bytes) -> list[str]:
    from pypdf import PdfReader
    out: list[str] = []
    for page in PdfReader(io.BytesIO(data)).pages:
        toks = (page.extract_text() or "").split()
        if "Reason" in toks:
            toks = toks[toks.index("Reason") + 1:]
        out += toks
    return out


def latest_nba_report_url(now: datetime, pause: float) -> tuple[str, str] | None:
    """Newest hourly file (:30 ET) for today or yesterday ET that exists. HEAD requests, newest first."""
    et = now.astimezone(timezone(timedelta(hours=-5)))  # ET approximation; a file one hour off is still found by the scan
    for back in range(0, 4):  # newest hourly file first; a few hours back is enough, each miss costs one paced request
        t = (et - timedelta(hours=back)).replace(minute=30, second=0, microsecond=0)
        if t > et:
            t -= timedelta(hours=1)
        h = t.strftime("%I_%M%p")
        name = f"Injury-Report_{t.strftime('%Y-%m-%d')}_{h}.pdf"
        url = f"https://ak-static.cms.nba.com/referee/injury/{name}"
        req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=30):
                time.sleep(pause)
                return url, name
        except urllib.error.HTTPError as exc:
            time.sleep(pause)
            if exc.code == 429:
                raise Refused("HTTP 429") from exc
            continue  # the file store answers 403/404 for a key that does not exist yet
        except (urllib.error.URLError, TimeoutError):
            time.sleep(pause)
    return None


# ---------- ESPN reads ----------
def load_games(sport: str, now: datetime, state_dir: Path, pause: float) -> list[dict]:
    """Today's and tomorrow's games, cached on disk for an hour."""
    cache = state_dir / f"games_{sport}.json"
    if cache.exists() and (now.timestamp() - cache.stat().st_mtime) < 3600:
        return json.loads(cache.read_text(encoding="utf-8"))
    games = []
    for d in (now - timedelta(hours=8), now + timedelta(hours=16)):
        data = http_get(f"{SITE}/{PATHS[sport][0]}/scoreboard?dates={d.strftime('%Y%m%d')}&limit=100", pause)
        for ev in data.get("events") or []:
            comp = (ev.get("competitions") or [{}])[0]
            teams = {c["homeAway"]: c for c in comp.get("competitors") or []}
            if len(teams) < 2:
                continue
            g = {"event_id": str(ev["id"]), "tip_utc": ev.get("date"), "status": ((ev.get("status") or {}).get("type") or {}).get("name"),
                 "home": teams["home"]["team"].get("abbreviation"), "away": teams["away"]["team"].get("abbreviation"),
                 "home_id": str(teams["home"]["team"].get("id")), "away_id": str(teams["away"]["team"].get("id"))}
            if g not in games:
                games.append(g)
    state_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(games), encoding="utf-8")
    return games


def espn_rows(sport: str, g: dict, pause: float) -> dict[str, list[dict]]:
    """source -> list of {team, player_id, player_name, kind, status, detail}."""
    out: dict[str, list[dict]] = {}
    summ = http_get(f"{SITE}/{PATHS[sport][0]}/summary?event={g['event_id']}", pause)
    inj = []
    for t in summ.get("injuries") or []:
        abbr = (t.get("team") or {}).get("abbreviation")
        for it in t.get("injuries") or []:
            a = it.get("athlete") or {}
            inj.append({"team": abbr, "player_id": str(a.get("id") or ""), "player_name": a.get("displayName") or "", "kind": "injury_listed",
                        "status": it.get("status") or "", "detail": ((it.get("details") or {}).get("detail") or it.get("shortComment") or "")[:120]})
    out["espn_summary_injuries"] = inj
    box = []
    for tp in (summ.get("boxscore") or {}).get("players") or []:
        abbr = (tp.get("team") or {}).get("abbreviation")
        for stat in tp.get("statistics") or []:
            for a in stat.get("athletes") or []:
                ath = a.get("athlete") or {}
                kind = "dnp" if a.get("didNotPlay") else ("starter" if a.get("starter") else "bench")
                box.append({"team": abbr, "player_id": str(ath.get("id") or ""), "player_name": ath.get("displayName") or "", "kind": kind, "status": "", "detail": ""})
    out["espn_summary_box"] = box
    core = []
    for side in ("home", "away"):
        tid, abbr = g[f"{side}_id"], g[side]
        data = http_get(f"{CORE}/{PATHS[sport][1]}/events/{g['event_id']}/competitions/{g['event_id']}/competitors/{tid}/roster", pause)
        for e in data.get("entries") or []:
            if "active" not in e and "starter" not in e and "didNotPlay" not in e:
                continue  # season roster placeholder, no game-day flags yet
            kind = "dnp" if e.get("didNotPlay") else ("starter" if e.get("starter") else ("active" if e.get("active") else "inactive"))
            core.append({"team": abbr, "player_id": str(e.get("playerId") or ""), "player_name": e.get("displayName") or "", "kind": kind, "status": "", "detail": ""})
    out["espn_core_roster"] = core
    return out


def nba_official_rows(games: list[dict], now: datetime, pause: float, state_dir: Path) -> tuple[list[dict], str | None, str]:
    found = latest_nba_report_url(now, pause)
    if not found:
        return [], None, "no report file found"
    url, name = found
    data = http_get(url, pause, binary=True)
    toks = pdf_tokens(data)
    parsed = parse_nba_report(toks)
    abbr_by_name = {}
    for g in games:
        abbr_by_name[g["home"]] = g
    want = {f"{g['away']}@{g['home']}": g for g in games}
    rows = []
    for r in parsed:
        if r["matchup"] not in want or not r["player"]:
            continue
        g = want[r["matchup"]]
        rows.append({"event_id": g["event_id"], "team": r["team"], "player_id": "", "player_name": r["player"], "kind": "injury_report",
                     "status": r["status"], "detail": r["reason"][:120]})
    return rows, name, f"parsed {len(parsed)} rows from {name}"


# ---------- state and output ----------
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--sports", default="nba,nfl")
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--now", default=None, help="ISO time to act as 'now' (testing)")
    ap.add_argument("--simulate-event", default=None, help="poll this event id regardless of the window (testing); needs --sport")
    ap.add_argument("--sport", default=None)
    ap.add_argument("--dry-run", action="store_true", help="make the requests but write nothing; print what would be written")
    a = ap.parse_args()
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    out = Path(a.out_dir)
    state_dir = out / "_state"
    log_path = out / "poll_log.csv"
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    log_rows, wrote = [], 0
    for sport in [s for s in a.sports.split(",") if s in PATHS]:
        try:
            if a.simulate_event:
                if a.sport != sport:
                    continue
                games = [g for g in load_games(sport, now, state_dir, a.pause)] or []
                sim = [g for g in games if g["event_id"] == a.simulate_event]
                if not sim:
                    sim = [{"event_id": a.simulate_event, "tip_utc": stamp, "status": "SIM", "home": "?", "away": "?", "home_id": "0", "away_id": "0"}]
                due = sim
            else:
                games = load_games(sport, now, state_dir, a.pause)
                lo, hi = WINDOW[sport]
                due = [g for g in games if g["status"] in ("STATUS_SCHEDULED", "STATUS_IN_PROGRESS", "STATUS_HALFTIME", "STATUS_DELAYED") and
                       -hi <= (datetime.fromisoformat(g["tip_utc"].replace("Z", "+00:00")) - now).total_seconds() / 60 <= lo]
        except Refused as exc:
            log_rows.append([stamp, sport, "", "scoreboard", 0, 0, 0, f"refused {exc}"])
            continue
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            log_rows.append([stamp, sport, "", "scoreboard", 0, 0, 0, f"error {type(exc).__name__}"])
            continue
        if not due:
            continue
        sources_rows: dict[str, list[dict]] = {}
        for g in due:
            tip = datetime.fromisoformat(g["tip_utc"].replace("Z", "+00:00"))
            mtt = round((tip - now).total_seconds() / 60, 1)
            try:
                per = espn_rows(sport, g, a.pause)
            except Refused as exc:
                log_rows.append([stamp, sport, g["event_id"], "espn", 0, 0, 0, f"refused {exc}"])
                break
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                log_rows.append([stamp, sport, g["event_id"], "espn", 0, 0, 0, f"error {type(exc).__name__}"])
                continue
            sf = state_dir / f"{sport}_{g['event_id']}.json"
            seen = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
            for source, rows in per.items():
                new = []
                for r in rows:
                    key = f"{source}|{r['team']}|{r['player_id'] or r['player_name']}"
                    val = f"{r['kind']}|{r['status']}|{r['detail']}"
                    if seen.get(key) != val:
                        seen[key] = val
                        new.append([stamp, sport, g["event_id"], g["tip_utc"], mtt, r["team"], source, r["player_id"], r["player_name"], r["kind"], r["status"], r["detail"], ""])
                log_rows.append([stamp, sport, g["event_id"], source, 1, len(rows), len(new), ""])
                sources_rows.setdefault("rows", []).extend(new)
            if not a.dry_run:
                state_dir.mkdir(parents=True, exist_ok=True)
                sf.write_text(json.dumps(seen), encoding="utf-8")
        if sport == "nba":
            try:
                rows, fname, note = nba_official_rows(due, now, a.pause, state_dir)
                sf = state_dir / f"nba_official_{now.strftime('%Y-%m-%d')}.json"
                seen = json.loads(sf.read_text(encoding="utf-8")) if sf.exists() else {}
                new = []
                for r in rows:
                    key = f"{r['event_id']}|{r['team']}|{r['player_name']}"
                    val = f"{r['status']}|{r['detail']}"
                    g = next(x for x in due if x["event_id"] == r["event_id"])
                    mtt = round((datetime.fromisoformat(g["tip_utc"].replace("Z", "+00:00")) - now).total_seconds() / 60, 1)
                    if seen.get(key) != val:
                        seen[key] = val
                        new.append([stamp, sport, r["event_id"], g["tip_utc"], mtt, r["team"], "nba_official_pdf", "", r["player_name"], r["kind"], r["status"], r["detail"], fname or ""])
                log_rows.append([stamp, sport, "", "nba_official_pdf", 1 if fname else 0, len(rows), len(new), note])
                sources_rows.setdefault("rows", []).extend(new)
                if not a.dry_run and new:
                    state_dir.mkdir(parents=True, exist_ok=True)
                    sf.write_text(json.dumps(seen), encoding="utf-8")
            except Refused as exc:
                log_rows.append([stamp, sport, "", "nba_official_pdf", 0, 0, 0, f"refused {exc}"])
            except Exception as exc:  # a parse or network problem here must not lose the ESPN rows
                log_rows.append([stamp, sport, "", "nba_official_pdf", 0, 0, 0, f"error {type(exc).__name__}: {str(exc)[:80]}"])
        rows_out = sources_rows.get("rows", [])
        wrote += len(rows_out)
        if rows_out:
            if a.dry_run:
                for r in rows_out[:15]:
                    print("WOULD WRITE", r)
            else:
                target = out / sport / f"lineups_{now.strftime('%Y-%m-%d')}.csv"
                target.parent.mkdir(parents=True, exist_ok=True)
                new_file = not target.exists()
                with target.open("a", newline="", encoding="utf-8") as fh:
                    w = csv.writer(fh)
                    if new_file:
                        w.writerow(COLUMNS)
                    w.writerows(rows_out)
    if log_rows:
        if a.dry_run:
            for r in log_rows:
                print("WOULD LOG", r)
        else:
            out.mkdir(parents=True, exist_ok=True)
            new_file = not log_path.exists()
            with log_path.open("a", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                if new_file:
                    w.writerow(LOG_COLUMNS)
                w.writerows(log_rows)
    if log_rows or a.dry_run:
        print(f"{stamp} polls={len(log_rows)} rows_written={0 if a.dry_run else wrote}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
