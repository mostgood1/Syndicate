#!/usr/bin/env python3
"""Soccer team_trends_soccer.json, built with the frozen build_team_trends.py (imported, not edited).

Differences from the other sports, all done here: the scoreboard spine covers 13 league slugs (top flights, second tiers of England
and Spain, the Netherlands, Portugal, MLS, the three European cups); the Asian-handicap spread is dropped, so records are
W-D-L and over/under against the closing total only; a `wdl` block is added per team. Everything else (matching, the
main-line pre-tip rule, 2-hour freshness, Fanatics outlier rule, format) is the frozen builder's.

  build_team_trends_soccer.py --out-dir DIR --work-dir DIR [--max-days N] [--max-files N] [--backfill-from YYYY-MM-DD]
"""
import argparse, json, os, sys, time, urllib.error
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_team_trends as b

SLUGS = ["soccer/eng.1", "soccer/eng.2", "soccer/esp.1", "soccer/esp.2", "soccer/ger.1", "soccer/ita.1", "soccer/fra.1", "soccer/ned.1",
         "soccer/por.1", "soccer/usa.1", "soccer/uefa.champions", "soccer/uefa.europa", "soccer/uefa.europa.conf"]
EXTRA = ["soccer/bel.1", "soccer/bel.2"]   # Belgium: teams that meet the Europa/Conference sides and show up in the quote log
b.CFG["soccer"] = ("soccer", "soccer_source", "2026-08-01", "2025-08-01", "")


def update_spine(work, today, backfill_from, max_days, pause=2.0):
    fp = os.path.join(work, "spine_soccer.json")
    sp = json.load(open(fp)) if os.path.exists(fp) else {"games": {}, "done_through": None}
    d = date.fromisoformat(sp["done_through"]) - timedelta(days=2) if sp["done_through"] else date.fromisoformat(backfill_from or "2025-08-01")
    end, n, err = today + timedelta(days=1), 0, None
    # extra leagues keep their own marker so adding them later does not redo the main ones
    e = date.fromisoformat(sp["extra_done"]) - timedelta(days=2) if sp.get("extra_done") else date.fromisoformat(backfill_from or "2025-08-01")
    m = 0
    while e <= end and m < max_days:
        for slug in EXTRA:
            try:
                data = b.get(b.ESPN.format(path=slug, d=e.strftime("%Y%m%d"), extra=""))
            except Exception as ex:  # noqa: BLE001
                err = repr(ex)
                data = {}
            for ev in data.get("events", []):
                g = b.parse_event(ev)
                if g:
                    g["league"] = slug.split("/")[1]
                    sp["games"][g["id"]] = g
            time.sleep(pause)
        sp["extra_done"] = e.isoformat()
        e += timedelta(days=1)
        m += 1
    while d <= end and n < max_days:
        for slug in SLUGS:
            try:
                data = b.get(b.ESPN.format(path=slug, d=d.strftime("%Y%m%d"), extra=""))
            except urllib.error.HTTPError as e:
                err = "HTTP %s" % e.code
                if e.code in (403, 429):
                    json.dump(sp, open(fp, "w"))
                    return sp, err, False
                continue
            except Exception as e:  # noqa: BLE001
                json.dump(sp, open(fp, "w"))
                return sp, repr(e), False
            for ev in data.get("events", []):
                g = b.parse_event(ev)
                if g:
                    g["league"] = slug.split("/")[1]
                    sp["games"][g["id"]] = g
            time.sleep(pause)
        sp["done_through"] = d.isoformat()
        d += timedelta(days=1)
        n += 1
    json.dump(sp, open(fp, "w"))
    return sp, err, d > end


def strip_spreads(work):
    fp = os.path.join(work, "lines2_soccer.json")
    st = json.load(open(fp))
    for ev in st["events"].values():
        for bk in ev["books"].values():
            for k in [k for k in bk if k.startswith("sp_")]:
                del bk[k]
    json.dump(st, open(fp, "w"))


def add_wdl(path, work, today):
    doc = json.load(open(path))
    sp = json.load(open(os.path.join(work, "spine_soccer.json")))["games"]
    start = date.fromisoformat(b.CFG["soccer"][2])
    rec = {}
    for g in sp.values():
        if not g["completed"] or g["hs"] is None or g["as"] is None:
            continue
        day = b.central(g["start"])
        if day >= today or day < start:
            continue
        for tid, pf, pa in ((g["home_id"], g["hs"], g["as"]), (g["away_id"], g["as"], g["hs"])):
            r = rec.setdefault(tid, [0, 0, 0])
            r[0 if pf > pa else 1 if pf == pa else 2] += 1
    for tid, t in doc["teams"].items():
        if tid in rec:
            t["wdl"] = {"w": rec[tid][0], "d": rec[tid][1], "l": rec[tid][2]}
    doc["format_notes"] = dict(doc.get("format_notes") or {}, soccer="No spread: the Asian handicap is not used. Records are wdl (wins, draws, losses across the listed leagues and cups since 2026-08-01) and ou against the closing total. `ats` is absent; pf/pa are goals. Leagues covered: " + ", ".join(s.split("/")[1] for s in SLUGS) + ".")
    tmp = path + ".tmp"
    json.dump(doc, open(tmp, "w"))
    os.replace(tmp, path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--today")
    ap.add_argument("--backfill-from")
    ap.add_argument("--max-days", type=int, default=6)
    ap.add_argument("--max-files", type=int, default=8)
    a = ap.parse_args()
    today = date.fromisoformat(a.today) if a.today else datetime.now(b.CT).date()
    os.makedirs(a.work_dir, exist_ok=True)
    sp, err, caught = update_spine(a.work_dir, today, a.backfill_from, a.max_days)
    b.update_lines("soccer", a.work_dir, today, None, a.max_files)
    if not os.path.exists(os.path.join(a.work_dir, "lines2_soccer.json")):
        print("no lines store", flush=True)
        return
    strip_spreads(a.work_dir)
    doc = b.build("soccer", a.work_dir, a.out_dir, today, [os.path.expanduser("~/espn_summaries/officials")])
    path = os.path.join(a.out_dir, "team_trends_soccer.json")
    add_wdl(path, a.work_dir, today)
    print("soccer spine_caught_up", caught, "err", err, "teams", len(doc["teams"]), "today", len(doc["today"]), "match", doc["coverage"]["match_rate"], "ok", doc["built_ok"], flush=True)


if __name__ == "__main__":
    main()
