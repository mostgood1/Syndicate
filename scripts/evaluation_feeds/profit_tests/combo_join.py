"""Test 4 step 3: join combos to Kalshi leg quotes and count the usable ones (no outcomes or prices scored here).
python combo_join.py <workdir>  -> prints the funnel, writes <workdir>/combo_joined.jsonl"""
import json,glob,sys,re,collections,bisect,datetime as dt,statistics as st
W=sys.argv[1]
def ts(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def letters(s): return re.sub('[^A-Z]','',s.upper())
def sub(code,name):
    n=letters(name); i=0
    if not n or n[0]!=code[0]: return False
    for ch in code:
        j=n.find(ch,i)
        if j<0: return False
        i=j+1
    return True
NBAM={'PTS':'player_points','REB':'player_rebounds','AST':'player_assists','3PT':'player_threes'}  # PRA has no Kalshi rows in the log
MON={m:i+1 for i,m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}
def gdate(g): return dt.date(2000+int(g[:2]),MON[g[2:5]],int(g[5:7]))
combos=[]
for f in sorted(glob.glob(W+'/combo/*.jsonl')):
    for l in open(f): combos.append(json.loads(l))
need=collections.defaultdict(set)
for c in combos: need[c['sp'][0]].add(c['game'])
# index kalshi rows by (sport, event_id)
ev={}; rows=collections.defaultdict(list)
for sp in ('nba','soccer'):
    for l in open(f'{W}/kq/{sp}.jsonl'):
        r=json.loads(l)
        k=(sp,r['event_id']); 
        if k not in ev: ev[k]=(r['home_team'],r['away_team'],ts(r['commence_time']))
        rows[k].append((ts(r['captured_at']),r['market'],r['selection'],r['player_name'],r['line'],r['price']))
for k in rows: rows[k].sort(key=lambda x:x[0])
bydate=collections.defaultdict(list)
for k,(h,a,ct) in ev.items(): bydate[(k[0],dt.datetime.fromtimestamp(ct,dt.timezone.utc).date())].append(k)
gcache={}
def find_event(sp,game):
    if (sp,game) in gcache: return gcache[(sp,game)]
    d=gdate(game); out=None; tail=game[7:]
    splits=[(tail[:i],tail[i:]) for i in range(2,len(tail)-1)] if sp=='soccer' else [(tail[:3],tail[3:6])]
    for dd in (d,d+dt.timedelta(1),d-dt.timedelta(1)):
        c=[]
        for k in bydate.get((sp,dd),[]):
            h,a,ct=ev[k]
            if any((sub(x,a) and sub(y,h)) or (sub(x,h) and sub(y,a)) for x,y in splits): c.append(k)
        if len(c)==1: out=c[0]; break
    gcache[(sp,game)]=out; return out
def player_key(name): 
    p=[x for x in re.sub(r"[^A-Za-z ]",'',name).split() if x.upper() not in('JR','SR','II','III','IV')]
    return (p[0][0]+''.join(p[1:])).upper() if len(p)>1 else None
F=collections.Counter(); out=open(W+'/combo_joined.jsonl','w'); ages=[]; games=collections.defaultdict(set)
def leg_quote(k,t,leg):
    tk,side=leg; ser,gm,rest=tk.split('-',2)[0],tk.split('-')[1],tk.split('-',2)[2]
    R=rows[k]; idx=bisect.bisect_right([x[0] for x in R],t)
    h,a,ct=ev[k]
    if ser.startswith('KXNBA') and ser[5:] not in NBAM: return 'unsupported'
    if ser.startswith('KXNBA') and ser[5:] in NBAM:
        code,n=rest.rsplit('-',1); pk=code[3:-1] if code[-1].isdigit() else code[3:]
        line=float(n)-0.5; m=NBAM[ser[5:]]
        for i in range(idx-1,-1,-1):
            x=R[i]
            if x[1]==m and x[4]==line and x[3] and player_key(x[3])==pk and x[2]=='over': return x
        return None
    if ser.endswith('GAME'):
        code=rest
        sel='draw' if code=='TIE' else ('home' if sub(code,h) and not sub(code,a) else 'away' if sub(code,a) and not sub(code,h) else None)
        if not sel: return 'amb'
        for i in range(idx-1,-1,-1):
            x=R[i]
            if x[1]=='h2h' and x[2]==sel: return x
        return None
    if ser.endswith('TOTAL'):
        line=float(rest)-0.5
        for i in range(idx-1,-1,-1):
            x=R[i]
            if x[1]=='totals' and x[4]==line and x[2]=='over': return x
        return None
    return 'unsupported'
for c in combos:
    sp=c['sp'][0]; cell=sp
    F[cell,'combos']+=1
    k=find_event(sp,c['game'])
    if not k: F[cell,'game not matched in quote log']+=1; continue
    ct=ev[k][2]; pre=[t for t in c['tr'] if ts(t[0])<ct]
    if not pre: F[cell,'no pregame print']+=1; continue
    t=pre[-1]; tt=ts(t[0])
    if t[1]<=0.02 or t[1]>=0.98: F[cell,'placeholder-extreme print']+=1; continue
    R=rows[k]; i=bisect.bisect_left([x[0] for x in R],tt-300); alive=i<len(R) and R[i][0]<=tt+300
    q=[leg_quote(k,tt,l) for l in c['legs']]
    if any(x=='unsupported' for x in q): F[cell,'leg type not in quote log (e.g. BTTS)']+=1; continue
    if any(x=='amb' for x in q): F[cell,'leg team ambiguous']+=1; continue
    if any(x is None for x in q): F[cell,'a leg has no Kalshi row before the print']+=1; continue
    if not alive: F[cell,'recorder not alive near print']+=1; continue
    F[cell,'USABLE']+=1; games[cell].add(c['game']); ages+=[(tt-x[0])/60 for x in q]
    out.write(json.dumps({'sp':sp,'game':c['game'],'res':c['res'],'t':t[0],'yes':t[1],'legs':c['legs'],'q':[(x[1],x[2],x[3],x[4],x[5],x[0]) for x in q],'ct':ct})+'\n')
for k,v in sorted(F.items()): print(k,v)
for s,g in games.items(): print('usable games',s,len(g))
if ages: print('leg quote age min: median %.1f p90 %.1f share>60min %.2f'%(st.median(ages),sorted(ages)[int(.9*len(ages))],sum(a>60 for a in ages)/len(ages)))
