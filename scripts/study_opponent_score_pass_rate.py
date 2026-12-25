"""Study: how an opponent score (TD or FG, against a punt) changes the answering team's pass rate, pass attempts and completion rate for the rest of the game.
Reads the nflverse play-by-play pack (2018-2026 regular seasons). Offline, light. Result: .syndicate/findings_2026-12-25_opponent_score_pass_rate.md
Usage: python scripts/study_opponent_score_pass_rate.py [out_csv]   (default /tmp/opponent_score_events.csv)"""
import sys
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/opponent_score_events.csv"
import glob, os, numpy as np, pandas as pd
COLS = ["game_id","season","season_type","posteam","defteam","qtr","game_seconds_remaining","drive","fixed_drive_result","pass_attempt","rush_attempt","sack","complete_pass","posteam_score_post","defteam_score_post","posteam_score","defteam_score","play_type","desc"]
fs = sorted(glob.glob(os.path.expanduser('~/nfl_history_pack/pbp/play_by_play_20*.csv.gz')))
fs = [f for f in fs if int(f[-11:-7]) >= 2018]
ev = []
for f in fs:
    d = pd.read_csv(f, usecols=lambda c: c in COLS, low_memory=False)
    d = d[(d.season_type == 'REG') & d.posteam.notna() & d.drive.notna()].copy()
    d['db'] = ((d.pass_attempt == 1) | (d.sack == 1)).astype(int)
    d['ru'] = (d.rush_attempt == 1).astype(int)
    d['cp'] = (d.complete_pass == 1).astype(int)
    d['att'] = (d.pass_attempt == 1).astype(int)
    d = d.sort_values(['game_id', 'drive', 'game_seconds_remaining'], ascending=[True, True, False])
    for gid, g in d.groupby('game_id', sort=False):
        drives = g.groupby('drive', sort=True)
        info = []
        for dr, x in drives:
            last = x.iloc[-1]; first = x.iloc[0]
            info.append((dr, first.posteam, last.fixed_drive_result, last.qtr, last.game_seconds_remaining, first.posteam_score if pd.notna(first.posteam_score) else np.nan, first.defteam_score, last.posteam_score_post, last.defteam_score_post))
        teams = {i[1] for i in info}
        if len(teams) != 2: continue
        for k, (dr, O, res, q, gsr, ps, ds, pps, dps) in enumerate(info):
            if res not in ('Touchdown', 'Field goal', 'Punt'): continue
            T = [t for t in teams if t != O][0]
            if gsr < 420 or gsr > 3500: continue
            # T's margin before (from T's view) and after
            if pd.isna(ps) or pd.isna(ds) or pd.isna(pps) or pd.isna(dps): continue
            mb = ds - ps; ma = dps - pps
            rest = g[(g.game_seconds_remaining < gsr) & (g.posteam == T)]
            if len(rest) < 8: continue
            dbk, ru, att, cp = rest.db.sum(), rest.ru.sum(), rest.att.sum(), rest.cp.sum()
            if dbk + ru == 0: continue
            nxt = [i for i in info[k + 1:] if i[1] == T][:1]
            ev.append((int(g.season.iloc[0]), gid, T, res, int(q), gsr, mb, ma, dbk / (dbk + ru), (dbk + ru) / (gsr / 60.0), cp / max(att, 1), att, cp, dbk + ru))
    print(os.path.basename(f), len(ev), flush=True)
df = pd.DataFrame(ev, columns=['season', 'gid', 'T', 'res', 'qtr', 'gsr', 'mb', 'ma', 'pass_rate', 'plays_per_min', 'comp_rate', 'att', 'cp', 'plays'])
df.to_csv(OUT, index=False)
print(len(df))


# ---- summary
df = pd.read_csv(OUT)
df['att_per_min'] = df.att / (df.gsr / 60)
df['mb_b'] = np.select([df.mb <= -9, df.mb < 0, df.mb == 0, df.mb <= 8], ['behind 9+', 'behind 1-8', 'tied', 'ahead 1-8'], 'ahead 9+')
print('events', len(df), 'games', df.gid.nunique(), 'seasons 2018-2026 regular, opponent drive ends (TD/FG/punt) with 7+ minutes left')
print(df.groupby('res')[['pass_rate', 'att_per_min', 'comp_rate']].mean().round(3).assign(n=df.groupby('res').size()).to_string())
for q in (1, 2, 3, 4):
    print(f'\nQuarter {q}: pass rate for the rest of the game, by margin BEFORE the opponent drive and its result (n)')
    g = df[df.qtr == q].groupby(['mb_b', 'res']).agg(n=('pass_rate', 'size'), pr=('pass_rate', 'mean')).round(3)
    t = g.unstack('res')
    print(t.to_string())
X = pd.get_dummies(df[['res']]).astype(float).drop(columns=['res_Punt'])
X['mb'] = df.mb.clip(-21, 21); X['mb_neg'] = df.mb.clip(-21, 0)
for q in (2, 3, 4): X[f'q{q}'] = (df.qtr == q).astype(float)
X['gsr'] = df.gsr / 3600; X['const'] = 1.0
n, k = X.shape
def fit(y, label, scale=1.0, unit=''):
    b, *_ = np.linalg.lstsq(X.values, y, rcond=None); r = y - X.values @ b
    se = np.sqrt(np.diag(np.linalg.inv(X.values.T @ X.values) * (r @ r / (n - k))))
    print(label)
    for nm, bb, ss in zip(X.columns, b, se):
        if nm.startswith('res_'): print(f'   {nm[4:]} vs punt: {bb*scale:+.3f}{unit} (se {ss*scale:.3f})')
print()
fit(df.pass_rate.values, 'Pass rate for the rest of the game, same margin before / quarter / time left (points of rate):', 1.0)
fit(df.att_per_min.values, 'Pass attempts per remaining minute:', 1.0)
fit(df.att_per_min.values, 'Extra pass attempts over the next 20 minutes of game time:', 20.0)
fit(df.comp_rate.values, 'Completion rate:', 1.0)
# leading-by-margin-after view: team trailing after the score vs not
df['after'] = np.select([df.ma <= -9, df.ma < 0, df.ma == 0, df.ma <= 8], ['behind 9+', 'behind 1-8', 'tied', 'ahead 1-8'], 'ahead 9+')
print('\nBy margin AFTER the score (what the game looks like now), all quarters, pass rate rest of game (n):')
print(df.groupby(['after', 'res']).agg(n=('pass_rate', 'size'), pr=('pass_rate', 'mean')).round(3).unstack('res').to_string())
