"""Build the joined table for the NHL shot-quality test (plan: .syndicate/findings_2027-01-01_nhl_shot_quality_test_plan.md).
One row per first-pregame `over` recorder row (our served model `mp`, market fair `fp`, line) joined to the FINAL boxscore outcome and to the shot-quality
features known BEFORE the game. Rows are dropped and counted, never guessed. `--end` caps the date: the holdout (2026-12-14 on) is not read until asked for.

    python scripts/nhl_shot_quality_build.py --rec DIR --box DIR --player player.csv.gz --team team.csv.gz --out out.csv --end 2026-12-13
"""
from __future__ import annotations

import argparse, glob, json, os, sys, unicodedata
from collections import Counter, defaultdict

import pandas as pd

MARKETS = {"sog": "sog", "goals": "goals", "points": "points", "totals": "total"}
DIVISION = {  # 2026-27 NHL divisions (abbreviations as in the shot-quality tables)
    "ATL": ["BOS", "BUF", "DET", "FLA", "MTL", "OTT", "TBL", "TOR"], "MET": ["CAR", "CBJ", "NJD", "NYI", "NYR", "PHI", "PIT", "WSH"],
    "CEN": ["CHI", "COL", "DAL", "MIN", "NSH", "STL", "UTA", "WPG"], "PAC": ["ANA", "CGY", "EDM", "LAK", "SJS", "SEA", "VAN", "VGK"]}
DIV_OF = {t: d for d, ts in DIVISION.items() for t in ts}


def norm(s) -> str:
    t = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode("ascii")
    return " ".join(t.lower().replace(".", "").replace("'", "").replace("-", " ").split())


