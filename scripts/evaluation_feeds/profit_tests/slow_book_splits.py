"""Follow-up to test 1: try to break the result. Splits and a freshness audit of the 'close'. python slow_book_splits.py <workdir>"""
import json,glob,sys,collections,random
W=sys.argv[1]; R=json.load(open(f'{W}/flags_pre.json'))
X={}
for f in glob.glob(f'{W}/res/*_pre.jsonl'):
    for l in open(f):
        r=json.loads(l)
        if not r.get('audit'): X[(r['sp'],r['eid'],r['mk'],r['L'],r['sel'],r['S'])]=r
for r in R:
    x=X[(r['sp'],r['eid'],r['mk'],r['L'],r['sel'],r['S'])]; r.update({k:x[k] for k in ('now_books','old_books','ref_n','ref_newest_t','ref_oldest_t','now_newest_t','tbA','tcapA')})
    r['days']=(r['ct']-r['t'])/86400; r['same_set']=set(r['now_books'])==set(r['old_books'])
    r['close_fresh_min']=(r['ct']-r['ref_newest_t'])/60       # how long before the start the NEWEST quote in the close was recorded
    r['now_to_close_min']=(r['ref_newest_t']-r['now_newest_t'])/60  # newest-quote time at close minus newest at flag
    r['age_min']=(r['t']-r['tbA'])/60 if r.get('tbA') else None
def clus(rows,f,B=1000):
    g=collections.defaultdict(list)
    for x in rows:
        v=f(x)
        if v is not None: g[x['game']].append(v)
    ks=list(g)
    if not ks: return None
    s={k:sum(v) for k,v in g.items()}; n={k:len(v) for k,v in g.items()}; N=sum(n.values()); tot=sum(s.values()); random.seed(7); bs=[]
    for _ in range(B):
        S=M=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; M+=n[k]
        bs.append(S/M)
    bs.sort(); return (round(tot/N,2),N,len(ks),round(bs[int(.025*B)],2),round(bs[int(.975*B)],2))
ev=lambda x:x['evB']; real=lambda x:None if x['pnlB'] is None else 100*x['pnlB']
def show(lab,S): print(f'{lab:46s} n={len(S):4d} edge {clus(S,ev)} | real {clus(S,real)}')
show('ALL',R)
print('--- audit of the close')
show('close has NO newer quote than the flag',[r for r in R if r['now_to_close_min']<=0.01])
show('close has a newer quote than the flag',[r for r in R if r['now_to_close_min']>0.01])
show('newest close quote within 60 min of start',[r for r in R if r['close_fresh_min']<=60])
show('newest close quote 60 min-6 h before start',[r for r in R if 60<r['close_fresh_min']<=360])
show('newest close quote over 6 h before start',[r for r in R if r['close_fresh_min']>360])
show('consensus members same now and 30 min ago',[r for r in R if r['same_set']])
show('consensus members differ',[r for r in R if not r['same_set']])
show('CLEAN: same members, newer close quote, close fresh<=60',[r for r in R if r['same_set'] and r['now_to_close_min']>0.01 and r['close_fresh_min']<=60])
print('--- splits')
for b in ('draftkings','fanatics'): show('book '+b,[r for r in R if r['S']==b])
for m in ('h2h','spreads','totals'): show('market '+m,[r for r in R if r['mk']==m])
for lab,lo,hi in (('<1 day',0,1),('1-3 days',1,3),('>3 days',3,99)): show('days before start '+lab,[r for r in R if lo<=r['days']<hi])
for lab,lo,hi in (('<30 min',0,30),('30 min-3 h',30,180),('>3 h',180,1e9)): show('price age '+lab,[r for r in R if r['age_min'] is not None and lo<=r['age_min']<hi])
for lab,lo,hi in (('3 books',3,4),('4-5',4,6),('6-9',6,10),('10+',10,99)): show('consensus size '+lab,[r for r in R if lo<=r['nb']<hi])
for lab,lo,hi in (('implied prob<0.2',0,0.2),('0.2-0.5',0.2,0.5),('0.5+',0.5,1)): show('side fair '+lab,[r for r in R if lo<=r['fref']<hi])
