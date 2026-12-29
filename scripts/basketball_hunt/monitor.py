import json,subprocess,datetime as dt,urllib.request,sys,math
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQQm3KEUgGkvoCcjFH8/scripts')
from write_live_total_lines_ncaab import norm_key
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
now=dt.datetime.now(dt.timezone.utc).timestamp()
def ssh(c): return subprocess.run(['ssh','-n','syndicate-ro',c],capture_output=True,text=True).stdout
D='/home/mostgood/syndicate-prod/data'; CT=lambda ts: dt.datetime.fromtimestamp(ts-6*3600,dt.timezone.utc).strftime('%-I:%M')
BOOKS=('draftkings','fanatics')
def sb(path,dates='20261228'):
    u=f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates={dates}&limit=200'+('&groups=50' if path!='nba' else '')
    return [e for e in json.load(urllib.request.urlopen(u,timeout=30))['events'] if e['status']['type']['state']=='in']
def load(src):
    qs=[json.loads(l) for l in ssh(f'tail -n 50000 {D}/{src}/tracking/book_quotes/2026-12-28.jsonl').splitlines() if l.startswith('{')]
    led=[json.loads(l) for l in ssh(f'tail -n 2500 {D}/{src}/data/live_gameline_ledger/live_gameline_ledger_2026-12-28.jsonl').splitlines() if l.startswith('{')]
    L={}
    for q in qs:
        if q.get('kind')=='game' and q['segment']=='full' and q['market']=='totals': L[(norm_key(q['home_team']),norm_key(q['away_team']),q['bookmaker'],q['selection'])]=q
    M={}
    for r in led:
        if r['segment']=='full' and r['market']=='totals': M[(norm_key(r['home_team']),norm_key(r['away_team']))]=r
    return L,M
def info(e):
    c=e['competitions'][0]; t={x['homeAway']:x for x in c['competitors']}
    return t['home']['team']['displayName'],t['away']['team']['displayName'],int(t['home']['score']),int(t['away']['score']),e['status']['period'],e['status']['displayClock']
def fresh(L,k,mk='totals'):
    out=[]
    for b in set(x[2] for x in L if x[:2]==k):
        o=L.get(k+(b,'over')); u=L.get(k+(b,'under'))
        if o and u: 
            age=now-T(o['captured_at'])
            out.append((b,o['line'],o['price'],u['price'],int(age)))
    return out
print('--- monitor',CT(now),'CT')
# men's blowouts
L,M=load('ncaab_source')
for e in sb('mens-college-basketball'):
    h,a,hs,as_,per,ck=info(e); m,s=ck.split(':') if ':' in ck else (0,0); left=float(m)*60+float(s)
    if abs(hs-as_)>=20 or (per==1 and abs(hs-as_)>=15):
        k=(norm_key(h),norm_key(a)); fr=[f for f in fresh(L,k) if f[4]<=60 and f[0] in BOOKS]
        best=max(fr,key=lambda f:f[1]) if fr else None
        imp=(best[1]-(hs+as_)) if best else None
        print(f"MEN {a} at {h} {as_}-{hs} P{per} {ck} lead {abs(hs-as_)} fresh DK/FA {fr} implied more {imp}")
        if per==2 and left<=330 and imp is not None and imp>=21: print('TRIGGER blowout under',a,h,imp)
# NBA Pelicans
L,M=load('nba_source')
for e in sb('nba'):
    h,a,hs,as_,per,ck=info(e)
    k=(norm_key(h),norm_key(a)); fr=[f for f in fresh(L,k) if f[4]<=60]
    print(f"NBA {a} at {h} {as_}-{hs} Q{per} {ck} totals(fresh) {fr}")
    if 'Pelicans' in a:
        for f in fr:
            if f[0] in BOOKS and f[1]>=225.5 and f[3]>=-115: print('TRIGGER pelicans total',f)
# women
L,M=load('wncaab_source')
for e in sb('womens-college-basketball'):
    h,a,hs,as_,per,ck=info(e); k=(norm_key(h),norm_key(a)); r=M.get(k)
    if not r or per<3 and not any(x in h+a for x in ('Pittsburgh','Vanderbilt','Auburn','Miami','Texas')): continue
    m,s=ck.split(':') if ':' in ck else (0,0); left=(4-per)*10+(float(m)*60+float(s))/60
    mean=r.get('model_total_mean'); fr=[f for f in fresh(L,k) if f[4]<=60]
    if mean is None or left<=0.5: continue
    sd=13*math.sqrt(left/40)
    for f in fr:
        x=(mean-f[1])/sd; gap=mean-f[1]
        flag=' TRIGGER' if (abs(x)>=0.5 or abs(gap)>=5) else ''
        print(f"WOMEN {a} at {h} {as_}-{hs} Q{per} {ck} ours {mean:.1f} ({int(now-T(r['recorded_at']))}s) {f[0]} {f[1]} ({f[2]}/{f[3]}) {f[4]}s x {x:+.2f} gap {gap:+.1f}{flag}")
