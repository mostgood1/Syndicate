"""Test 2 coordinator report: streams res/*_arb.jsonl (no engine rerun). python arb_report.py <workdir>
Persisted = legs fresh at start, still present at a following capture, lasted >=60 s. Lock is already net of exchange fees."""
import json,glob,sys,collections,statistics as st
W=sys.argv[1]; HAND={'draftkings','fanatics'}; EX={'kalshi','polymarket','prophetx','novig','matchbook','betopenly'}
S=collections.defaultdict(lambda:{'n':0,'keys':set(),'locks':[],'gap':[],'dkfd':set(),'dkfdl':[],'anyhand':set(),'ex':set(),'pairs':collections.Counter(),'ge1':0,'ge2':0})
for f in glob.glob(f'{W}/res/*_arb.jsonl'):
    for l in open(f):
        r=json.loads(l)
        if r['kind']!='arb' or not r['fresh'] or r['n_evals']<2 or r['end']-r['start']<60: continue
        ph='pre' if r['start']<r['ct'] else 'live'; a=S[ph]; a['n']+=1
        k=(r['sp'],r['eid'],r['mk'],str(r['L'])); a['keys'].add(k)
        if len(a['locks'])<300000: a['locks'].append(r['lock']); a['gap'].append(abs(r['ages'][0]-r['ages'][1]))
        a['ge1']+=r['lock']>=1; a['ge2']+=r['lock']>=2
        if r['A'] in HAND and r['B'] in HAND: a['dkfd'].add(k); a['dkfdl'].append(r['lock'])
        if r['A'] in HAND or r['B'] in HAND: a['anyhand'].add(k)
        if r['A'] in EX or r['B'] in EX: a['ex'].add(k)
        a['pairs'][tuple(sorted((r['A'],r['B'])))]+=1
for ph,a in S.items():
    print(ph,'persisted records',a['n'],'sets',len(a['keys']),'| lock median %.2f%% >=1%%:%d >=2%%:%d'%(st.median(a['locks']),a['ge1'],a['ge2']),'| quote-age gap median %.0fs p90 %.0fs'%(st.median(a['gap']),sorted(a['gap'])[int(.9*len(a['gap']))]))
    print('  only DK+FD both legs:',len(a['dkfd']),'sets, lock med',round(st.median(a['dkfdl']),2) if a['dkfdl'] else None,'| at least one DK/FD leg:',len(a['anyhand']),'| exchange leg:',len(a['ex']))
    print('  top pairs',a['pairs'].most_common(6))
