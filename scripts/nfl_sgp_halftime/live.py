import pandas as pd, numpy as np, json, subprocess, re, sys, itertools
from model import *
from scipy.stats import norm
df=pd.read_pickle('pgw.pkl')
MIN={'pa':10,'pc':6,'py':60,'ptd':0.5,'pint':0.3,'ra':3,'ry':10,'rtd':0.2,'tgt':2,'rec':1.5,'rey':15}
MK={'Passing Yards':'py','Passing Attempts':'pa','Passing Completions':'pc','Passing TDs':'ptd','Interceptions':'pint','Rushing Attempts':'ra','Rushing Yards':'ry','Receptions':'rec','Receiving Yards':'rey'}
# fits on all data through 2025 for live; train<=2023 for calibration/corr
def fitall(d): 
    return {s:fit(d[(d[f'pri_{s}']>=MIN[s])&(d.ngames>=3)],s) for s in STATS}
F=fitall(df[df.season<=2025])
# pairwise residual correlation on 2024-25 held out (fit<=2023)
F23=fitall(df[df.season<=2023]); te=df[df.season>=2024]
res={}
k=np.arange(0,300)
for s in ('py','pa','pc','ptd','pint','ra','ry','rec','rey','tgt'):
    e=te[(te[f'pri_{s}']>=MIN[s])&(te.ngames>=3)]; b,a=F23[s]; mu=np.exp(np.clip(feats(e,s)@b,-8,6)); h1=e[f'{s}_h1'].values; fin=h1+e[f'{s}_h2'].values
    line=np.where(e[f'pri_{s}'].values<1,0.5,np.floor(e[f'pri_{s}'].values)+0.5)
    p=np.array([nbpmf(k,mu[i],a)[k>int(np.floor(line[i]-h1[i]))].sum() for i in range(len(e))]); y=(fin>line).astype(float)
    res[s]=pd.DataFrame({'game_id':e.game_id.values,'pid':e.pid.values,'team':e.team.values,'r':y-p})
def pair_corr(s1,s2,same_team,pid_same=False):
    a,b=res[s1],res[s2]
    m=a.merge(b,on='game_id',suffixes=('1','2'))
    m=m[(m.pid1!=m.pid2)]
    m=m[(m.team1==m.team2)==same_team]
    return float(np.corrcoef(m.r1,m.r2)[0,1]) if len(m)>200 else 0.0
def pgames(name,team):
    last=name.split()[-1].lower().replace('.','')
    d=df[(df.team==team)&(df.season>=2025)&df.name.str.lower().str.replace('.','',regex=False).str.endswith(last)]
    return d
def prior_for(name,team,s):
    d=pgames(name,team)
    if d.empty: return None
    d=d.sort_values(['season','week']); full=(d[f'{s}_h1']+d[f'{s}_h2']).tail(8)
    return float(full.mean()), len(full), d.pid.iloc[-1]
def espn():
    subprocess.run(['curl','-s','-m','20','https://site.api.espn.com/apis/site/v2/sports/football/nfl/summary?event=401873140','-o','sum.json'])
    s=json.load(open('sum.json')); h=s['header']['competitions'][0]
    st={'detail':h['status']['type']['detail'],'score':{c['team']['abbreviation']:int(c['score']) for c in h['competitors']}}
    box={}
    for tp in s['boxscore']['players']:
        T=tp['team']['abbreviation']
        for cat in tp['statistics']:
            for a in cat['athletes']:
                n=a['athlete']['displayName']; lab=cat['labels']; v=a['stats']; d=dict(zip(lab,v)); x=box.setdefault((n,T),{})
                if cat['name']=='passing': ca=d['C/ATT'].split('/'); x.update(pc=int(ca[0]),pa=int(ca[1]),py=int(d['YDS']),ptd=int(d['TD']),pint=int(d['INT']))
                if cat['name']=='rushing': x.update(ra=int(d['CAR']),ry=int(d['YDS']),rtd=int(d['TD']))
                if cat['name']=='receiving': x.update(rec=int(d['REC']),rey=int(d['YDS']),tgt=int(d['TGTS']))
    return st,box
if __name__=='__main__':
    st,box=espn(); print(st)
    subprocess.run("ssh syndicate-ro 'cat /home/mostgood/syndicate-prod/data/nfl_source/data/book_grid/book_grid_inplay_2026-12-24.json' > bgi.json",shell=True)
    g=json.load(open('bgi.json')); print('grid',g['grid_generated_at'])
    hs=st['score']; mar={'PHI':hs['PHI']-hs['HOU'],'HOU':hs['HOU']-hs['PHI']}; spr={'PHI':-3.5 if False else 0}
    # pregame spread for 2026_16_HOU_PHI from sched
    sc=pd.read_csv('../sched.csv'); r=sc[sc.game_id=='2026_16_HOU_PHI'].iloc[0]; spread_home=float(r.spread_line); tot=float(r.total_line)
    team_spr={'PHI':spread_home,'HOU':-spread_home}
    rows=[]
    for c in g['cards']:
        pn=c.get('player_name'); mk=MK.get(c.get('market'))
        if not pn or not mk or c['segment']!='full': continue
        T='HOU' if c.get('player_side')=='away' else 'PHI'
        pr=prior_for(pn,T,mk)
        if pr is None or pr[1]<3 or pr[0]<MIN[mk]: continue
        a=box.get((pn,T),{}).get(mk,0)
        b,al=F[mk]
        X=np.array([1,np.log(max(pr[0],0.05)/2),a,mar[T]/10,(tot-44)/10,team_spr[T]/10])
        po=p_over(b,al,X,a,c['line'],'over')
        side=c['side']; p=po if side=='over' else 1-po
        q=c['quote']; bp=q.get('book_prices') or {}
        rows.append(dict(player=pn,team=T,stat=mk,market=c['market'],side=side,line=c['line'],actual=a,prior=round(pr[0],1),our=p,fair=q.get('fair_probability'),best=q.get('price'),book=q.get('bookmaker'),dk=bp.get('draftkings'),fan=bp.get('fanatics'),age=q.get('book_age_seconds')))
    R=pd.DataFrame(rows); R['gap']=R.our-R.fair
    R.to_pickle('pool.pkl'); pd.set_option('display.width',250)
    print(len(R),'legs scored'); print(R.sort_values('our',ascending=False).head(30).round(3).to_string())
