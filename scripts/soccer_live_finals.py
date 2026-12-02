"""Soccer finals for grading live MODEL != LINE flags: regulation, first-half and second-half scores per match.

Owner: soccer area (lane soccer-owner). READ-ONLY on the fleet: it reads the soccer live game-line ledgers from the
data root and ESPN's public match summary, and writes one JSONL file plus a JSON cache on this machine. It prices,
stakes and places nothing. Betting change: no.

THE JOIN IS THE ESPN EVENT ID, NOT TEAM NAMES. Every soccer ledger row's `game_pk` is the ESPN event id (checked
2026-12-02: FC Dallas @ Portland 11-28 = 401933721 = ESPN usa.1 401933721). `soccer/all/summary?event=<id>` answers
for any league and names the league in `header.league.slug`. Team names are still compared, as a CHECK: a match
whose ESPN sides do not match the ledger's names (or match them the other way round) is refused, never flipped.

REGULATION, NOT THE ESPN SCORE. Soccer markets settle on 90 minutes plus stoppage time. ESPN's `score` includes
extra time (and its linescores list the shootout separately). FC Dallas @ Portland 11-28 went to penalties: ESPN
score 2-2 after extra time, linescores H1 1-0 / H2 1-2 / ET 0-0 / 0-0 / pens 5-3. So:
  full  = H1 + H2 from the linescores (the regulation score),
  h1    = H1, h2 = H2,
and a match without at least two linescore periods is refused (`no_half_scores`), never settled on `score`.
Where `status` is a plain full time, H1 + H2 must equal `score`; a mismatch refuses the match (`score_mismatch`).

USE
  py -3 scripts/soccer_live_finals.py --start 2026-11-17 --end 2026-12-01
  -> C:/SyndicateProd/soccer_finals/soccer_live_finals.jsonl (one row per ledger match) + a summary on stdout.

  from soccer_live_finals import SoccerFinals
  finals = SoccerFinals.from_file(path)
  finals.score(flag) -> ((home_goals, away_goals), None) or (None, reason)
  finals.progress(flag) -> (progress_fraction, period, minute) at flag["recorded_at"], from ESPN's kickoff /
  half-time / second-half wall clocks (the soccer ledger records no period or clock).
  `flag` needs `segment` and either `game_pk` (preferred) or (`date`, `home_team`, `away_team`).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

DEFAULT_DATA_ROOT = "//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data"
DEFAULT_OUT_DIR = r"C:\SyndicateProd\soccer_finals"
SUMMARY_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/all/summary?event={event_id}"

# ESPN status names that mean the match is over. Anything else is not graded.
FINAL_STATUSES = {"STATUS_FULL_TIME", "STATUS_FINAL", "STATUS_FINAL_AET", "STATUS_FINAL_PEN"}
PLAIN_FULL_TIME = {"STATUS_FULL_TIME", "STATUS_FINAL"}
# Statuses that will never produce a result for the ledger's market (refused by name).
VOID_STATUSES = {"STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_ABANDONED", "STATUS_SUSPENDED", "STATUS_FORFEIT"}

R_NOT_FINAL = "game_not_final"
R_VOID = "match_void"
R_NO_HALVES = "no_half_scores"
R_MISMATCH = "score_mismatch"
R_NAMES = "team_names_do_not_match"
R_SWAPPED = "home_away_swapped"
R_FETCH = "espn_fetch_failed"
R_UNKNOWN = "match_not_in_finals_file"
R_SEGMENT = "segment_not_graded"

_STOP = {"fc", "cf", "afc", "sc", "ac", "cd", "ud", "sv", "fk", "sk", "the", "club", "de", "real", "1", "04", "05",
         "calcio", "football", "futbol"}


# -- names -----------------------------------------------------------------------------------------------------------

def _fold(name: Any) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s).split())


def _tokens(name: Any) -> set[str]:
    toks = set(_fold(name).split())
    core = toks - _STOP
    return core or toks


def name_similarity(a: Any, b: Any) -> float:
    """0..1: 1 for the same club after folding / aliases, else the Jaccard overlap of core tokens."""
    ka, kb = ALIASES.get(_fold(a).strip(), _fold(a).strip()), ALIASES.get(_fold(b).strip(), _fold(b).strip())
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    ta, tb = _tokens(ka), _tokens(kb)
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def names_match(a: Any, b: Any) -> bool:
    """Same club? Equal after folding, one name's core tokens inside the other's, or a shared core token of 4+
    letters ("Wolverhampton Wanderers" / "Wolves" is NOT matched here: that pair is listed in ALIASES)."""
    fa, fb = _fold(a).strip(), _fold(b).strip()
    if not fa or not fb:
        return False
    if fa == fb:
        return True
    ka, kb = ALIASES.get(fa, fa), ALIASES.get(fb, fb)
    if ka == kb:
        return True
    ta, tb = _tokens(ka), _tokens(kb)
    if ta <= tb or tb <= ta:
        return True
    return any(len(t) >= 4 for t in ta & tb)


# OddsAPI / ESPN spellings that share no token. Keys and values are folded names. Extend as the check finds them.
ALIASES: dict[str, str] = {
    "wolves": "wolverhampton wanderers",
    "spurs": "tottenham hotspur",
    "inter": "internazionale",
    "inter milan": "internazionale",
    "psg": "paris saint germain",
    "man utd": "manchester united",
    "manchester utd": "manchester united",
    "man city": "manchester city",
    "nott m forest": "nottingham forest",
    "athletic bilbao": "athletic club",
    "bayern munich": "bayern munchen",
    "sporting lisbon": "sporting cp",
    # Found by the 11-17..12-01 run (2026-12-02): each pair is the same ESPN event id, so the same match.
    "1 fc koln": "fc cologne",
    "fc koln": "fc cologne",
    "hamburger sv": "hamburg sv",
    "los angeles fc": "lafc",
    "stade rennais": "rennes",
}


# -- ledger ----------------------------------------------------------------------------------------------------------

def ledger_matches(data_root: str, start: str, end: str) -> list[dict[str, Any]]:
    """Distinct (date, game_pk) in the soccer ledgers for slates start..end, with the ledger's own team names."""
    d0, d1 = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    day = d0
    while day <= d1:
        path = f"{data_root}/soccer_source/data/live_gameline_ledger/live_gameline_ledger_{day.isoformat()}.jsonl"
        if os.path.exists(path):
            with open(path, "rb") as fh:
                for line in fh:
                    if b'"game_pk"' not in line:
                        continue
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    pk = str(r.get("game_pk") or "").strip()
                    if not pk:
                        continue
                    key = (day.isoformat(), pk)
                    if key not in out:
                        out[key] = {"date": day.isoformat(), "game_pk": pk, "home_team": r.get("home_team"),
                                    "away_team": r.get("away_team"), "ledger_rows": 0}
                    out[key]["ledger_rows"] += 1
        day += dt.timedelta(days=1)
    return sorted(out.values(), key=lambda m: (m["date"], m["game_pk"]))


