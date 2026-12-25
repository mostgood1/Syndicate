"""SGP unseen-games check, step 1: per (event, player, market) main line + consensus no-vig P(over), from the quote log (read-only).
python sgp_legs.py <workdir> <sport nba|nfl> <date>... -> <workdir>/sgp/<sport>_legs.jsonl"""
import json,subprocess,sys,os,collections,datetime as dt
W=sys.argv[1]; sp=sys.argv[2]; os.makedirs(W+'/sgp',exist_ok=True)
def ts(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def imp(p): return 100/(p+100) if p>0 else -p/(-p+100)
out=open(f'{W}/sgp/{sp}_legs.jsonl','a')
for d in sys.argv[3:]:
    p=f'/home/mostgood/syndicate-prod/data/{sp}_source/tracking/book_quotes/{d}.jsonl'
    pr=subprocess.Popen(['ssh','syndicate-ro',f'zcat -f {p}.gz {p} | grep -a -e kind.:.prop'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1<<20)
    last={}; meta={}
    for l in pr.stdout:
        try: r=json.loads(l)
        except Exception: continue
        if r.get('bookmaker')=='kalshi' or r.get('segment')!='full' or r.get('line') is None or not r.get('player_name') or r.get('selection') not in('over','under'): continue
        c=ts(r['commence_time']); t=ts(r['captured_at'])
        if t>c: continue
        k=(r['event_id'],r['player_name'],r['market'],r['line'],r['bookmaker'],r['selection'])
        o=last.get(k)
        if o is None or t>=o[0]: last[k]=(t,r['price'])
        meta[r['event_id']]=(c,r['home_team'],r['away_team'])
    pr.wait()
    g=collections.defaultdict(dict)
    for (e,pl,m,line,bk,sel),(t,price) in last.items(): g[(e,pl,m,line)].setdefault(bk,{})[sel]=price
    best={}
    for (e,pl,m,line),bks in g.items():
        ps=[imp(v['over'])/(imp(v['over'])+imp(v['under'])) for v in bks.values() if 'over' in v and 'under' in v]
        if len(ps)>=2:
            key=(e,pl,m); cand=(len(ps),-abs(sum(ps)/len(ps)-0.5),line,sum(ps)/len(ps))
            if key not in best or cand>best[key]: best[key]=cand
    for (e,pl,m),(n,_,line,p) in best.items():
        c,h,a=meta[e]; out.write(json.dumps({'e':e,'ct':c,'h':h,'a':a,'pl':pl,'m':m,'line':line,'p':p,'n':n})+'\n')
    out.flush(); print(sp,d,len(best),flush=True)
