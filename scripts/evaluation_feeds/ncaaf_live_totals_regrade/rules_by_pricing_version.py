import json,sys,subprocess,datetime as dt,collections,random,urllib.request,importlib.util
sp=importlib.util.spec_from_file_location('s','/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQP3JJ6eLMbksoFV8Ww/scripts/evaluation_feeds/strict_live_cells.py'); S=importlib.util.module_from_spec(sp); sp.loader.exec_module(S)
ESPN={'ncaab':'basketball/mens-college-basketball','wncaab':'basketball/womens-college-basketball','nhl':'hockey/nhl'}
def finals(sport,d0,d1):
    fin={}; d=d0-dt.timedelta(days=1)
    while d<=d1+dt.timedelta(days=1):
        u=f"https://site.api.espn.com/apis/site/v2/sports/{ESPN[sport]}/scoreboard?dates={d:%Y%m%d}&limit=500"+("&groups=50" if sport!='nhl' else "")
        try: j=json.load(urllib.request.urlopen(u,timeout=40))
        except Exception: d+=dt.timedelta(days=1); continue
        for e in j.get('events',[]):
            c=e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t={x['homeAway']:x for x in c['competitors']}
            try: fin.setdefault(str(d),[]).append((S.norm(t['home']['team']['displayName']),S.norm(t['away']['team']['displayName']),float(t['home']['score']),float(t['away']['score'])))
            except Exception: pass
        d+=dt.timedelta(days=1)
    return fin
def run(sport,market,rules,splits):
    cmd=f"grep -r -h -F '\"market\":\"{market}\"' /home/mostgood/syndicate-prod/data/{sport}_source/data/live_gameline_ledger"
    p=subprocess.Popen(['ssh','syndicate-ro',cmd],stdout=subprocess.PIPE,text=True)
    rows=[]
    for l in p.stdout:
        try:r=json.loads(l)
        except: continue
        if r.get('game_state')!='live' or r.get('segment')!='full' or r['date']<'2026-11-10': continue
        if r.get('model_home_win_prob') is None or r.get('market_fair_prob') is None: continue
        if not S.strict_ok(r): continue
        qa=r.get('quote_age_seconds')
        if qa is None or qa>120: continue
        rows.append((r['recorded_at'],r['date'],r['event_id'],r.get('line'),r.get('home_score'),r.get('away_score'),r['model_home_win_prob'],r['market_fair_prob'],qa,r['home_team'],r['away_team']))
    fin=finals(sport,dt.date(2026,11,10),dt.date(2026,12,23))
    seen=set();cache={};obs=[]
    for t,d,ev,L,hs,as_,p_,f_,qa,h,a in sorted(rows):
        if ev not in cache: cache[ev]=S.final_for(fin,d,h,a,loose=True)
        if cache[ev] is None: continue
        y=S.outcome(market,cache[ev][0],cache[ev][1],L)
        if y is None: continue
        k=(ev,L,hs,as_)
        if k in seen: continue
        seen.add(k); obs.append({'ev':ev,'d':d,'p':p_,'f':f_,'qa':qa,'gap':abs(p_-f_)*100,'y':y})
    print(f'## {sport} {market}: events {len(cache)}, unmatched {sum(1 for v in cache.values() if v is None)}, obs {len(obs)}',flush=True)
    for rname,pred in rules.items():
        for lab,lo,hi in splits:
            v=[o for o in obs if pred(o) and lo<=o['d']<=hi]
            by=collections.defaultdict(list)
            for o in v: by[o['ev']].append((o['p']-o['y'])**2-(o['f']-o['y'])**2)
            g=list(by.values())
            if len(g)<8: print(f'  {rname:26s} {lab:22s} games={len(g)} (too few)'); continue
            m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
            rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(1000))
            print(f'  {rname:26s} {lab:22s} games={len(g):4d} gap={m(g):+.4f} [{bs[25]:+.4f},{bs[975]:+.4f}]',flush=True)
sp1=[('11-10..12-07','2026-11-10','2026-12-07'),('12-08..12-23','2026-12-08','2026-12-23')]
run('ncaab','totals',{'G1-like gap10 qa30':lambda o:o['gap']>=10 and o['qa']<=30,'Y_q120 gap10 30<qa<=120':lambda o:o['gap']>=10 and 30<o['qa']<=120},sp1)
run('wncaab','totals',{'Y_wncaab gap10 qa30':lambda o:o['gap']>=10 and o['qa']<=30},[('11-10..12-07','2026-11-10','2026-12-07'),('12-08..12-21','2026-12-08','2026-12-21'),('12-22..12-23','2026-12-22','2026-12-23'),('12-08..12-23','2026-12-08','2026-12-23')])
run('nhl','h2h',{'Y_nhl_h2h gap10 qa120':lambda o:o['gap']>=10},[('11-10..11-23','2026-11-10','2026-11-23'),('11-24..12-07','2026-11-24','2026-12-07'),('12-08..12-23','2026-12-08','2026-12-23')])
