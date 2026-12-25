"""SGP unseen-games check, step 3 (rule: .syndicate/prereg_2026-12-25_sgp_unseen_games_check.md). python sgp_score.py <workdir> <nba|nfl> <sgp_file.json>"""
import json,sys,re,collections,itertools,datetime as dt,math
import numpy as np
from scipy.stats import norm
W,sp,F=sys.argv[1:4]
cells=json.load(open(F))['cells']['market']
def nm(s): return re.sub('[^a-z]','',s.lower())
def ts(d): return dt.datetime.fromisoformat(d.replace('Z','+00:00')).timestamp()
box=json.load(open(f'{W}/sgp/{sp}_box.json')); box={k:v for k,v in box.items() if v}
if sp=='nba':
    CODE={'player_points':'PTS','player_rebounds':'REB','player_assists':'AST','player_threes':'FG3M','player_steals':'STL','player_blocks':'BLK','player_points_rebounds_assists':'PRA','player_points_rebounds':'PR','player_points_assists':'PA','player_rebounds_assists':'RA'}
    def num(s,k):
        v=s.get(k)
        if v in(None,'','--'): return None
        return float(v.split('-')[0])
    def stat(o,m):
        s=o['st']; g=lambda k:num(s,k)
        P,R,A=g('PTS'),g('REB'),g('AST')
        v={'PTS':P,'REB':R,'AST':A,'FG3M':g('3PT'),'STL':g('STL'),'BLK':g('BLK')}
        if None in(P,R,A): return None if m in('PRA','PR','PA','RA') else v.get(m)
        v.update(PRA=P+R+A,PR=P+R,PA=P+A,RA=R+A); return v.get(m)
else:
    CODE={'Passing Yards':'Passing Yards','Passing TDs':'Passing TDs','Passing Attempts':'Passing Attempts','Interceptions':'Interceptions','Receptions':'Receptions','Receiving Yards':'Receiving Yards','Rushing Yards':'Rushing Yards','Rushing Attempts':'Rushing Attempts','Anytime TD':'Anytime TD'}
    def stat(o,m):
        s=o['st']
        def f(k):
            v=s.get(k)
            try: return float(v)
            except Exception: return None
        if m=='Passing Yards': return f('passing:YDS')
        if m=='Passing TDs': return f('passing:TD')
        if m=='Interceptions': return f('passing:INT')
        if m=='Passing Attempts':
            v=s.get('passing:C/ATT'); return float(v.split('/')[1]) if v and '/' in v else None
        if m=='Receptions': return f('receiving:REC')
        if m=='Receiving Yards': return f('receiving:YDS')
        if m=='Rushing Yards': return f('rushing:YDS')
        if m=='Rushing Attempts': return f('rushing:CAR')
        if m=='Anytime TD': return (f('rushing:TD') or 0)+(f('receiving:TD') or 0)
byteams={}
for k,g in box.items(): byteams.setdefault((nm(g['h']),nm(g['a'])),[]).append((ts(g['date']),k))
legs=collections.defaultdict(list)
for l in open(f'{W}/sgp/{sp}_legs.jsonl'):
    r=json.loads(l)
    if r['m'] in CODE and 0.03<r['p']<0.97: legs[r['e']].append(r)
cnt=collections.Counter(); pairs=collections.defaultdict(lambda:collections.defaultdict(lambda:[0,0.0,0.0,0.0,0.0,0.0]))  # per type per game: n, sum dy, sum dd, both, model, indep
def phi2(pa,pb,rho):
    a,b=norm.ppf(pa),norm.ppf(pb); pa_,pb_=norm.pdf(a),norm.pdf(b)
    # tetrachoric series: P11 = PaPb + phi(a)phi(b) sum_{k>=1} rho^k/k! He_{k-1}(a)He_{k-1}(b)
    He=lambda n,x:[1,x,x*x-1,x**3-3*x,x**4-6*x*x+3,x**5-10*x**3+15*x][n]
    s=sum(rho**k/math.factorial(k)*He(k-1,a)*He(k-1,b) for k in range(1,7))
    return pa*pb+pa_*pb_*s
games=[]
for e,L in legs.items():
    c=L[0]['ct']; h,a=nm(L[0]['h']),nm(L[0]['a'])
    cand=[k for t,k in byteams.get((h,a),[]) if abs(t-c)<86400*1.5]
    if len(cand)!=1: cnt['game no box match']+=1; continue
    g=box[cand[0]]; cnt['games']+=1
    gl=[]
    for r in L:
        o=g['pl'].get(nm(r['pl']))
        if not o or o['dnp']: cnt['leg: player not in box / dnp']+=1; continue
        v=stat(o,CODE[r['m']])
        if v is None: cnt['leg: stat missing']+=1; continue
        if sp=='nba' and v==r['line']: cnt['leg push']+=1; continue
        gl.append((r,o['team'],1 if v>r['line'] else 0))
    games.append((c,e,gl))
