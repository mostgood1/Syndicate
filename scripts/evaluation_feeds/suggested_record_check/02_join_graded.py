import json,collections,pickle
rows=[json.loads(l) for l in open('sg_all.jsonl',errors='replace')]
pg=[r for r in rows if r['gs']=='pregame' and r.get('sg') is True]
first={}
for r in sorted(pg,key=lambda r:r['t']):
    first.setdefault(r['k'],r)
st=json.load(open('state.json')); g=st['graded']; ug=st['ungradable']
def dec(p): return 1+p/100 if p>0 else 1+100/-p
cnt=collections.Counter(); samepx=0; difft=0
mine=[]
for k,r in first.items():
    kk=r['sport']+'|'+k+'|pregame'
    d=r['ct'][:10]
    if d>'2026-12-24': cnt['future_kick']+=1; continue
    if kk in g:
        row=g[kk]['row']; cnt['graded']+=1
        if row['px']==r['px']: samepx+=1
        if row['t']!=r['t']: difft+=1
        mine.append((r,row))
    elif kk in ug: cnt['ug:'+ug[kk]['reason']]+=1
    else: cnt['missing']+=1
print(cnt); print('same px',samepx,'diff t',difft)
# state keys not in my first set
fk={r['sport']+'|'+k+'|pregame' for k,r in first.items()}
extra=[k for k,v in g.items() if v['row']['phase']=='pregame' and k not in fk]
print('graded pregame not in my sg-first set',len(extra), extra[:2])
pickle.dump(mine,open('mine.pkl','wb'))
