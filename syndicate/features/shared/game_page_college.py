"""College football extras for the game page, read from files the workers write (display only, never fetched at request time):

- our record in spots like this: the football card's own record lines (same `scenario/season_record_cards.json`, same matching), so the page never keeps a second copy;
- who is out: the playoff's OFFICIAL availability report (`scenario/cfb_availability_typed*.csv`; an official report is the source, so one source is enough);
  a game with no row says the report has not been read yet, never "none";
- weather: `cfb_weather_forecast_<date>.csv` (event_id, venue, forecast_for, temp_f, wind_mph, precip_pct, short_forecast, collected_at); no row, no card.
Every reader returns None / [] on a missing or broken file."""
from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _latest(root, folder: str, pattern: str) -> Path | None:
    for d in (Path(root) / folder, Path(root)):
        try:
            hits = sorted(d.glob(pattern))
        except OSError:
            hits = []
        if hits:
            return hits[-1]
    return None


def _rows(path: Path | None) -> list[dict]:
    if not path:
        return []
    try:
        with path.open(newline="", encoding="utf-8") as fh:
            return [dict(r) for r in csv.DictReader(fh)]
    except (OSError, csv.Error, UnicodeDecodeError):
        return []


def _key(s: Any) -> str:
    return re.sub(r"[^a-z0-9 ]", "", str(s or "").lower()).strip()


def _hit(team: str, names: list[str]) -> bool:
    t = _key(team)
    return bool(t) and any(t == _key(n) or t in _key(n).split(" | ") or _key(n).startswith(t + " ") or t.startswith(_key(n) + " ") for n in names if n)


def summary(root, sport: str) -> list[str]:
    """The plain season summary from the evaluation owner's one record file (`sports.<sport>.summary`); nothing when the file or the text is missing (its `notes` field is never read)."""
    try:
        from syndicate.features.scenario import record_cells as rc
        t = str((((rc._file(root).get("sports") or {}).get(sport)) or {}).get("summary") or "").strip()
    except Exception:  # noqa: BLE001
        return []
    return [t] if t and "registered rule" not in t and "cells" not in t else []


def record_title(root, sport: str) -> str:
    """The record box's title: "How close we've been" when the file says the sport has an accuracy record only (no betting record), else "How we have done"."""
    try:
        from syndicate.features.scenario import record_cells as rc
        kind = str((((rc._file(root).get("sports") or {}).get(sport)) or {}).get("record_type") or "")
    except Exception:  # noqa: BLE001
        kind = ""
    return "How close we've been" if kind == "accuracy" else "How we have done"


def football_card(sport: str, root, g: dict, now: float) -> dict | None:
    """The football card's own sections (our number, the books' number, the gap, why, how it has measured), so this page and the board card read one source."""
    try:
        from syndicate.features.scenario import football_pregame as fp
        return fp.for_game(sport, root, g, now)
    except Exception:  # noqa: BLE001 - the football card may not be on this tree yet
        return None


def record_lines(sport: str, root, g: dict, now: float) -> list[str]:
    """Only the short, matched cell sentence: the season summary (long, our own jargon) is not shown until evaluation writes a plain short one."""
    return [str(x) for x in ((football_card(sport, root, g, now) or {}).get("record_lines") or []) if str(x).strip() and len(str(x)) <= 320 and "registered rule" not in str(x)]


def _when(ts: str) -> str:
    try:
        from zoneinfo import ZoneInfo
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago"))
        return d.strftime("%-I:%M %p CT").replace("AM", "AM")
    except (ValueError, ImportError):
        return ""


_ORDER = {p: i for i, ps in enumerate(("QB", "RB FB HB", "WR TE", "OL OT OG C G T", "DL DE DT NT", "LB OLB ILB", "DB CB S FS SS", "K P LS")) for p in ps.split()}


