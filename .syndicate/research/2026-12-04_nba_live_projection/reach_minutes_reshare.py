"""READ-ONLY reachability: the minutes re-share on a REAL fleet sim payload (12-06 slate), off vs on."""
import json, copy, os, sys
sys.path.insert(0, "/home/amyn/tmp_kot/code2"); os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from syndicate.features.shared.nba_projections import nba_processed_file
from syndicate.features.shared import nba_sim_minutes_reshare as R
from syndicate.features.basketball_engine.orchestrator.prop_ladders import build_exact_ladder_payload
d = json.load(open(nba_processed_file("cards_sim_detail_2026-12-06.json")))
tot = moved = lad = 0
for g in d["games"]:
    sim = g["sim"]; off = copy.deepcopy(sim); on = copy.deepcopy(sim)
    R.apply_nba_minutes_reshare(off, league_code="nba", build_ladder=build_exact_ladder_payload, env={})
    s = R.apply_nba_minutes_reshare(on, league_code="nba", build_ladder=build_exact_ladder_payload, env={R.FLAG: "on"})
    assert off == sim, "off changed the payload"
    tot += 1; moved += s["players"]; lad += s["ladders"]
    for p0, p1 in zip(sim["players"]["home"], on["players"]["home"]):
        if p1.get("minutes_reshare_k"):
            l0, l1 = p0["prop_ladders"].get("pts", {}), p1["prop_ladders"].get("pts", {})
            print(g["home_tri"], p1["player_name"], "min %.1f -> %.1f" % (p0["min_mean"], p1["min_mean"]), "pts_mean %.2f -> %.2f" % (p0["pts_mean"], p1["pts_mean"]),
                  "ladder mean", l0.get("mean"), "->", l1.get("mean"), "keys", sorted(p1["prop_ladders"])[:8])
            break
print("games", tot, "players scaled", moved, "ladders rebuilt", lad, "| off == original payload: yes")
