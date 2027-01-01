"""Print a slate under the built funnel gate (display only). usage: python -I scripts/funnel_gate_slate.py <workdir>
workdir holds the private scratch inputs used on 2026-12-31: ex/{nba,nhl}_adv_sheet.json, ex/nfl_sheet2.json, tn/*.csv, nbaq/, nfl_data/."""
import csv, json, sys
from syndicate.features.shared import funnel_gate as fg, sport_reason as sr

W = sys.argv[1]
reg = fg._registry()
out = {}
# NBA
d = json.load(open(f"{W}/ex/nba_adv_sheet.json")); L = sr.nba_prop_lines(f"{W}/nbaq"); T = sr.load_tonight(f"{W}/tn", "nba")
rows = [r for r in d["rows"] if r.get("side") in ("over", "under")]
out["nba"] = [(r, fg.stage_for(r, "nba", sr.nba_prop_reason(r, lines=L.get((r["player"], r["market"])), today="2026-12-31", tonight=T)["facts"], steady=fg.steady_nba(r), reg=reg)) for r in rows]
# NHL
d = json.load(open(f"{W}/ex/nhl_adv_sheet.json")); T = sr.load_tonight_nhl(f"{W}/tn")
rows = [r for r in d["rows"] if r.get("side") in ("over", "under")]
out["nhl"] = [(r, fg.stage_for(r, "nhl", sr.nhl_prop_reason(r, tonight=T)["facts"], reg=reg)) for r in rows]
# NFL
d = json.load(open(f"{W}/ex/nfl_sheet2.json")); root = f"{W}/nfl_data"
hist = sr.nfl_line_history(root); games = sr.nfl_games_from_sheet(d)
uidx = sr.nfl_usage_index(json.load(open(f"{root}/nfl_source/fantasy/nfl_fantasy_usage_2026.json")))
snap = {(r["player"], r["team"]): r for r in csv.DictReader(open(f"{W}/tn/share_nfl.csv"))}
evn = {g.get("event_id"): g.get("matchup") for g in d.get("games") or []}
res = []
for r in [x for x in d["rows"] if x.get("side") in ("over", "under")]:
    ev = games.get(r.get("event_id")) or {}; under = ev.get("underdog") or {}; ub = under.get(r.get("team_name"))
    if ub is None and under:
        ub = -max(under.values())
    h = sr.previous_lines(hist.get((r["player"].lower(), r["market"].lower())), evn.get(r.get("event_id")))
    facts = sr.nfl_prop_reason(r, game={"underdog_by": ub, "total": ev.get("total")}, line_history=h, usage=sr.nfl_usage_for(r, uidx))["facts"]
    s = snap.get((r["player"], r["team"]))
    try:
        steady = bool(s) and abs(float(s["snap_pct_l5"]) - float(s["snap_pct_season"])) <= fg.STEADY_SNAP
    except ValueError:
        steady = False
    res.append((r, fg.stage_for(r, "nfl", facts, steady=steady, reg=reg)))
out["nfl"] = res
for sp, lst in out.items():
    c = {s: sum(1 for _, o in lst if o["funnel_stage"] == s) for s in fg.STAGES}
    print(f"\n{sp.upper()}: {len(lst)} lines checked -> {c}")
    for r, o in lst:
        if o["funnel_stage"] != "all":
            pc = o.get("funnel_price_check") or {}
            print(f"  [{o['funnel_stage']}] {r['player']} {r['market']} {r['side']} {r['line']} | {o['funnel_reason']['text'][:150]} | blocked: {o['funnel_blocked']}")
