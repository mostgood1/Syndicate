"""Counts only, no outcomes: W1-DK flags and price-open check per slate, women's live totals."""
import json, glob, bisect, math, collections, sys, datetime as dt
W='/tmp/claude-1002/scr/w'
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
def key(n): return ''.join(c for c in n.casefold() if c.isalnum())
out={}
for day in ('2026-12-22','2026-12-23','2026-12-27','2026-12-28'):
    sb=json.load(open(f'{W}/sb_{day}.json'))['games']
    sbk={(key(g['home']['name']),key(g['away']['name'])) for g in sb}
    led=collections.defaultdict(list); names={}
    for l in open(f'{W}/led_{day}.jsonl'):
        r=json.loads(l)
        if r.get('segment')!='full' or r.get('market')!='totals': continue
        led[r['event_id']].append(r); names[r['event_id']]=(key(r['home_team']),key(r['away_team']))
    dk=collections.defaultdict(list)   # event -> capture times of DK full totals rows
    dkl=collections.defaultdict(list)  # event -> (t,line,sel)
    for l in open(f'{W}/q_{day}.jsonl'):
        r=json.loads(l)
        if r.get('kind')!='game' or r['bookmaker']!='draftkings' or r['market']!='totals' or r['segment']!='full': continue
        t=T(r['captured_at']); dk[r['event_id']].append(t); dkl[r['event_id']].append((t,r['line'],r['selection']))
    for v in dk.values(): v.sort()
    for v in dkl.values(): v.sort()
    polls=collections.defaultdict(list)
    for l in open(f'{W}/hb_{day}.jsonl'):
        r=json.loads(l)
        if 'draftkings' in r['books']:
            for e in r['events']: polls[e].append(T(r['captured_at']))
    for v in polls.values(): v.sort()
    live=[e for e,rs in led.items() if any(r.get('game_state')=='live' or r.get('state_period') for r in rs)]
    matched=[e for e in live if names[e] in sbk]
    tot=flags=nopoll=fresh=bk=either=0; fg=set(); eg=set()
    for e in live:
        rs=sorted(led[e],key=lambda r:r['recorded_at']); seen=set()
        for r in rs:
            if r.get('state_period') is None or r.get('model_total_mean') is None or r.get('line') is None: continue
            st=T(r['recorded_at'])-T(r['live_state_as_of']) if r.get('live_state_as_of') else 999
            if st>120: continue
            left=(4-r['state_period'])*10+r['state_clock_seconds']/60
            if left<=0.5 or left>40: continue
            k=int(left//4)
            if k in seen: continue
            seen.add(k); tot+=1
            x=(r['model_total_mean']-r['line'])/(13*math.sqrt(left/40))
            if abs(x)<0.5: continue
            flags+=1
            t=T(r['recorded_at']); P=polls.get(e,[]); i=bisect.bisect_left(P,t+30)
            if i==len(P) or P[i]-(t+30)>300: nopoll+=1; continue
            c=P[i]; A=dk.get(e,[]); j=bisect.bisect_right(A,c+1)-1
            f1= j>=0 and A[j]>=c-20
            f2=any('draftkings' in (q.get('books_key') or '') for q in rs if c-20<=T(q['recorded_at'])<=c+75)
            if f1: fresh+=1
            if f2: bk+=1
            if f1 or f2: either+=1; eg.add(e)
            fg.add(e)
    out[day]=dict(scoreboard=len(sb),ledger_games_live=len(live),matched_exact=len(matched),snapshots=tot,flags=flags,no_poll=nopoll,fresh=fresh,books_key=bk,open_either=either,games_with_flag=len(fg),games_with_open_flag=len(eg))
    print(day,out[day])
