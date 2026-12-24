import re,numpy as np,pandas as pd
txt=open('<scratch>/sim_raw2.txt').read().split('## ')[1:]
def num(l):
    m=re.search(r': (-?[0-9.]+)',l); return float(m.group(1)) if m else np.nan
rows=[]
for blk in txt:
    ls=blk.strip().split('\n'); d,h,a=ls[0].split(); r=dict(date=d,h=h,a=a)
    for l in ls[1:]:
        for k in ('home_injuries_out','away_injuries_out','margin_w','anchored_margin','model_margin_raw','market_spread'):
            if l.startswith('"%s"'%k) and k not in r: r[k]=num(l)
        if l.startswith('"margin_mean"') and 'sim_margin' not in r: r['sim_margin']=num(l)
        if l.startswith('"market_home_spread"') and 'sim_line' not in r: r['sim_line']=num(l)
        if l.startswith('"home_b2b"'): r['hb2b']=('true' in l)
        if l.startswith('"away_b2b"'): r['ab2b']=('true' in l)
    rows.append(r)
s=pd.DataFrame(rows); e=pd.read_pickle('<scratch>/served.pkl').drop(columns=[c for c in ('sim_margin','margin_w','anch') if c in pd.read_pickle('<scratch>/served.pkl').columns]).merge(s,on=['date','h','a'])
print(len(e)); print(e[['sim_margin','anchored_margin','model_margin_raw','market_spread','sim_line','margin_w']].describe().round(2).loc[['count','mean','std']])
e['am']=e.hs-e.as_; e['line']=e.mm  # consensus home margin
e['y_dev']=e.am-e.line
e['served_dev']=e.sim_margin-e.line
e['late_move']=e.line-(-e.market_spread)      # consensus minus the line the sim anchored to
e['inj']=e.home_injuries_out-e.away_injuries_out; e['hb2b']=e.get('hb2b',False); e['ab2b']=e.get('ab2b',False); e['b2b']=e.hb2b.fillna(False).astype(int)-e.ab2b.fillna(False).astype(int)
e['raw_dev']=e.model_margin_raw-(-e.market_spread)
e['anch_dev']=e.anchored_margin-(-e.market_spread)
print('corr of served_dev with:',e[['served_dev','late_move','inj','b2b','raw_dev','anch_dev']].corr().round(2).served_dev.to_dict())
print('std served_dev',round(e.served_dev.std(),2),'std late_move',round(e.late_move.std(),2),'share served_dev==0',round((e.served_dev.abs()<.01).mean(),2))
fit=e[e.date<'2026-12-01'].dropna(subset=['late_move','inj','b2b','raw_dev']); chk=e[(e.date>='2026-12-01')].dropna(subset=['late_move','inj','b2b','raw_dev'])
rng=np.random.default_rng(1)
feats=['late_move','inj','b2b','raw_dev','served_dev']
def ols(df,fs):
    X=np.c_[np.ones(len(df)),df[fs].values]; return np.linalg.lstsq(X,df.y_dev.values,rcond=None)[0]
b=ols(fit,feats); bs=np.array([ols(fit.iloc[rng.integers(0,len(fit),len(fit))],feats) for _ in range(1000)])
print('FIT n',len(fit),'coefs'); 
for f,c,lo,hi in zip(['const']+feats,b,np.percentile(bs,2.5,axis=0),np.percentile(bs,97.5,axis=0)): print(' ',f,round(c,3),[round(lo,3),round(hi,3)],'KEEP' if lo>0 or hi<0 else '')
e.to_pickle('<scratch>/dec.pkl')
