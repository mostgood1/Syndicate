"""Read-only: split our exchange orders (paper and real) by mode, execution style, price band. Streams the fleet archive over ssh; keeps only aggregates.
python own_orders.py  (memory is tiny; run under ulimit -v 1000000)"""
import subprocess,json,sys,collections
B='/home/mostgood/syndicate-prod/data/reports/intelligence/execution_ledger_archive'
def dec(p): return 1+p/100 if p>0 else 1+100/-p
agg=collections.defaultdict(lambda:{'n':0,'stake':0.0,'ev':0.0,'evnet':0.0,'nnet':0,'pnl':0.0,'gross':0.0,'fees':0.0,'won':0,'wp':0.0})
modes=collections.Counter(); styles=collections.Counter(); status=collections.Counter(); samples=[]
for month in ('2026-10','2026-11','2026-12'):
    cmd=f"grep -a -e 'book.:.kalshi' -e 'book.:.polymarket' -e 'venue.:.kalshi' -e 'venue.:.polymarket' -e 'mode.:.live' {B}/orders_{month}.jsonl"
    p=subprocess.Popen(['nice','ssh','syndicate-ro',cmd],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,errors='replace')
    for l in p.stdout:
        try: r=json.loads(l)
        except Exception: continue
        book=r.get('book') or ''; venue=str(r.get('venue') or '')
        ex=book in('kalshi','polymarket') or 'kalshi' in venue or 'polymarket' in venue
        mode=r.get('mode'); modes[(mode,ex)]+=1
        if not ex: continue
        status[(mode,r.get('status'),r.get('outcome'))]+=1
        if r.get('status')!='filled' or r.get('outcome') not in('won','lost'): continue
        fp=r.get('fill_price'); st=r.get('fill_stake_dollars')
        if fp is None or not st: continue
        p_=1/dec(float(fp)); style=r.get('execution_style') or 'none'; styles[(mode,style)]+=1
        band='<0.25' if p_<.25 else '0.25-0.50' if p_<.5 else '0.50-0.70' if p_<.7 else '>=0.70'
        a=agg[(mode,style,band)]; a['n']+=1; a['stake']+=float(st); a['ev']+=float(r.get('ev_pct') or 0)*float(st); 
        if r.get('ev_net_pct') is not None: a['evnet']+=float(r['ev_net_pct'])*float(st); a['nnet']+=float(st)
        a['pnl']+=float(r.get('pnl_dollars') or 0); a['gross']+=float(r.get('pnl_gross_dollars') or 0); a['fees']+=float(r.get('fees_dollars') or 0); a['won']+= r['outcome']=='won'; a['wp']+=p_
    p.wait()
print('mode counts (mode, is_exchange):',dict(modes)); print('exchange status:',dict(status)); print('styles (mode,style):',dict(styles))
print('mode|style|band: n, stake$, claimed edge % (stake-weighted, gross), net-of-fee edge % where recorded, return % (pnl/stake), gross return %, fees $, win rate vs mean price')
for k,a in sorted(agg.items()):
    if a['n']<5: continue
    print(k,a['n'],round(a['stake'],1),'claimed %.2f'%(a['ev']/a['stake']),'net_claim %s'%(round(a['evnet']/a['nnet'],2) if a['nnet'] else None),'ret %.2f%%'%(100*a['pnl']/a['stake']),'gross %.2f%%'%(100*a['gross']/a['stake']),'fees %.2f'%a['fees'],'win %.3f vs price %.3f'%(a['won']/a['n'],a['wp']/a['n']))
