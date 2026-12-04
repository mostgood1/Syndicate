"""12-03 close: append the 12-03 slate's fleet loads (through the close, 07:17Z 12-04) to the page's loads.json, from
origin/main .syndicate/deploys.md. Idempotent. Not loads: RIDE-ALONG NOTEs (PR #150, PR #162: merged to main, loaded
only with a later ff); the 07:10Z 12-04 #880 attempt (ABORTED, nothing loaded)."""
import json
import os

P = r"C:\tmp\railmon\dash\loads.json"
rows = json.load(open(P, encoding="utf-8"))
have = {r.get("at") for r in rows}
new = [
    {"at": "2026-12-03T16:12:36Z", "time": "10:12 AM",
     "change": "Past-date NBA finals get their score, and live NFL down & distance on the chips (PR #151, lane "
               "past-date-chips-latency); the board page serves its saved embed up to 60 min old",
     "betting_change": "no", "how": "ff to 209827712 + reload-web"},
    {"at": "2026-12-03T16:18:22Z", "time": "10:18 AM",
     "change": "The daily cheat-sheet review's flags judge the rules in force (lane cheat-sheet-optimization, #862); a "
               "report script only",
     "betting_change": "no", "how": "ff to e08895c22 only (no reload, no restart)"},
    {"at": "2026-12-03T16:23:55Z", "time": "10:23 AM",
     "change": "Model scorecard: the fill for finals with no score is held to shadow (lane product-optimization-program); "
               "runs at the 11:30Z scorecard job",
     "betting_change": "no", "how": "ff to e84cdc32a only (no reload, no restart)"},
    {"at": "2026-12-03T17:29:31Z", "time": "11:29 AM",
     "change": "The live buyer's tag names the order's price on bought / resting, and 'not judged yet' reads \"Not in the "
               "live buyer's last build\" (8869f8bad, this lane's build; loaded by lane live-verdict-price-paid on the "
               "user's \"proceed\"). The price itself needed the workers' restart that came at 1:31 PM",
     "betting_change": "no", "how": "ff to 27f5dead9 + reload-web"},
    {"at": "2026-12-03T19:31:07Z", "time": "1:31 PM",
     "change": "Unplanned: two WSL down/ups during the user's WSL disk compaction (about 1:31 PM and 3:28-3:34 PM). The "
               "workers loaded 27f5dead9: default-off switches, logging, display only; env unchanged",
     "betting_change": "no", "how": "host restart (no claim, no ff)"},
    {"at": "2026-12-04T05:52:41Z", "time": "11:52 PM",
     "change": "Rail card colours by sport x market x gap: yellow borderline / red no bet, NBA uncoloured, no green until "
               "a forward grade (user, after green boxes lost)",
     "betting_change": "no", "how": "ff to ca060eed5 + reload-web"},
    {"at": "2026-12-04T06:03:15Z", "time": "12:03 AM 12-04",
     "change": "Rail green by graded group with a reason line: SIM EDGE vs PRICE EDGE (teal dashed); new read-only "
               "/api/model-scorecard/rail-cells (user \"Do both labelled\")",
     "betting_change": "no", "how": "ff to 72a96bdb2 + reload-web"},
    {"at": "2026-12-04T06:40:24Z", "time": "12:40 AM 12-04",
     "change": "Drained full down/up: the nightly data backup keeps 2 snapshots (lane down-kills-supervisor-jobs); all "
               "three roles on 72a96bdb2, env unchanged",
     "betting_change": "no", "how": "down/up, no ff"},
    {"at": "2026-12-04T06:41:58Z", "time": "12:41 AM 12-04",
     "change": "PRICE EDGE badge on live prop groups whose scorecard price return holds (lane "
               "surface-consistency-oversight); new read-only /api/intelligence/prop-price-edges",
     "betting_change": "no", "how": "ff to 834e8d7b9 + reload-web"},
    {"at": "2026-12-04T06:43:00Z", "time": "12:43 AM 12-04",
     "change": "Rail green list v1.1: NCAAB totals first-sighting SIM EDGE rule, p band 0.10-0.90 (rail colours only)",
     "betting_change": "no", "how": "ff to 22e1231e6 + reload-web"},
]
added = [r for r in new if r["at"] not in have]
rows.extend(added)
rows.sort(key=lambda r: r.get("at") or "")
body = json.dumps(rows, indent=1, ensure_ascii=False)
tmp = P + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    f.write(body)
os.replace(tmp, P)
print("added", len(added), "total", len(rows))
