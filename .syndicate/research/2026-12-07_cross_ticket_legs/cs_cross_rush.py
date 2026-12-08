import json,glob,os
root=os.path.expanduser('~/syndicate-prod/data/cheatsheets_cross')
seen=set()
for g in sorted(glob.glob(root+'/2026-1*.graded.json')):
    day=os.path.basename(g)[:10]
    try: src=json.load(open(os.path.join(root,day+'.json')))
    except Exception: continue
    tk={}
    for lst in list((src.get('kinds') or {}).values())+[x for v in (src.get('by_sport') or {}).values() for x in v.values()]:
        for t in lst or []: tk[t['xg_id']]=t
    for xid,t in json.load(open(g))['tickets'].items():
        s=tk.get(xid)
        if not s: continue
        for gl,sl in zip(t['legs'],s['legs']):
            if sl['sport']=='nfl' and 'Rush' in str(sl.get('market')) and gl['result'] in('won','lost'):
                k=(day,gl['bet'])
                if k in seen: continue
                seen.add(k); print(day,s['kind'],gl['bet'],'p=%.2f'%sl['p'],gl['result'],gl.get('actual'))
