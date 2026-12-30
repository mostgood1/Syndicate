import sys,json,statistics as st
rows=[]
allr=[]
for l in sys.stdin:
    g=json.loads(l)
    if g['phase']!='regular': continue
    ls=g['home'].get('linescores') or []
    if len(ls)<2: continue
    h1=ls[0]+(g['away'].get('linescores') or [0])[0]
    sel=next((p for p in g['plays'] if p[1]==1 and p[2]<=633),None)
    if sel is None: continue
    tot=sel[3]+sel[4]; close=g['lines'].get('total_close') or g['lines'].get('total_open')
    allr.append((tot,close,h1-tot,sel[2],abs(sel[3]-sel[4])))
    rows.append((tot,close,h1-tot,sel[2],abs(sel[3]-sel[4]),g['date']))
import pickle;pickle.dump(rows,open('rows.pkl','wb'))
print(len(rows))
