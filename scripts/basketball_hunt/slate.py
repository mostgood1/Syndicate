import json,subprocess,datetime as dt,urllib.request,sys,collections
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQQm3KEUgGkvoCcjFH8/scripts')
from write_live_total_lines_ncaab import norm_key
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
now=dt.datetime.now(dt.timezone.utc).timestamp()
def ssh(c): return subprocess.run(['ssh','-n','syndicate-ro',c],capture_output=True,text=True).stdout
D='/home/mostgood/syndicate-prod/data'
CT=lambda ts: dt.datetime.fromtimestamp(ts-6*3600,dt.timezone.utc).strftime('%-I:%M %p')
for sp,path,src in (('NBA','nba','nba_source'),('MEN','mens-college-basketball','ncaab_source'),('WOMEN','womens-college-basketball','wncaab_source')):
    u=f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates=20261228&limit=200&groups=50' if sp!='NBA' else 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20261228'
    ev=json.load(urllib.request.urlopen(u,timeout=30))['events']
    ev=[e for e in ev if e['status']['type']['state']!='post' and T(e['date'])>now-4*3600]
    qs=[json.loads(l) for l in ssh(f'tail -n 70000 {D}/{src}/tracking/book_quotes/2026-12-28.jsonl').splitlines() if l.startswith('{')]
    led=[json.loads(l) for l in ssh(f'tail -n 6000 {D}/{src}/data/live_gameline_ledger/live_gameline_ledger_2026-12-28.jsonl').splitlines() if l.startswith('{')]
    last={}
    for q in qs:
        if q.get('kind')=='game' and q['segment']=='full' and q['market'] in('totals','spreads') and q['bookmaker'] in('draftkings','fanatics'):
            last[(norm_key(q['home_team']),norm_key(q['away_team']),q['bookmaker'],q['market'],q['selection'])]=q
    lg={}
    for r in led:
        if r['segment']=='full' and r['market']=='totals': lg[(norm_key(r['home_team']),norm_key(r['away_team']))]=r
    print(f'##### {sp}: {len(ev)} games not finished')
    for e in sorted(ev,key=lambda e:e['date']):
        c=e['competitions'][0]; t={x['homeAway']:x for x in c['competitors']}
        hn,an=t['home']['team']['displayName'],t['away']['team']['displayName']; k=(norm_key(hn),norm_key(an))
        st=e['status']['type']
        s=f"{an} at {hn} | tip {CT(T(e['date']))} CT | {st['detail'] if st['state']=='in' else 'not started'} {t['away']['score']}-{t['home']['score']}" 
        parts=[]
        for bk in('draftkings','fanatics'):
            for mk,sel in (('totals','over'),('spreads','home')):
                a=last.get(k+(bk,mk,sel)); b=last.get(k+(bk,mk,'under' if mk=='totals' else 'away'))
                if a and b: parts.append(f"{bk[:2].upper()} {mk[:3]} {a['line']} ({a['price']}/{b['price']}) {int(now-T(a['captured_at']))}s")
        r=lg.get(k)
        if r: parts.append(f"ours: total {r.get('model_total_mean') or r.get('total_mean')} margin {r.get('model_margin_mean') or r.get('home_margin')} (ledger {int(now-T(r['recorded_at']))}s, book line {r['line']})")
        print(s,'|',' ; '.join(parts))
