exec(open('anchor_test.py').read().split("for sp in ('ncaab','wncaab','nba'):")[0])
import json,glob,difflib,datetime as dt
norm=lambda s:''.join(c for c in s.lower() if c.isalnum() or c==' ')
names={}
for f in glob.glob('le/ncaab/*.jsonl'):
    for l in open(f):
        r=json.loads(l)
        if r['event_id'] not in names: names[r['event_id']]=(r['home_name'],r['away_name'],r['observed_at'])
q=json.load(open('../pregame/qlog_men.json'))
P=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
cl={}
byct={}
for k,v in q.items(): byct.setdefault(int(v['ct']//86400),[]).append((k,v))
for eid,(h,a,ob) in names.items():
    t=P(ob);best=(0,None)
    for dd in (int(t//86400)-1,int(t//86400),int(t//86400)+1):
        for k,v in byct.get(dd,[]):
            if not (0<t-v['ct']<4*3600 or abs(t-v['ct'])<3*3600): continue
            s=min(difflib.SequenceMatcher(None,norm(h),norm(v['h'])).ratio(),difflib.SequenceMatcher(None,norm(a),norm(v['a'])).ratio())
            if s>best[0]: best=(s,v['close'])
    if best[0]>=0.82: cl[eid]=best[1]
print('events with a closing line',len(cl),'of',len(names))
d_all=prep('ncaab');d_all['close']=d_all.game.astype(str).map(cl);d=d_all[d_all.reading_age<=90].copy()
s0=d.drop_duplicates('game');print('games with both',s0.close.notna().sum(),'of',len(s0))
d.drop(d.index[d.close.isna()],inplace=True)
d['g0c']=d.o0-d.close;d['gap_first']=d.gap-d.g0*d.share;d['gap_close']=d.gap-d.g0c*d.share
print('first-live-line vs closing line at the start reading: mean diff',(d.m0-d.close).mean().round(3),'SD',(d.m0-d.close).std().round(2))
for st in ('fit','check'):
    c=d[d.set==st]
    for lo,hi in ((30,41),(20,30),(10,20)):
        z=c[(c.x>=lo)&(c.x<hi)]
        print(st,f'{lo}-{hi}','RMSE to final of number: today',np.sqrt(((z.ours-z.final)**2).mean()).round(2),'first-line discount',np.sqrt(((z.ours-z.g0*z.share-z.final)**2).mean()).round(2),'closing-line discount',np.sqrt(((z.ours-z.g0c*z.share-z.final)**2).mean()).round(2),'line',np.sqrt(((z.mid-z.final)**2).mean()).round(2))
rngs=np.random.default_rng(20270101)
def stat(c,lab):
    c=c[(c.entry_age<=120)];c=c[((c.side=='over')&(c.gap_used>0))|((c.side=='under')&(c.gap_used<0))]
    c=c.sort_values('x',ascending=False).groupby(['game','side']).head(1).dropna(subset=['ret'])
    g=c.groupby('game').ret.agg(['sum','count']);s=g['sum'].values;cn=g['count'].values;n=len(g)
    if n<15: return f"{lab} too few"
    idx=rngs.integers(0,n,(2000,n));m=s[idx].sum(1)/cn[idx].sum(1);return f"{lab:34s} games {n:4d} return {100*s.sum()/cn.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]"
for st in ('fit','check'):
    c=d[d.set==st]
    for lab,col in (('today',"gap"),('first-line discount','gap_first'),('closing-line discount','gap_close')):
        z=c[c[col].abs()>=5].copy();z['gap_used']=z[col]
        print(st,stat(z,lab))
