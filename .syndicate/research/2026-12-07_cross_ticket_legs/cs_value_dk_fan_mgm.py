import json,glob,os,sys,collections
sys.path.insert(0,os.path.expanduser('~/Syndicate'))
from syndicate.features.shared import cheat_sheets as cs
BOOKS=('draftkings','fanatics','betmgm')
root=os.path.expanduser('~/syndicate-prod/data/cheatsheets')
agg=collections.defaultdict(lambda:[0,0,0.0,0.0,0,set(),set()]) # n graded, wins, sum p, units, n rows, games, days
for sport in ('nba','nhl','nfl','ncaab','ncaaf','soccer'):
    for f in sorted(glob.glob(f'{root}/{sport}/2026-1[12]-??.json')):
        day=os.path.basename(f)[:10]
        if day<'2026-11-13': continue
        try: s=json.load(open(f)); rec=json.load(open(f[:-5]+'.reconciled.json'))
        except Exception: continue
        rows=s.get('rows') or []; r=cs.sheet_rules(s)
        for i in cs.primary_lines(rows,rules=r):
            row=rows[i]; ch=row.get('check') or {}
            if ch.get('verdict') in ('one_sided_fair','suspect_price'): continue
            p=ch.get('p_market')
            if not isinstance(p,(int,float)) or not cs.sim_backs(row): continue
            for b in BOOKS:
                pr=(row.get('book_prices') or {}).get(b)
                if pr is None: continue
                ev=cs.ev_pct(p,pr)
                if ev is None or not (cs.VALUE_EV_PCT<=ev<=cs.SUSPECT_EV_PCT): continue
                for key in ((sport,b),('ALL',b)):
                    a=agg[key]; a[4]+=1; a[5].add(row.get('event_id')); a[6].add(day)
                k=cs.prop_result_key(row); res=(rec.get('props') or {}).get(k)
                if res and 'y' in res:
                    dec=1+(pr/100 if pr>0 else 100/abs(pr))
                    for key in ((sport,b),('ALL',b)):
                        a=agg[key]; a[0]+=1; a[1]+=res['y']; a[2]+=p; a[3]+= (dec-1) if res['y']==1 else -1
for k,a in sorted(agg.items()):
    n=a[0]
    print(k,'rows',a[4],'games',len(a[5]),'days',len(a[6]),'graded',n, ('hit %.1f%% vs fair %.1f%%  units %+.1f ROI %+.1f%%'%(100*a[1]/n,100*a[2]/n,a[3],100*a[3]/n) if n else ''))
