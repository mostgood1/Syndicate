import pandas as pd, numpy as np, sys, subprocess, io
cols=['game_id','season','week','season_type','qtr','posteam','defteam','play_type','yards_gained','pass_attempt','complete_pass','interception','pass_touchdown','rush_attempt','rush_touchdown','sack','passer_player_id','passer_player_name','rusher_player_id','rusher_player_name','receiver_player_id','receiver_player_name','total_home_score','total_away_score','home_team','away_team','spread_line','total_line','qb_dropback','two_point_attempt']
def load(y):
    if y<=2021:
        return pd.read_csv(f'/home/syndicate-dev/nfl_history_pack/pbp/play_by_play_{y}.csv.gz',usecols=cols,low_memory=False)
    p=subprocess.run(['ssh','syndicate-ro',f'cat /home/mostgood/syndicate-prod/data/nfl_source/tracking/nflverse/pbp/pbp_{y}.csv'],capture_output=True)
    return pd.read_csv(io.BytesIO(p.stdout),usecols=lambda c:c in cols,low_memory=False)
out=[]
for y in range(2016,2027):
    d=load(y); d=d[(d.season_type=='REG')&(d.two_point_attempt!=1)&d.play_type.isin(['pass','run'])].copy()
    d['half']=np.where(d.qtr<=2,'h1','h2'); d=d[d.qtr<=4]
    rows=[]
    # passing
    ps=d[d.pass_attempt==1]
    g=ps.groupby(['game_id','half','passer_player_id']).agg(season=('season','first'),week=('week','first'),team=('posteam','first'),opp=('defteam','first'),name=('passer_player_name','first'),pa=('pass_attempt','sum'),pc=('complete_pass','sum'),py=('yards_gained','sum'),ptd=('pass_touchdown','sum'),pint=('interception','sum')).reset_index().rename(columns={'passer_player_id':'pid'})
    r=d[(d.rush_attempt==1)&d.rusher_player_id.notna()].groupby(['game_id','half','rusher_player_id']).agg(season=('season','first'),week=('week','first'),team=('posteam','first'),opp=('defteam','first'),name=('rusher_player_name','first'),ra=('rush_attempt','sum'),ry=('yards_gained','sum'),rtd=('rush_touchdown','sum')).reset_index().rename(columns={'rusher_player_id':'pid'})
    t=d[(d.pass_attempt==1)&d.receiver_player_id.notna()].groupby(['game_id','half','receiver_player_id']).agg(season=('season','first'),week=('week','first'),team=('posteam','first'),opp=('defteam','first'),name=('receiver_player_name','first'),tgt=('pass_attempt','sum'),rec=('complete_pass','sum'),rey=('yards_gained',lambda s:0)).reset_index().rename(columns={'receiver_player_id':'pid'})
    # receiving yards only on completions
    rc=d[(d.complete_pass==1)&d.receiver_player_id.notna()].groupby(['game_id','half','receiver_player_id']).yards_gained.sum().rename('rey2').reset_index().rename(columns={'receiver_player_id':'pid'})
    t=t.merge(rc,on=['game_id','half','pid'],how='left'); t['rey']=t.rey2.fillna(0); t=t.drop(columns='rey2')
    m=g.merge(r,on=['game_id','half','pid','season','week','team','opp','name'],how='outer').merge(t,on=['game_id','half','pid','season','week','team','opp','name'],how='outer')
    # game context: margin at half for posteam, lines
    c=d.groupby('game_id').agg(home=('home_team','first'),spread=('spread_line','first'),tot=('total_line','first')).reset_index()
    h=d[d.qtr<=2].sort_values('game_id').groupby('game_id').tail(1)[['game_id','total_home_score','total_away_score']].rename(columns={'total_home_score':'hh','total_away_score':'ha'})
    m=m.merge(c,on='game_id',how='left').merge(h,on='game_id',how='left')
    out.append(m); print(y,len(m),flush=True)
pd.concat(out).fillna({'pa':0,'pc':0,'py':0,'ptd':0,'pint':0,'ra':0,'ry':0,'rtd':0,'tgt':0,'rec':0,'rey':0}).to_pickle('pg_half.pkl')