def out_list(root, home: str, away: str) -> dict:
    rows = _rows(_latest(root, "scenario", "cfb_availability_typed*.csv"))
    if not rows:
        return {"read": False, "text": "The official availability report has not been read yet.", "teams": []}
    mine = [r for r in rows if _hit(r.get("team"), [home, away])]
    if not mine:
        return {"read": False, "text": "The official availability report has not been read yet for this game.", "teams": []}
    teams = []
    for name in (away, home):
        ps = sorted((r for r in mine if _hit(r.get("team"), [name])), key=lambda r: _ORDER.get(str(r.get("position") or "").upper(), 9))
        if ps:
            teams.append({"team": name, "players": [{"name": r.get("player"), "pos": r.get("position"), "status": "Out" if str(r.get("status")).lower() == "out" else str(r.get("status") or "").capitalize()} for r in ps]})
    at = _when(max((r.get("report_time_utc") or "" for r in mine), default=""))
    return {"read": True, "text": "Official report%s." % (", %s" % at if at else ""), "teams": teams}


def weather(root, eid: str) -> dict | None:
    for r in reversed(_rows(_latest(root, "scenario", "cfb_weather_forecast_*.csv"))):
        if str(r.get("event_id")) == str(eid):
            bits = []
            if r.get("temp_f") not in (None, ""):
                bits.append("%s°F" % r["temp_f"])
            if r.get("wind_mph") not in (None, ""):
                bits.append("wind %s mph" % r["wind_mph"])
            if r.get("precip_pct") not in (None, ""):
                bits.append("%s%% chance of precipitation" % r["precip_pct"])
            if not bits and not r.get("short_forecast"):
                return None
            return {"venue": r.get("venue"), "text": ", ".join(bits), "short": r.get("short_forecast"), "at": _when(r.get("collected_at") or "")}
    return None


def tiles(card: dict | None) -> dict | None:
    """The hero and three tiles, read from the football card's own sentences (one source, so the page cannot disagree with the board card). None when a sentence is not in the expected shape:
    the sections still show, the hero does not."""
    if not card:
        return None
    lines = {s.get("h"): [str(x) for x in s.get("lines") or []] for s in card.get("sections") or []}
    ours = " ".join(lines.get("Our number") or [])
    m = re.search(r"Our projected score: (.+?) (\d+(?:\.\d+)?), (.+?) (\d+(?:\.\d+)?)\. (.+?) by (\d+(?:\.\d+)?), total (\d+(?:\.\d+)?)\.", ours)
    if not m:
        return None
    home, hs, away, as_, fav, mg, tot = m.groups()
    win = re.search(r"\((\d+(?:\.\d+)?)%\)", ours)
    books = " ".join(lines.get("The books' number") or [])
    gap = " ".join(lines.get("The gap") or [])
    bm = re.search(r"the book has (.+?) by (\d+(?:\.\d+)?)", gap)
    bt = re.search(r"total: (\d+(?:\.\d+)?)", books)
    bw = re.search(r"that is (\d+(?:\.\d+)?)% for", books)
    gt = re.search(r"Total: we are (\d+(?:\.\d+)?) points (higher|lower)", gap)
    gm = re.search(r"Margin: we have .+? by (\d+(?:\.\d+)?); the book has .+? by (\d+(?:\.\d+)?)", gap)
    gw = re.search(r"Win chance: we have .+? (\d+(?:\.\d+)?) points (higher|lower)", gap)
    tl = []
    tl.append({"h": "Margin", "big": "%s by %s" % (fav, mg), "book": ("Book: %s by %s" % (bm.group(1), bm.group(2))) if bm else None,
               "gap": ("%.1f points apart" % ((float(gm.group(1)) + float(gm.group(2))) if bm.group(1) != fav else abs(float(gm.group(1)) - float(gm.group(2))))) if gm and bm else None})
    tl.append({"h": "Total", "big": tot, "book": ("Book: %s" % bt.group(1)) if bt else None, "gap": ("%s points %s" % (gt.group(1), gt.group(2))) if gt else None})
    tl.append({"h": "Win chance", "big": ("%s%%" % win.group(1)) if win else None, "sub": home, "book": ("Book: %s%%" % bw.group(1)) if bw else None,
               "gap": ("%s points %s" % (gw.group(1), gw.group(2))) if gw else None})
    return {"score": "%s %d, %s %d" % (home, round(float(hs)), away, round(float(as_)))}| {"tiles": [t for t in tl if t["big"]], "rest": (lines.get("Our number") or [])[1:]}


