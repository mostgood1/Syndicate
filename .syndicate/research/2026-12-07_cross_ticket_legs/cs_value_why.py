import json,glob,os,sys,collections
sys.path.insert(0,os.path.expanduser('~/Syndicate'))
from syndicate.features.shared import cheat_sheets as cs
for sport in ('nba','nhl'):
    fs=sorted(glob.glob(os.path.expanduser(f'~/syndicate-prod/data/cheatsheets/{sport}/2026-1*.json')))
    fs=[f for f in fs if f.endswith(('0.json','1.json','2.json','3.json','4.json','5.json','6.json','7.json','8.json','9.json')) and '.' not in os.path.basename(f)[:-5]]
    for f in fs[-28::3]:
        s=json.load(open(f)); rows=s.get('rows') or []; r=cs.sheet_rules(s)
        prim=set(cs.primary_lines(rows,rules=r))
        c=collections.Counter()
        for i,row in enumerate(rows):
            if i not in prim: continue
            ch=row.get('check') or {}; ev=ch.get('ev_market'); v=ch.get('verdict')
            c['ev>=2']+= isinstance(ev,(int,float)) and ev>=2
            c['ev>=2&sim']+= isinstance(ev,(int,float)) and ev>=2 and cs.sim_backs(row)
            c['verdict_value']+= v=='value'
            c['value&sim']+= v=='value' and cs.sim_backs(row)
            c['suspect']+= v=='suspect_price'
            c['onesided']+= v=='one_sided_fair'
        print(sport,os.path.basename(f)[:10],'v%d'%r,'primary',len(prim),dict(c))
