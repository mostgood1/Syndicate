import json,glob,os,collections
root=os.path.expanduser('~/syndicate-prod/data/cheatsheets_cross')
st=collections.defaultdict(lambda:[0,0,0.0,0.0])  # n, hits, sum p, sum p_market? 
for g in sorted(glob.glob(root+'/2026-1*.graded.json')):
    day=os.path.basename(g)[:10]
    try: src=json.load(open(os.path.join(root,day+'.json')))
    except Exception: continue
    tk={}
    for lst in list((src.get('kinds') or {}).values())+[x for v in (src.get('by_sport') or {}).values() for x in v.values()]:
        for t in lst or []: tk[t['xg_id']]=t
    gd=json.load(open(g))
    seen=set()
    for xid,t in gd['tickets'].items():
        s=tk.get(xid)
        if not s: continue
        scope='multi' if len(s.get('sports',[]))>1 else s['sports'][0]
        for gl,sl in zip(t['legs'],s['legs']):
            if gl['result'] not in('won','lost'): continue
            key=(day,sl['result_key'] if isinstance(sl['result_key'],str) else str(sl['result_key']))
            if key in seen: continue
            seen.add(key)
            a=st[(s["kind"],sl["sport"],sl.get("kind"),sl.get("market") if sl["sport"] in ("nfl","ncaaf") else "")]; a[0]+=1; a[1]+=gl['result']=='won'; a[2]+=sl['p']
for k,a in sorted(st.items(), key=lambda x:-x[1][0]):
    n,h,sp,_=a; se=( (sp/n)*(1-sp/n)/n)**.5
    print(k,'unique legs',n,'hit %.1f%%'%(100*h/n),'mean p %.1f%%'%(100*sp/n),'diff %+.1fpp (SE %.1f)'%(100*(h-sp)/n,100*se))
