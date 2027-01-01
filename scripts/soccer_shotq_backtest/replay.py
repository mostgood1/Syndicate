import sys, csv, math, datetime as dt, json, random
import pathlib; sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]))
import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson
from syndicate.features.soccer.features.loaders import compute_team_ratings, match_team_name
S='/home/syndicate-dev/scratch_soccer/'
LG={'epl':'E0','la_liga':'SP1','bundesliga':'D1','serie_a':'I1','ligue_1':'F1'}
SHOTS_W=(-0.142,0.075,0.070,0.296)
def fnum(x):
    try: return float(x)
    except: return None
def fd_rows(path):
    out=[]
    for x in csv.DictReader(open(path,encoding='utf-8-sig')):
        if not x.get('FTHG'): continue
        x['day']=dt.datetime.strptime(x['Date'],'%d/%m/%Y').date().isoformat()
        out.append(x)
    return out
def ur(path):
    return list(csv.DictReader(open(path)))
def team_row(team,day,xf,xa,gf,ga):
    return dict(team=team,date=day+' 12:00:00',xg_for=xf,xg_against=xa,goals_for=gf,goals_against=ga,points=3.0 if gf>ga else (1.0 if gf==ga else 0.0))
res={}
per=[]
for lg,c in LG.items():
    CUT='2025-10-31'
    full=ur(S+f'th_all/{lg}_2024.csv')+ur(S+f'th_all/{lg}_2025.csv')
    allU=[r for r in full if r['date'][:10]<=CUT]
    frozen=[]
    names=sorted({r['team'] for r in full})
    cache={}
    def mp(n):
        if n not in cache: cache[n]=match_team_name(n,names)
        return cache[n]
    m26=fd_rows(S+f'fd/{c}_2526.csv'); m25=fd_rows(S+f'fd/{c}_2425.csv')
    def extra(kind):
        rows=[]
        for m in m26:
            if m['day']<=CUT: continue
            h,a=mp(m['HomeTeam']),mp(m['AwayTeam'])
            if not h or not a: continue
            gh,ga=float(m['FTHG']),float(m['FTAG'])
            if kind=='goals': xh,xa=gh,ga
            elif kind=='fdxg':
                xh,xa=fnum(m['HxG']),fnum(m['AxG'])
                if xh is None: xh,xa=gh,ga
            else:
                hs,hst,as_,ast=[fnum(m[k]) for k in ('HS','HST','AS','AST')]
                if None in (hs,hst,as_,ast): xh,xa=gh,ga
                else:
                    a0,b,cc,d=SHOTS_W
                    xh=max(0,a0+b*hs+cc*hst+d*gh); xa=max(0,a0+b*as_+cc*ast+d*ga)
            rows.append(team_row(h,m['day'],xh,xa,gh,ga)); rows.append(team_row(a,m['day'],xa,xh,ga,gh))
        return rows
    arms={'FROZEN':allU,'GOALS':allU+extra('goals'),'PROXY':allU+extra('proxy'),'ORACLE':full}
    # fit set: 2025-26 + 2026 up to 10-31 (Understat ratings, as of day) ; need ratings per day
    def feats(rows,day,h,a):
        r=compute_team_ratings(rows,as_of=day,window=45)
        if h not in r or a not in r: return None
        if r[h]['matches']<5 or r[a]['matches']<5: return None
        return (r[h]['attack_rating'],r[h]['defense_rating'],r[a]['attack_rating'],r[a]['defense_rating'])
    fit=[]
    for m in m25:
        h,a=mp(m['HomeTeam']),mp(m['AwayTeam'])
        if not h or not a: continue
        f=feats(allU,m['day'],h,a)
        if f: fit.append((f,int(m['FTHG']),int(m['FTAG'])))
    X=np.array([f for f,_,_ in fit]); gh=np.array([g for _,g,_ in fit]); ga=np.array([g for _,_,g in fit])
    def nll(p):
        mu,eta,k=p
        lh=mu+eta+k*(X[:,0]-X[:,3]); la=mu+k*(X[:,2]-X[:,1])
        return -(gh*lh-np.exp(lh)+ga*la-np.exp(la)).sum()
    p=minimize(nll,[0.2,0.2,0.3],method='Nelder-Mead').x
    print(lg,'fit n',len(fit),'mu,eta,k',np.round(p,3),flush=True)
    mu,eta,k=p
    def grid(lh,la,N=12):
        a=poisson.pmf(np.arange(N),np.exp(lh))[:,None]*poisson.pmf(np.arange(N),np.exp(la))[None,:]
        return a/a.sum()
    def nv(*o):
        o=[fnum(x) for x in o]
        if None in o or min(o)<=1: return None
        q=[1/x for x in o]; s=sum(q); return [x/s for x in q]
    for m in m26:
        if m['day']<=CUT: continue
        h,a=mp(m['HomeTeam']),mp(m['AwayTeam'])
        if not h or not a: continue
        H,A=int(m['FTHG']),int(m['FTAG'])
        rec=dict(lg=lg,day=m['day'],blk='A' if m['day']<='2025-12-30' else ('B' if m['day']<='2026-02-28' else 'C'))
        mk=nv(m.get('AvgCH'),m.get('AvgCD'),m.get('AvgCA'))
        out=0 if H>A else (1 if H==A else 2)
        tl=[1.5,2.0,2.5,3.0,3.5]
        ahl=fnum(m.get('AHCh')); ah=nv(m.get('AvgCAHH'),m.get('AvgCAHA'))
        ah_ok=ahl is not None and ah is not None and abs(ahl*2-round(ahl*2))<1e-9
        mt=nv(m.get('AvgC>2.5'),m.get('AvgC<2.5'))
        if mk: rec['mk_1x2']=-math.log(mk[out])
        if mt: rec['mk_t25']=-math.log(mt[0] if H+A>2.5 else mt[1])
        if ah_ok:
            d=H-A+ahl
            if d!=0: rec['mk_ah']=-math.log(ah[0] if d>0 else ah[1])
        for arm,rows in arms.items():
            f=feats(rows,m['day'],h,a)
            if not f: continue
            G=grid(mu+eta+k*(f[0]-f[3]),mu+k*(f[2]-f[1]))
            ph=np.tril(G,-1).sum(); pd_=np.trace(G); pa=np.triu(G,1).sum()
            rec[arm+'_1x2']=-math.log([ph,pd_,pa][out])
            T=G.sum(axis=0)*0; tot=np.array([G[i,j] for i in range(12) for j in range(12)]); idx=np.array([i+j for i in range(12) for j in range(12)])
            ls=[]
            for L in tl:
                po=tot[idx>L].sum(); pu=tot[idx<L].sum()
                if H+A==L: continue
                pov=po/(po+pu)
                ls.append(-math.log(pov if H+A>L else 1-pov))
                if L==2.5: rec[arm+'_t25']=ls[-1]
            rec[arm+'_tot']=float(np.mean(ls))
            if ah_ok:
                dd=np.array([[i-j+ahl for j in range(12)] for i in range(12)])
                pc=G[dd>0].sum(); pl=G[dd<0].sum()
                if H-A+ahl!=0: rec[arm+'_ah']=-math.log(pc/(pc+pl) if H-A+ahl>0 else pl/(pc+pl))
        per.append(rec)
json.dump(per,open(S+'replay_per.json','w'))
print(len(per))
