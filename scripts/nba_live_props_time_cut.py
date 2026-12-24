"""Time-in-game cut of the live prop re-sim vs the books (area nba-props, 2026-12-24). Usage: python scripts/nba_live_props_time_cut.py <dir containing rows_full.csv from grade_nba_live_props_window.py --dump-rows>"""
import pandas as pd, numpy as np, sys
D=sys.argv[1]
df=pd.read_csv(D+'/rows_full.csv'); df['d']=df.t.str[:10]
df['gap']=df.p_model-df.p_books
df['dB']=(df.p_model-df.y)**2-(df.p_books-df.y)**2
# side the model prefers vs books; realised edge: y - p_books on model's side for |gap|>=.05
df['side_y']=np.where(df.gap>0,df.y,1-df.y); df['side_b']=np.where(df.gap>0,df.p_books,1-df.p_books)
df['real']=df.side_y-df.side_b
rng=np.random.default_rng(7)
def ci(x,col):
    g=x.groupby('event_id')[col].agg(['sum','count']); s=g['sum'].values;c=g['count'].values;m=len(s)
    b=[s[i].sum()/c[i].sum() for i in (rng.integers(0,m,m) for _ in range(1500))]
    return np.percentile(b,[2.5,97.5])
order=['0-25','25-50','50-75','75-95','95-100','ot']
print('clock = share of regulation elapsed (%) at the quote; dB = Brier(model)-Brier(books) (+ = model worse); real = realised edge in pp on the model-preferred side when |gap|>=5pp')
for lab,sub in (('all quote ages',df),('quote <=120s',df[df.age_s<=120]),('quote <=30s',df[df.age_s<=30])):
    print('==',lab)
    for c in order:
        x=sub[sub.clock==c]
        if len(x)<300: continue
        l,h=ci(x,'dB'); e=x[x.gap.abs()>=0.05]
        r=('real %+.1f'%(100*e.real.mean()) if len(e)>200 else 'real n/a')+' [n=%d, games %d]'%(len(e),e.event_id.nunique())
        if len(e)>200: rl,rh=ci(e,'real'); r='real %+.1f [%+.1f,%+.1f] n=%d'%(100*e.real.mean(),100*rl,100*rh,len(e))
        print(f'  {c:7s} n={len(x):6d} games={x.event_id.nunique():3d} dB={x.dB.mean():+.4f} [{l:+.4f},{h:+.4f}]  {r}')
# by market group x early/late
print('== by group x half (quote<=120s)')
s=df[df.age_s<=120].assign(half=lambda x: np.where(x.clock.isin(['0-25','25-50']),'first half','second half+'))
for (g,h),x in s.groupby(['group','half']):
    if len(x)<500: continue
    l,hh=ci(x,'dB'); print(f'  {g:9s} {h:11s} n={len(x):6d} dB={x.dB.mean():+.4f} [{l:+.4f},{hh:+.4f}]')
