"""NBA injury-news timing test (plan in docs/ai_context/sport_reason_fitting_plan.md, 'NBA injury-news timing test'). Training file first.
usage: python -I scripts/sport_reason_fit_nba_news.py <injury_news_nba.csv.gz> <injury_news_books_nba.csv.gz>"""
import sys
import numpy as np, pandas as pd
sys.path.insert(0, "scripts")
import sport_reason_fit_nba as f

MK = ["player_points", "player_rebounds", "player_assists"]
pay = lambda p: np.where(p > 0, p / 100.0, np.where(p < 0, 100.0 / -p, np.nan))
imp = lambda p: np.where(p < 0, -p / (-p + 100), 100 / (p + 100))


def build(news_path, books_path):
    n = pd.read_csv(news_path, low_memory=False)
    b = pd.read_csv(books_path, low_memory=False)
    keep = n[["change_id", "bet_group_id", "game_id", "market", "out_minutes_season", "hours_before_start", "result_actual", "ww_ready", "ww_pts_diff", "ww_reb_diff", "ww_ast_diff", "consensus_pre_line"]].drop_duplicates(["change_id", "bet_group_id"])
    return b.merge(keep, on=["change_id", "bet_group_id"], how="inner"), n


def settle(b, side, lo, hi, only_book=None, minutes=15.0, min_hours=0.25, markets=MK, extra=None):
    """One play per (change, bet group): the best old-line price among quotes posted lo..hi seconds after the news."""
    col = f"post_same_line_{side}"
    s = b[(b.market.isin(markets)) & (b.out_minutes_season >= minutes) & (b.hours_before_start >= min_hours) & b[col].notna() & b.post_same_line_delay_s.between(lo, hi) & b.result_actual.notna()]
    if only_book:
        s = s[s.book == only_book]
    if extra is not None:
        s = extra(s)
    if s.empty:
        return s
    s = s.assign(pay=pay(s[col].to_numpy(float)))
    s = s.sort_values("pay", ascending=False).drop_duplicates(["change_id", "bet_group_id"])
    line = s.pre_line
    win = (s.result_actual > line) if side == "over" else (s.result_actual < line)
    push = s.result_actual == line
    s = s.assign(win=win.astype(float), push=push)
    s = s[~s.push]
    po, pu = s.pre_over.to_numpy(float), s.pre_under.to_numpy(float)
    ok = ~np.isnan(po) & ~np.isnan(pu)
    fair_o = np.where(ok, imp(po) / (imp(po) + imp(pu)), np.nan)
    fair = fair_o if side == "over" else 1 - fair_o
    s = s.assign(fair=fair, add=s.win - fair, ret=np.where(s.win == 1, s.pay, -1.0))
    return s


def summarize(name, s, need_base=True):
    if len(s) < 30:
        print(f"{name:55s} plays {len(s)}: too few"); return None
    sd = s.dropna(subset=["add"]) if need_base else s
    g = s.assign(game=s.game_id.values)
    pt, lo, hi, p = f.boot(sd.assign(game=sd.game_id.values), "add")
    rp, rlo, rhi, rp_ = f.boot(g, "ret")
    print(f"{name:55s} plays {len(s):5d} games {s.game_id.nunique():4d} win {s.win.mean():.3f} added {pt:+.4f} [{lo:+.4f},{hi:+.4f}] p {p:.3f} | return {rp:+.4f} [{rlo:+.4f},{rhi:+.4f}] p {rp_:.3f}")
    return dict(name=name, plays=len(s), games=s.game_id.nunique(), added=pt, p=p, ret=rp, ret_p=rp_)


def main(news, books):
    b, n = build(news, books)
    print(f"news rows {len(n)} events {n.change_id.nunique()} games {n.game_id.nunique()}; book rows joined {len(b)}")
    res = []
    res.append(summarize("PRIMARY over, any book best, 45-300 s, pts/reb/ast", settle(b, "over", 45, 300)))
    res.append(summarize("  over, DraftKings only", settle(b, "over", 45, 300, only_book="draftkings")))
    res.append(summarize("  over, 300-900 s", settle(b, "over", 300, 900)))
    res.append(summarize("  UNDER, 45-300 s (should be worse)", settle(b, "under", 45, 300)))
    for m in MK:
        res.append(summarize(f"  over, {m}", settle(b, "over", 45, 300, markets=[m])))
    res.append(summarize("  over, out player >= 25 min", settle(b, "over", 45, 300, minutes=25.0)))
    res.append(summarize("  over, > 2 h before start", settle(b, "over", 45, 300, min_hours=2.0)))
    def ww(s):
        d = np.where(s.market == "player_points", s.ww_pts_diff, np.where(s.market == "player_rebounds", s.ww_reb_diff, s.ww_ast_diff))
        return s[(s.ww_ready == 1) & (d > 0)]
    res.append(summarize("  over, with/without evidence same way", settle(b, "over", 45, 300, extra=ww)))
    res = [r for r in res if r and r["name"].startswith(("PRIMARY", "  over", "  UNDER")) and "UNDER" not in r["name"]]
    fam = [r for r in res]
    ps = np.array([r["p"] for r in fam]); adj = f.holm(ps)
    print("\nHolm over the primary + secondary over cells (added rate):")
    for r, a in zip(fam, adj):
        print(f"  {r['name']:55s} raw p {r['p']:.3f} Holm {a:.3f}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
