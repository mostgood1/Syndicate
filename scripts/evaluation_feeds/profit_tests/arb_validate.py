"""Test 2 validation: for each persisted pregame arb, check both legs against the all-book consensus at the arb's start.
A leg is VALID if its no-vig-side probability sits within 0.06 of the median of the OTHER books' same-side no-vig probability
(catches swapped home/away at neutral sites and stale/placeholder prices). python arb_validate.py <workdir>"""
import json,glob,sys,collections,bisect,statistics as st
W=sys.argv[1]
def imp(p): return 100/(p+100) if p>0 else -p/(-p+100)
Q=[]
for f in glob.glob(f'{W}/res/*_arb.jsonl'):
    for l in open(f):
        r=json.loads(l)
        if r['kind']=='arb' and r['start']<r['ct'] and r['fresh'] and r['n_evals']>=2 and r['end']-r['start']>=60: Q.append(r)
need=collections.defaultdict(list)
for r in Q: need[(r['sp'],r['eid'])].append(r)
SIDES={'h2h':('home','away'),'totals':('over','under'),'spreads':('home','away')}
hist=collections.defaultdict(list)
for sp in set(k[0] for k in need):
    for fn in glob.glob(f'{W}/part/{sp}/*.tsv'):
        for l in open(fn):
            p=l.split('\t')
            if len(p)<11 or not p[0] or (sp,p[2]) not in need: continue
            hist[(sp,p[2])].append((float(p[0]),p[6],p[7],p[8],float(p[9]) if p[9] else None,float(p[10])))
res=collections.Counter(); good=[]
for k,rs in need.items():
    rows=sorted(hist[k])
    for r in rs:
        t=r['start']; mk=r['mk']; a,b=SIDES[mk]
        last={}
        for tt,bk,m,sel,line,price in rows:
            if tt>t: break
            if m==mk: last[(bk,sel)]=(line,price)
        def side_prob(bk,sel,other):
            x=last.get((bk,sel)); y=last.get((bk,other))
            if not x or not y: return None
            if mk=='totals' and not(x[0]==y[0]==r['L']): return None
            if mk=='spreads' and not(x[0]==r['L'] if sel=='home' else x[0]==-r['L']): return None
            return imp(x[1])/(imp(x[1])+imp(y[1]))
        books=set(bk for bk,_ in last)
        okc=True; info=[]
        for leg,bk,sel,other in ((0,r['A'],a,b),(1,r['B'],b,a)):
            mine=side_prob(bk,sel,other)
            others=[side_prob(x,sel,other) for x in books if x not in(r['A'],r['B'])]
            others=[o for o in others if o is not None]
            if mine is None or len(others)<3: okc=None; break
            if abs(mine-st.median(others))>0.06: okc=False
        res['unverifiable (fewer than 3 other books)' if okc is None else 'valid' if okc else 'INVALID leg (off consensus by >6 pts: swap or stale)']+=1
        if okc: good.append(r)
print(dict(res))
days=set(); 
import datetime as dt
for f in glob.glob(f'{W}/res/*_arb.jsonl'): pass
weeks=73/7
keys={(r['sp'],r['eid'],r['mk'],str(r['L'])) for r in good}
print('valid persisted pregame arbs: distinct sets',len(keys),'=%.1f per week'%(len(keys)/weeks))
if good:
    print('lock median %.2f%%'%st.median(r['lock'] for r in good),'max %.2f'%max(r['lock'] for r in good),'| >=1%:',sum(r['lock']>=1 for r in good),'>=2%:',sum(r['lock']>=2 for r in good))
    print('by sport',dict(collections.Counter(r['sp'] for r in good)),'| with an exchange leg',sum(1 for r in good if r['A'] in('kalshi','polymarket') or r['B'] in('kalshi','polymarket')))
    d=sorted(r['end']-r['start'] for r in good); print('duration median %.0f s p90 %.0f s'%(d[len(d)//2],d[int(.9*len(d))]))
    for r in sorted(good,key=lambda r:-r['lock'])[:6]: print('  ',r['sp'],r['home'],'v',r['away'],r['mk'],r['L'],r['A'],r['pa'],'vs',r['B'],r['pb'],'lock %.2f%% dur %ds'%(r['lock'],r['end']-r['start']))
json.dump(good,open(f'{W}/arb_valid.json','w'))
