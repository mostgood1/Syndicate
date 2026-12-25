import pandas as pd, numpy as np
D=pd.read_pickle('drives.pkl').rename(columns={'home_x':'home','home_y':'home_team'})
D=D[D.res!='End of half'].copy()   # no real "next drive" for kneel-outs
D['pts_off']=np.select([D.cls==2,D.cls==1],[7,3],0)
# ---- team-game offense table
T=D.groupby(['game_id','season','week','team']).agg(n=('n','sum'),epa=('epa','sum'),dr=('fd','size'),pts=('pts_off','sum')).reset_index()
T=T.sort_values(['team','season','week'])
opp=D.groupby(['game_id','team']).opp.first().reset_index()
T=T.merge(opp,on=['game_id','team'])
Topp=T[['game_id','team','n','epa','dr','pts']].rename(columns={'team':'opp','n':'dn','epa':'depa','dr':'ddr','pts':'dpts'})
T=T.merge(Topp,on=['game_id','opp'])
T['oe']=T.epa/T.n; T['de']=T.depa/T.dn; T['op']=T.pts/T.dr; T['dp']=T.dpts/T.ddr
LG={'oe':T.oe.mean(),'de':T.de.mean(),'op':T.op.mean(),'dp':T.dp.mean()}
for c in ['oe','de','op','dp']:
    T[c+'_pri']=(T.groupby('team')[c].transform(lambda s:s.shift(1).rolling(16,min_periods=1).sum().fillna(0))+6*LG[c])/ (T.groupby('team')[c].transform(lambda s:s.shift(1).rolling(16,min_periods=1).count().fillna(0))+6)
pri=T[['game_id','team','oe_pri','de_pri','op_pri','dp_pri']]
D=D.merge(pri,on=['game_id','team']).merge(pri.rename(columns={'team':'opp','oe_pri':'o_oe_pri','de_pri':'o_de_pri','op_pri':'o_op_pri','dp_pri':'o_dp_pri'}),on=['game_id','opp'])
# ---- in-game running stats, strictly prior drives
D=D.sort_values(['game_id','fd']).reset_index(drop=True)
num=['n','epa','suc','yds','pn','rn','pe','re','en','es','t3a','t3c','sk','hit','rzd']
D['pts_c']=D.pts_off
num2=num+['pts_c']
cum=D.groupby(['game_id','team'])[num2].cumsum()-D[num2]
cum['dr']=D.groupby(['game_id','team']).cumcount()
cum.columns=['c_'+c for c in cum.columns]
D=pd.concat([D,cum],axis=1)
# opponent cumulative at the time of this drive: opponent's cum over drives with fd < this fd
o=D[['game_id','team','fd']+['c_'+c for c in num2]+['c_dr']].copy()
# opponent state before this drive = last row of opp with fd < current, plus that row's own drive
oc=D[['game_id','team','fd']+num2].copy()
oc['k']=1
oc=oc.sort_values(['game_id','team','fd'])
for c in num2: oc['x_'+c]=oc.groupby(['game_id','team'])[c].cumsum()
oc['x_dr']=oc.groupby(['game_id','team']).cumcount()+1
oc=oc[['game_id','team','fd']+['x_'+c for c in num2]+['x_dr']].rename(columns={'team':'opp','fd':'ofd'})
# merge_asof
D=D.sort_values('fd'); oc=oc.sort_values('ofd')
D=pd.merge_asof(D,oc,left_on='fd',right_on='ofd',by=['game_id','opp'],allow_exact_matches=False)
for c in ['x_'+c for c in num2]+['x_dr']: D[c]=D[c].fillna(0)
D=D.sort_values(['game_id','fd']).reset_index(drop=True)
K=40.0
def shr(s,n,prior): return (s+K*prior)/(n+K)
D['ig_oe']=shr(D.c_epa,D.c_n,D.oe_pri)           # my offense, in game
D['ig_de']=shr(D.x_epa,D.x_n,D.de_pri)           # their offense vs my defense
D['ig_o_oe']=shr(D.x_epa,D.x_n,D.o_oe_pri)       # their offense (relative to their own prior)
D['ig_oe_raw']=np.where(D.c_n>0,D.c_epa/D.c_n.clip(lower=1),0)
D['ig_suc']=np.where(D.c_n>0,D.c_suc/D.c_n.clip(lower=1),np.nan)
D['ig_pass_epa']=np.where(D.c_pn>0,D.c_pe/D.c_pn.clip(lower=1),np.nan)
D['ig_run_epa']=np.where(D.c_rn>0,D.c_re/D.c_rn.clip(lower=1),np.nan)
D['ig_early_suc']=np.where(D.c_en>0,D.c_es/D.c_en.clip(lower=1),np.nan)
D['ig_t3']=np.where(D.c_t3a>0,D.c_t3c/D.c_t3a.clip(lower=1),np.nan)
D['ig_sack']=np.where(D.c_pn>0,D.c_sk/D.c_pn.clip(lower=1),np.nan)
D['ig_ppd']=np.where(D.c_dr>0,D.c_pts_c/D.c_dr.clip(lower=1),np.nan)
D['ig_pace']=np.where(D.c_dr>0,D.c_n/D.c_dr.clip(lower=1),np.nan)
D['ig_ypp']=np.where(D.c_n>0,D.c_yds/D.c_n.clip(lower=1),np.nan)
D['ig_opp_ppd']=np.where(D.x_dr>0,D.x_pts_c/D.x_dr.clip(lower=1),np.nan)
D['ig_opp_suc']=np.where(D.x_n>0,D.x_suc/D.x_n.clip(lower=1),np.nan)
D['ig_opp_epa_raw']=np.where(D.x_n>0,D.x_epa/D.x_n.clip(lower=1),np.nan)
D['n_dr_me']=D.c_dr; D['n_dr_opp']=D.x_dr
D['rz_stall']=D.c_rzd-D.groupby(['game_id','team']).cls.transform(lambda s:(s==2).astype(int).cumsum().shift(1).fillna(0))
# last-drive flags
D['prev_cls']=D.groupby(['game_id','team']).cls.shift(1)
D['prev_n']=D.groupby(['game_id','team']).n.shift(1)
D['prev_yds']=D.groupby(['game_id','team']).dyds.shift(1)
D['empties_in_row']=D.groupby(['game_id','team']).cls.transform(lambda s:(s==0).astype(int).groupby((s!=0).cumsum()).cumsum().shift(1).fillna(0))
D['ptotal']=D.total_line;D['pspread']=np.where(D.home==1,-D.spread,D.spread)  # my team favoured => negative... spread_line is home margin
D['pspread']=np.where(D.home==1,D.spread,-D.spread)  # positive = my team favoured by that many
D['team_implied']=(D.total_line+D.pspread)/2
D['dome']=D.roof.isin(['dome','closed']).astype(int)
D['wind_f']=np.where(D.dome==1,0,D.wind.fillna(5)); D['temp_f']=np.where(D.dome==1,70,D.temp.fillna(60))
D['half1']=(D.half=='Half1').astype(int)
D['hsr']=D.start_hsr
D['drive_idx']=D.fd
D.to_pickle('feat.pkl'); print(D.shape); print(D[['ig_oe','ig_suc','ig_ppd','empties_in_row','rz_stall']].describe().T[['count','mean','std']])
