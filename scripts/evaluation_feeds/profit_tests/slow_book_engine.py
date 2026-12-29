"""Test 1 engine (pre-registered 2026-12-25, .syndicate/prereg_2026-12-25_profit_tests_1_3_2.md).
python slow_book_engine.py <sport> <pre|live> <workdir>"""
import sys,glob,json,bisect,collections
sp,mode,WD=sys.argv[1],sys.argv[2],sys.argv[3]
SLOW={'draftkings','fanatics'}; EXCH={'kalshi','polymarket'}
W=1800 if mode=='pre' else 300
MOVE=0.010; BUCKET=30
def imp(p): return 100/(p+100) if p>0 else -p/(-p+100)
def dec(p): return 1+p/100 if p>0 else 1+100/-p
class Ev:
    def __init__(s): s.h={}
    def add(s,t,tb,book,mk,sel,line,price):
        h=s.h.setdefault((book,mk,sel),([],[],[],[]))
        h[0].append(t);h[1].append(line);h[2].append(price);h[3].append(tb)
    def asof(s,book,mk,sel,t):
        h=s.h.get((book,mk,sel))
        if not h: return None
        i=bisect.bisect_right(h[0],t)-1
        return None if i<0 else (h[1][i],h[2][i],h[0][i],h[3][i])
def pair(ev,book,mk,t,L):
    if mk=='h2h':
        a=ev.asof(book,mk,'home',t); b=ev.asof(book,mk,'away',t)
        if not a or not b: return None
    elif mk=='totals':
        a=ev.asof(book,mk,'over',t); b=ev.asof(book,mk,'under',t)
        if not a or not b or a[0]!=L or b[0]!=L: return None
    else:
        a=ev.asof(book,mk,'home',t); b=ev.asof(book,mk,'away',t)
        if not a or not b or a[0]!=L or b[0]!=-L: return None
    x,y=imp(a[1]),imp(b[1]); return x/(x+y)
def members(ev,books,mk,t,L,excl):
    out=[]
    for b in books:
        if b==excl or b in EXCH: continue
        if pair(ev,b,mk,t,L) is not None:
            a=ev.asof(b,mk,SIDES[mk][0],t); bb=ev.asof(b,mk,SIDES[mk][1],t); out.append((b,max(a[2],bb[2])))
    return out
def consensus(ev,books,mk,t,L,excl):
    ps=[p for b in books if b!=excl and b not in EXCH for p in [pair(ev,b,mk,t,L)] if p is not None]
    return (sum(ps)/len(ps),len(ps)) if len(ps)>=3 else (None,len(ps))
