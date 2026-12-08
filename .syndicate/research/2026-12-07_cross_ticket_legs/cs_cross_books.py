import json,glob,os,collections
root=os.path.expanduser('~/syndicate-prod/data/cheatsheets_cross')
agg=collections.defaultdict(lambda:[0,0,0.0,0.0,set()])
for g in sorted(glob.glob(root+'/2026-1*.graded.json')):
    day=os.path.basename(g)[:10]
    try: src=json.load(open(os.path.join(root,day+'.json')))
    except Exception: continue
    tk={}
    for lst in list((src.get('kinds') or {}).values())+[x for v in (src.get('by_sport') or {}).values() for x in v.values()]:
        for t in lst or []: tk[t['xg_id']]=t
    for xid,t in json.load(open(g))['tickets'].items():
        s=tk.get(xid)
        if not s or t.get('status') not in('won','lost'): continue
        for key in ((s['kind'],s['book']),(s['kind'],'ALL'),(s['kind'],'DK+FAN' if s['book'] in('draftkings','fanatics') else 'other')):
            a=agg[key]; a[0]+=1; a[1]+=t['status']=='won'; a[2]+=s['p_joint']; a[3]+=t.get('units') or 0; a[4].add(day)
for k,a in sorted(agg.items(), key=lambda x:(x[0][0],-x[1][0])):
    n=a[0]; print(k,'n',n,'days',len(a[4]),'won %.1f%% vs p %.1f%%'%(100*a[1]/n,100*a[2]/n),'units %+.1f ROI %+.1f%%'%(a[3],100*a[3]/n))
print(sorted(json.load(open(sorted(glob.glob(root+'/2026-1*[0-9].json'))[-1])).keys()))
