import json,glob,gzip,time,urllib.request,os,sys
ids={}
for f in sorted(glob.glob('sb_*.json')):
    try: d=json.load(open(f))
    except Exception: continue
    for g in d.get('games',[]):
        if g['start_time_utc']<'2026-12-22T21:00Z': ids[g['event_id']]=(f[3:13],g['home']['name'],g['away']['name'])
print('men games',len(ids),flush=True)
done=set()
try:
    for f in glob.glob('men_pbp*.jsonl.gz'):
        for l in gzip.open(f,'rt'): done.add(json.loads(l)['game_id'])
except Exception: pass
def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(u,timeout=30))
        except Exception: time.sleep(2)
def secs(s):
    try: m,x=s.split(':'); return float(m)*60+float(x)
    except Exception: return None
SH=int(sys.argv[1]); NS=int(sys.argv[2])
with gzip.open(f'men_pbp_{SH}.jsonl.gz','at') as out:
    for n,(e,(day,h,a)) in enumerate(ids.items()):
        if n%NS!=SH: continue
        if e in done: continue
        j=get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={e}'); time.sleep(0.5)
        if not j: continue
        c=j['header']['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t={x['homeAway']:x for x in c['competitors']}
        pl=[[p['period']['number'],secs(p['clock']['displayValue']),p.get('homeScore'),p.get('awayScore'),p.get('type',{}).get('text',''),(p.get('team') or {}).get('id'),p.get('wallclock')] for p in j.get('plays',[]) if p.get('clock')]
        out.write(json.dumps({'game_id':e,'date':day,'home':h,'away':a,'hid':t['home']['team']['id'],'aid':t['away']['team']['id'],'hs':int(t['home']['score']),'as':int(t['away']['score']),'plays':pl},separators=(',',':'))+'\n'); out.flush()
print('done')
