import json,glob,os,sys,collections,statistics as st
sys.path.insert(0,os.path.expanduser('~/Syndicate'))
from syndicate.features.shared import cheat_sheets as cs
for sport in ('nba','nhl'):
  for d in ['11-28','11-30','12-01','12-02','12-03','12-04','12-05','12-06','12-07']:
    f=os.path.expanduser(f'~/syndicate-prod/data/cheatsheets/{sport}/2026-{d}.json')
    if not os.path.exists(f): continue
    s=json.load(open(f)); rows=s.get('rows') or []; r=cs.sheet_rules(s)
    prim=[rows[i] for i in cs.primary_lines(rows,rules=r)]
    evs=[(x.get('check') or {}).get('ev_market') for x in prim]; evs=[e for e in evs if isinstance(e,(int,float))]
    nb=[len(x.get('book_prices') or {}) for x in prim]
    bk=collections.Counter((x.get('check') or {}).get('book') for x in prim)
    print(sport,d,'gen',s.get('generated_at','')[:16],'prim',len(prim),'ev>=2',sum(e>=2 for e in evs),'ev med %.2f'%(st.median(evs) if evs else 0),'books med',st.median(nb) if nb else 0,'top best books',bk.most_common(3))
