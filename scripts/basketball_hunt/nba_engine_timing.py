import os,sys,time,pickle,threading,resource
os.environ.setdefault('SYNDICATE_DATA_ROOT','/home/syndicate-dev/timing_nba/dataroot')
os.environ['OMP_NUM_THREADS']='1'; os.environ['OPENBLAS_NUM_THREADS']='1'; os.environ['MKL_NUM_THREADS']='1'
LIMIT_MB=900
def rss_mb():
    with open('/proc/self/statm') as f: return int(f.read().split()[1])*4096/1048576
def dog():
    while True:
        if rss_mb()>LIMIT_MB:
            print('WATCHDOG: rss over',LIMIT_MB,'MB, exiting',flush=True); os._exit(3)
        time.sleep(0.2)
threading.Thread(target=dog,daemon=True).start()
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/nba-sim-display')
import numpy as np
from syndicate.features.shared import basketball_props_smart_sim as S
from syndicate.features.nba import live_resim as LR
doc=pickle.load(open('CHI_BOS.pkl','rb'))
kw=LR.decode_inputs(doc['kwargs'])
overrides=LR.league_params_overrides_of(kw)
eng=S._engine_for_league_local('nba',overrides)
import inspect
allowed=set(inspect.signature(eng.simulate_pbp_game_boxscore).parameters)
call={k:v for k,v in kw.items() if k in allowed and k!='rng'}
print('overrides',overrides,'target',kw.get('target_home_points'),kw.get('target_away_points'),'rss after load MB',round(rss_mb()))
import statistics as st
plan=[(int(a.split(':')[0]),int(a.split(':')[1])) for a in sys.argv[1:]]  # n:seeds
for n,seeds in plan:
    ms=[];ts=[];ws=[];walls=[];peak=0
    for sd in range(seeds):
        rng=np.random.default_rng(1000+sd); t0=time.time(); tot=[];mar=[]
        for i in range(n):
            hb,ab,hq,aq=eng.simulate_pbp_game_boxscore(rng,**call)
            h=sum(hq);a=sum(aq);tot.append(h+a);mar.append(h-a); peak=max(peak,rss_mb())
        walls.append(time.time()-t0); ts.append(np.mean(tot)); ms.append(np.mean(mar)); ws.append(np.mean(np.array(mar)>0))
    sd_=lambda x: st.pstdev(x) if len(x)>1 else float('nan')
    print(f"n={n:5d} seeds={seeds:2d} wall/run-set {np.mean(walls):6.1f}s ({np.mean(walls)/n*1000:.0f} ms/game) peak rss {peak:.0f} MB | across seeds: margin mean {np.mean(ms):+.2f} sd {sd_(ms):.2f}, total mean {np.mean(ts):.2f} sd {sd_(ts):.2f}, home win mean {np.mean(ws):.3f} sd {100*sd_(ws):.1f}pp",flush=True)