# -- ESPN ------------------------------------------------------------------------------------------------------------

def _http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as fh:
        return json.loads(fh.read().decode("utf-8"))


def fetch_summary(event_id: str, cache_dir: Path, fetch: Callable[[str], Any] = _http_json) -> tuple[Any, str | None]:
    """The ESPN summary's header for one event. Only a FINAL (or void) header is cached; an unfinished one is
    re-fetched next run."""
    cpath = cache_dir / f"{event_id}.json"
    if cpath.exists():
        try:
            cached = json.loads(cpath.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and "_key_times" in cached:  # older cache entries lack the key times
                return cached, None
        except ValueError:
            pass
    try:
        summary = fetch(SUMMARY_URL.format(event_id=event_id))
    except Exception as exc:  # noqa: BLE001
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"
    header = (summary or {}).get("header") if isinstance(summary, dict) else None
    if not isinstance(header, dict):
        return None, "no header in summary"
    header = {**header, "_key_times": key_times(summary.get("keyEvents") or [])}
    status = _status(header)
    if status in FINAL_STATUSES or status in VOID_STATUSES:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp = cpath.with_suffix(".tmp")
        tmp.write_text(json.dumps(header), encoding="utf-8")
        os.replace(tmp, cpath)
    return header, None


# ESPN keyEvents types whose `wallclock` marks the match clock: the first of each is kept.
_KEY_TIME_TYPES = {"kickoff": "kickoff", "halftime": "halftime", "start-2nd-half": "second_half",
                   "end-regular-time": "end_regulation"}


def key_times(events: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """{kickoff, halftime, second_half, end_regulation} -> ISO wall time, from the summary's keyEvents."""
    out: dict[str, str] = {}
    for e in events:
        name = _KEY_TIME_TYPES.get(str(((e or {}).get("type") or {}).get("type") or ""))
        wall = (e or {}).get("wallclock")
        if name and wall and name not in out:
            out[name] = str(wall)
    return out


def _wall(s: Any) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


# Used only where ESPN gives a match no key events (all 18 Belgian Pro League matches 11-17..12-01): a 45-minute
# half plus ~2 minutes of stoppage, a 15-minute break, then the second half.
_EST_HALFTIME_MIN = 47.0
_EST_SECOND_HALF_MIN = 62.0
_EST_END_MIN = 111.0


def fill_key_times(times: Mapping[str, str], scheduled_kickoff: Any) -> tuple[dict[str, str], str]:
    """ESPN's key-event clocks where it has them, else an estimate from the scheduled kickoff, and which it is:
    `espn_key_events`, `partly_estimated` or `scheduled_kickoff_estimate` (or `none` with no kickoff at all)."""
    out = dict(times)
    ko = _wall(out.get("kickoff"))
    if ko is None:
        ko = _wall(scheduled_kickoff)
        if ko is None:
            return out, "none"
        out["kickoff"] = ko.isoformat()
    filled = 0
    for name, mins in (("halftime", _EST_HALFTIME_MIN), ("second_half", _EST_SECOND_HALF_MIN),
                       ("end_regulation", _EST_END_MIN)):
        if not out.get(name):
            out[name] = (ko + dt.timedelta(minutes=mins)).isoformat()
            filled += 1
    if not times:
        return out, "scheduled_kickoff_estimate"
    return out, "espn_key_events" if not filled and "kickoff" in times else "partly_estimated"


def match_progress(times: Mapping[str, Any], at: Any) -> tuple[float | None, int | None, float | None]:
    """(fraction of the 90 minutes played, period 1/2, match minute) at wall time `at`, from ESPN's own kickoff,
    half-time, second-half and end-of-regulation wall clocks. Stoppage time holds the fraction at 0.5 / 1.0, and
    the half-time break reads 0.5. (None, None, None) when a needed key time is missing or `at` is before kickoff."""
    t = _wall(at)
    ko, ht, s2 = (_wall(times.get(k)) for k in ("kickoff", "halftime", "second_half"))
    end = _wall(times.get("end_regulation"))
    if t is None or ko is None or t < ko:
        return None, None, None
    if ht is None or t < ht:
        minute = (t - ko).total_seconds() / 60.0
        if ht is None and minute > 45:
            return None, None, None  # first half with no half-time mark: cannot place it
        return min(minute, 45.0) / 90.0, 1, minute
    if s2 is None or t < s2:
        return 0.5, 1, 45.0
    if end is not None and t >= end:
        return 1.0, 2, 90.0
    minute = 45.0 + (t - s2).total_seconds() / 60.0
    return min(minute, 90.0) / 90.0, 2, minute


def _status(header: Mapping[str, Any]) -> str:
    try:
        return str(header["competitions"][0]["status"]["type"]["name"])
    except (KeyError, IndexError, TypeError):
        return ""


def _int(x: Any) -> int | None:
    try:
        return int(str(x).strip())
    except (TypeError, ValueError):
        return None


def settle_match(match: Mapping[str, Any], header: Mapping[str, Any] | None, fetch_error: str | None = None) -> dict[str, Any]:
    """One output row: the ledger's names, ESPN's names and scores, and `refused` (None when gradable)."""
    row: dict[str, Any] = {"date": match["date"], "game_pk": match["game_pk"], "home_team": match.get("home_team"),
                           "away_team": match.get("away_team"), "ledger_rows": match.get("ledger_rows")}
    if header is None:
        return {**row, "refused": R_FETCH, "detail": fetch_error}
    comp = (header.get("competitions") or [{}])[0]
    status = _status(header)
    sides = {c.get("homeAway"): c for c in comp.get("competitors") or []}
    h, a = sides.get("home") or {}, sides.get("away") or {}
    row.update({
        "league_slug": (header.get("league") or {}).get("slug"),
        "kickoff": comp.get("date"),
        "status": status,
        "espn_home": (h.get("team") or {}).get("displayName"),
        "espn_away": (a.get("team") or {}).get("displayName"),
        "espn_score_home": _int(h.get("score")),
        "espn_score_away": _int(a.get("score")),
        "key_times": header.get("_key_times") or {},
    })
    row["key_times"], row["key_times_source"] = fill_key_times(row["key_times"], row.get("kickoff"))
    if status in VOID_STATUSES:
        return {**row, "refused": R_VOID}
    if status not in FINAL_STATUSES:
        return {**row, "refused": R_NOT_FINAL}
    hl = [_int(x.get("displayValue")) for x in (h.get("linescores") or [])]
    al = [_int(x.get("displayValue")) for x in (a.get("linescores") or [])]
    row["linescores_home"], row["linescores_away"] = hl, al
    if len(hl) < 2 or len(al) < 2 or None in hl[:2] + al[:2]:
        return {**row, "refused": R_NO_HALVES}
    row.update({"h1_home": hl[0], "h1_away": al[0], "h2_home": hl[1], "h2_away": al[1],
                "ft_home": hl[0] + hl[1], "ft_away": al[0] + al[1],
                "extra_time": status in ("STATUS_FINAL_AET", "STATUS_FINAL_PEN"),
                "shootout": status == "STATUS_FINAL_PEN"})
    if status in PLAIN_FULL_TIME and (row["ft_home"], row["ft_away"]) != (row["espn_score_home"], row["espn_score_away"]):
        return {**row, "refused": R_MISMATCH}
    if row["extra_time"]:
        et_h = sum(x or 0 for x in hl[2:4])
        et_a = sum(x or 0 for x in al[2:4])
        if (row["ft_home"] + et_h, row["ft_away"] + et_a) != (row["espn_score_home"], row["espn_score_away"]):
            return {**row, "refused": R_MISMATCH}
    # Both sides must match, AND the straight pairing must beat the crossed one: a derby (Manchester United v
    # Manchester City) shares a token across sides, so "matches" alone could not tell a swap.
    direct = names_match(row["home_team"], row["espn_home"]) and names_match(row["away_team"], row["espn_away"])
    straight = name_similarity(row["home_team"], row["espn_home"]) + name_similarity(row["away_team"], row["espn_away"])
    cross = name_similarity(row["home_team"], row["espn_away"]) + name_similarity(row["away_team"], row["espn_home"])
    if not direct or straight <= cross:
        crossed = names_match(row["home_team"], row["espn_away"]) and names_match(row["away_team"], row["espn_home"])
        return {**row, "refused": R_SWAPPED if crossed and cross > straight else R_NAMES}
    return {**row, "refused": None}


# -- the grader's interface ------------------------------------------------------------------------------------------

class SoccerFinals:
    """`score(flag)` -> ((home_goals, away_goals), None) or (None, reason), oriented to the ledger's home/away."""

    def __init__(self, rows: Iterable[Mapping[str, Any]]) -> None:
        self.by_pk: dict[str, Mapping[str, Any]] = {}
        self.by_names: dict[tuple[str, str, str], Mapping[str, Any]] = {}
        for r in rows:
            self.by_pk[str(r["game_pk"])] = r
            self.by_names[(str(r["date"]), _fold(r.get("home_team")).strip(), _fold(r.get("away_team")).strip())] = r

    @classmethod
    def from_file(cls, path: str | os.PathLike[str]) -> "SoccerFinals":
        with open(path, encoding="utf-8") as fh:
            return cls(json.loads(line) for line in fh if line.strip())

    def row_for(self, flag: Mapping[str, Any]) -> Mapping[str, Any] | None:
        pk = str(flag.get("game_pk") or "").strip()
        if pk and pk in self.by_pk:
            return self.by_pk[pk]
        return self.by_names.get((str(flag.get("date")), _fold(flag.get("home_team")).strip(),
                                  _fold(flag.get("away_team")).strip()))

    def score(self, flag: Mapping[str, Any]) -> tuple[tuple[float, float] | None, str | None]:
        r = self.row_for(flag)
        if r is None:
            return None, R_UNKNOWN
        if r.get("refused"):
            return None, str(r["refused"])
        seg = str(flag.get("segment") or "full")
        if seg == "full":
            return (float(r["ft_home"]), float(r["ft_away"])), None
        if seg == "h1":
            return (float(r["h1_home"]), float(r["h1_away"])), None
        if seg == "h2":
            return (float(r["h2_home"]), float(r["h2_away"])), None
        return None, R_SEGMENT

    def progress(self, flag: Mapping[str, Any]) -> tuple[float | None, int | None, float | None]:
        """(progress_fraction, period, match minute) at the flag's `recorded_at`, from ESPN's key-event wall clocks.
        The soccer ledger records neither period nor clock, so this is the grader's phase for soccer flags. A match
        refused for its score still has a clock, so this does not check `refused`."""
        r = self.row_for(flag)
        if r is None:
            return None, None, None
        return match_progress(r.get("key_times") or {}, flag.get("recorded_at"))


# -- CLI -------------------------------------------------------------------------------------------------------------

def build(data_root: str, start: str, end: str, out_dir: Path, fetch: Callable[[str], Any] = _http_json,
          pause_s: float = 0.15) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    cache_dir = out_dir / "espn_cache"
    matches = ledger_matches(data_root, start, end)
    rows = []
    fetched = 0
    for m in matches:
        cpath = cache_dir / f"{m['game_pk']}.json"
        cached = cpath.exists() and '"_key_times"' in cpath.read_text(encoding="utf-8")
        header, err = fetch_summary(m["game_pk"], cache_dir, fetch)
        if not cached:
            fetched += 1
            time.sleep(pause_s)
        rows.append(settle_match(m, header, err))
    counts: dict[str, int] = {}
    for r in rows:
        k = r["refused"] or "graded"
        counts[k] = counts.get(k, 0) + 1
    summary = {"start": start, "end": end, "matches": len(rows), "fetched": fetched, "by_result": counts,
               "extra_time_graded_on_90": sum(1 for r in rows if not r["refused"] and r.get("extra_time")),
               "clock_source": {src: sum(1 for r in rows if r.get("key_times_source") == src)
                                for src in sorted({str(r.get("key_times_source")) for r in rows})},
               "name_problems": [{k: r.get(k) for k in ("date", "game_pk", "home_team", "away_team", "espn_home",
                                                         "espn_away", "refused")}
                                 for r in rows if r["refused"] in (R_NAMES, R_SWAPPED)]}
    return rows, summary


def main(argv: Iterable[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", default=DEFAULT_DATA_ROOT)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out-dir", default=DEFAULT_OUT_DIR)
    args = ap.parse_args(list(argv) if argv is not None else None)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, summary = build(args.data_root, args.start, args.end, out_dir)
    out = out_dir / "soccer_live_finals.jsonl"
    tmp = out.with_suffix(".jsonl.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    os.replace(tmp, out)
    summary["out"] = str(out)
    (out_dir / "soccer_live_finals_summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
