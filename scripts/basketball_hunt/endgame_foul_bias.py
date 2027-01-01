"""End-game foul bias of our live total: final total minus our live proj.total, at 6/4/3/2/1 min left, by margin bucket.
Read-only: live_evidence over the read-only ssh alias (streamed, nothing stored but a small table) + ESPN public scoreboard finals.
Reserved dates (from 2026-12-22) are never read. usage: measure.py <sport: ncaab|wncaab|nba> <first> <last> <fit_last>"""
import json,sys,subprocess,datetime as dt,urllib.request,collections,statistics as st,os
sport,d0,d1,fit_last=sys.argv[1:5]
ESPN={'ncaab':'mens-college-basketball','wncaab':'womens-college-basketball','nba':'nba'}[sport]
NPER={'ncaab':2,'wncaab':4,'nba':4}[sport]; PLEN={'ncaab':1200,'wncaab':600,'nba':720}[sport]
D="/home/mostgood/syndicate-prod/data/live_evidence"
def days(a,b):
    x=dt.date.fromisoformat(a);y=dt.date.fromisoformat(b)
    while x<=y: yield x.isoformat(); x+=dt.timedelta(days=1)
CACHE=os.path.expanduser(f"~/endgame/finals_{sport}.json")
fin=json.load(open(CACHE)) if os.path.exists(CACHE) else {}
def finals_for(day):
    for off in (0,1):
        d=(dt.date.fromisoformat(day)+dt.timedelta(days=off)).strftime('%Y%m%d')
        if d in fin.get('_done',[]): continue
        try:
            url=f"https://site.api.espn.com/apis/site/v2/sports/basketball/{ESPN}/scoreboard?dates={d}&limit=400"+("&groups=50" if sport!='nba' else "")
            ev=json.load(urllib.request.urlopen(url,timeout=30))['events']
        except Exception as e: print('espn err',d,e,file=sys.stderr); continue
        for e in ev:
            if e['status']['type']['state']!='post': continue
            c=e['competitions'][0]['competitors']
            ls=[len(x.get('linescores',[])) for x in c]
            fin[e['id']]={'total':sum(int(x['score']) for x in c),'nls':ls}
        fin.setdefault('_done',[]).append(d)
    json.dump(fin,open(CACHE,'w'))
TARGETS=[360,240,180,120,60]
BUCK=[(0,3),(4,8),(9,12),(13,19),(20,999)]
def bidx(m):
    for i,(a,b) in enumerate(BUCK):
        if a<=m<=b: return i
def T(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
rows=collections.defaultdict(list)     # (period_set,target,bucket) -> diffs ; set = fit/check
for day in days(d0,d1):
    assert day<'2026-12-22', 'reserved date'
    finals_for(day)
    best={}   # (eid,target) -> (abs delta, diff, bucket)
    p=subprocess.Popen(["ssh","-n","syndicate-ro",f"cat {D}/{sport}/{day}.jsonl"],stdout=subprocess.PIPE,text=True)
    for line in p.stdout:
        if '"live_resim"' not in line: continue
        try:r=json.loads(line)
        except: continue
        if r.get('source')!='live_resim' or r.get('carried') or not r.get('state'): continue
        s=r['state']
        if s.get('scoreSource')=='pbp_lagging_header': continue
        if not r.get('as_of') or T(r['observed_at'])-T(r['as_of'])>90: continue
        per=s['period']
        if per!=NPER: continue
        left=float(s['clockSeconds'])
        f=fin.get(r['event_id'])
        if not f or any(n!=NPER for n in f['nls']): continue      # not final or went to overtime
        tot_now=s['homeScore']+s['awayScore']; m=abs(s['homeScore']-s['awayScore'])
        pt=r['proj']['total']
        for t in TARGETS:
            dl=abs(left-t)
            if dl>45: continue
            k=(r['event_id'],t)
            if k not in best or dl<best[k][0]: best[k]=(dl,f['total']-pt,bidx(m),f['total']-tot_now,pt-tot_now)
    p.wait()
    which='fit' if day<=fit_last else 'check'
    for (eid,t),(dl,diff,b,arem,erem) in best.items(): rows[(which,t,b)].append((diff,arem,erem))
    print('day',day,'games',len({k[0] for k in best}),file=sys.stderr,flush=True)
out={}
for (which,t,b),v in rows.items():
    diffs=[x[0] for x in v]
    out[f"{which}|{t}|{b}"]={'n':len(v),'mean':round(st.mean(diffs),2),'sd':round(st.pstdev(diffs),2) if len(v)>1 else None,'actual_rem':round(st.mean(x[1] for x in v),1),'expected_rem':round(st.mean(x[2] for x in v),1)}
json.dump(out,open(os.path.expanduser(f"~/endgame/table_{sport}.json"),'w'),indent=1)
print('done',sport)
