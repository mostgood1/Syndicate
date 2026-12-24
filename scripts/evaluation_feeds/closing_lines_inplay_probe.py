import csv,glob,json,urllib.request,datetime as dt,collections
def norm(s): return ''.join(c for c in str(s or '').lower() if c.isalnum())
URL={'nba':'basketball/nba','nhl':'hockey/nhl','nfl':'football/nfl','ncaaf':'football/college-football','ncaab':'basketball/mens-college-basketball'}
start={}  # sport -> list of (date,home,away,start_dt)
def load(sport,day):
    x=dt.date.fromisoformat(day)
    out=[]
    for k in (0,1):
        d=x+dt.timedelta(days=k)
        extra='&groups=50' if sport=='ncaab' else ('&groups=80' if sport=='ncaaf' else '')
        u=f"https://site.api.espn.com/apis/site/v2/sports/{URL[sport]}/scoreboard?dates={d:%Y%m%d}&limit=400{extra}"
        try: j=json.load(urllib.request.urlopen(u,timeout=30))
        except Exception: continue
        for e in j.get('events',[]):
            c=e['competitions'][0]; t={y['homeAway']:y['team']['displayName'] for y in c['competitors']}
            out.append((norm(t['home']),norm(t['away']),dt.datetime.fromisoformat(e['date'].replace('Z','+00:00'))))
    return out
def pt(v):
    try:
        t=dt.datetime.fromisoformat(v.replace('Z','+00:00')); return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except Exception: return None
stat=collections.defaultdict(lambda:collections.Counter()); ex=collections.defaultdict(list)
cache={}
for f in sorted(glob.glob('cl/*.csv')):
    day=f.split('/')[-1][:10]
    for r in csv.DictReader(open(f)):
        sp=r['sport']
        if sp not in URL: continue
        key=(sp,day)
        if key not in cache: cache[key]=load(sp,day)
        h,a=norm(r['home_team']),norm(r['away_team'])
        st=None
        for H,A,T in cache[key]:
            if (H==h or H.startswith(h) or h.startswith(H)) and (A==a or A.startswith(a) or a.startswith(A)): st=T;break
        if not st: stat[sp]['no_start']+=1; continue
        stat[sp]['rows']+=1
        for fld in ('book_updated_at','captured_at'):
            t=pt(r[fld])
            if t and t>=st:
                stat[sp][fld+'_after_start']+=1
                if len(ex[sp])<3: ex[sp].append((day,r['home_team'],fld,r[fld],st.isoformat(),r['market'],r['closing_price']))
for sp,c in stat.items(): print(sp,dict(c))
for sp,e in ex.items(): print(sp,e)
