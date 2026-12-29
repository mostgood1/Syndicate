"""NFL game status for Ask: injuries (two sources must agree), inactives, and the kickoff forecast, in one small JSON file.

DISPLAY ONLY. Plain script, no AI, no keys, no paid calls, standard library only. Writes the file whole to a temp name and renames it,
so a reader never sees half a file. Sources, each stamped with when it was read:
  * nflverse injuries (the NFL's official weekly report, mirrored by nflverse) and nflverse weekly rosters (reserve lists)
  * ESPN's public injury feed (and its scoreboard for the schedule, venue and event ids)
  * the US National Weather Service hourly forecast at kickoff, outdoor and retractable-roof stadiums only

A status is `confirmed` only when BOTH sources list the same status for the player (report: nflverse + ESPN; reserve list: nflverse roster
+ ESPN). One source alone is `confirmed: false` ("unconfirmed"). Inactives are ESPN's game-day inactive flag (single source): `inactives` is
null until ESPN has announced them for that game (about 90 minutes before kickoff), a list afterwards.

    python scripts/build_nfl_game_status.py --out <data root>/scenario/nfl_status.json
Refresh every 20 minutes, or run with --watch: every 5 minutes from 100 minutes before a kickoff until it; a reader should treat `built` older than 3 hours as missing. Requests are paced (1.5 s) and the
National Weather Service forecasts are cached for 60 minutes and the rosters for 6 hours in --cache-dir.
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
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from collect_nfl_weather_forecast import STADIUMS, nws_hourly  # noqa: E402

UA = "research-collector/1.0"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"
NFLV = "https://github.com/nflverse/nflverse-data/releases/download"
ABBR_MAP = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX"}            # candidate-file (ESPN style) -> nflverse
RETRACTABLE = {"ATL", "DAL", "HOU", "IND", "ARI"}               # roof state is only known on game day
RESERVE = {"IR": "Injured Reserve", "IR-R": "Injured Reserve", "RESERVE-CEL": "Injured Reserve", "PUP-R": "PUP", "NFI-R": "NFI"}
STATUSES = {"out": "Out", "doubtful": "Doubtful", "questionable": "Questionable"}
PAUSE = 1.5


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def cached(path: Path, url: str, max_age_s: float) -> bytes:
    if path.exists() and time.time() - path.stat().st_mtime < max_age_s:
        return path.read_bytes()
    time.sleep(PAUSE)
    data = get(url)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp"); tmp.write_bytes(data); os.replace(tmp, path)
    return data


def nk(s) -> str:
    s = re.sub(r"[^a-z ]", "", str(s).lower().replace(".", "").replace("'", ""))
    return re.sub(r"\s+(jr|sr|ii|iii|iv|v)$", "", s).strip()


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def espn_status(x: dict) -> tuple[str | None, str | None, bool]:
    """-> (status, list, inactive): list is 'report' or 'reserve'."""
    fs = (((x.get("details") or {}).get("fantasyStatus") or {}).get("abbreviation") or "").upper()
    if fs == "INACTIVE":
        return "Out", "report", True
    if fs in RESERVE:
        return RESERVE[fs], "reserve", False
    st = STATUSES.get(str(x.get("status") or "").lower())
    if st:
        return st, "report", False
    if str(x.get("status") or "").lower() == "injured reserve":
        return "Injured Reserve", "reserve", False
    return None, None, False


def apply_inactive_override(row: dict, announced: bool) -> dict:
    """A player the week's report lists Questionable or Doubtful who is NOT on the game's announced inactive list is playing: the list beats the report."""
    if announced and row.get("list") == "report" and row.get("status") in ("Questionable", "Doubtful") and not row.get("inactive"):
        return {**row, "status": "Active", "report_status": row["status"], "active_per_inactives": True}
    return row


NEAR_KICKOFF_S = 100 * 60       # from this long before a kickoff...
WATCH_PAUSE_S = 300             # ...rebuild every 5 minutes until the kickoff (the official inactive list arrives about 90 minutes before)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--cache-dir", type=Path, default=None, help="default: next to --out")
    ap.add_argument("--now", help="ISO UTC time to build as of (tests / the proof); default now")
    ap.add_argument("--no-weather", action="store_true")
    ap.add_argument("--watch", action="store_true", help="after each build, if a game kicks off within 100 minutes, wait 5 minutes and build again until the kickoff (at most 3 hours); otherwise one build and exit")
    a = ap.parse_args(argv)
    if not a.watch:
        return build_once(a)
    t0 = time.time()
    while True:
        rc = build_once(a)
        doc = json.loads(a.out.read_text())
        now = datetime.now(timezone.utc)
        near = any(-120 <= (datetime.fromisoformat(g["kickoff_utc"].replace("Z", "+00:00")) - now).total_seconds() <= NEAR_KICKOFF_S
                   for g in (doc.get("games") or {}).values() if g.get("game_status") == "STATUS_SCHEDULED")
        if not near or time.time() - t0 > 3 * 3600:
            return rc
        time.sleep(WATCH_PAUSE_S)


def build_once(a) -> int:
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    cdir = a.cache_dir or a.out.parent / ".nfl_status_cache"
    # schedule
    time.sleep(PAUSE)
    sb = json.loads(get(f"{ESPN}/scoreboard"))
    wk0 = (sb.get("week") or {}).get("number")
    evs = [(e, wk0) for e in sb.get("events", [])]
    if wk0 and wk0 < 18 and (sb.get("season") or {}).get("type") == 2:
        time.sleep(PAUSE)
        evs += [(e, wk0 + 1) for e in json.loads(get(f"{ESPN}/scoreboard?week={wk0 + 1}&seasontype=2")).get("events", [])]
    events = []
    for e, ewk in evs:
        c = e["competitions"][0]
        tm = {t["homeAway"]: t["team"] for t in c["competitors"]}
        events.append(dict(id=e["id"], kick=datetime.fromisoformat(e["date"].replace("Z", "+00:00")), week=ewk,
                           status=e["status"]["type"]["name"], venue=c["venue"]["fullName"], indoor=bool(c["venue"].get("indoor")),
                           home=tm["home"]["abbreviation"], away=tm["away"]["abbreviation"], names={tm["home"]["abbreviation"]: tm["home"]["displayName"], tm["away"]["abbreviation"]: tm["away"]["displayName"]},
                           neutral=bool(c.get("neutralSite"))))
    season = (sb.get("season") or {}).get("year") or now.year
    # injuries: ESPN feed
    time.sleep(PAUSE)
    feed = json.loads(get(f"{ESPN}/injuries"))
    fetched_espn = iso(datetime.now(timezone.utc))
    espn_by_team = {t["displayName"]: t["injuries"] for t in feed.get("injuries", [])}
    # nflverse injuries + rosters
    fetched_nv = iso(datetime.now(timezone.utc))
    inj_rows = list(csv.DictReader(io.StringIO(cached(cdir / f"injuries_{season}.csv", f"{NFLV}/injuries/injuries_{season}.csv", 15 * 60).decode("utf-8"))))
    ros_rows = list(csv.DictReader(io.StringIO(cached(cdir / f"roster_weekly_{season}.csv", f"{NFLV}/weekly_rosters/roster_weekly_{season}.csv", 6 * 3600).decode("utf-8"))))
    fetched_ros = iso(datetime.now(timezone.utc))
    nv_inj, ros_res = {}, {}
    for r in inj_rows:
        nv_inj.setdefault((r["team"], int(r["week"])), []).append(r)
    last_ros_week = max(int(r["week"]) for r in ros_rows) if ros_rows else 0
    for r in ros_rows:
        if r["status"] == "RES" and int(r["week"]) == last_ros_week:
            ros_res.setdefault(r["team"], []).append(r)
    games, weather_used = {}, False
    for ev in events:
        h, aw = ev["home"], ev["away"]
        key = f"{aw} @ {h}"
        started = now >= ev["kick"]
        teams = {}
        for abbr in (aw, h):
            nvt = ABBR_MAP.get(abbr, abbr)
            wk = ev["week"]
            merged: dict = {}
            inactive_names = []
            for x in espn_by_team.get(ev["names"][abbr], []):
                st, lst, ina = espn_status(x)
                if not st:
                    continue
                when = str(x.get("date") or "")
                if started and when and when > iso(ev["kick"]):
                    continue                                   # a status change during the game is not a pregame status
                ath = x.get("athlete") or {}
                m = merged.setdefault(nk(ath.get("displayName")), dict(name=ath.get("displayName"), pos=(ath.get("position") or {}).get("abbreviation") if isinstance(ath.get("position"), dict) else None,
                                                                   espn_id=str(ath.get("id") or x.get("id") or ""), list=lst, espn=None, nflverse=None, injury=None, inactive=False, as_of=None))
                m["espn"], m["list"], m["inactive"], m["as_of"] = st, lst, m["inactive"] or ina, when or m["as_of"]
                m["injury"] = ((x.get("details") or {}).get("type")) or m["injury"]
                if ina:
                    inactive_names.append(ath.get("displayName"))
            for r in nv_inj.get((nvt, int(wk)), []) if wk else []:
                st = r["report_status"] if r["report_status"] in ("Out", "Doubtful", "Questionable") else None
                if not st:
                    continue
                m = merged.setdefault(nk(r["full_name"]), dict(name=r["full_name"], pos=r["position"], espn_id="", list="report", espn=None, nflverse=None, injury=None, inactive=False, as_of=None))
                m["nflverse"] = st
                m["injury"] = m["injury"] or r["report_primary_injury"] or None
                m["pos"] = m.get("pos") or r["position"]
            for r in ros_res.get(nvt, []):
                m = merged.setdefault(nk(r["full_name"]), dict(name=r["full_name"], pos=r["position"], espn_id="", list="reserve", espn=None, nflverse=None, injury=None, inactive=False, as_of=None))
                if m["list"] == "reserve":
                    m["nflverse"] = {"P": "PUP", "N": "NFI"}.get((r.get("status_description_abbr") or "")[:1], "Injured Reserve")
                m["pos"] = m.get("pos") or r["position"]
            out = []
            for m in merged.values():
                if m["list"] == "reserve" and m["nflverse"] is None and m["espn"] is None:
                    continue
                if m["list"] == "report" and m["espn"] is None and m["nflverse"] is None:
                    continue
                status = m["espn"] or m["nflverse"]
                row = dict(name=m["name"], pos=m["pos"], status=status, list=m["list"], confirmed=bool(m["espn"] and m["nflverse"] and m["espn"] == m["nflverse"]),
                           nflverse=m["nflverse"], espn=m["espn"], injury=m["injury"], inactive=m["inactive"] or None, as_of=m["as_of"])
                # the game-day inactive list beats the week's report: a player listed Questionable or Doubtful who is NOT on the announced inactive list is playing
                row = apply_inactive_override(row, bool(inactive_names))
                out.append(row)
            out.sort(key=lambda z: (z["list"], z["status"] or "", z["name"] or ""))
            announced = bool(inactive_names)
            teams[abbr] = dict(injuries=out, inactives=sorted(set(inactive_names)) if announced else None,
                               inactives_source="espn" if announced else None)
        # weather
        wx = dict(status="unavailable", fetched=None)
        if ev["indoor"] and h not in RETRACTABLE:
            wx = dict(status="indoor", fetched=iso(now))
        elif not a.no_weather and not started and nvt_ok(h) and not ev["neutral"]:
            try:
                wx = forecast(cdir, ABBR_MAP.get(h, h), ev["kick"], now)
                weather_used = True
            except Exception as exc:  # noqa: BLE001
                wx = dict(status="unavailable", fetched=None, error=str(exc)[:80])
        games[key] = dict(event_id=ev["id"], week=ev["week"], kickoff_utc=iso(ev["kick"]), game_status=ev["status"], venue=ev["venue"],
                          roof="retractable" if h in RETRACTABLE else ("dome" if ev["indoor"] else "outdoors"), weather=wx, teams=teams)
    doc = dict(built=iso(now), season=season, week=max((e["week"] or 0) for e in events) if events else None,
               sources=dict(nflverse=dict(fetched=fetched_nv, files=["injuries", "weekly_rosters"]), espn=dict(fetched=fetched_espn, feed_timestamp=feed.get("timestamp")), nws=dict(fetched=iso(now) if weather_used else None)),
               abbr_map=ABBR_MAP, refresh_minutes=20, inactives_note="null = not announced yet; [] = announced with none; ESPN flag, single source", games=games)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_name(a.out.name + ".tmp")
    tmp.write_text(json.dumps(doc, indent=1))
    os.replace(tmp, a.out)
    n_inj = sum(len(t["injuries"]) for g in games.values() for t in g["teams"].values())
    print(f"games={len(games)} injuries={n_inj} weather_forecasts={sum(1 for g in games.values() if g['weather']['status']=='forecast')} -> {a.out}", flush=True)
    return 0


def nvt_ok(home: str) -> bool:
    return ABBR_MAP.get(home, home) in STADIUMS


def forecast(cdir: Path, home_nv: str, kick: datetime, now: datetime) -> dict:
    cf = cdir / f"nws_{home_nv}.json"
    fc = None
    if cf.exists() and time.time() - cf.stat().st_mtime < 3600:
        fc = json.loads(cf.read_text())
    if fc is None:
        lat, lon = STADIUMS[home_nv]
        fc = nws_hourly(lat, lon, PAUSE)
        cdir.mkdir(parents=True, exist_ok=True)
        tmp = cf.with_suffix(".tmp"); tmp.write_text(json.dumps(fc)); os.replace(tmp, cf)
    for p in fc.get("periods") or []:
        start = datetime.fromisoformat(p["startTime"])
        if start <= kick < start + timedelta(hours=1):
            wind = re.findall(r"\d+", str(p.get("windSpeed") or ""))
            return dict(status="forecast", for_utc=iso(start), temp_f=p.get("temperature"), wind_mph=max(map(int, wind)) if wind else None,
                        gust_mph=None, wind_dir=p.get("windDirection") or None, precip_pct=(p.get("probabilityOfPrecipitation") or {}).get("value"),
                        sky=p.get("shortForecast"), issued=fc.get("updateTime"), fetched=iso(datetime.fromtimestamp((cdir / f"nws_{home_nv}.json").stat().st_mtime, timezone.utc)))
    return dict(status="unavailable", fetched=None, error="kickoff beyond the forecast window")


if __name__ == "__main__":
    raise SystemExit(main())
