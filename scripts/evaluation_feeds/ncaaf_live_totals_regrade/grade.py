import json,random,datetime as dt,collections,sys
def norm(s): return ''.join(c for c in str(s or '').lower() if c.isalnum())
fin=json.load(open('ncaaf_finals.json'))
def utc(v):
    try:
        t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except Exception: return None
def final_for(d,h,a):
    hn,an=norm(h),norm(a); day=dt.date.fromisoformat(d)
    for k in (0,1,-1):
        for f in fin.get(str(day+dt.timedelta(days=k)),[]):
            if norm(f['h'])==hn and norm(f['a'])==an: return f
    for k in (0,1,-1):
        for f in fin.get(str(day+dt.timedelta(days=k)),[]):
            if norm(f['h'])[:7]==hn[:7] and norm(f['a'])[:7]==an[:7]: return f
rows=[];miss=set();cache={}
for l in open('ncaaf_totals_raw.jsonl'):
    r=json.loads(l)
    if r['model_home_win_prob'] is None or r['market_fair_prob'] is None or r['line'] is None: continue
    k=(r['event_id'])
    if k not in cache: cache[k]=final_for(r['date'],r['home_team'],r['away_team'])
    f=cache[k]
    if not f: miss.add(k); continue
    tot=f['hs']+f['as']
    if tot==float(r['line']): continue
    sa,qu=utc(r['live_state_as_of']),utc(r['quote_updated_at'])
    r['strict']=bool(sa and qu and sa<=qu)
    r['y']=1.0 if tot>float(r['line']) else 0.0
    r['tot']=tot
    r['gap']=abs(r['model_home_win_prob']-r['market_fair_prob'])*100
    rows.append(r)
print('events',len(cache),'unmatched',len(miss),'rows',len(rows))
# dedupe
def dedupe(rs):
    rs=sorted(rs,key=lambda r:r['recorded_at']); seen=set(); out=[]
    for r in rs:
        k=(r['event_id'],r['line'],r['home_score'],r['away_score'])
        if k in seen: continue
        seen.add(k); out.append(r)
    return out
def grade(rs,label,B=2000):
    by=collections.defaultdict(list)
    for r in rs:
        p,f,y=r['model_home_win_prob'],r['market_fair_prob'],r['y']
        by[r['event_id']].append((p-y)**2-(f-y)**2)
    g=list(by.values())
    if len(g)<5: print(f'{label:55s} games={len(g)} (too few)'); return
    m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(B))
    # game-equal weighting too
    me=sum(sum(x)/len(x) for x in g)/len(g)
    dates={r['date'] for r in rs}
    print(f'{label:55s} games={len(g):3d} rows={len(rs):5d} dates={len(dates):2d} brier_diff={m(g):+.4f} [{bs[int(B*.025)]:+.4f},{bs[int(B*.975)]:+.4f}] game-eq={me:+.4f}')
def sel(strict=None,qa=None,gap=10,lo='0000',hi='9999',fn=None):
    out=[]
    for r in rows:
        if strict is not None and r['strict']!=strict: continue
        if qa is not None and (r['quote_age_seconds'] is None or r['quote_age_seconds']>qa): continue
        if r['gap']<gap: continue
        if not(lo<=r['date']<=hi): continue
        if fn and not fn(r): continue
        out.append(r)
    return dedupe(out)
W={'all':('0000','9999'),'09..10':('0000','2026-10-31'),'11-05..12-02':('2026-11-05','2026-12-02'),'11-26..12-23':('2026-11-26','2026-12-23'),'12-03..12-23':('2026-12-03','2026-12-23')}
if __name__=='__main__':
    for wn,(lo,hi) in W.items():
        for sname,s in (('nonstrict',None),('strict',True)):
            grade(sel(strict=s,qa=30,lo=lo,hi=hi),f'G5 gap10 qa<=30 {sname} {wn}')
    print('--- all gaps / qa<=120, strict')
    for wn,(lo,hi) in W.items():
        grade(sel(strict=True,qa=120,gap=0,lo=lo,hi=hi),f'ALL rows qa<=120 strict gap0 {wn}')
        grade(sel(strict=True,qa=120,gap=10,lo=lo,hi=hi),f'gap10 qa<=120 strict {wn}')
