import json,subprocess,datetime as dt,sys,urllib.request,collections
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
now=dt.datetime.now(dt.timezone.utc).timestamp()
B='/home/mostgood/syndicate-prod/data/ncaab_source'
e='b0d271e9ede8a6cbda8abe843811259f'
def ssh(c): return subprocess.run(['ssh','-n','syndicate-ro',c],capture_output=True,text=True).stdout
led=[json.loads(l) for l in ssh(f'tail -n 600 {B}/data/live_gameline_ledger/live_gameline_ledger_2026-12-28.jsonl').splitlines() if l.startswith('{')]
led=[r for r in led if r['event_id']==e and r['segment']=='full']
for mk in ('totals','spreads'):
    rs=[r for r in led if r['market']==mk]
    if rs:
        r=rs[-1]; print(mk,'ledger',r['recorded_at'][11:19],'line',r['line'],'model_total',r['model_total_mean'],'model_margin',r['model_margin_mean'],'p_home_win',round(r['model_home_win_prob'],3),'fair',r['market_fair_prob'],'edge',r['edge_pp'],'state',r['state_period'],r['state_clock_seconds'],r['state_away_score'],r['state_home_score'],'state_asof',r['live_state_as_of'][11:19],'qage',r['quote_age_seconds'])
q=ssh(f'tail -n 40000 {B}/tracking/book_quotes/2026-12-28.jsonl').splitlines()
last={}
for l in q:
    try:r=json.loads(l)
    except: continue
    if r.get('event_id')==e and r.get('kind')=='game' and r['bookmaker'] in('draftkings','fanatics') and r['segment']=='full' and r['market'] in('totals','spreads'): last[(r['bookmaker'],r['market'],r['selection'])]=r
for k,r in sorted(last.items()): print(k,r['line'],r['price'],'cap age',round(now-T(r['captured_at'])),'book age',round(now-T(r['book_updated_at'])))
d=json.load(urllib.request.urlopen('https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event=401911501' if False else sys.argv[1],timeout=20))
pl=d['plays']; last=pl[-1]
print('ESPN',d['header']['competitions'][0]['status']['type']['detail'],'away',last['awayScore'],'home',last['homeScore'])
for t in d['boxscore']['teams']: print(t['team']['displayName'],'fouls',[s['displayValue'] for s in t['statistics'] if s['name']=='fouls'])
clk=lambda p:(lambda a:int(a[0])*60+int(a[1]))(p['clock']['displayValue'].split(':'))
h2=[p for p in pl if p['period']['number']==2]
f=collections.Counter(p['team']['id'] for p in h2 if 'oul' in p.get('type',{}).get('text','') and p.get('team'))
print('H2 foul plays by team id (295 ODU, 2127 CSU):',dict(f))
n=clk(last); b=[p for p in h2 if clk(p)>=n+180][-1]; print('last 3:00: away',last['awayScore']-b['awayScore'],'home',last['homeScore']-b['homeScore'])
