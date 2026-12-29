"""Pull full-game h2h/spreads/totals quote rows for one sport from the fleet (read-only ssh) and partition by commence date.
python pull_partition.py <sport> <workdir>   -> <workdir>/part/<sport>/<date>.tsv"""
import subprocess,json,sys,os,datetime as dt
sp,W=sys.argv[1],sys.argv[2]; out=f'{W}/part/{sp}'; os.makedirs(out,exist_ok=True)
B='/home/mostgood/syndicate-prod/data'
def T(s):
    if not s: return ''
    try: return f"{dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp():.1f}"
    except Exception: return ''
fh={}; n=0
d=dt.date(2026,10,13)
while d<dt.date(2026,12,24):
    for ext in ('jsonl.gz','jsonl'):
        cmd=f"zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.{ext} | grep -a -e 'market.:.h2h.,.segment.:.full' -e 'market.:.spreads.,.segment.:.full' -e 'market.:.totals.,.segment.:.full'"
        p=subprocess.Popen(['nice','ssh','syndicate-ro',cmd],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,errors='replace')
        for l in p.stdout:
            try: r=json.loads(l)
            except Exception: continue
            if r.get('kind')!='game' or r.get('segment')!='full': continue
            c=r['commence_time'][:10]; f=fh.get(c) or fh.setdefault(c,open(f'{out}/{c}.tsv','a'))
            line=r.get('line'); line='' if line is None or line!=line else line
            f.write('\t'.join(str(x) for x in (T(r['captured_at']),T(r.get('book_updated_at') or ''),r['event_id'],T(r['commence_time']),r['home_team'],r['away_team'],r['bookmaker'],r['market'],r['selection'],line,r['price']))+'\n'); n+=1
        p.wait()
    d+=dt.timedelta(days=1)
for f in fh.values(): f.close()
print(sp,n,'days',len(fh),flush=True)
