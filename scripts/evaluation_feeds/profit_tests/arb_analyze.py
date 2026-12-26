"""Test 2 read: stream the arb/middle records, count by the registered rules. python arb_analyze.py <workdir>"""
import json,glob,sys,collections,statistics as st,datetime as dt
W=sys.argv[1]
agg=collections.defaultdict(lambda:{'n':0,'fresh':0,'persist':0,'ok':0,'keys':set(),'locks':[],'dur':[],'sp':collections.Counter(),'exch':0,'ge2':0,'ge5':0})
days=set()
for f in glob.glob(f'{W}/res/*_arb.jsonl'):
    for l in open(f):
        r=json.loads(l); days.add(dt.datetime.fromtimestamp(r['ct'],dt.timezone.utc).date())
        a=agg[(r['kind'],'pre' if r['start']<r['ct'] else 'live')]
        a['n']+=1; d=r['end']-r['start']
        if r['fresh']:
            a['fresh']+=1
            if r['n_evals']>=2:
                a['persist']+=1
                if d>=60:
                    a['ok']+=1; a['keys'].add((r['sp'],r['eid'],r['mk'],str(r['L']))); 
                    if len(a['locks'])<200000: a['locks'].append(r['lock']); a['dur'].append(d)
                    a['sp'][r['sp']]+=1; a['exch']+= (r['A'] in('kalshi','polymarket') or r['B'] in('kalshi','polymarket')); a['ge2']+=r['lock']>=2; a['ge5']+=r['lock']>=5
weeks=len(days)/7; print('days covered',len(days),'weeks',round(weeks,1))
for (kind,ph),a in sorted(agg.items()):
    print(f"{kind:6s} {ph:4s} records {a['n']} | fresh legs {a['fresh']} | + present at the following capture {a['persist']} | + lasted >=60 s {a['ok']}")
    if a['ok']:
        print('     distinct event/market/line sets',len(a['keys']),'= %.1f per week'%(len(a['keys'])/weeks),'| lock median %.2f%%'%st.median(a['locks']),'| duration median %.0f s p90 %.0f s'%(st.median(a['dur']),sorted(a['dur'])[int(.9*len(a['dur']))]),'| lock>=2%:',a['ge2'],' >=5%:',a['ge5'],'| with an exchange leg:',a['exch'],'| by sport',dict(a['sp']))
