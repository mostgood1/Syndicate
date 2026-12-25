"""Test 4 step 2: Kalshi single-leg quote rows (nba, soccer) from the quote log, read-only. python combo_kalshi_quotes.py <workdir> <sport> <date>..."""
import json,subprocess,sys,os
W=sys.argv[1]; sp=sys.argv[2]; os.makedirs(W+'/kq',exist_ok=True)
keep=('captured_at','commence_time','home_team','away_team','market','selection','player_name','line','price','event_id','segment')
with open(f'{W}/kq/{sp}.jsonl','a') as out:
    for d in sys.argv[3:]:
        p=f'/home/mostgood/syndicate-prod/data/{sp}_source/tracking/book_quotes/{d}.jsonl'
        pr=subprocess.Popen(['ssh','syndicate-ro',f'zcat -f {p}.gz {p} | grep -a -e bookmaker.:.kalshi'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1<<20)
        n=0
        for l in pr.stdout:
            try: r=json.loads(l)
            except Exception: continue
            out.write(json.dumps({k:r.get(k) for k in keep})+'\n'); n+=1
        pr.wait(); print(sp,d,n,flush=True)
