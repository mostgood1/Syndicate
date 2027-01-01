import json,numpy as np,collections
per=json.load(open('/home/syndicate-dev/scratch_soccer/fdbt_per.json'))
rng=np.random.default_rng(7)
arms=['FROZEN','GOALS','FDXG','PROXY']
def ci(rows,a,b,m):
    d=np.array([r[a+'_'+m]-(r[b+'_'+m] if b in arms else r[b]) for r in rows if (a+'_'+m) in r and ((b+'_'+m) in r if b in arms else b in r)])
    if len(d)<10: return 'n<10'
    bs=[rng.choice(d,len(d)).mean() for _ in range(2000)]
    return '%+.4f [%+.4f,%+.4f] n=%d'%(d.mean(),np.percentile(bs,2.5),np.percentile(bs,97.5),len(d))
groups=[('POOLED',per)]+[(l,[r for r in per if r['lg']==l]) for l in ['epl','la_liga','bundesliga','serie_a','ligue_1']]
for name,rows in groups:
    print('==',name,len(rows))
    for m in ['1x2','tot','t25','ah']:
        for a,b in [('FDXG','FROZEN'),('FDXG','GOALS'),('GOALS','FROZEN'),('PROXY','FROZEN'),('FDXG','PROXY')]:
            print(f'  {m:4s} {a} - {b}:',ci(rows,a,b,m))
    for m,mk in [('1x2','mk_1x2'),('t25','mk_t25'),('ah','mk_ah')]:
        for a in ['FROZEN','GOALS','FDXG']:
            print(f'  vs market {m} {a}-MKT:',ci(rows,a+'_'+m,mk,'') if False else (lambda: (lambda d:'%+.4f [%+.4f,%+.4f] n=%d'%(d.mean(),*np.percentile([rng.choice(d,len(d)).mean() for _ in range(2000)],[2.5,97.5]),len(d)))(np.array([r[a+'_'+m]-r[mk] for r in rows if a+'_'+m in r and mk in r])))())