games.sort(key=lambda x:x[0]); half=len(games)//2
def logit(p): return np.log(p/(1-p))
shift={}
early=collections.defaultdict(list)
for c,e,gl in games:
    for r,t,o in gl: early[CODE[r['m']]].append((r['p'],o))
for m,v in early.items():
    p=np.array([x[0] for x in v]); o=np.mean([x[1] for x in v]); lo,hi=-3.0,3.0
    for _ in range(50):
        mid=(lo+hi)/2
        if (1/(1+np.exp(-(logit(p)+mid)))).mean()>o: hi=mid
        else: lo=mid
    shift[m]=(lo+hi)/2
print('logit shift per market (ALL unseen games, A2; %d games):'%len(games),{k:round(v,3) for k,v in shift.items()},'| scored games:',len(games))
late=collections.defaultdict(list)
for c,e,gl in games:
    pl=[(r,t,o,1/(1+np.exp(-(logit(r['p'])+shift.get(CODE[r['m']],0.0))))) for r,t,o in gl]
    for r,t,o,pc in pl: late[CODE[r['m']]].append((pc,o))
    for (r1,t1,o1,pa),(r2,t2,o2,pb) in itertools.combinations(pl,2):
        if nm(r1['pl'])==nm(r2['pl']): rel='same_player'
        else: rel='teammate' if t1==t2 else 'opponent'
        m1,m2=sorted((CODE[r1['m']],CODE[r2['m']]))
        if m1==m2 and rel=='same_player': continue
        key=f'{m1}~{m2}~{rel}'; cell=cells.get(key)
        if cell is None: cnt['pair with no file cell']+=1; continue
        p11=phi2(pa,pb,cell['rho']); ind=pa*pb; y=o1*o2-ind; d=p11-ind
        x=pairs[key][e]; x[0]+=1; x[1]+=d*y; x[2]+=d*d; x[3]+=o1*o2; x[4]+=p11; x[5]+=ind
print('LATE-HALF marginal check (mean calibrated p vs actual over rate):',{k:(round(float(np.mean([x[0] for x in v])),3),round(float(np.mean([x[1] for x in v])),3)) for k,v in late.items()})
print(dict(cnt))
rng=np.random.default_rng(7); rows=[]
for key,G in pairs.items():
    A=np.array(list(G.values())); n=A[:,0].sum(); ng=len(A)
    if n<300 or ng<30: rows.append((key,'too few',int(n),ng)); continue
    b=A[:,1].sum()/A[:,2].sum(); idx=rng.integers(0,ng,(1000,ng))
    bb=A[:,1][idx].sum(1)/A[:,2][idx].sum(1)
    lo,hi=np.percentile(bb,[2.5,97.5]); p=2*min((bb<=0).mean(),(bb>=0).mean()); rho=cells[key]['rho']
    rows.append((key,'ok',int(n),ng,rho,b,lo,hi,p,A[:,3].sum()/n,A[:,4].sum()/n,A[:,5].sum()/n))
ok=sorted([r for r in rows if r[1]=='ok'],key=lambda r:r[8]); m=len(ok); adj={}; run=0
for i,r in enumerate(ok): run=max(run,min(1,(m-i)*r[8])); adj[r[0]]=run
print(f'{sp}: types tested {m}, too few {sum(r[1]!="ok" for r in rows)}')
print('type | pairs | games | file rho | b [95% CI] | Holm p | both-over actual / model / indep | reading')
for r in sorted(ok,key=lambda r:-abs(r[4])):
    key,_,n,ng,rho,b,lo,hi,p,act,mod,ind=r; q=adj[key]
    read='REAL' if lo>0 and q<0.05 else 'INDEPENDENT' if (lo<=0<=hi or lo<=0) and (abs(rho)<=0.05 or hi*abs(rho)<0.03) else 'UNDERPOWERED'
    if key.endswith('same_player') and read=='REAL': read+=' (overlapping legs)'
    print(f'{key} | {n} | {ng} | {rho:+.3f} | {b:+.2f} [{lo:+.2f},{hi:+.2f}] | {q:.3f} | {act:.4f} / {mod:.4f} / {ind:.4f} | {read}')
json.dump(rows,open(f'{W}/sgp/{sp}_score.json','w'))
