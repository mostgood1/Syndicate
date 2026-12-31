#!/usr/bin/env python3
"""NBA table for testing slow lines after injury news: when a rotation player is ruled OUT, how long does each book take to move his teammates' props?

One row per (news item, teammate prop): the news item is a rotation player (15+ minutes a game this season, from games before it) whose
status in the timestamped injury log changed to Out. For every prop of a teammate in that team's next game (starting within 48 h of the
news) each book's quotes are read from the change-only quote log:

  <book>_pre_*      the book's last quote captured at or before the news (its main line then: line, over price, under price, age in seconds)
  <book>_post_*     its first quote captured after the news, on any line: line, over price, under price, seconds after the news
  <book>_post_same_line_*   its first quote after the news ON THE SAME LINE as before (over, under, seconds)

Fanatics and DraftKings have their own columns; every other book is in ``injury_news_books_nba*.csv.gz`` (one row per book). "News time" is
our log's capture time (``news_ts_logged``): the earliest we could have known. ESPN's own posting time is ``news_ts_source`` when the log has it.
Nothing captured after the news can appear in a ``pre`` column; a book that never repriced before the start has blank ``post`` columns.
Results (actual stat, over/under/push at the consensus pre-news line) are attached last. Slates from ``--holdout-from`` go to ``*_holdout.csv.gz``.
Not a betting change; nothing in the app reads this file.

    ~/venv/bin/python scripts/build_injury_news_table.py --quotes-dir ~/bq/nba --injuries-dir ~/bq/inj/nba --player-log player_logs.csv --share-table share_of_work_nba.csv.gz --out-dir OUT
"""
from __future__ import annotations

import argparse
import bisect
import datetime as dt
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_blowout_risk as bl  # noqa: E402
import build_fact_table as ft  # noqa: E402
import build_with_without as bww  # noqa: E402
import export_tonight as ex  # noqa: E402

FMT = "%Y-%m-%dT%H:%M:%S"
WIDE = ["fanatics", "draftkings"]
ROTATION_MIN = 15.0
WINDOW_H = 48


