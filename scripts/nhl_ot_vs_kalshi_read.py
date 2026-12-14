"""Read-only: P(regulation tie) = P(OT) for the next slates -- model at tie_weight 0.7539 (live) and 0.40 (12-22 item)
vs Kalshi KXNHLOT mids and the season base rate. Betting change: no."""
import csv, json, sys, urllib.request, urllib.error, zlib
sys.path.insert(0, r"C:\tmp\syndicate-sessions\nhl-period-lines")
from syndicate.features.nhl.sim_engine.hockeysim.adapters import NHL_GAME_MARKET_CALIBRATION as CAL
from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import SimConfig, simulate_from_period_lambdas

FLEET = "//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data/nhl_source/data/processed"
ABBR = {}
import time
for _try in range(4):
    try:
        m = json.load(urllib.request.urlopen("https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNHLOT&status=open&limit=200", timeout=60))["markets"]
        break
    except urllib.error.HTTPError as e:
        if e.code != 429 or _try == 3: raise
        time.sleep(30 * (_try + 1))
kal = {}
for x in m:
    mid = (float(x["yes_bid_dollars"]) + float(x["yes_ask_dollars"])) / 2
    t = (x.get("rules_primary") or x.get("title") or "")
    kal[x["event_ticker"]] = (mid, t, float(x["yes_bid_dollars"]), float(x["yes_ask_dollars"]))


def tie(hp, ap, tw, seed):
    cfg = SimConfig(n_sims=40000, random_state=seed, empty_net_p=CAL["empty_net_p"], tie_weight=tw,
                    full_game_settlement=True, ot_home_win_prob=0.5, emit_team_pmfs=True)
    out = simulate_from_period_lambdas(home_periods=hp, away_periods=ap, total_line=None, cfg=cfg)
    return float(((out.get("team_goal_pmfs") or {}).get("reg") or {}).get("tie"))


rows = []
for d in ("2026-12-11", "2026-12-12"):
    try:
        f = list(csv.DictReader(open(f"{FLEET}/predictions_{d}.csv", encoding="utf-8-sig")))
    except FileNotFoundError:
        continue
    for r in f:
        hp = [float(r[f"period{i}_home_proj"]) for i in (1, 2, 3)]
        ap = [float(r[f"period{i}_away_proj"]) for i in (1, 2, 3)]
        seed = zlib.crc32(f"{d}{r['home']}".encode()) & 0x7FFFFFFF
        rows.append((d, r["home"], r["away"], tie(hp, ap, CAL["tie_weight"], seed), tie(hp, ap, 0.40, seed)))
match = []
for d, h, a, t75, t40 in rows:
    hw, aw = h.split()[-1].lower(), a.split()[-1].lower()
    first = lambda s: s.split()[0].lower()
    hit = [v for k, v in kal.items() if (first(h) in v[1].lower() or hw in v[1].lower()) and (first(a) in v[1].lower() or aw in v[1].lower())]
    k = hit[0] if hit else None
    match.append((d, h, a, t75, t40, k))
    print(f"{d} {a[:14]:14s}@{h[:14]:14s} model tie tw.754 {t75:.3f} tw.40 {t40:.3f} kalshi {('%.3f (%.2f/%.2f)' % (k[0], k[2], k[3])) if k else '-'}")
mm = [x for x in match if x[5]]
if mm:
    n = len(mm)
    print(f"matched {n}: mean model .754 {sum(x[3] for x in mm)/n:.3f}  .40 {sum(x[4] for x in mm)/n:.3f}  kalshi mid {sum(x[5][0] for x in mm)/n:.3f}  season OT rate 0.204 (509 g)")
    print(f"  mean |model-kalshi| .754 {sum(abs(x[3]-x[5][0]) for x in mm)/n:.3f}  .40 {sum(abs(x[4]-x[5][0]) for x in mm)/n:.3f}")
