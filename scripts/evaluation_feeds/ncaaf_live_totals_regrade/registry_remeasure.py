import json,random,collections,datetime as dt,sys
sys.argv=['x']
import grade as an
from grade import norm,utc,final_for,dedupe
def load(mk):
    out=[];cache={}
    for l in open(f'ncaaf_{mk}_raw.jsonl'):
        r=json.loads(l)
        if r['line'] is None and mk!='h2h': continue
        if r['model_home_win_prob'] is None or r['market_fair_prob'] is None: continue
        k=r['event_id']
        if k not in cache: cache[k]=final_for(r['date'],r['home_team'],r['away_team'])
        f=cache[k]
        if not f: continue
        sa,qu=utc(r['live_state_as_of']),utc(r['quote_updated_at'])
        if not(sa and qu and sa<=qu): continue
        if r['quote_age_seconds'] is None or r['quote_age_seconds']>120: continue
        r['hs'],r['as']=f['hs'],f['as']; r['margin']=f['hs']-f['as']; r['tot']=f['hs']+f['as']
        out.append(r)
    return out
def boot(vals_by_game,B=2000):
    g=list(vals_by_game.values()); m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(B))
    return len(g),m(g),bs[int(B*.025)],bs[int(B*.975)]
W={'regime 11-09..12-23':('2026-11-09','2026-12-23'),'early 10-01..11-08':('0000','2026-11-08'),'all':('0000','9999')}
res={}
for mk in ('totals','spreads','h2h'):
    rows=load(mk)
    for wn,(lo,hi) in W.items():
        rs=dedupe([dict(r,y=0) for r in rows if lo<=r['date']<=hi])
        by=collections.defaultdict(list);bm=collections.defaultdict(list);bk=collections.defaultdict(list)
        for r in rs:
            if mk=='totals':
                if r['model_total_mean'] is None or r['tot']==float(r['line']): continue
                a=abs(r['model_total_mean']-r['tot']); b=abs(float(r['line'])-r['tot'])
            elif mk=='spreads':
                if r['model_margin_mean'] is None: continue
                a=abs(r['model_margin_mean']-r['margin']); b=abs(float(r['line'])-r['margin'])
            else:
                if r['hs']==r['as']: continue
                y=1.0 if r['hs']>r['as'] else 0.0; a=(r['model_home_win_prob']-y)**2; b=(r['market_fair_prob']-y)**2
            by[r['event_id']].append(a-b); bm[r['event_id']].append(a); bk[r['event_id']].append(b)
        if len(by)<5: continue
        n,d,lo_,hi_=boot(by); mean=lambda dd: sum(sum(x) for x in dd.values())/sum(len(x) for x in dd.values())
        print(f'{mk:8s} {wn:22s} games={n:3d} model={mean(bm):.4f} market={mean(bk):.4f} diff={d:+.4f} [{lo_:+.4f},{hi_:+.4f}]')
