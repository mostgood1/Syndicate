#!/usr/bin/env python3
"""DraftKings closing spread and total from ESPN game summaries (free, public), for games our own quote log cannot close.

Reads the team_trends spine (work/spine_<sport>.json) and folded lines (work/lines2_<sport>.json), picks this season's completed games
that have no usable close of our own (plus a small verification set that does), fetches each game's summary once
(pause >= 2 s, stops on HTTP 403/429), and saves work/dk_<sport>.json = {game_id: {spread, total, spread_open, total_open, ok}}.
Spread is the HOME line (negative = home favoured). Resumable; games are ordered: teams playing today first.

  collect_espn_dk_close.py --sport ncaab_men --work-dir DIR [--max N] [--verify N]
"""
import argparse, json, os, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_team_trends as b

PATH = {k: v[0] for k, v in b.CFG.items()}


def num(x):
    try:
        return float(str(x).replace("o", "").replace("u", ""))
    except (TypeError, ValueError):
        return None


def dk_from_summary(d):
    for p in d.get("pickcenter") or []:
        if (p.get("provider") or {}).get("name") == "DraftKings":
            g = lambda o, *k: __import__("functools").reduce(lambda a, c: (a or {}).get(c), k, o)
            ps, tot = p.get("pointSpread") or {}, p.get("total") or {}
            sp, to = num(g(ps, "home", "close", "line")), num(g(tot, "over", "close", "line"))
            if sp is None and to is None:
                sp, to = p.get("spread"), p.get("overUnder")
                return {"ok": sp is not None or to is not None, "spread": sp, "total": to, "from": "summary_headline"}
            return {"ok": True, "spread": sp, "total": to, "spread_open": num(g(ps, "home", "open", "line")),
                    "total_open": num(g(tot, "over", "open", "line")), "from": "close_block"}
    return {"ok": False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", required=True)
    ap.add_argument("--work-dir", required=True)
    ap.add_argument("--max", type=int, default=100000)
    ap.add_argument("--verify", type=int, default=60, help="games that already have our own fresh close, fetched to compare")
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    sport, W = a.sport, a.work_dir
    sp = json.load(open(os.path.join(W, "spine_%s.json" % sport)))["games"]
    st = json.load(open(os.path.join(W, "lines2_%s.json" % sport)))
    fp = os.path.join(W, "dk_%s.json" % sport)
    dk = json.load(open(fp)) if os.path.exists(fp) else {}
    s0 = date.fromisoformat(b.CFG[sport][2])
    today = datetime.now(b.CT).date()
    played = {k: g for k, g in sp.items() if g["completed"] and g.get("stype") != 1 and g["hs"] is not None and b.central(g["start"]) >= s0 and b.central(g["start"]) < today}
    matched, _ = b.match_lines(sport, played, st)
    now = datetime.now(timezone.utc)
    playing = set()
    for g in sp.values():
        if not g["completed"]:
            s = datetime.fromisoformat(g["start"].replace("Z", "+00:00"))
            if now - timedelta(hours=4) <= s <= now + timedelta(hours=30):
                playing |= {g["home_id"], g["away_id"]}
    need, have = [], []
    for k, g in played.items():
        ev = matched.get(k)
        L = b.lines_for(ev) if ev else None
        ok = L and (L["total"].get("fanatics", {}).get("close") is not None or L["total"].get("middle_book", {}).get("close") is not None)
        (have if ok else need).append(k)
    need.sort(key=lambda k: (not ({played[k]["home_id"], played[k]["away_id"]} & playing), played[k]["start"]))
    todo = [k for k in need if k not in dk][: a.max] + [k for k in sorted(have, key=lambda k: played[k]["start"], reverse=True) if k not in dk][: a.verify]
    print(sport, "need", len(need), "have", len(have), "to fetch", len(todo), flush=True)
    n = 0
    for k in todo:
        try:
            req = urllib.request.Request("https://site.api.espn.com/apis/site/v2/sports/%s/summary?event=%s" % (PATH[sport], k), headers={"User-Agent": "research-collector/1.0"})
            d = json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                print("stop: HTTP", e.code, flush=True)
                break
            dk[k] = {"ok": False, "err": e.code}
            continue
        except Exception as e:  # noqa: BLE001
            print("error", repr(e), flush=True)
            break
        dk[k] = dk_from_summary(d)
        n += 1
        if n % 50 == 0:
            tmp = fp + ".tmp"
            json.dump(dk, open(tmp, "w"))
            os.replace(tmp, fp)
            print(sport, "fetched", n, "of", len(todo), flush=True)
        time.sleep(a.pause)
    tmp = fp + ".tmp"
    json.dump(dk, open(tmp, "w"))
    os.replace(tmp, fp)
    print(sport, "done", n, flush=True)


if __name__ == "__main__":
    main()
