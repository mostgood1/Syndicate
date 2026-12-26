import json,glob,os,sys
# usage: python cs_cross_rush.py [ROOT] [SINCE]  (defaults: the WSL data root, all 2026-1x days). The 12-29 read: SINCE=2026-12-08.
root=sys.argv[1] if len(sys.argv)>1 else os.path.expanduser('~/syndicate-prod/data/cheatsheets_cross')
since=sys.argv[2] if len(sys.argv)>2 else '2026-10-00'
seen=set()
for g in sorted(glob.glob(root+'/2026-1*.graded.json')):
    day=os.path.basename(g)[:10]
    if day<since: continue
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