def _pos(v):
    v = str(v or "").strip()
    return None if v.lower() in ("", "none", "null", "n/a") else v


def _age(minutes):
    """A plain age: minutes under an hour, then hours, then days (never '26368 min')."""
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return None
    if m < 60:
        return "%d min old" % max(0, round(m))
    if m < 2880:
        return "%.0f h old" % (m / 60)
    return "%d days old" % round(m / 1440)


def _soon_rank(status):
    t = str(status or "").lower()
    return 0 if t.startswith("out") else 1 if "doubtful" in t else 2 if ("question" in t or "game time" in t or "day" in t) else 3


def _long_term(p, now):
    """Out for a long stretch (injured reserve, out for the season, a return date more than three weeks away): folded behind "More"."""
    import datetime as _dt
    txt = (" ".join(str(p.get(k) or "") for k in ("status", "detail"))).lower()
    if "injured reserve" in txt or "season" in txt or "indefinite" in txt or txt.strip() in ("ir", "out ir") or " ir " in (" " + txt + " "):
        return True
    rd = p.get("return_date")
    if rd:
        try:
            d = _dt.date.fromisoformat(str(rd)[:10])
            return (d - _dt.datetime.fromtimestamp(now, _dt.timezone.utc).date()).days > 21
        except (ValueError, TypeError, OSError):
            return False
    return False


def name_the_book(hero: dict | None, table: list[dict]) -> dict | None:
    """The card's tiles say "Book: ..." because the card's sentence does not say which book. When the number equals Fanatics' own line in the lines table, the tile says "Fanatics:" (Fanatics is the
    primary book); otherwise it keeps the general wording. Only the label changes, never a number."""
    if not hero:
        return hero
    fan = {r["market"]: r.get("fanatics") for r in table or []}
    for t in hero.get("tiles") or []:
        b = t.get("book")
        if not b or not str(b).startswith("Book: "):
            continue
        m = re.search(r"(\d+(?:\.\d+)?)", str(b))
        if not m:
            continue
        v = float(m.group(1))
        q = fan.get("total" if t.get("h") == "Total" else "spread" if t.get("h") == "Margin" else "")
        if q and q.get("line") is not None and abs(abs(float(q["line"])) - v) < 0.05:
            t["book"] = "Fanatics: " + str(b)[len("Book: "):]
    return hero


def availability(root, sport: str, game: dict, now: float) -> dict | None:
    """Who is out, from the one shared reader (`scenario.availability.for_game`) when this build has it; the page shows its `confirmation` text as it comes and never works out confirmed itself.
    None when the module is missing, the feed is missing or older than its limit (the box is then hidden)."""
    try:
        from syndicate.features.scenario import availability as av
        r = av.for_game(root, sport, game, now=now)
    except Exception:  # noqa: BLE001 - the reader may not be on this tree yet
        return None
    if not isinstance(r, dict) or not r.get("available"):
        return None
    teams = []
    for side in ("away", "home"):
        t = (r.get("teams") or {}).get(side) or {}
        ps = [{"name": p.get("name"), "pos": _pos(p.get("pos")), "status": p.get("status"), "detail": p.get("detail"), "confirmation": p.get("confirmation"),
               "age": _age(p.get("age_minutes")), "source": p.get("source"), "long_term": _long_term(p, now)} for p in (t.get("players") or []) if isinstance(p, dict)]
        ps.sort(key=lambda x: (x["long_term"], _soon_rank(x.get("status"))))      # the players who may miss THIS game first, long-term injured reserve last
        teams.append({"team": t.get("name"), "players": [x for x in ps if not x["long_term"]], "more": [x for x in ps if x["long_term"]], "none_listed": bool(t.get("none_listed")), "note": t.get("note")})
    return {"teams": teams, "footer": r.get("footer"), "age": r.get("read_age_minutes"), "notes": [str(x) for x in (r.get("notes") or []) if str(x).strip()]}


_SEG = re.compile(r"smartsim2_segment_distributions_(\d{4})_wk(\d+)\.json$")


