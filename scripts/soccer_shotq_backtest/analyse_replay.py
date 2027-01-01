import json,numpy as np,sys
per=json.load(open('/home/syndicate-dev/scratch_soccer/replay_per.json'))
rng=np.random.default_rng(11)
def ci(rows,a,b,m):
    d=np.array([r[f'{a}_{m}']-r[f'{b}_{m}'] for r in rows if f'{a}_{m}' in r and f'{b}_{m}' in r])
    if len(d)<10: return 'n<10'
    bs=np.percentile([rng.choice(d,len(d)).mean() for _ in range(2000)],[2.5,97.5])
    return '%+.4f [%+.4f,%+.4f] n=%d'%(d.mean(),bs[0],bs[1],len(d))
def mk(rows,a,m,k):
    d=np.array([r[f'{a}_{m}']-r[k] for r in rows if f'{a}_{m}' in r and k in r])
    bs=np.percentile([rng.choice(d,len(d)).mean() for _ in range(2000)],[2.5,97.5])
    return '%+.4f [%+.4f,%+.4f]'%(d.mean(),bs[0],bs[1])
for blk in ['A','B']:
    R=[r for r in per if r['blk']==blk]
    for name,rows in [('POOLED',R)]+[(l,[r for r in R if r['lg']==l]) for l in ['epl','la_liga','bundesliga','serie_a','ligue_1']]:
        print('== block',blk,name,len(rows))
        for m in ['1x2','tot','ah']:
            for a,b in [('PROXY','FROZEN'),('GOALS','FROZEN'),('ORACLE','FROZEN'),('PROXY','GOALS')]:
                print(f'  {m:4s} {a}-{b}:',ci(rows,a,b,m))
        if name=='POOLED':
            for a in ['FROZEN','GOALS','PROXY','ORACLE']:
                print('  vs close 1x2',a,mk(rows,a,'1x2','mk_1x2'),' t25',mk(rows,a,'t25','mk_t25'))
