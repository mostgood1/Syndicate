"""Executability check for live green cells (lane sim-accuracy-scorecard, 2026-12-04).

Usage: py -3 scripts/sim_accuracy/live_lag_check.py <sport> <totals|spreads> <first|repeat|any>
Run live_served_grade.py for the sport first (it caches chips under %TEMP%/claude_acc).
Grades the model at t against the SAME line's fresh fair 45-180 s later, and how far the fair moved toward the model.
"""
import os,json,sys,random,collections,datetime as dt,bisect
T=os.environ['TEMP']+'/claude_acc/'
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'live_served_grade.py')).read().split("rows=[]")[0].split("cf=T+")[0])  # imports + norm
sport=sys.argv[1]; mk_want=sys.argv[2]; mode=sys.argv[3]  # mode first|repeat|any
chips=json.load(open(T+f'chips_{sport}.json')); fin={}
for d,cs in chips.items():
    for c in cs or []:
        try: a=float(c['away']['score']); h=float(c['home']['score'])
        except: continue
        fin.setdefault(d,[]).append((norm(c['home'].get('name')),norm(c['away'].get('name')),h,a))
def final_for(d,home,away):
    hn,an=norm(home),norm(away)
    for dd in (d,str(dt.date.fromisoformat(d)+dt.timedelta(days=1)),str(dt.date.fromisoformat(d)-dt.timedelta(days=1))):
        for h,a,hs,as_ in fin.get(dd,[]):
            if h[:7]==hn[:7] and a[:7]==an[:7]: return hs,as_
    return None
P=f'//wsl.localhost/Ubuntu-24.04/home/amyn/syndicate-prod/data/{sport}_source/data/live_gameline_ledger/'
ts=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
rows=[]
for f in sorted(os.listdir(P)):
    d=f[-16:-6]
    if d<'2026-11-05' or d>'2026-12-02': continue
    for l in open(P+f):
        if '"full"' not in l or f'"{mk_want}"' not in l: continue
        r=json.loads(l)
        if r.get('segment')!='full' or r.get('game_state')!='live' or r.get('market')!=mk_want: continue
        if r.get('model_home_win_prob') is None or r.get('market_fair_prob') is None or r.get('line') is None: continue
        rows.append((ts(r['recorded_at']),d,r['event_id'],float(r['line']),r['model_home_win_prob'],r['market_fair_prob'],r.get('quote_age_seconds'),r.get('state_period') or 0,r.get('state_clock_seconds'),r.get('home_score'),r.get('away_score'),r['home_team'],r['away_team']))
rows.sort()
byline=collections.defaultdict(list)
for i,r in enumerate(rows): byline[(r[2],r[3])].append(i)
cache={}; seen=set(); first=set(); res=collections.defaultdict(list)
for (t,d,ev,L,p,f,qa,per,clk,hs,as_,ht,at) in rows:
    if ev not in cache: cache[ev]=final_for(d,ht,at)
    F=cache[ev]
    if F is None: continue
    H,A=F
    if mk_want=='totals':
        if H+A==L: continue
        y=1.0 if H+A>L else 0.0
    else:
        if H-A==L: continue  # L is the away-frame line: home covers when margin > L (live_gameline_join.py ~1610)
        y=1.0 if H-A>L else 0.0
    gap=(p-f)*100; side=gap>0
    key=(ev,L,hs,as_)
    if key in seen: continue
    seen.add(key)
    isf=False
    if abs(gap)>=10 and (ev,side) not in first: first.add((ev,side)); isf=True
    if abs(gap)<10 or qa is None or qa>30: continue
    if mode=='first' and not isf: continue
    if mode=='repeat' and (isf or per<2): continue
    # later fair at same line, 45-180 s later, fresh quote
    later=None
    for j in byline[(ev,L)]:
        rt=rows[j]
        if rt[0]-t<45: continue
        if rt[0]-t>180: break
        if rt[6] is not None and rt[6]<=30: later=rt; break
    res['now'].append((ev,d,(p-y)**2-(f-y)**2))
    sp=4 if sport=='nba' else 2
    late = per>sp or (per==sp and clk is not None and clk<=300)
    res['now_last5min' if late else 'now_before_last5'].append((ev,d,(p-y)**2-(f-y)**2))
    res['pbucket_'+('ext' if (p<0.1 or p>0.9) else 'mid')].append((ev,d,(p-y)**2-(f-y)**2))
    if later:
        f2=later[5]
        res['later'].append((ev,d,(p-y)**2-(f2-y)**2))
        res['move'].append((ev,d,(f2-f)*(1 if side else -1)*100))  # pp the fair moved toward model side
        res['nowmatched'].append((ev,d,(p-y)**2-(f-y)**2))
random.seed(3)
def ci(xs):
    by=collections.defaultdict(list)
    for ev,d,v in xs: by[ev].append(v)
    g=list(by.values()); m=lambda gs:sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    bs=sorted(m([random.choice(g) for _ in g]) for _ in range(800))
    return f"{m(g):+.4f} [{bs[20]:+.4f},{bs[779]:+.4f}] g={len(g)} n={len(xs)}"
print(sport,mk_want,mode)
for k in ('now','now_before_last5','now_last5min','pbucket_mid','pbucket_ext','later','move'): 
    if res[k]: print('  ',k,ci(res[k]))
