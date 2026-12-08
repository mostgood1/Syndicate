"""READ-ONLY: NBA FIRST-HALF team points vs the closing h1 total/spread (book-quote log) and vs the full-game implied
team total x share; ESPN h1 scores. Writes h1_fit.jsonl, prints the fit."""
import json, sys, math, statistics, collections, datetime as dt
sys.path.insert(0, "/mnt/c/tmp/oversight_nba_live")
from syndicate.features.shared.odds_book_quotes import iter_book_quotes
from syndicate.features.ncaab import live_resim as lr
import lea
fin = lea.EspnFinals(cache_dir="/mnt/c/tmp/oversight_nba_live/espn")
d0, d1 = dt.date.fromisoformat(sys.argv[1]), dt.date.fromisoformat(sys.argv[2])
out = open("/mnt/c/tmp/oversight_nba_live/h1_fit.jsonl", "w")
segs = collections.Counter()
d = d0
while d <= d1:
    ds = d.isoformat()
    last = {}   # (key, seg, kind, book) -> (seen, line)
    names = {}
    try:
        for row in iter_book_quotes("nba", ds):
            seg = str(row.get("segment") or "full"); segs[seg] += 1
            mk, sel = row.get("market"), str(row.get("selection") or "").lower()
            if seg not in ("full", "full_game", "h1") or row.get("line") is None: continue
            if not ((mk == "totals" and sel == "over") or (mk == "spreads" and sel == "home")): continue
            seen, commence = lr._utc(row.get("snapshot_ts") or row.get("captured_at")), lr._utc(row.get("commence_time"))
            if seen is None or commence is None or seen >= commence: continue
            key = (lr._join_key("nba", row.get("home_team")), lr._join_key("nba", row.get("away_team")))
            names[key] = (row.get("home_team"), row.get("away_team"), str(commence.date()))
            k = (key, "h1" if seg == "h1" else "full", mk, str(row.get("bookmaker") or ""))
            if k not in last or seen > last[k][0]: last[k] = (seen, float(row["line"]))
    except Exception as e:
        print(ds, "ERR", e, flush=True); d += dt.timedelta(days=1); continue
    agg = collections.defaultdict(list)
    for (key, seg, mk, _b), (_s, line) in last.items(): agg[(key, seg, mk)].append(line)
    n = 0
    for key, (home, away, cdate) in names.items():
        med = {(seg, mk): statistics.median(agg[(key, seg, mk)]) for seg in ("h1", "full") for mk in ("totals", "spreads") if agg.get((key, seg, mk))}
        if ("full", "totals") not in med or ("full", "spreads") not in med: continue
        pair, why = fin.score({"sport": "nba", "home_team": home, "away_team": away, "date": ds, "segment": "h1"})
        if pair is None: continue
        rec = {"date": ds, "home": home, "away": away, "h1h": pair[0], "h1a": pair[1],
               "T": med[("full", "totals")], "M": -med[("full", "spreads")],
               "T1": med.get(("h1", "totals")), "M1": None if ("h1", "spreads") not in med else -med[("h1", "spreads")]}
        out.write(json.dumps(rec) + "\n"); n += 1
    print(ds, "games", n, flush=True)
    d += dt.timedelta(days=1)
print("segments seen", segs.most_common(8))
