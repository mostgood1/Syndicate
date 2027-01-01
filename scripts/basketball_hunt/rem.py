import gzip,json,sys,numpy as np
sec=float(sys.argv[1]); mlo,mhi=int(sys.argv[2]),int(sys.argv[3])
R=[]
for l in gzip.open('pbp.gz','rt'):
    g=json.loads(l)
    if g['phase']!='regular': continue
    pl=g['plays']; sel=None
    for p in pl:
        if p[1]==2 and p[2]<=sec: sel=p; break
    if sel is None: continue
    h,a=sel[3],sel[4]
    if mlo<=abs(h-a)<=mhi:
        R.append(g['home']['score']+g['away']['score']-h-a)
R=np.array(R); print('n',len(R),'mean',R.mean().round(2),'sd',R.std().round(2))
for k in (2,3,4,5,10,11,12,13,14): print(k,'P(rem>=k)',(R>=k).mean().round(3))