def load_boxes(box_dir: str, end: str) -> dict:
    out = {}
    for p in glob.glob(os.path.join(box_dir, "boxscore_*.json")):
        try:
            d = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("gameState") not in ("OFF", "FINAL") or int(d.get("gameType") or 2) != 2 or str(d.get("gameDate")) > end:
            continue
        h, a = d["homeTeam"], d["awayTeam"]
        home = f"{(h.get('placeName') or {}).get('default', '')} {(h.get('commonName') or {}).get('default', '')}".strip()
        pl = defaultdict(list)
        for side in ("homeTeam", "awayTeam"):
            for pos in ("forwards", "defense"):
                for s in ((d.get("playerByGameStats") or {}).get(side) or {}).get(pos) or []:
                    nm = norm((s.get("name") or {}).get("default", "")).split()
                    if len(nm) >= 2:
                        pl[(nm[0][0], " ".join(nm[1:]))].append((side, s))
        out[(str(d["gameDate"]), home)] = {"id": int(d["id"]), "players": pl, "home": h.get("abbrev"), "away": a.get("abbrev"), "hs": h.get("score"), "as": a.get("score")}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    for n in ("rec", "box", "player", "team", "out"):
        ap.add_argument("--" + n, required=True)
    ap.add_argument("--start", default="2026-10-01")
    ap.add_argument("--end", default="2026-12-13")
    a = ap.parse_args()
    boxes = load_boxes(a.box, a.end)
    pq = pd.read_csv(a.player)
    tq = pd.read_csv(a.team)
    pq["slate"] = pq["slate"].astype(str)
    tq["slate"] = tq["slate"].astype(str)
    pidx = pq.set_index(["game_id", "player_id"])
    tidx = tq.set_index(["game_id", "team"])
    ppa = pq.groupby(["game_id", "team"])["power_play_attempts_n_l10_before"].sum()      # team power-play volume per game, last 10, of the skaters who dressed
    # back-to-back: team played the previous calendar day (from the team table's own schedule)
    played = defaultdict(set)
    for g, s, t in zip(tq.game_id, tq.slate, tq.team):
        played[t].add(s)
    first: dict = {}
    for path in sorted(glob.glob(os.path.join(a.rec, "*.jsonl"))):
        d = os.path.basename(path).split(".")[0]
        if not (a.start <= d <= a.end):
            continue
        for line in open(path, encoding="utf-8"):
            r = json.loads(line)
            k = str(r.get("k", "")).split("|")
            if len(k) != 6 or k[1] not in MARKETS or k[3] != "full" or k[4] != "over" or r.get("gs") != "pregame" or r.get("fp") is None:
                continue
            key = f"{d}|{r.get('ht')}|" + "|".join(k)
            t = str(r.get("t") or "")
            if key not in first or t < first[key][0]:
                first[key] = (t, r, d)
    rows, refused = [], Counter()
    for key, (t, r, d) in first.items():
        k = r["k"].split("|")
        box = boxes.get((d, str(r.get("ht"))))
        if box is None:
            refused["no_final_boxscore"] += 1
            continue
        mk = MARKETS[k[1]]
        base = {"date": d, "game_id": box["id"], "market": mk, "line": float(k[5]), "mp": r.get("mp"), "fp": float(r["fp"]), "book": r.get("bk"), "t": t, "home": box["home"], "away": box["away"]}
        if mk == "total":
            if box["hs"] is None or box["as"] is None:
                refused["no_score"] += 1
                continue
            base["y"] = float(box["hs"] + box["as"] > float(k[5]))
            for side, team, opp in (("h", box["home"], box["away"]), ("a", box["away"], box["home"])):
                try:
                    tr = tidx.loc[(box["id"], team)]
                except KeyError:
                    refused["no_team_features"] += 1
                    base = None
                    break
                for c in tq.columns:
                    if c.endswith("_before"):
                        base[f"{side}_{c}"] = tr[c]
            if base is None:
                continue
            base["team"] = box["home"]; base["is_home"] = 1
            prev = (pd.Timestamp(d) - pd.Timedelta(days=1)).date().isoformat()
            base["b2b"] = int(prev in played[box["home"]] or prev in played[box["away"]])
            base["division"] = int(DIV_OF.get(box["home"]) is not None and DIV_OF.get(box["home"]) == DIV_OF.get(box["away"]))
            rows.append(base)
            continue
        nm = norm(k[2]).split()
        cands = box["players"].get((nm[0][0], " ".join(nm[1:]))) if len(nm) >= 2 else None
        if not cands or len(cands) != 1:
            refused["player_not_matched_or_ambiguous"] += 1
            continue
        side, s = cands[0]
        pid = int(s["playerId"])
        stat = {"sog": s.get("sog"), "goals": s.get("goals"), "points": (s.get("goals") or 0) + (s.get("assists") or 0)}[mk]
        if stat is None:
            refused["no_stat"] += 1
            continue
        try:
            pr = pidx.loc[(box["id"], pid)]
        except KeyError:
            refused["no_shot_quality_row"] += 1
            continue
        team = pr["team"]
        opp = box["away"] if team == box["home"] else box["home"]
        base.update(y=float(float(stat) > float(k[5])), player_id=pid, team=team, opp=opp, is_home=int(team == box["home"]), games_before_n=pr["games_before_n"])
        for c in pq.columns:
            if c.endswith("_before"):
                base["p_" + c] = pr[c]
        try:
            to, tt = tidx.loc[(box["id"], opp)], tidx.loc[(box["id"], team)]
        except KeyError:
            refused["no_team_features"] += 1
            continue
        for c in tq.columns:
            if c.endswith("_before"):
                base["o_" + c] = to[c]
                base["t_" + c] = tt[c]
        base["t_ppa"] = float(ppa.get((box["id"], team), float("nan")))
        base["o_ppa"] = float(ppa.get((box["id"], opp), float("nan")))
        prev = (pd.Timestamp(d) - pd.Timedelta(days=1)).date().isoformat()
        base["b2b"] = int(prev in played[team])
        base["division"] = int(DIV_OF.get(team) is not None and DIV_OF.get(team) == DIV_OF.get(opp))
        rows.append(base)
    df = pd.DataFrame(rows)
    df.to_csv(a.out, index=False)
    print(f"rows {len(df)} games {df.game_id.nunique() if len(df) else 0} refused {dict(refused)}", flush=True)
    print(df.groupby("market").agg(n=("y", "size"), games=("game_id", "nunique"), mp=("mp", lambda x: x.notna().sum())).to_string(), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
