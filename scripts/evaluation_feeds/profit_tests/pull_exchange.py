"""Pull kalshi/polymarket quote rows (all markets) per sport -> <workdir>/exch/<sport>.jsonl (read-only ssh)"""
import subprocess,sys,os,datetime as dt
W=sys.argv[1]; os.makedirs(f'{W}/exch',exist_ok=True); B='/home/mostgood/syndicate-prod/data'
for sp in sys.argv[2:]:
    out=open(f'{W}/exch/{sp}.jsonl','w'); n=0; d=dt.date(2026,10,13)
    while d<dt.date(2026,12,24):
        for ext in ('jsonl.gz','jsonl'):
            cmd=f"zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.{ext} | grep -a -e 'bookmaker.:.kalshi' -e 'bookmaker.:.polymarket'"
            p=subprocess.Popen(['nice','ssh','syndicate-ro',cmd],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,errors='replace')
            for l in p.stdout: out.write(l); n+=1
            p.wait()
        d+=dt.timedelta(days=1)
    out.close(); print(sp,n,flush=True)
