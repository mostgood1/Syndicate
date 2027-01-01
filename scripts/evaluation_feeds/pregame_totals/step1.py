import numpy as np,pandas as pd,json
from scipy import stats
def ols(X,y,groups):
    X=np.asarray(X,float);y=np.asarray(y,float);XtXi=np.linalg.inv(X.T@X);b=XtXi@X.T@y;e=y-X@b
    h=np.einsum('ij,jk,ik->i',X,XtXi,X);w=(e/(1-h))**2
    V3=XtXi@(X.T*w)@X@XtXi
    g=pd.Series(groups).reset_index(drop=True);S=np.zeros((X.shape[1],)*2)
    for k,idx in g.groupby(g).groups.items():
        u=X[idx].T@e[idx];S+=np.outer(u,u)
    n,p=X.shape;G=g.nunique();c=(G/(G-1))*((n-1)/(n-p))
    Vc=c*XtXi@S@XtXi
    return b,np.sqrt(np.diag(V3)),np.sqrt(np.diag(Vc))
D=pd.read_csv('step1_frame.csv')
D['f4_rest']=D.f4_rest.astype(float)
feats=[('pace','f1_pace',+1),('form5','f2_form5',+1),('form10','f3_form10',+1),('rest','f4_rest',-1),('travel','f5_travel_miles',-1),('style_gap','f6_style_gap',-1),('margin_gap','f7_margin_gap',-1),('line_move','f8_move',+1)]
fit=D[D.set=='fit'];res=[]
print('miss SD fit',round(fit.miss.std(),2),'games',len(D))
for name,col,sg in feats:
    d=D.dropna(subset=[col,'miss']).copy()
    base=d[d.set=='fit'][col];mu,sd=base.mean(),base.std()
    d['z']=(d[col]-mu)/sd
    cl=d.home_id.fillna(d.team_a).astype(int)
    X=np.column_stack([np.ones(len(d)),d.z.values,d.season_fe.values]);bb,s3,sc=ols(X,d.miss.values,cl.values)
    b=bb[1];se=max(s3[1],sc[1]);t=b/se;p1=1-stats.norm.cdf(sg*t)
    sets={}
    for s in ('fit','confirm','test'):
        x=d[d.set==s]
        if len(x)>30:
            bb=np.polyfit(x.z,x.miss,1)[0];sets[s]=bb
    same=all(np.sign(v)==sg for v in sets.values())
    res.append(dict(reason=name,n=len(d),slope=b,se=se,lo=b-1.96*se,hi=b+1.96*se,p1=p1,sets=sets,same=same,sg=sg))
# Holm
order=sorted(range(len(res)),key=lambda i:res[i]['p1']);k=len(res);adj={};run=0
for r,i in enumerate(order):
    run=max(run,min(1,(k-r)*res[i]['p1']));adj[i]=run
for i,r in enumerate(res):
    r['holm']=adj[i]
    sig=r['holm']<0.05
    upper=(r['hi'] if r['sg']>0 else -r['lo'])  # interval limit in the expected direction
    # FAIL: interval excludes an effect of +0.5 in expected direction
    excl=(r['hi']<0.5) if r['sg']>0 else (r['lo']>-0.5)
    r['verdict']='PASS step 1 (holdout pending)' if sig and r['same'] else ('CAN\'T TELL (significant pooled, sign differs in a set)' if sig else ('FAIL (rules out 0.5 pt/SD)' if excl else "CAN'T TELL"))
out=[]
for r in res:
    s=r['sets'];out.append(f"{r['reason']:11s} n={r['n']:5d} expected {'+' if r['sg']>0 else '-'}  slope {r['slope']:+.3f} pts/SD  95% [{r['lo']:+.2f},{r['hi']:+.2f}]  one-sided p {r['p1']:.4f}  Holm {r['holm']:.4f}  sets fit {s.get('fit',float('nan')):+.2f} confirm {s.get('confirm',float('nan')):+.2f} test {s.get('test',float('nan')):+.2f}  same sign {r['same']}  -> {r['verdict']}")
print("\n".join(out));open('step1_result.txt','w').write("\n".join(out))
