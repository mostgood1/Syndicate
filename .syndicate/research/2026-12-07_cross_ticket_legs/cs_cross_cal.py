import json,glob,os,collections,math
root=os.path.expanduser('~/syndicate-prod/data/cheatsheets_cross')
agg=collections.defaultdict(lambda:[0,0,0.0,0.0,0,0.0])  # n, wins, sum p, units, legs, legwins
leg=collections.defaultdict(lambda:[0,0])
for f in sorted(glob.glob(root+'/2026-1*.graded.json')):
    d=json.load(open(f))
    for t in d['tickets'].values():
        if t.get('status') not in ('won','lost'): continue
        k=(t.get('kind'),t.get('scope'))
        a=agg[k]; a[0]+=1; a[1]+= t['status']=='won'; a[2]+=t.get('p_joint') or 0; a[3]+=t.get('units') or 0
        for l in t['legs']:
            if l['result'] in('won','lost'):
                leg[k][0]+=1; leg[k][1]+= l['result']=='won'
for k,a in sorted(agg.items(), key=lambda x:-x[1][0]):
    n,w,sp,u=a[:4]
    print(k,'tickets',n,'won %.1f%%'%(100*w/n),'mean p_joint %.1f%%'%(100*sp/n),'units %+.2f'%u, 'ROI %+.1f%%'%(100*u/n), 'legs %d hit %.1f%%'%(leg[k][0],100*leg[k][1]/max(1,leg[k][0])))
