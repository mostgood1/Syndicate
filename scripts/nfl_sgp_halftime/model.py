import pandas as pd, numpy as np
from scipy.optimize import minimize
from scipy.special import gammaln
STATS=['pa','pc','py','ptd','pint','ra','ry','rtd','tgt','rec','rey']
def build():
    m=pd.read_pickle('pg_half.pkl')
    base=m[['game_id','pid','season','week','team','opp','name','home','spread','tot','hh','ha']].drop_duplicates(['game_id','pid'])
    p=m.pivot_table(index=['game_id','pid'],columns='half',values=STATS,aggfunc='sum',fill_value=0)
    p.columns=[f'{s}_{h}' for s,h in p.columns]; p=p.reset_index()
    df=base.merge(p,on=['game_id','pid'])
    df=df.sort_values(['pid','season','week'])
    return df
def add_prior(df,N=8):
    for s in STATS:
        full=df[f'{s}_h1']+df[f'{s}_h2']
        df[f'pri_{s}']=df.groupby('pid')[s+'_h1'].transform(lambda x:0)  # placeholder
        df[f'pri_{s}']=full.groupby(df.pid).transform(lambda x:x.shift(1).rolling(N,min_periods=3).mean())
    df['ngames']=df.groupby('pid').cumcount()
    ishome=(df.team==df.home)
    df['mar']=np.where(ishome,df.hh-df.ha,df.ha-df.hh).clip(-21,21)
    df['spr']=np.where(ishome,df.spread,-df.spread)
    df['totc']=(df.tot-44).fillna(0); df['spr']=df.spr.fillna(0)
    return df
def feats(d,s):
    X=np.column_stack([np.ones(len(d)),np.log(np.maximum(d[f'pri_{s}'].values,0.05)/2),d[f'{s}_h1'].values,d.mar.values/10,d.totc.values/10,d.spr.values/10])
    return X
def fit(d,s):
    X=feats(d,s); y=d[f'{s}_h2'].values
    def nll(b):
        eta=np.clip(X@b,-8,6); mu=np.exp(eta); return (mu-y*eta).sum()+0.01*(b[1:]**2).sum()
    b=minimize(nll,np.array([0,1,0,0,0,0.]),method='L-BFGS-B').x
    mu=np.exp(np.clip(X@b,-8,6)); a=max(((y-mu)**2-mu).sum()/(mu**2).sum(),1e-3)
    return b,a
def nbpmf(k,mu,a):
    r=1/a; p=r/(r+mu)
    return np.exp(gammaln(k+r)-gammaln(r)-gammaln(k+1)+r*np.log(p)+k*np.log(1-p))
def p_over(b,a,row_feats,h1,line,side='over'):
    mu=float(np.exp(np.clip(row_feats@b,-8,6))); need=int(np.floor(line-h1))  # H2 must exceed line-h1 -> H2>=floor(line-h1)+1
    k=np.arange(0,400); pm=nbpmf(k,mu,a); 
    po=pm[k>need].sum()
    return po if side=='over' else 1-po
if __name__=='__main__':
    df=add_prior(build()); df.to_pickle('pgw.pkl')
    tr=df[(df.season<=2023)]; te=df[(df.season>=2024)]
    out=[]
    minpri={'pa':10,'pc':6,'py':60,'ptd':0.5,'pint':0.3,'ra':3,'ry':10,'rtd':0.2,'tgt':2,'rec':1.5,'rey':15}
    for s in STATS:
        t=tr[(tr[f'pri_{s}']>=minpri[s])&(tr.ngames>=3)]; e=te[(te[f'pri_{s}']>=minpri[s])&(te.ngames>=3)]
        b,a=fit(t,s)
        X=feats(e,s); mu=np.exp(np.clip(X@b,-8,6)); h1=e[f'{s}_h1'].values; fin=h1+e[f'{s}_h2'].values
        pri=e[f'pri_{s}'].values; line=np.floor(pri)+0.5 if s in('ptd','pint','rtd') else np.floor(pri)+0.5
        line=np.where(pri<1,0.5,line)
        ps=[]
        k=np.arange(0,400)
        for i in range(len(e)):
            pm=nbpmf(k,mu[i],a); need=int(np.floor(line[i]-h1[i])); ps.append(pm[k>need].sum())
        ps=np.array(ps); y=(fin>line).astype(float)
        for side,pp,yy in (('over',ps,y),('under',1-ps,1-y)):
            out.append(pd.DataFrame({'stat':s,'side':side,'p':pp,'y':yy}))
        print(s,len(e),'coefs',np.round(b,2),'alpha',round(a,2),'brier over',round(((ps-y)**2).mean(),4),'base',round(((y.mean()-y)**2).mean(),4),flush=True)
    o=pd.concat(out); o['bin']=pd.cut(o.p,[0,.4,.5,.55,.6,.65,.7,.75,.8,.9,1.0])
    print(o.groupby('bin',observed=True).agg(n=('y','size'),stated=('p','mean'),hit=('y','mean')).round(3).to_string())
    hi=o[o.p>=0.6]; print('stated>=60%:',len(hi),'stated',round(hi.p.mean(),3),'hit',round(hi.y.mean(),3))
