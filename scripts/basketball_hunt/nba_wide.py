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

# ---------- NBA
games=[]
try:
    for l in gzip.open('/tmp/claude-1002/scr/nb/nba_pbp.jsonl.gz','rt'):
        try: games.append(json.loads(l))
        except Exception: pass
except EOFError: pass
Q,_=load_q('nq_*.jsonl.gz',('q2','q4'))
def NW(d): return 'DEV' if d<='2026-11-30' else 'LATE'
def reportN(name,rows):
    for w in ('DEV','LATE'):
        r=[x for x in rows if NW(x[0])==w]
        if not READ: print(f'{name} {w}: priced games {len(r)}'); continue
        v=[x[1] for x in r if x[1] is not None]
        if len(v)<30: print(f'{name} {w}: {len(v)} games, not read'); continue
        m,lo,hi=boot(v); print(f'{name} {w}: {len(v)} games return {100*m:+.1f}% [{100*lo:+.1f}, {100*hi:+.1f}]')
res={'W3':[],'W4':[],'W5':[]}
for g in games:
    pl=g['plays']; k0=(norm_key(g['home']['name']),norm_key(g['away']['name']))
    def at(per,sec):
        for i,p in enumerate(pl):
            if p[0]==per and p[1] is not None and p[1]<=sec and p[2] is not None and p[3] is not None: return i
    def qpts(per):
        a=[p for p in pl if p[0]==per and p[2] is not None]; b=[p for p in pl if p[0]==per-1 and p[2] is not None]
        if not a or not b: return None
        return (a[-1][2]+a[-1][3])-(b[-1][2]+b[-1][3])
    for rule,per,sec in (('W3',4,360),('W4',4,360),('W5',2,360)):
        i=at(per,sec)
        if i is None: continue
        p=pl[i]; lead=abs(p[2]-p[3]); side='under'
        if rule=='W3' and lead<20: continue
        if rule=='W4':
            if lead>5: continue
            f=collections.Counter(q[5] for q in pl[:i+1] if q[0]==4 and 'Foul' in q[4] and 'Turnover' not in q[4] and 'Technical' not in q[4])
            if not(f.get(g['home']['id'],0)>=3 and f.get(g['away']['id'],0)>=3): continue
            side='over'
        if rule=='W5':
            j=None
            for k,q in enumerate(pl):
                if q[0]==2 and q[1] is not None and q[1]<=sec+240 and q[2] is not None: j=k; break
            if j is None or abs((p[2]-pl[j][2])-(p[3]-pl[j][3]))<10: continue
        seg='q4' if per==4 else 'q2'; b=best(Q,k0+(seg,),T(p[7]),side)
        if not b: continue
        pts=qpts(per)
        if pts is None: continue
        ret=None if pts==b[3] else ((dec(b[1])-1 if pts<b[3] else -1) if side=='under' else (dec(b[1])-1 if pts>b[3] else -1))
        res[rule].append((g['date'],ret))
print('NBA games with play-by-play',len(games))
for r in res: reportN(r,res[r])
