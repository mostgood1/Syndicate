import json,glob,os,sys,collections
sys.path.insert(0,os.path.expanduser('~/Syndicate'))
from syndicate.features.shared import cheat_sheets as cs
for sport in ('nba','nhl','nfl','ncaab'):
    for f in sorted(glob.glob(os.path.expanduser(f'~/syndicate-prod/data/cheatsheets/{sport}/2026-12-0[1-7].json')))[-4:]:
        s=json.load(open(f)); rows=s.get('rows') or []; rules=cs.sheet_rules(s) if hasattr(cs,'sheet_rules') else 9
        full=cs.sections(rows,top=10**6,rules=rules)['value']; shown=cs.sections(rows,rules=rules)['value']
        print(sport,os.path.basename(f),'rules',rules,'rows',len(rows),'value eligible',len(full),'featured',len(shown))
