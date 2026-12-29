"""Wider stretch rules (prereg_2026-12-28_live_stretch_markets.md amendments 1-2). python wide.py [--read]. Without --read: counts only (no outcomes touched)."""
import json,glob,gzip,sys,bisect,collections,datetime as dt,numpy as np
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQQm3KEUgGkvoCcjFH8/scripts')
from write_live_total_lines_ncaab import norm_key
READ='--read' in sys.argv
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
BET={'draftkings','fanduel','betmgm','caesars','betrivers','bovada','espnbet','hardrockbet','fanatics'}
dec=lambda p: 1+p/100 if p>0 else 1+100/-p
def load_q(pat,segs):
    Q=collections.defaultdict(lambda: collections.defaultdict(list))   # (home,away,seg) -> book -> rows
    ct={}
    for f in sorted(glob.glob(pat)):
        for l in gzip.open(f,'rt'):
            try:r=json.loads(l)
            except: continue
            if r['bookmaker'] not in BET or r['segment'] not in segs or r['market']!='totals' or r['selection'] not in('over','under'): continue
            k=(norm_key(r['home_team']),norm_key(r['away_team']),r['segment'])
            Q[k][r['bookmaker']].append((T(r['captured_at']),r['selection'],r['line'],r['price']))
            ct[k]=T(r['commence_time'])
    for k in Q:
        for b in Q[k]: Q[k][b].sort()
    return Q,ct
def pair(rows,t0,t1):
    ov=[r for r in rows if t0<=r[0]<=t1 and r[1]=='over']; un=[r for r in rows if t0<=r[0]<=t1 and r[1]=='under']
    for o in ov:
        for u in un:
            if o[2]==u[2]: return o[2],o[3],u[3]
    return None
def best(Q,k,t,side,minimpl=None,score=None):
    cands=[]
    for b,rows in Q.get(k,{}).items():
        p=pair(rows,t+30,t+150)
        if not p: continue
        line,po,pu=p
        if minimpl is not None and line-score<minimpl: continue
        cands.append((line if side=='under' else -line,(pu if side=='under' else po),b,line,po,pu))
    if not cands: return None
    return max(cands,key=lambda c:(c[0],dec(c[1])))
def boot(v):
    v=np.array(v); rng=np.random.default_rng(20281229); ix=rng.integers(0,len(v),(2000,len(v))); m=v[ix].mean(1)
    return v.mean(),np.percentile(m,2.5),np.percentile(m,97.5)
def report(name,rows):
    # rows: (date, ret or None)
    def win(d): return 'DEV' if d<='2026-12-07' else 'LATE'
    for w in ('DEV','LATE'):
        r=[x for x in rows if win(x[0])==w]
        if not READ: print(f'{name} {w}: priced games {len(r)}'); continue
        v=[x[1] for x in r if x[1] is not None]
        if len(v)<30: print(f'{name} {w}: {len(v)} games, not read'); continue
        m,lo,hi=boot(v); print(f'{name} {w}: {len(v)} games return {100*m:+.1f}% [{100*lo:+.1f}, {100*hi:+.1f}]')
# ---------- men's
games=[]
for f in glob.glob('men_pbp*.jsonl.gz'):
    try:
        for l in gzip.open(f,'rt'):
            try: games.append(json.loads(l))
            except Exception: pass
    except EOFError: pass
seen=set(); G=[]
for g in games:
    if g['game_id'] in seen: continue
    seen.add(g['game_id']); G.append(g)
print('men games with play-by-play',len(G))
Qf,cf=load_q('mf_*.jsonl.gz',('full',)); Qh,ch=load_q('mq_*.jsonl.gz',('h2',))
print('men quote keys full',len(Qf),'h2',len(Qh))
w6=[];w2=[];DIAG=[]
for g in G:
    pl=g['plays']; k0=(norm_key(g['home']),norm_key(g['away']))
    def spot(cut):
        for i,p in enumerate(pl):
            if p[0]==2 and p[1] is not None and p[1]<=cut and p[2] is not None and p[3] is not None and p[6]: return i
    i=spot(300)
    if i is not None:
        p=pl[i]
        if abs(p[2]-p[3])>=20:
            b=best(Qf,k0+('full',),T(p[6]),'under',21,p[2]+p[3])
            if b:
                tot=g['hs']+g['as']; ret=None if tot==b[3] else (dec(b[1])-1 if tot<b[3] else -1)
                w6.append((g['date'],ret)); DIAG.append((g['date'],b[2],b[3],b[1],tot,p[2]+p[3],abs(p[2]-p[3]),ret))
    i=spot(600)
    if i is not None:
        p=pl[i]; j=None
        for kk,q in enumerate(pl):
            if q[0]==2 and q[1] is not None and q[1]<=p[1]+300 and q[2] is not None: j=kk; break
        if j is not None and abs((p[2]-pl[j][2])-(p[3]-pl[j][3]))>=10:
            b=best(Qh,k0+('h2',),T(p[6]),'under')
            if b:
                h1=[q for q in pl if q[0]==1 and q[2] is not None]; 
                if h1:
                    h2pts=g['hs']+g['as']-(h1[-1][2]+h1[-1][3]); ret=None if h2pts==b[3] else (dec(b[1])-1 if h2pts<b[3] else -1)
                    w2.append((g['date'],ret))
report('W6 men blowout under (20+, 5:00, implied>=21)',w6); report('W2 men H2 run under',w2)

import pickle; pickle.dump(DIAG,open('diag.pkl','wb'))
