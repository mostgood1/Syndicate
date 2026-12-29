"""Test 2 engine (pre-registered 2026-12-25): arbitrage and middles on full-game h2h/spreads/totals, two-way, same line, fees netted.
python arb_engine.py <sport> <workdir>  -> <workdir>/res/<sport>_arb.jsonl"""
import sys,glob,json,bisect,collections
sp,WD=sys.argv[1],sys.argv[2]
FRESH=300; MARGIN=0.005; BUCKET=30
QUAD={'kalshi':0.07,'polymarket':0.0695}; COMM={'prophetx','novig','matchbook','betfair_ex_eu','betfair_ex_uk','betfair_ex_au','betopenly'}
def dec(p): return 1+p/100 if p>0 else 1+100/-p
def eff(book,price):
    d=dec(price)
    if book in QUAD:
        p=1/d; return 1/(p+QUAD[book]*p*(1-p))
    if book in COMM: return 1+(d-1)*0.98
    return d
SIDES={'h2h':('home','away'),'totals':('over','under'),'spreads':('home','away')}
class Ev:
    def __init__(s): s.h={}
    def add(s,t,tb,book,mk,sel,line,price):
        h=s.h.setdefault((book,mk,sel),([],[],[],[])); h[0].append(t);h[1].append(line);h[2].append(price);h[3].append(tb)
    def asof(s,book,mk,sel,t):
        h=s.h.get((book,mk,sel))
        if not h: return None
        i=bisect.bisect_right(h[0],t)-1
        return None if i<0 else (h[1][i],h[2][i],h[0][i],h[3][i])
out=open(f'{WD}/res/{sp}_arb.jsonl','w'); n=collections.Counter()
for fn in sorted(glob.glob(f'{WD}/part/{sp}/*.tsv')):
    evs=collections.defaultdict(list)
    for l in open(fn):
        p=l.rstrip('\n').split('\t')
        if len(p)<11 or not p[0]: continue
        evs[p[2]].append((float(p[0]),float(p[1]) if p[1] else None,float(p[3]),p[4],p[5],p[6],p[7],p[8],float(p[9]) if p[9] else None,float(p[10])))
    for eid,rows in evs.items():
        rows.sort(key=lambda r:r[0]); ev=Ev(); commence=rows[0][2]; books=sorted(set(r[5] for r in rows))
        for t,tb,c,h_,a_,book,mk,sel,line,price in rows: ev.add(t,tb,book,mk,sel,line,price)
        times=collections.defaultdict(list)   # (mk) -> sorted bucket times
        for t,tb,c,h_,a_,book,mk,sel,line,price in rows:
            if mk in SIDES: times[mk].append(t)
        for mk,ts in times.items():
            ts=sorted(set(int(t//BUCKET)*BUCKET+BUCKET-1 for t in ts))
            active={}  # (L,bookA,bookB,kind) -> dict
            for tt in ts:
                state=collections.defaultdict(lambda:{'a':[], 'b':[]})   # keyed by line key
                for b in books:
                    A=ev.asof(b,mk,SIDES[mk][0],tt); B=ev.asof(b,mk,SIDES[mk][1],tt)
                    if A and A[0]==A[0]: pass
                    if A: state[('a',A[0])]  # touch
                # best price per side per line
                bestA={}; bestB={}
                for b in books:
                    A=ev.asof(b,mk,SIDES[mk][0],tt); B=ev.asof(b,mk,SIDES[mk][1],tt)
                    if A:
                        key=A[0] if mk!='h2h' else None
                        d=eff(b,A[1]); 
                        if key not in bestA or d>bestA[key][0]: bestA[key]=(d,b,A[2],A[3],A[1])
                    if B:
                        key=B[0] if mk!='h2h' else None
                        d=eff(b,B[1])
                        if key not in bestB or d>bestB[key][0]: bestB[key]=(d,b,B[2],B[3],B[1])
                found=set()
                # arbitrage: same line (totals: same L; spreads: home L with away -L; h2h none)
                for L,a in bestA.items():
                    Lb=L if mk in('h2h','totals') else (-L if L is not None else None)
                    b=bestB.get(Lb)
                    if not b: continue
                    marg=1/a[0]+1/b[0]
                    if marg<=1/(1+MARGIN):
                        key=(mk,L,a[1],b[1],'arb'); found.add(key)
                        if key not in active:
                            ages=[tt-(x[3] or x[2]) for x in (a,b)]
                            active[key]={'start':tt,'lock':100*(1/marg-1),'ages':ages,'fresh':all(g<=FRESH for g in ages),'pa':a[4],'pb':b[4],'last_seen':tt,'n_evals':1}
                        else: active[key]['last_seen']=tt; active[key]['n_evals']+=1
                # middles: totals over at L1, under at L2>=L1+1 ; spreads home h, away w with h+w>=1.0
                if mk in('totals','spreads'):
                    for L1,a in bestA.items():
                        if L1 is None: continue
                        for L2,b in bestB.items():
                            if L2 is None: continue
                            gap=(L2-L1) if mk=='totals' else (L1+L2)
                            if gap>=1.0 and 1/a[0]+1/b[0]<=1.06:
                                key=(mk,(L1,L2),a[1],b[1],'middle'); found.add(key)
                                if key not in active:
                                    ages=[tt-(x[3] or x[2]) for x in (a,b)]
                                    active[key]={'start':tt,'lock':100*(1/(1/a[0]+1/b[0])-1),'gap':gap,'ages':ages,'fresh':all(g<=FRESH for g in ages),'pa':a[4],'pb':b[4],'last_seen':tt,'n_evals':1}
                                else: active[key]['last_seen']=tt; active[key]['n_evals']+=1
                for key in list(active):
                    if key not in found:
                        r=active.pop(key); r.update(end=tt,broke=True); r.update({'sp':sp,'eid':eid,'ct':commence,'mk':key[0],'L':key[1],'A':key[2],'B':key[3],'kind':key[4],'home':rows[0][3],'away':rows[0][4]}); out.write(json.dumps(r)+'\n'); n[key[4]]+=1
            for key,r in active.items():
                r.update(end=min(commence,r['last_seen']),broke=False); r.update({'sp':sp,'eid':eid,'ct':commence,'mk':key[0],'L':key[1],'A':key[2],'B':key[3],'kind':key[4],'home':rows[0][3],'away':rows[0][4]}); out.write(json.dumps(r)+'\n'); n[key[4]]+=1
print(sp,dict(n),flush=True)
