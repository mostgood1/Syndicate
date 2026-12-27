"""Test 4b count: NBA combos whose every leg is quoted (over+under, exact line) by >=2 books within 30 min before the print.
Streams the big book file, keeping only needed (date,player,market,line) rows. python combo_join_books.py <workdir>"""
import json,glob,sys,re,collections,bisect,datetime as dt
W=sys.argv[1]
def ts(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def pk(name):
    q=[x for x in re.sub(r"[^A-Za-z ]",'',name or '').split() if x.upper() not in('JR','SR','II','III','IV')]
    return (q[0][0]+''.join(q[1:])).upper() if len(q)>1 else None
M={'PTS':'player_points','REB':'player_rebounds','AST':'player_assists','PRA':'player_points_rebounds_assists','3PT':'player_threes'}
MON={m:i+1 for i,m in enumerate('JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC'.split())}
def gdate(g): return dt.date(2000+int(g[:2]),MON[g[2:5]],int(g[5:7]))
def legkey(tk):
    s=tk.split('-'); code=s[2]; return (M[s[0][5:]],code[3:-1] if code[-1].isdigit() else code[3:],float(s[3])-0.5)
combos=[json.loads(l) for f in sorted(glob.glob(W+'/combo/*.jsonl')) for l in open(f)]
combos=[c for c in combos if c['sp']==['nba'] and all(t.split('-')[0][5:] in M for t,_ in c['legs'])]
need=set()
for c in combos:
    d=gdate(c['game'])
    for t,_ in c['legs']:
        m,p,l=legkey(t)
        for dd in (d,d+dt.timedelta(1)): need.add((str(dd),p,m,l))
rows=collections.defaultdict(list); CT={}
for l in open(W+'/kq/nba_books.jsonl'):
    r=json.loads(l)
    if r['line'] is None: continue
    k=(r['commence_time'][:10],pk(r['player_name']),r['market'],r['line'])
    if k in need: rows[(k,r['event_id'])].append((ts(r['captured_at']),r['bookmaker'],r['selection'],r['price'])); CT[r['event_id']]=ts(r['commence_time'])
for v in rows.values(): v.sort()
byk=collections.defaultdict(list)
for (k,e),v in rows.items(): byk[k].append((e,v))
print('kept row groups',len(rows))
def imp(p): return 100/(p+100) if p>0 else -p/(-p+100)
def leg_p(v,t,win):
    """no-vig P(over) per book from last over+under rows at or before t; rows older than win seconds are dropped (win=None: any age)."""
    last={}
    for ts_,bk,sel,pr in v:
        if ts_>t: break
        last[(bk,sel)]=(ts_,pr)
    ps=[];ages=[]
    for bk in {b for b,_ in last}:
        o=last.get((bk,'over')); u=last.get((bk,'under'))
        if not o or not u: continue
        if win is not None and (t-o[0]>win or t-u[0]>win): continue
        a,b=imp(o[1]),imp(u[1]); ps.append(a/(a+b)); ages.append(t-max(o[0],u[0]))
    return ps,ages
F=collections.Counter(); games=collections.defaultdict(set); out=open(W+'/combo_books_joined.jsonl','w'); same=0; ages_all=[]
for c in combos:
    F['combos']+=1
    d=gdate(c['game']); legs=[]
    for t,side in c['legs']:
        m,p,l=legkey(t); cand=[]
        for dd in (d,d+dt.timedelta(1)): cand+=byk.get((str(dd),p,m,l),[])
        legs.append(dict(cand))
    ev=set(legs[0])&set(legs[1])
    if not ev: F['a leg has no book rows at that exact line / event']+=1; continue
    if len(ev)!=1: F['event not unique']+=1; continue
    e=next(iter(ev)); ct=CT[e]
    pre=[t for t in c['tr'] if ts(t[0])<ct]
    if not pre: F['no pregame print']+=1; continue
    t=pre[-1]; tt=ts(t[0])
    if t[1]<=0.02 or t[1]>=0.98: F['placeholder-extreme print']+=1; continue
    res={}
    for tag,win in (('strict30',1800),('loose',None)):
        pa=[leg_p(legs[i][e],tt,win) for i in (0,1)]
        res[tag]=all(len(x[0])>=2 for x in pa); 
        if tag=='strict30' and res[tag]: ages_all+=[min(x[1]) for x in pa]
    F['loose: >=2 books each leg, any age']+=res['loose']; F['STRICT30: >=2 books each leg within 30 min']+=res['strict30']
    if res['strict30']:
        games['n'].add(c['game']); a,b=c['legs'][0][0].split('-')[2],c['legs'][1][0].split('-')[2]
        if a[:-1]==b[:-1] or a==b: same+=1
        out.write(json.dumps({'tk':c['tk'],'game':c['game'],'res':c['res'],'t':t[0],'yes':t[1],'legs':c['legs'],'ct':ct,'e':e})+'\n')
for k,v in sorted(F.items()): print(k,v)
print('strict30 games',len(games['n']),'| same-player combos among them',same)
