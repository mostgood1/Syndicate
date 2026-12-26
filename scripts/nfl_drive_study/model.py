import pandas as pd, numpy as np, warnings; warnings.filterwarnings('ignore')
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.metrics import log_loss
D=pd.read_pickle('feat.pkl')[lambda x: x.season>=2021]
tr=D[D.season<=2024]; te=D[D.season>=2025]
SIT=['yl','score_diff','hsr','half1','to_pos','to_def','home','drive_idx']
PRE=SIT+['ptotal','pspread','team_implied','dome','wind_f','temp_f','oe_pri','de_pri','op_pri','dp_pri','o_oe_pri','o_de_pri']
IG=PRE+['ig_oe','ig_de','ig_o_oe','ig_suc','ig_pass_epa','ig_run_epa','ig_early_suc','ig_t3','ig_sack','ig_ppd','ig_pace','ig_ypp','ig_opp_ppd','ig_opp_suc','n_dr_me','n_dr_opp','empties_in_row','prev_cls','prev_n']
def fit(cols,kind):
    if kind=='gbm': m=H(max_iter=150,learning_rate=0.04,max_depth=3,min_samples_leaf=80,l2_regularization=5,random_state=0)
    else: m=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LogisticRegression(C=0.3,max_iter=500))
    m.fit(tr[cols],tr.cls); return m
base=np.tile(tr.cls.value_counts(normalize=True).sort_index().values,(len(te),1))
print('train',len(tr),'test',len(te),'test seasons',te.season.unique())
for sub,name in ((te,'all drives'),(te[te.half1==1],'first-half drives'),(te[(te.half1==1)&(te.hsr<1500)],'1H, after first drive')):
    idx=sub.index
    print('==',name,len(sub))
    y=sub.cls
    print(' league-rate     logloss %.4f'%log_loss(y,np.tile(tr.cls.value_counts(normalize=True).sort_index().values,(len(sub),1))))
    for lab,cols in (('situation',SIT),('+pregame',PRE),('+in-game',IG)):
        for kind in ('logit','gbm'):
            m=fit(cols,kind);p=m.predict_proba(sub[cols])
            print(f' {lab:10s} {kind:5s} logloss %.4f  P(score) brier %.4f  P(TD) brier %.4f'%(log_loss(y,p),((p[:,1]+p[:,2]-(y>0))**2).mean(),((p[:,2]-(y==2))**2).mean()))
