import json,glob,bisect,collections,datetime as dt,sys,urllib.request,time,pickle
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQQm3KEUgGkvoCcjFH8/scripts')
from write_live_total_lines_ncaab import norm_key
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
sb={}
for f in glob.glob('sb_*.json'):
    for g in json.load(open(f))['games']:
        sb[(norm_key(g['home']['name']),norm_key(g['away']['name']))]=g['event_id']
spots=[]; skip=collections.Counter()
for f in sorted(glob.glob('led_*.jsonl')):
    day=f[4:14]; led=collections.defaultdict(list)
    for l in open(f):
        r=json.loads(l)
        if r.get('segment')!='full' or r.get('market')!='totals' or r.get('state_period')!=2: continue
        led[r['event_id']].append(r)
    q=collections.defaultdict(list)
    for l in open(f'h2_{day}.jsonl'):
        r=json.loads(l)
        if r['segment']=='h2' and r['market']=='totals': q[r['event_id']].append((T(r['captured_at']),r['selection'],r['line'],r['price']))
    for e,rows in led.items():
        rows.sort(key=lambda r:r['recorded_at'])
        for r in rows:
            if r['state_clock_seconds']>600: continue
            ts=T(r['recorded_at']); age=ts-T(r['live_state_as_of'])
            if age>120 or (r.get('quote_age_seconds') or 999)>60: continue
            Q=sorted(q.get(e,[])); i=bisect.bisect_left([x[0] for x in Q],ts)
            pair=[x for x in Q[i:] if x[0]-ts<=120]
            ov=[x for x in pair if x[1]=='over']; un=[x for x in pair if x[1]=='under']
            if not ov or not un: skip['no_dk_pair_within_120s']+=1; break
            k=(norm_key(r['home_team']),norm_key(r['away_team']))
            if k not in sb: skip['no_espn_match']+=1; break
            spots.append(dict(day=day,e=e,espn=sb[k],t=ts,clock=r['state_clock_seconds'],h=r['state_home_score'],a=r['state_away_score'],line=ov[0][2],po=ov[0][3],pu=un[0][3])); break
print('spots with a DK h2 pair',len(spots),dict(skip))
def get(u):
    for _ in range(3):
        try: return json.load(urllib.request.urlopen(u,timeout=30))
        except Exception: time.sleep(1)
clk=lambda p:(lambda a:int(a[0])*60+int(a[1]))(p['clock']['displayValue'].split(':'))
out=[]
for s in spots:
    j=get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={s['espn']}")
    if not j: continue
    pl=[p for p in j['plays'] if p['period']['number']==2 and clk(p)>=s['clock']-0]   # plays up to the spot (clock counts down)
    f=collections.Counter(p['team']['id'] for p in pl if 'Foul' in p.get('type',{}).get('text','') and p.get('team'))
    cur=pl[-1] if pl else None
    run=None
    if cur:
        b=[p for p in pl if clk(p)>=s['clock']+300]
        if b: 
            b=b[-1]; hd=(cur['homeScore']-b['homeScore'])-(cur['awayScore']-b['awayScore']); run=hd
    s2=dict(s,fouls=dict(f),run5=run); out.append(s2)
pickle.dump(out,open('spots.pkl','wb'))
S1=[s for s in out if s['fouls'] and max(s['fouls'].values())>=7]
S2=[s for s in out if s['run5'] is not None and abs(s['run5'])>=10]
print('parsed',len(out),'S1 (a team with >=7 fouls in H2):',len(S1),'games; S2 (a 10+ run in last 5:00):',len(S2))
