"""Read-only: re-run the production staked-probability fit (scripts/fit_staked_probability.py) with and without the after-kickoff tier A orders.
Orders come from the execution-ledger archive (paper rows only; live rows live in Redis and are not readable here); the archive is an event log,
so lines are de-duplicated on idempotency_key (last line wins). Nothing is written. python tierA_staked_refit.py <tierA.csv> <fsp.py> <sport> <month>... [--upto ISO]"""
import csv,json,subprocess,sys,importlib.util,collections
csvp,fsp,sport=sys.argv[1:4]
PBO='--portfolio' in sys.argv[4:]
_raw=[x for x in sys.argv[4:] if x!='--portfolio']
_cut=_raw.index('--upto') if '--upto' in _raw else None
upto=_raw[_cut+1] if _cut is not None else None
months=_raw[:_cut] if _cut is not None else _raw
sys.path.insert(0,'.')
spec=importlib.util.spec_from_file_location('fsp',fsp); m=importlib.util.module_from_spec(spec); sys.modules['fsp']=m; spec.loader.exec_module(m)
tier={r['idempotency_key']:r['tier'][:1] for r in csv.DictReader(open(csvp))}
recs={}
for mo in months:
    p=f'/home/mostgood/syndicate-prod/data/reports/intelligence/execution_ledger_archive/orders_{mo}.jsonl'
    pr=subprocess.Popen(['ssh','syndicate-ro',f'grep -a -e sport.:.{sport}. {p}'],stdout=subprocess.PIPE,text=True,bufsize=1<<20)
    for l in pr.stdout:
        try: r=json.loads(l)
        except Exception: continue
        k=r.get('idempotency_key')
        if k and r.get('sport')==sport: recs[k]=r
    pr.wait()
allr=[r for r in recs.values() if not upto or str(r.get('submitted_at') or '')<=upto]
print(sport,'de-duplicated orders',len(allr),'| in tier file:',collections.Counter(tier.get(r['idempotency_key'],'-') for r in allr))
def run(label,recs_):
    rows,drop=m.rows_from_records(recs_,sport=sport,start=None,end=None,portfolio_book_only=PBO)
    res=m.fit_all(rows); print('==',label,'rows',len(rows))
    for c,v in res.items():
        if v['n_rows']>=100: print(' ',c,{k:(round(x,4) if isinstance(x,float) else x) for k,x in v.items() if k in('n_rows','n_train','n_test','beta_fit','brier_beta0','brier_beta1','brier_fit','verdict')})
run('ALL orders',allr)
run('without tier A',[r for r in allr if tier.get(r['idempotency_key'])!='A'])
run('without tier A and B',[r for r in allr if tier.get(r['idempotency_key']) not in('A','B')])
