import sys,glob,os,numpy as np,pandas as pd
from pathlib import Path
sys.path.insert(0,'.')
from syndicate.features.shared import nba_team_inputs as t
root=Path(sys.argv[1])
dates=sorted(p.split('player_checks_')[1][:-4] for p in glob.glob(str(root)+'/rotation_stints/player_checks_*.csv'))
res={}
for mode in ['0','1']:
    t.STARTER_MIN_PLAYED=int(os.environ.get('MP','2'))
    os.environ[t.STARTER_PLAYED_DENOM_ENV]=mode
    rows=[]
    for d in dates:
        if not('2026-11-18'<=d<='2026-12-20'):continue
        a=pd.read_csv(root/f'rotation_stints/player_checks_{d}.csv')
        a=a[['team','player_name','starter','event_id','box_minutes']]
        b=t.build_starters(processed_root=root,date_str=d,slate_phase='regular')
        m=a.merge(b[['team_tri','player_name','starter_prob','is_starter']],left_on=['team','player_name'],right_on=['team_tri','player_name'],how='left')
        m['date']=d; rows.append(m)
    res[mode]=pd.concat(rows)
o,n=res['0'],res['1']
def stats(df):
    has=df.starter_prob.notna()
    d=df[has]
    br=((d.starter_prob-d.starter)**2).mean()
    ac=((d.starter_prob>=0.6)==(d.starter==1)).mean()
    st=d[d.starter==1]
    return dict(n=len(df),no_prob=int((~has).sum()),brier=round(br,4),acc=round(ac,4),starters=len(st),starters_flagged_non=int((st.starter_prob<0.6).sum()),nonst_flagged_st=int(((d.starter==0)&(d.starter_prob>=0.6)).sum()))
print('old',stats(o)); print('new',stats(n))
# game-clustered bootstrap of brier diff
m=o[['event_id','team','player_name','starter','starter_prob']].merge(n[['event_id','team','player_name','starter_prob']],on=['event_id','team','player_name'],suffixes=('_o','_n'))
m=m.dropna(); m['d']=(m.starter_prob_n-m.starter)**2-(m.starter_prob_o-m.starter)**2
g=m.groupby('event_id').d.agg(['sum','count'])
rng=np.random.default_rng(1); ids=np.arange(len(g)); bs=[]
for _ in range(2000):
    s=rng.choice(ids,len(ids)); bs.append(g['sum'].values[s].sum()/g['count'].values[s].sum())
print('brier diff new-old',round(m.d.mean(),4),'95% CI',np.percentile(bs,[2.5,97.5]).round(4),'games',len(g))
# curry 12-10
for mode,df in res.items():
    x=df[(df.date=='2026-12-10')&df.player_name.str.contains('Curry')]; print(mode,x[['player_name','starter','starter_prob']].values.tolist())
