import pandas as pd, numpy as np, warnings; warnings.filterwarnings('ignore')
from sklearn.ensemble import HistGradientBoostingRegressor as R
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
exec(open('model.py').read().split("def fit")[0].split("D=pd.read_pickle")[0])
D=pd.read_pickle('feat.pkl')[lambda x: x.season>=2021]
tr=D[D.season<=2024]; te=D[D.season>=2025]
exec("SIT="+open('model.py').read().split("SIT=")[1].split("def fit")[0])
def rm(y,p): return np.sqrt(((y-p)**2).mean())
# time used per drive (non-final drives of half)
for tgt,sub in (('used',lambda d:d[d.used>0]),('nplays',lambda d:d)):
    a=sub(tr);b=sub(te);print(tgt,'sd',b[tgt].std().round(2))
    for lab,cols in (('situation',SIT),('+pregame',PRE),('+in-game',IG)):
        m=R(max_iter=150,learning_rate=0.05,max_depth=3,min_samples_leaf=80,random_state=0).fit(a[cols],a[tgt]);print(f' {lab:10s} rmse {rm(b[tgt],m.predict(b[cols])):.3f}')
# rest-of-half points from first-half drive starts
def rest(d):
    d=d[d.half1==1].copy()
    g=d.groupby('game_id');d['h1_end']=g.apply(lambda x:(x.hs2.fillna(x.hs)+x.as2.fillna(x.as_)).iloc[-1]).reindex(d.game_id).values
    d['cur']=d.hs+d.as_; d['rest']=d.h1_end-d.cur; return d
a=rest(tr)[lambda x: x.hsr<1700];b=rest(te)[lambda x: x.hsr<1700]
print('rest-of-half points, rows',len(b),'sd',b.rest.std().round(2))
for lab,cols in (('situation',SIT),('+pregame',PRE),('+in-game',IG)):
    m=R(max_iter=150,learning_rate=0.04,max_depth=3,min_samples_leaf=80,l2_regularization=5,random_state=0).fit(a[cols],a.rest);print(f' {lab:10s} rmse {rm(b.rest,m.predict(b[cols])):.3f}')
    l=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),RidgeCV(alphas=[10,100,1000])).fit(a[cols],a.rest);print(f' {lab:10s} ridge rmse {rm(b.rest,l.predict(b[cols])):.3f}')
# Amyn's read: stall stats vs next score
te2=te[(te.half1==1)&(te.n_dr_me>=2)]
print('P(score) by empties_in_row:',te2.groupby(te2.empties_in_row.clip(upper=3)).cls.apply(lambda s:(s>0).mean()).round(3).to_dict())
print('P(score) by opp last-drive: skipping')
