"""Orders submitted at or after kickoff whose sim view is NOT a live one (agrees/disagrees/contradicts/neutral/unpriced/none), by month, from the execution-ledger archive (read-only, streamed).
python after_kickoff_orders.py <YYYY-MM>..."""
import json,subprocess,sys,collections,datetime as dt
def ts(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
for m in sys.argv[1:]:
    p=f'/home/mostgood/syndicate-prod/data/reports/intelligence/execution_ledger_archive/orders_{m}.jsonl'
    pr=subprocess.Popen(['ssh','syndicate-ro',f'grep -a -v -e sim_view.:.live_agrees -e sim_view.:.live_disagrees {p}'],stdout=subprocess.PIPE,text=True,bufsize=1<<20)
    c=collections.Counter(); sp=collections.Counter(); day=collections.Counter(); stake=0.0
    for l in pr.stdout:
        try: r=json.loads(l)
        except Exception: continue
        c['non-live-view rows']+=1
        c['mode '+str(r.get('mode'))]+=0
        try: late=ts(r['submitted_at'])>=ts(r['commence_time'])
        except Exception: c['no time']+=1; continue
        if not late: continue
        c['after kickoff']+=1; c['filled' if r.get('status')=='filled' else 'not filled']+=1
        c['settled' if r.get('outcome') in('won','lost','push') else 'unsettled']+=1
        sp[r.get('sport')]+=1; day[r['submitted_at'][:10]]+=1; c['mode='+str(r.get('mode'))]+=1; c['view='+str(r.get('sim_view'))]+=1; stake+=float(r.get('fill_stake_dollars') or 0)
    pr.wait(); print(m,dict(c),'| stake $%.0f'%stake,'| by sport',dict(sp),'| first days',sorted(day.items())[:3],'last',sorted(day.items())[-2:],flush=True)