SIDES={'h2h':('home','away'),'totals':('over','under'),'spreads':('home','away')}
out=open(f'{WD}/res/{sp}_{mode}.jsonl','w'); stats=collections.Counter()
for fn in sorted(glob.glob(f'{WD}/part/{sp}/*.tsv')):
    evs=collections.defaultdict(list)
    for l in open(fn):
        p=l.rstrip('\n').split('\t')
        if len(p)<11 or not p[0]: continue
        evs[p[2]].append((float(p[0]),float(p[1]) if p[1] else None,float(p[3]),p[4],p[5],p[6],p[7],p[8],float(p[9]) if p[9] else None,float(p[10])))
    for eid,rows in evs.items():
        rows.sort(key=lambda r:r[0]); ev=Ev(); commence=rows[0][2]; home,away=rows[0][3],rows[0][4]
        books=set(r[5] for r in rows)
        if not (books&SLOW): continue
        flagged=set()
        def run(bucket):
            for (mk,L),tt in bucket.items():
                for S in SLOW&books:
                    a=ev.asof(S,mk,SIDES[mk][0],tt); b=ev.asof(S,mk,SIDES[mk][1],tt)
                    if not a or not b: continue
                    if mk=='totals' and not(a[0]==L and b[0]==L): continue
                    if mk=='spreads' and not(a[0]==L and b[0]==-L): continue
                    if max(a[2],b[2])>tt-W: continue
                    for si,(sel,price) in enumerate(((SIDES[mk][0],a[1]),(SIDES[mk][1],b[1]))):
                        key=(mk,L,sel,S)
                        if key in flagged: continue
                        fn_,nn=consensus(ev,books,mk,tt,L,S); fo,no=consensus(ev,books,mk,tt-W,L,S)
                        if fn_ is None or fo is None: stats['no_consensus']+=1; continue
                        fnow=fn_ if si==0 else 1-fn_; fold=fo if si==0 else 1-fo
                        if fnow-fold<MOVE: continue
                        if fnow*dec(price)-1<=0: stats['no_ev']+=1; continue
                        flagged.add(key); stats['flags']+=1
                        h=ev.h[(S,mk,sel)]; j=bisect.bisect_right(h[0],tt); nxt=None
                        if j<len(h[0]):
                            nl,npx=h[1][j],h[2][j]
                            same=True if mk=='h2h' else (nl==L if sel in('home','over') else nl==(-L if mk=='spreads' else L))
                            nxt=('same',npx,h[0][j]) if same else ('line_changed',None,h[0][j])
                        ref,nr=consensus(ev,books,mk,commence if mode=='pre' else tt+300,L,S)
                        if ref is None: stats['no_ref']+=1; continue
                        # extra reading for the audit: did S record ANYTHING for this event after the flag?
                        later=[t for k,v in ev.h.items() if k[0]==S for t in v[0][-1:]]
                        mnow=members(ev,books,mk,tt,L,S); mold=members(ev,books,mk,tt-W,L,S); mref=members(ev,books,mk,commence if mode=='pre' else tt+300,L,S)
                        extra={'now_books':sorted(b for b,_ in mnow),'old_books':sorted(b for b,_ in mold),'ref_n':len(mref),'ref_newest_t':max(t for _,t in mref),'ref_oldest_t':min(t for _,t in mref),'now_newest_t':max(t for _,t in mnow)}
                        rec={**extra,'sp':sp,'mode':mode,'eid':eid,'home':home,'away':away,'ct':commence,'t':tt,'mk':mk,'L':L,'sel':sel,'S':S,'pxA':price,'f_now':fnow,'f_old':fold,'fref':ref if si==0 else 1-ref,'nb':nn,'nxt':nxt[0] if nxt else 'none','pxB':nxt[1] if nxt else None,'tB':nxt[2] if nxt else None,'S_last_any_so_far':max(later) if later else None,'tbA':(a[3] if si==0 else b[3]),'tcapA':(a[2] if si==0 else b[2])}
                        out.write(json.dumps(rec)+'\n')
        bucket={}; cur=None; Slast=collections.defaultdict(float)
        # BUG FIX 2026-12-25 (found by reading flags by hand): the first version added rows to `ev` while replaying, so the
        # "next quote" and the "closing consensus" could only see rows up to the flag time. Load the whole event first;
        # every lookup below is as-of a time, so the replay order does not change what a flag can see at its own time.
        for t,tb,c,h_,a_,book,mk,sel,line,price in rows:
            ev.add(t,tb,book,mk,sel,line,price); Slast[book]=t
        for t,tb,c,h_,a_,book,mk,sel,line,price in rows:
            if (mode=='pre' and t>=commence-300) or (mode=='live' and t<commence) or mk not in SIDES: continue
            if mk=='totals' and sel not in('over','under'): continue
            L=None if mk=='h2h' else (-line if (mk=='spreads' and sel=='away' and line is not None) else line)
            bk=int(t//BUCKET)
            if cur is None: cur=bk
            if bk!=cur: run(bucket); bucket={}; cur=bk
            bucket[(mk,L)]=t
        run(bucket)
        # end-of-event record of S's last row of any kind, for the "did the slow book go silent" audit
        for S in SLOW&books: out.write(json.dumps({'audit':'S_last','sp':sp,'eid':eid,'S':S,'ct':commence,'last':Slast[S]})+'\n')
print(sp,mode,dict(stats),flush=True)
