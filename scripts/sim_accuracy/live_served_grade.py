r"""Live served-probability grade per sport (lane sim-accuracy-scorecard, 2026-12-04).

Usage: py -3 scripts/sim_accuracy/live_served_grade.py <sport>   (run from repo root, Windows; reads the fleet disk via \wsl.localhost)
Source: <sport>_source/data/live_gameline_ledger, segment full, live; p = model_home_win_prob (SERVED), fair = market_fair_prob;
finals from /api/board/game-chips; Brier model - market per row, game bootstrap, LODO. PASS = CI upper < 0, LODO < 0, >=60 g, >=5 dates.
Caches chips in %TEMP%/claude_acc (scratch; not durable).
"""
import os,json,sys,random,collections,datetime as dt
sys.path.insert(0,'.claude/skills/daily-accuracy'); import driver
T=os.environ['TEMP']+'/claude_acc/'
os.makedirs(T,exist_ok=True)
sport=sys.argv[1]; START,END,POST='2026-11-05','2026-12-02','2026-11-19'
B='http://127.0.0.1:10000'
def norm(s): return ''.join(c for c in str(s or '').lower() if c.isalnum())
cf=T+f'chips_{sport}.json'
if not os.path.exists(cf):
    tok=driver._admin_token(B); out={}; d=dt.date(2026,11,4)
    while d<=dt.date(2026,12,3):
        try: j=driver._get_json(B,f'/api/board/game-chips?date={d}&sport={sport}',tok); out[str(d)]=j.get('chips') if isinstance(j,dict) else j
        except Exception as e: out[str(d)]=None
        d+=dt.timedelta(days=1)
    json.dump(out,open(cf,'w'))
chips=json.load(open(cf)); fin={}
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
rows=[]
for f in sorted(os.listdir(P)):
    d=f[-16:-6]
    if d<START or d>END: continue
    for l in open(P+f):
        if '"full"' not in l: continue
        r=json.loads(l)
        if r.get('segment')!='full' or r.get('game_state')!='live' or r.get('market') not in ('totals','spreads','h2h'): continue
        if r.get('model_home_win_prob') is None or r.get('market_fair_prob') is None: continue
        rows.append((r['recorded_at'],r['date'],r['event_id'],r['market'],r.get('line'),r['model_home_win_prob'],r['market_fair_prob'],r.get('quote_age_seconds'),r.get('state_period'),r.get('home_score'),r.get('away_score'),r['home_team'],r['away_team']))
rows.sort()
cache={}; out=[]; seen=set(); first=set()
for (t,d,ev,mk,L,p,f,qa,per,hs,as_,ht,at) in rows:
    if ev not in cache: cache[ev]=final_for(d,ht,at)
    F=cache[ev]
    if F is None: continue
    H,A=F
    if mk=='totals':
        if L is None or H+A==float(L): continue
        y=1.0 if H+A>float(L) else 0.0
    elif mk=='spreads':
        if L is None or H-A==float(L): continue  # L is the away-frame line: home covers when margin > L (live_gameline_join.py ~1610)
        y=1.0 if H-A>float(L) else 0.0
    else:
        if H==A: continue
        y=1.0 if H>A else 0.0
    gap=(p-f)*100; side='a' if gap>0 else 'b'
    key=(ev,mk,L,hs,as_)
    if key in seen: continue
    seen.add(key)
    isf=False
    if abs(gap)>=10 and (ev,mk,side) not in first: first.add((ev,mk,side)); isf=True
    out.append(dict(ev=ev,date=d,mk=mk,gap=abs(gap),qa=qa,per=per or 0,first=isf,dB=(p-y)**2-(f-y)**2,mB=(f-y)**2))
random.seed(7); res=[]
def rep(name,sel):
    by=collections.defaultdict(list)
    for o in sel: by[o['ev']].append(o['dB'])
    g=list(by.values()); dates={o['date'] for o in sel}
    if len(g)<20: return
    m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    bs=sorted(m([random.choice(g) for _ in g]) for _ in range(1000))
    lodo=max(sum(o['dB'] for o in sel if o['date']!=d)/max(1,sum(1 for o in sel if o['date']!=d)) for d in dates)
    mb=sum(o['mB'] for o in sel)/len(sel)
    v='PASS' if bs[974]<0 and lodo<0 and len(g)>=60 and len(dates)>=5 else ('LOSE' if bs[25]>0 else '-')
    line=f"{sport:7s} {name:44s} g={len(g):4d} d={len(dates):2d} rows={len(sel):6d} mktB={mb:.3f} dB={m(g):+.4f} [{bs[25]:+.4f},{bs[974]:+.4f}] lodo={lodo:+.4f} {v}"
    print(line); res.append(line)
fq=lambda o:o['qa'] is not None and o['qa']<=120
for mk in ('totals','spreads','h2h'):
    for era,pop in (('28d',out),('since11-19',[o for o in out if o['date']>=POST])):
        s=[o for o in pop if o['mk']==mk and fq(o)]
        rep(f'{mk} {era} >=10pp first q<=30',[o for o in s if o['gap']>=10 and o['first'] and o['qa']<=30])
        rep(f'{mk} {era} ALL',s)
        rep(f'{mk} {era} 5-10pp',[o for o in s if 5<=o['gap']<10])
        rep(f'{mk} {era} >=10pp',[o for o in s if o['gap']>=10])
        rep(f'{mk} {era} >=10pp first q<=120',[o for o in s if o['gap']>=10 and o['first'] and o['qa'] is not None and o['qa']<=120])
        rep(f'{mk} {era} >=10pp repeat per>=2',[o for o in s if o['gap']>=10 and not o['first'] and o['per']>=2])
open(T+f'sweep2_{sport}.txt','w').write('\n'.join(res))
