import sys,json,pickle,statistics as st
spots=(435,360,180)
rows=[]
for l in sys.stdin:
    g=json.loads(l)
    if g['phase']!='regular': continue
    ls=g['home'].get('linescores') or []
    if len(ls)<2: continue
    h1=ls[0]+(g['away'].get('linescores') or [0])[0]
    close=g['lines'].get('total_close') or g['lines'].get('total_open')
    for s in spots:
        sel=next((p for p in g['plays'] if p[1]==1 and p[2]<=s),None)
        if sel is None: continue
        rows.append((s,sel[3]+sel[4],close,h1-(sel[3]+sel[4]),sel[2],g['date'],g['game_id']))
pickle.dump(rows,open('rows2.pkl','wb')); print(len(rows))
