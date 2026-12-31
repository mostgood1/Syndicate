import json,sys,collections,statistics as st,math
def run(path,label):
    rows=collections.defaultdict(dict)
    for line in open(path):
        try: r=json.loads(line)
        except: continue
        if r.get('segment')!='full' or r.get('carried_forward') or r.get('game_state')!='live': continue
        if r.get('model_margin_mean') is None or r.get('model_home_win_prob') is None or r.get('model_total_mean') is None or r.get('state_home_score') is None: continue
        k=(r['event_id'],r['market']); t=r['recorded_at']; rows[k][r['live_state_as_of']]=(t,r)   # one per live-state timestamp
    pairs=[]
    for ev,d in rows.items():
        seq=sorted(d.values(),key=lambda x:x[0])
        for (t1,a),(t2,b) in zip(seq,seq[1:]):
            if (a['state_home_score'],a['state_away_score'],a['state_period'])!=(b['state_home_score'],b['state_away_score'],b['state_period']): continue
            c1,c2=a.get('state_clock_seconds'),b.get('state_clock_seconds')
            if c1 is None or c2 is None or not(0<=c1-c2<=75): continue   # same score, <=75 s of game clock between ticks
            if a.get('sims_run')!=200 or b.get('sims_run')!=200: continue
            lead=a['state_home_score']-a['state_away_score']
            per=a['state_period']; rem=(max(0,(2-per))*1200 if per<=2 else 0)+c1  # seconds left in regulation (2 halves of 20:00)
            pairs.append((rem,b['model_margin_mean']-a['model_margin_mean'],b['model_total_mean']-a['model_total_mean'],b['model_home_win_prob']-a['model_home_win_prob'],a['model_home_win_prob']))
    print(label,'pairs',len(pairs),'(paired within the same market; win chance is meaningful only for market h2h)')
    buckets=[(2400,1800,'first 10 min'),(1800,1200,'10-20 min (to half)'),(1200,600,'half 2, 20-10 left'),(600,180,'10-3 min left'),(180,0,'last 3 min')]
    hi=0
    for lo_,hi_,name in [(2400,1800,'>30 min left'),(1800,1200,'20-30 min left'),(1200,600,'10-20 min left'),(600,180,'3-10 min left'),(180,-1,'<3 min left')]:
        sel=[p for p in pairs if hi_<p[0]<=lo_]
        if len(sel)<8: print(f'  {name:16} n={len(sel)} too few'); continue
        # SD of a difference of two independent noisy reads = sqrt(2)*per-read noise
        dm=st.pstdev([p[1] for p in sel]); dt=st.pstdev([p[2] for p in sel]); dp=st.pstdev([p[3] for p in sel])
        mid=[p for p in sel if 0.2<p[4]<0.8]; dpm=st.pstdev([p[3] for p in mid]) if len(mid)>=8 else float('nan')
        print(f'  {name:16} n={len(sel):4} | two reads differ by SD: margin {dm:.2f} pts, total {dt:.2f} pts, win {100*dp:.1f}pp (mid-range games {100*dpm:.1f}pp) -> per-read noise margin {dm/math.sqrt(2):.2f}, win {100*dp/math.sqrt(2):.1f}pp')
run('/tmp/led_ncaab.jsonl','men')
run('/tmp/led_wncaab.jsonl','women')
