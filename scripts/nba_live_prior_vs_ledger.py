import json,glob,re,numpy as np,pandas as pd
NAMES=eval(re.search(r'NAMES = (\{.*?\})\n',open('<scratch>/names_src.py').read()).group(1))
e=pd.read_pickle('<scratch>/served.pkl'); e['p_served']=1/(1+np.exp(-e.sim_margin/6.5))
e['p_shr']=1/(1+np.exp(-0.1*np.log(e.p/(1-e.p)))); e['p_file']=(0.75*e.p+0.25/(1+np.exp(-e.margin/6.0))).clip(.03,.97)
G={(r.date,r.h,r.a):r for r in e.itertuples()}
rows=[]
for f in sorted(glob.glob('<scratch>/led/2026-*.json')):
    for d,hn,an,ev,per,clk,hs,as_,mf,mp,qa in json.load(open(f)):
        g=G.get((d,NAMES.get(hn),NAMES.get(an)))
        if g is None or per>4 or (qa is not None and qa>120): continue
        el=(per-1)*12+(720-clk)/60
        if el<0.5 or el>47.5: continue
        left=48-el; sp=1/(1+np.exp(-(hs-as_)/(6+0.35*left))); w=el/48
        rows.append(dict(date=d,ev=ev,per=per,left=left,y=g.y,mkt=mf,nat=mp,**{k:(1-w)*getattr(g,k)+w*sp for k in ('p_file','p_shr','p_served')}))
t=pd.DataFrame(rows); print(len(t),t.ev.nunique(),'games')
t=t.dropna(subset=['mkt'])
t['lb']=pd.cut(t.left,[0,12,24,36,48])
rng=np.random.default_rng(9)
def cb(sub,a):
    d=((sub[a]-sub.y)**2-(sub.mkt-sub.y)**2).groupby(sub.ev).mean().values
    bs=[d[rng.integers(0,len(d),len(d))].mean() for _ in range(1000)]; return round(d.mean(),4),np.percentile(bs,[2.5,97.5]).round(4).tolist(),len(d)
for half,sub in (('Oct-Nov (11-18..11-30 here)',t[t.date<'2026-12-01']),('check Dec 12-01..12-23',t[t.date>='2026-12-01'])):
    print('==',half,sub.ev.nunique())
    for col,grp in (('per','by quarter'),('lb','by minutes left')):
        for b,x in sub.groupby(col,observed=True):
            print(' ',grp,b,'file',cb(x,'p_file'),'shrunk',cb(x,'p_shr'),'served',cb(x,'p_served'))
x=t[t.nat.notna()]; print('native resim vs market all',cb(x,'nat'))
print('served vs market, all ticks',cb(t,'p_served'))
