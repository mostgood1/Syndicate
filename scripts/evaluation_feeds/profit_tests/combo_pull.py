"""Test 4 step 1: pull settled 2-leg same-game combos with pregame trades from the fleet capture (read-only, one file at a time).
python combo_pull.py <workdir> <date> ... -> <workdir>/combo/<date>.jsonl (compact rows)"""
import json,subprocess,sys,os
W=sys.argv[1]; os.makedirs(W+'/combo',exist_ok=True)
for d in sys.argv[2:]:
    p=f'/home/mostgood/syndicate-prod/data/reports/intelligence/kalshi_combo_capture/combos_{d}.jsonl.gz'
    pr=subprocess.Popen(['ssh','syndicate-ro',f'zcat {p} | grep -a -e trades_status.:.ok'],stdout=subprocess.PIPE,text=True,bufsize=1<<20)
    n=k=0
    with open(f'{W}/combo/{d}.jsonl','w') as out:
        for l in pr.stdout:
            n+=1
            try: r=json.loads(l)
            except Exception: continue
            if r.get('n_legs')!=2 or len(r.get('same_game') or [])!=1 or r.get('result') not in('yes','no') or not r.get('trades'): continue
            k+=1
            out.write(json.dumps({'tk':r['ticker'],'res':r['result'],'ct':r['close_time'],'sp':r['sports'],'game':r['same_game'][0]['game'],'legs':[(x['market_ticker'],x['side']) for x in r['legs']],'tr':[(t['t'],t['yes'],t['count'],t.get('taker_side')) for t in r['trades']]})+'\n')
    pr.wait(); print(d,'ok-rows',n,'kept',k,flush=True)
