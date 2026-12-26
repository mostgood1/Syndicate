import pandas as pd, numpy as np, sys
import os
R=os.environ.get('NFL_PACK','/home/syndicate-dev/nfl_history_pack')+'/'
cols=['game_id','season','season_type','week','posteam','defteam','home_team','away_team','play_id','play_type','fixed_drive','fixed_drive_result','qtr','game_half','game_seconds_remaining','half_seconds_remaining','yardline_100','down','ydstogo','epa','success','pass','rush','sack','qb_hit','yards_gained','total_home_score','total_away_score','posteam_timeouts_remaining','defteam_timeouts_remaining','total_line','spread_line','roof','temp','wind','third_down_converted','third_down_failed','no_huddle','penalty']
fr=[]
for y in range(2020,2027):
    d=pd.read_csv(R+f'pbp/play_by_play_{y}.csv.gz',usecols=cols,low_memory=False)
    d=d[d.season_type=='REG']; fr.append(d)
P=pd.concat(fr,ignore_index=True)
P=P[P.game_half.isin(['Half1','Half2'])].sort_values(['game_id','play_id'])
S=P[P.posteam.notna()&P.fixed_drive.notna()&P.play_type.isin(['pass','run','punt','field_goal','qb_kneel','qb_spike'])].copy()
S['isplay']=S.play_type.isin(['pass','run']).astype(int)
# game-level info
G=P.groupby('game_id').agg(season=('season','first'),week=('week','first'),home=('home_team','first'),away=('away_team','first'),total_line=('total_line','first'),spread=('spread_line','first'),roof=('roof','first'),temp=('temp','first'),wind=('wind','first')).reset_index()
# per-drive table
S['hs']=S.total_home_score;S['as_']=S.total_away_score
dr=[]
for gid,g in S.groupby('game_id',sort=False):
    ks=g.groupby('fixed_drive',sort=True)
    heads=[];
    for k,x in ks:
        f=x.iloc[0];l=x.iloc[-1]
        heads.append((k,x,f,l))
    for i,(k,x,f,l) in enumerate(heads):
        nxt=heads[i+1][2] if i+1<len(heads) else None
        half=f.game_half
        if nxt is not None and nxt.game_half==half:
            end_gsr=nxt.game_seconds_remaining; hs2=nxt.hs; as2=nxt['as_']
        else:
            end_gsr=1800 if half=='Half1' else 0
            # scores at end: last play of this drive then add scoring via result
            hs2=np.nan;as2=np.nan
        dr.append(dict(game_id=gid,fd=k,half=half,qtr=f.qtr,team=f.posteam,opp=f.defteam,start_gsr=f.game_seconds_remaining,end_gsr=end_gsr,
          start_hsr=f.half_seconds_remaining,yl=f.yardline_100,home=int(f.posteam==f.home_team),hs=f.hs,as_=f['as_'],hs2=hs2,as2=as2,
          to_pos=f.posteam_timeouts_remaining,to_def=f.defteam_timeouts_remaining,res=f.fixed_drive_result,nplays=int(x.isplay.sum()),
          dyds=float(x.yards_gained.fillna(0)[x.isplay==1].sum()),
          last_gsr=l.game_seconds_remaining))
D=pd.DataFrame(dr)
D['score_diff']=np.where(D.home==1,D.hs-D.as_,D.as_-D.hs)
D['pts_total']=(D.hs2-D.hs)+(D.as2-D.as_)
D['cls']=np.select([D.res=='Touchdown',D.res=='Field goal'],[2,1],0)
D['used']=(D.start_gsr-D.end_gsr).clip(lower=0)
D=D.merge(G,on='game_id')
# per-play team-game cumulative features: compute per drive stats first
X=S[S.isplay==1].copy()
X['dropback']=((X['pass']==1)).astype(int)
X['early']=X.down.isin([1,2]).astype(int)
X['third']=(X.down==3).astype(int)
X['rz']=(X.yardline_100<=20).astype(int)
X['pe']=X.epa*(X['pass']==1); X['re']=X.epa*(X['rush']==1)
X['pn']=(X['pass']==1).astype(int); X['rn']=(X['rush']==1).astype(int)
X['es']=X.success*X.early; X['en']=X.early
X['t3c']=X.third_down_converted.fillna(0); X['t3a']=X.third*1
X['sk']=X.sack.fillna(0); X['hit']=X.qb_hit.fillna(0)
X['epa']=X.epa.fillna(0); X['success']=X.success.fillna(0)
agg=X.groupby(['game_id','fixed_drive']).agg(n=('epa','size'),epa=('epa','sum'),suc=('success','sum'),yds=('yards_gained','sum'),pn=('pn','sum'),rn=('rn','sum'),pe=('pe','sum'),re=('re','sum'),en=('en','sum'),es=('es','sum'),t3a=('t3a','sum'),t3c=('t3c','sum'),sk=('sk','sum'),hit=('hit','sum'),rz=('rz','sum')).reset_index().rename(columns={'fixed_drive':'fd'})
D=D.merge(agg,on=['game_id','fd'],how='left').fillna({c:0 for c in agg.columns if c not in('game_id','fd')})
D['rzd']=(D.rz>0).astype(int)
D=D.sort_values(['game_id','fd']).reset_index(drop=True)
D.to_pickle(''+os.environ.get('NFL_STUDY_OUT','.')+'/drives.pkl'); print(D.shape, D.cls.value_counts(normalize=True).round(3).to_dict(), D.season.value_counts().sort_index().to_dict())