def _hist(block: dict, key: str) -> dict[float, int] | None:
    raw = (block or {}).get(key)
    if not isinstance(raw, dict) or not raw:
        return None
    try:
        h = {float(k): int(v) for k, v in raw.items()}
    except (TypeError, ValueError):
        return None          # one bad key voids the whole histogram rather than quietly reweighting it
    return h if sum(h.values()) > 0 else None


def _mean(h: dict[float, int]) -> float:
    return sum(k * v for k, v in h.items()) / sum(h.values())


def _p(h: dict[float, int], test) -> float:
    return sum(v for k, v in h.items() if test(k)) / sum(h.values())


def football_shape(root, eid: str, home: str, away: str, our_total: float | None = None) -> dict | None:
    """Game shape from the football sim's own saved segment histograms (`smartsim2_segment_distributions_<season>_wk<week>.json`, keyed by ESPN game id; margin is home minus away).
    Expected halftime score, points by quarter, the chance of a 14+ and a 21+ margin either way, and of a total 10+ over or under our own number. No team pace: the sim has none,
    and nothing is guessed. None when the file, the game or a histogram is missing."""
    best = None
    for d in (Path(root) / "ncaaf_source" / "data", Path(root)):
        try:
            for f in d.glob("smartsim2_segment_distributions_*_wk*.json"):
                m = _SEG.search(f.name)
                if m and (best is None or (int(m.group(1)), int(m.group(2))) > best[0]):
                    best = ((int(m.group(1)), int(m.group(2))), f)
        except OSError:
            continue
    if not best:
        return None
    try:
        import json
        doc = json.loads(best[1].read_text(encoding="utf-8"))
        seg = ((doc.get("games") or {}).get(str(eid)) or {}).get("segments") or {}
    except (OSError, ValueError, AttributeError):
        return None
    sims = int((((doc.get("games") or {}).get(str(eid)) or {}).get("sims")) or 0)

    def score(name):
        b = seg.get(name) or {}
        t, m = _hist(b, "total_points_dist"), _hist(b, "margin_dist")
        if not t or not m:
            return None
        tm, mm = _mean(t), _mean(m)
        hm, am = b.get("home_points_mean"), b.get("away_points_mean")      # the sim's own saved means when it has them, else worked out from the two histograms
        if isinstance(hm, (int, float)) and isinstance(am, (int, float)) and not isinstance(hm, bool) and not isinstance(am, bool):
            return {"home": float(hm), "away": float(am), "total": tm}
        return {"home": (tm + mm) / 2, "away": (tm - mm) / 2, "total": tm}

    full_t, full_m = _hist(seg.get("full") or {}, "total_points_dist"), _hist(seg.get("full") or {}, "margin_dist")
    h1 = score("h1")
    qs = [score(q) for q in ("q1", "q2", "q3", "q4")]
    if not (h1 and full_t and full_m and all(qs)):
        return None
    mt = _mean(full_t)
    if isinstance(our_total, (int, float)) and not isinstance(our_total, bool):
        mt = float(our_total)      # the 10+ chances are measured from the SAME total the page shows as Our number, never from the histogram's own mean
    return {"sims": sims, "home": home, "away": away,
            "half": {"home": round(h1["home"], 1), "away": round(h1["away"], 1)},
            "quarters": [{"q": "Q%d" % (i + 1), "home": round(q["home"], 1), "away": round(q["away"], 1)} for i, q in enumerate(qs)],
            "margin14": round(_p(full_m, lambda k: abs(k) >= 14) * 100), "margin21": round(_p(full_m, lambda k: abs(k) >= 21) * 100),
            "total_high": round(_p(full_t, lambda k: k >= mt + 10) * 100), "total_low": round(_p(full_t, lambda k: k <= mt - 10) * 100), "total_mean": round(mt, 1)}


def period_shape(chip: dict | None) -> list[dict] | None:
    """Expected points by period from the rail chip's own interval projection (halves, quarters or periods as the sport has them); None when it has none."""
    ps = (((chip or {}).get("intervals") or {}).get("periods")) or []
    rows = [{"label": p.get("label"), "away": p.get("away"), "home": p.get("home"), "total": p.get("total")} for p in ps if isinstance(p, dict) and p.get("away") is not None and p.get("home") is not None]
    return rows or None
