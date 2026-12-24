"""Why NCAAF live totals (rail rule G5) lost to the market until 11-13 and beat it after: the #780 probability scale.

Run in a directory holding the evaluation owner's PR 394 inputs: `grade.py` (scripts/evaluation_feeds/ncaaf_live_totals_regrade/),
`ncaaf_totals_raw.jsonl` (live, full-game totals rows of the fleet ledger, 10-01 on) and `ncaaf_finals.json` (fetch_finals.py).
It reuses grade.py's row building (strict, one row per game/line/score) and compares, on the SAME rows, the served probability
with the ledger v7 `model_home_win_prob_unscaled` (the engine's own number before the k=2.48 scale). Findings:
`.syndicate/findings_2026-12-24_ncaaf_g5_scale_cause.md`.
"""
import json,collections,random,sys

exec(open('grade.py').read().split("if __name__")[0])   # rows, dedupe, final_for
print('scale values by date:')
sv=collections.defaultdict(collections.Counter)
for r in rows: sv[r['date']][r.get('prob_scale')]+=1
for d in sorted(sv):
    if d>='2026-11-10': print(' ',d,dict(sv[d]))
def gr(rs,label,pk):
    by=collections.defaultdict(list)
    for r in rs:
        p=r[pk]; f=r['market_fair_prob']; y=r['y']
        if p is None: continue
        by[r['event_id']].append((p-y)**2-(f-y)**2)
    g=list(by.values())
    if len(g)<8: print(f'{label:62s} games={len(g)} too few'); return
    m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(2000))
    print(f'{label:62s} games={len(g):3d} rows={sum(len(x) for x in g):5d} brier_gap={m(g):+.4f} [{bs[50]:+.4f},{bs[1950]:+.4f}]')
def base(r): return r['strict'] and r['quote_age_seconds'] is not None and r['quote_age_seconds']<=30
for r in rows:
    r['p_served']=r['model_home_win_prob']
    r['p_unscaled']=r.get('model_home_win_prob_unscaled') if r.get('model_home_win_prob_unscaled') is not None else r['model_home_win_prob']
    r['scaled']=bool(r.get('prob_scale')) and r.get('prob_scale')!=1.0
for tag,fn in (('before 11-14 (nothing scaled)',lambda r:r['date']<'2026-11-14'),('11-14 on, served prob SCALED',lambda r:r['date']>='2026-11-14' and r['scaled']),('11-14 on, served prob UNSCALED',lambda r:r['date']>='2026-11-14' and not r['scaled'])):
    sub=[r for r in rows if base(r) and fn(r)]
    gap10=dedupe([r for r in sub if r['gap']>=10])
    gr(gap10,f'G5 served gap>=10, served prob: {tag}','p_served')
    gr(gap10,f'G5 served gap>=10, UNSCALED prob (counterfactual): {tag}','p_unscaled')
    # all strict rows with qa<=30 no gap filter
    allr=dedupe(sub)
    gr(allr,f'all rows, served prob: {tag}','p_served')
    gr(allr,f'all rows, unscaled prob: {tag}','p_unscaled')
    # gap picked on unscaled
    sub2=dedupe([r for r in sub if abs(r['p_unscaled']-r['market_fair_prob'])*100>=10])
    gr(sub2,f'gap>=10 on UNSCALED prob, unscaled prob: {tag}','p_unscaled')
    gr(sub2,f'gap>=10 on UNSCALED prob, served prob: {tag}','p_served')