def news_events(folder: Path) -> list:
    """status changes to Out: new or changed events whose status is Out and whose previous status was not."""
    out = []
    for p in sorted(folder.glob("20*.jsonl")):
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") in ("new", "changed") and r.get("status") == "Out" and r.get("previous_status") != "Out":
                out.append({"ts": r["captured_at"][:19], "src_ts": (r.get("source_updated_at") or "")[:16], "athlete": r["athlete"],
                            "team": ex.TEAMS["nba"].get(bl.nk(r.get("team", "")), ""), "prev": r.get("previous_status") or ""})
    out.sort(key=lambda x: x["ts"])
    seen, ded = set(), []
    for e in out:  # the log repeats a status after a clear; one Out per athlete per 12 h
        k = (e["athlete"], e["ts"][:10], int(e["ts"][11:13]) // 12)
        if k not in seen:
            seen.add(k)
            ded.append(e)
    return ded


def first_after(seq: list, ts: str):
    """seq: [(ts, line, price)] sorted; first element strictly after ts."""
    i = bisect.bisect_right([x[0] for x in seq], ts)
    return seq[i] if i < len(seq) else None


def last_at_or_before(seq: list, ts: str):
    i = bisect.bisect_right([x[0] for x in seq], ts)
    return seq[i - 1] if i else None


def secs(a: str, b: str) -> float:
    return (dt.datetime.strptime(a, FMT) - dt.datetime.strptime(b, FMT)).total_seconds()


def process_event(ev: dict, changes: list, H, INJ, wwi_by_day: dict, rows: list, longrows: list):
    meta = ev["meta"]
    day, home, away = meta["slate"], ex.TEAMS["nba"].get(bl.nk(meta["home"]), ""), ex.TEAMS["nba"].get(bl.nk(meta["away"]), "")
    com = meta["commence"]
    # index quotes: (book, market, player) -> side -> [(ts, line, price)]
    ix: dict = defaultdict(lambda: {"over": [], "under": []})
    for ts, book, market, player, sel, line, price in ev["rows"]:
        ix[(book, market, player)][sel].append((ts, line, price))
    for v in ix.values():
        for s_ in v.values():
            s_.sort()
    players = sorted({(m, p) for (_b, m, p) in ix})
    for ch in changes:
        if ch["team"] not in (home, away):
            continue
        hrs = secs(com, ch["ts"]) / 3600
        if not (0.05 <= hrs <= WINDOW_H):
            continue
        pid_out, team = H.resolve(ch["athlete"], (home, away), day)
        if not pid_out:
            continue
        f_out = H.feats(pid_out, day, ["PTS"], 0.0, "2026-27")
        if not (f_out.get("minutes_season", 0) >= ROTATION_MIN):
            continue
        change_id = f"{ch['ts']}|{pid_out}"
        for (market, player) in players:
            stat = ft.C["markets"].get(market)
            if not stat:
                continue
            pid, pteam = H.resolve(player, (home, away), day)
            if not pid or pid == pid_out or pteam != ch["team"]:
                continue
            per_book = {}
            for (book, m_, p_), sides in ix.items():
                if m_ != market or p_ != player:
                    continue
                best = None
                for L_ in sorted({x[1] for x in sides["over"]}):
                    o_ = last_at_or_before([x for x in sides["over"] if x[1] == L_], ch["ts"])
                    u_ = last_at_or_before([x for x in sides["under"] if x[1] == L_], ch["ts"])
                    if o_ and u_:
                        gap = abs(ft.devig(o_[2], u_[2]) - 0.5)
                        if best is None or gap < best[0]:
                            best = (gap, L_, o_, u_)
                if not best:
                    continue
                _, L, pre_o, pre_u = best
                post_o, post_u = first_after(sides["over"], ch["ts"]), first_after(sides["under"], ch["ts"])
                same_o = first_after([x for x in sides["over"] if x[1] == L], ch["ts"])
                same_u = first_after([x for x in sides["under"] if x[1] == L], ch["ts"])
                post_any = min([x for x in (post_o, post_u) if x], default=None)
                per_book[book] = {
                    "pre_line": L, "pre_over": pre_o[2], "pre_under": pre_u[2] if pre_u else np.nan, "pre_age_s": secs(ch["ts"], pre_o[0]),
                    "post_line": post_any[1] if post_any else np.nan, "post_over": post_o[2] if post_o else np.nan, "post_under": post_u[2] if post_u else np.nan,
                    "post_delay_s": secs(post_any[0], ch["ts"]) if post_any else np.nan,
                    "post_same_line_over": same_o[2] if same_o else np.nan, "post_same_line_under": same_u[2] if same_u else np.nan,
                    "post_same_line_delay_s": secs(min(x[0] for x in (same_o, same_u) if x), ch["ts"]) if (same_o or same_u) else np.nan}
            if not per_book:
                continue
            pre_lines = [v["pre_line"] for v in per_book.values()]
            cons = float(np.median(pre_lines))
            cons = min(pre_lines, key=lambda x: (abs(x - cons), x))
            row = {"change_id": change_id, "game_id": meta["event_id"], "slate": day, "commence_utc": com, "out_player_id": pid_out, "out_player_name": ch["athlete"],
                   "out_team": ch["team"], "out_minutes_season": f_out.get("minutes_season"), "out_prior_status": ch["prev"], "news_ts_logged": ch["ts"],
                   "news_ts_source": ch["src_ts"], "hours_before_start": round(hrs, 3), "teammate_id": pid, "teammate_name": player, "market": market,
                   "bet_group_id": f"{meta['event_id']}|{market}|{pid}", "consensus_pre_line": cons, "n_books_pre": len(per_book)}
            w = wwi_by_day.get(day, {}).get((pid, pid_out))
            for c in ("minutes", "usage", "pts", "reb", "ast"):
                row[f"ww_{c}_diff"] = getattr(w, f"{c}_diff") if w is not None else np.nan
            row["ww_ready"] = int(w is not None)
            for b in WIDE:
                v = per_book.get(b)
                for k_ in ("pre_line", "pre_over", "pre_under", "pre_age_s", "post_line", "post_over", "post_under", "post_delay_s",
                           "post_same_line_over", "post_same_line_under", "post_same_line_delay_s"):
                    row[f"{b}_{k_}"] = v[k_] if v else np.nan
            for b, v in per_book.items():
                longrows.append({"change_id": change_id, "bet_group_id": row["bet_group_id"], "slate": day, "book": b, **v})
            # result at the consensus pre-news line
            vv = H.p[pid]
            j = bisect.bisect_left(vv["dates"], day)
            played = j < len(vv["dates"]) and vv["dates"][j] == day and vv["a"]["PLAYED"][j] > 0
            if played:
                act = float(sum(vv["a"][c][j] for c in stat))
                row["result_actual"] = act
                row["result_over_consensus_pre_line"] = "over" if act > cons else ("under" if act < cons else "push")
            else:
                row["result_actual"], row["result_over_consensus_pre_line"] = np.nan, "void"
            rows.append(row)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quotes-dir", required=True, type=Path)
    ap.add_argument("--injuries-dir", required=True, type=Path)
    ap.add_argument("--player-log", required=True, type=Path)
    ap.add_argument("--share-table", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--holdout-from", default="2026-12-14")
    ap.add_argument("--from-date", default="2026-10-13")
    a = ap.parse_args()
    ft.configure("nba")
    H = ft.History(a.player_log, a.share_table)
    INJ = None
    changes = news_events(a.injuries_dir)
    by_team = defaultdict(list)
    for c in changes:
        by_team[c["team"]].append(c)
    ww_log = bww.load("nba", a.player_log)
    wwi_by_day: dict = {}
    rows, longrows = [], []
    state: dict = {}

    def get_ww(day: str):
        if day not in wwi_by_day:
            prev = (dt.date.fromisoformat(day) - dt.timedelta(days=1)).isoformat()
            _, ww = bww.build("nba", ww_log, prev, 5, None)
            ww = ww[ww["ready"]] if len(ww) else ww
            wwi_by_day[day] = {(r.player_key, r.teammate_key): r for r in ww[ww["season"] == "2026-27"].itertuples(index=False)} if len(ww) else {}

    def flush(eid):
        ev = state.pop(eid)
        home = ex.TEAMS["nba"].get(bl.nk(ev["meta"]["home"]), "")
        away = ex.TEAMS["nba"].get(bl.nk(ev["meta"]["away"]), "")
        ch = by_team.get(home, []) + by_team.get(away, [])
        if ch:
            get_ww(ev["meta"]["slate"])
            process_event(ev, ch, H, INJ, wwi_by_day, rows, longrows)

    for fp in sorted(a.quotes_dir.glob("20*.jsonl.gz")):
        fdate = fp.name[:10]
        if fdate < a.from_date:
            continue
        with gzip.open(fp, "rt", encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("kind") != "prop" or r.get("segment") != "full" or r.get("selection") not in ("over", "under"):
                    continue
                price = r.get("price")
                if price is None or price != price:
                    continue
                com, eid = r["commence_time"], r["event_id"]
                ts = (r.get("captured_at") or "")[:19]
                if not ts or ts > com[:19]:
                    continue
                ev = state.get(eid)
                if ev is None:
                    ev = state[eid] = {"meta": {"slate": (dt.datetime.strptime(com[:19], FMT) - dt.timedelta(hours=12)).strftime("%Y-%m-%d"),
                                                "event_id": eid, "commence": com[:19], "home": r["home_team"], "away": r["away_team"]}, "rows": []}
                ev["rows"].append((ts, r["bookmaker"], r["market"], r.get("player_name") or "", r["selection"], float(r["line"]), float(price)))
        for eid in [e for e, v in state.items() if v["meta"]["commence"][:10] < fdate]:
            flush(eid)
        print(f"[{fdate}] active={len(state)} rows={len(rows)}", flush=True)
    for eid in list(state):
        flush(eid)
    if not rows:
        print("[warn] no rows")
        return 1
    t = pd.DataFrame(rows)
    lg = pd.DataFrame(longrows)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    for name, df, key in (("injury_news_nba", t, "slate"), ("injury_news_books_nba", lg, "slate")):
        hold = df[key] >= a.holdout_from
        df[~hold].to_csv(a.out_dir / f"{name}.csv.gz", index=False, compression="gzip")
        df[hold].to_csv(a.out_dir / f"{name}_holdout.csv.gz", index=False, compression="gzip")
        print(f"[ok] {name}: train={int((~hold).sum())} holdout={int(hold.sum())} columns={df.shape[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
