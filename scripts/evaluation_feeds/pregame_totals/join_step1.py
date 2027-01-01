import json,difflib,statistics,datetime as dt,collections,sys
import numpy as np,pandas as pd
P=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00').replace(' ','T')).timestamp()
F=pd.read_csv('/home/syndicate-dev/syndicate_private/college/men_features.csv');FIN=json.load(open('finals.json'))
norm=lambda s:''.join(c for c in s.lower() if c.isalnum() or c==' ')
# ESPN index by ET date
byd=collections.defaultdict(list)
for gid,g in FIN.items(): byd[g['d']].append((gid,norm(g['h']),norm(g['a'])))
def et_date(ts): return (dt.datetime.fromtimestamp(ts,dt.timezone.utc)-dt.timedelta(hours=5)).date()
def match(h,a,ts):
    d0=et_date(ts);best=(0,None)
    for k in (-1,0,1):
        for gid,eh,ea in byd.get(str(d0+dt.timedelta(days=k)),[]):
            s=min(difflib.SequenceMatcher(None,norm(h),eh).ratio(),difflib.SequenceMatcher(None,norm(a),ea).ratio())
            s2=min(difflib.SequenceMatcher(None,norm(h),ea).ratio(),difflib.SequenceMatcher(None,norm(a),eh).ratio())
            if max(s,s2)>best[0]: best=(max(s,s2),gid)
    return best[1] if best[0]>=0.82 else None
rows={}
# 2025-26 snapshots
best=json.load(open('../menspre/men_pre_best.json'));ser=json.load(open('../menspre/men_pre_series.json'))
st=collections.Counter()
for eid,v in best.items():
    if v['ct']-v['S']>3600: st['snap_too_early']+=1;continue
    if len(v['bks'])<3: st['snap_lt3books']+=1;continue
    gid=match(v['h'],v['a'],v['ct'])
    if not gid: st['snap_nomatch']+=1;continue
    close=statistics.median([x[1] for x in v['bks']])
    opn=None
    for S,m,n in sorted(ser[eid]):
        if v['ct']-S>=3*3600 and n>=3: opn=m;break
    if gid in rows: continue
    rows[gid]=dict(src='snap',close=close,open=opn,n=len(v['bks']))
q=json.load(open('qlog_men.json'))
for eid,v in q.items():
    gid=match(v['h'],v['a'],v['ct'])
    if not gid: st['log_nomatch']+=1;continue
    if gid in rows: st['dup']+=1;continue
    rows[gid]=dict(src='log',close=v['close'],open=v['open'],n=v['n'])
print(dict(st),len(rows))
F['gid']=F.game_id.astype(str)
D=F[F.gid.isin(rows)&F.gid.isin(FIN)].copy()
D['close']=D.gid.map(lambda g:rows[g]['close']);D['open']=D.gid.map(lambda g:rows[g]['open']);D['src']=D.gid.map(lambda g:rows[g]['src'])
D['final']=D.gid.map(lambda g:FIN[g]['hs']+FIN[g]['as_']);D['miss']=D.final-D.close
D['f8_move']=D.close-D.open
D['set']=np.where(D.date_et<='2026-02-10','fit',np.where(D.date_et<='2026-03-15','confirm',np.where((D.date_et>='2026-11-09')&(D.date_et<='2026-12-21'),'test','out')))
D=D[D.set!='out'].copy();D['season_fe']=(D.season==2027).astype(float)
print(D.groupby('set').size().to_dict(),'sd miss by set',D.groupby('set').miss.std().round(2).to_dict())
D.to_csv('step1_frame.csv',index=False)
