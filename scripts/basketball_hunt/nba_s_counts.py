import gzip,json,glob,bisect,collections,datetime as dt,numpy as np
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
games=[]
try:
    for l in gzip.open('nba_pbp.jsonl.gz','rt'):
        try: games.append(json.loads(l))
        except Exception: break
except EOFError: pass
Q=collections.defaultdict(list)  # (home,away,date) -> rows
for f in glob.glob('q_*.jsonl'):
    for l in open(f):
        try:r=json.loads(l)
        except: continue
        if r['bookmaker']!='draftkings' or r['market']!='totals' or r['segment'] not in('q2','q4'): continue
        d=r['commence_time'][:10]
        Q[(r['home_team'],r['away_team'],r['segment'])].append((T(r['captured_at']),r['selection'],r['line'],r['price'],T(r['commence_time'])))
for v in Q.values(): v.sort()
def priced(g,seg,t):
    best=None
    for (h,a,s),rows in Q.items():
        if s!=seg or h!=g['home']['name'] or a!=g['away']['name']: continue
        c=rows[0][4]
        if abs(c-T(g['plays'][0][7]))>4*3600: continue
        ts=[r[0] for r in rows]; i=bisect.bisect_left(ts,t)
        pair=[r for r in rows[i:] if r[0]-t<=120]
        ov=[r for r in pair if r[1]=='over']; un=[r for r in pair if r[1]=='under']
        if ov and un: return ov[0],un[0]
    return None
res=collections.defaultdict(list)
for g in games:
    pl=g['plays']
    def at(per,sec):
        for i,p in enumerate(pl):
            if p[0]==per and p[1] is not None and p[1]<=sec: return i
    for rule,per,sec in (('S3',4,360),('S4',4,360),('S5',2,360)):
        i=at(per,sec)
        if i is None: continue
        p=pl[i]; h,a=p[2],p[3]
        if h is None or a is None: continue
        lead=abs(h-a)
        if rule=='S3' and lead<20: continue
        if rule=='S4':
            if lead>5: continue
            f=collections.Counter(q[5] for q in pl[:i+1] if q[0]==4 and 'Foul' in q[4] and 'Turnover' not in q[4] and 'Technical' not in q[4])
            if not(f.get(g['home']['id'],0)>=3 and f.get(g['away']['id'],0)>=3): continue
        if rule=='S5':
            j=None
            for k,q in enumerate(pl):
                if q[0]==2 and q[1] is not None and q[1]<=sec+240: j=k; break
            if j is None: continue
            run=(pl[i][2]-pl[j][2])-(pl[i][3]-pl[j][3])
            if abs(run)<10: continue
        pr=priced(g,'q4' if per==4 else 'q2',T(p[7]))
        res[rule].append((g['date'],pr is not None))
print('games with play-by-play so far',len(games))
for r in ('S3','S4','S5'):
    v=res[r]; print(r,'games meeting the condition',len(v),'with a DK pair within 120 s',sum(1 for x in v if x[1]),'DEV(<=11-30)',sum(1 for x in v if x[1] and x[0]<='2026-11-30'),'CONFIRM',sum(1 for x in v if x[1] and x[0]>'2026-11-30'))
