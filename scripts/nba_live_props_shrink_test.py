import pandas as pd, numpy as np, sys
D=sys.argv[1]
df=pd.read_csv(D+'/rows_full.csv'); df['d']=df.t.str[:10]
rng=np.random.default_rng(1)
def fit(x): 
    a=((x.p_model-x.p_books)*(x.y-x.p_books)).sum(); b=((x.p_model-x.p_books)**2).sum(); return a/b
def sc(x,k): return ((x.p_books+k*(x.p_model-x.p_books)-x.y)**2)
def boot(x,k,n=2000):
    # diff in per-game mean sums: shrink - books
    x=x.assign(diff=sc(x,k)-sc(x,0)); g=x.groupby('event_id')['diff'].agg(['sum','count'])
    s=g['sum'].values; c=g['count'].values; m=len(s)
    out=[]
    for _ in range(n):
        i=rng.integers(0,m,m); out.append(s[i].sum()/c[i].sum())
    return x['diff'].mean(), np.percentile(out,[2.5,97.5])
for name,sub in (('all',df),('age<=120',df[df.age_s<=120]),('age<=30',df[df.age_s<=30])):
    ds=sorted(sub.d.unique()); print('==',name,len(sub),'rows',len(ds),'dates',sub.event_id.nunique(),'games','k*(all)=%.3f'%fit(sub))
    cut=ds[len(ds)//2]
    tr=sub[sub.d<cut]; te=sub[sub.d>=cut]; k=fit(tr)
    print(' split at',cut,'train n',len(tr),'k*=%.3f'%k,'held-out n',len(te))
    for kk,l in((k,'fitted'),(0.2,'0.2'),(1.0,'raw model')):
        m,ci=boot(te,kk); print('   %-9s k=%.3f  dBrier vs books %+.4f [%+.4f,%+.4f]'%(l,kk,m,*ci))
    # k fitted per fold by 4 date blocks (leave-one-block-out)
    blocks=np.array_split(ds,4); res=[]
    for b in blocks:
        te=sub[sub.d.isin(b)]; tr=sub[~sub.d.isin(b)]; k=fit(tr); res.append((b[0],b[-1],round(k,3),round(sc(te,k).mean()-sc(te,0).mean(),5)))
    print(' leave-block-out (start,end,k*,dBrier):',res)
    # bootstrap CI for k* clustered
    g=sub.assign(a=(sub.p_model-sub.p_books)*(sub.y-sub.p_books),b=(sub.p_model-sub.p_books)**2).groupby('event_id')[['a','b']].sum()
    A=g.a.values;B=g.b.values;m=len(A);ks=[]
    for _ in range(2000): i=rng.integers(0,m,m); ks.append(A[i].sum()/B[i].sum())
    print(' k* 95%% CI (game-clustered): [%.3f, %.3f]'%tuple(np.percentile(ks,[2.5,97.5])))
    for g_,x in sub.groupby('group'): print('   ',g_,len(x),'k*=%.3f'%fit(x))
