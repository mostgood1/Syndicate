import json,glob,sys,math,random,collections,bisect
from datetime import datetime
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQRgzkGowQTf35k8rga'); sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQRgzkGowQTf35k8rga/scripts')
from syndicate.features.scenario import ncaab_chat as CH
from write_live_total_lines_ncaab import norm_key
M=json.load(open('/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQRgzkGowQTf35k8rga/syndicate/features/scenario/ncaab_totals_model_v1.json'))
def ts(s): return datetime.fromisoformat(str(s).replace('Z','+00:00').replace(' ','T')).timestamp()
fin=json.load(open('finals.json'))
byname={}
for k,v in fin.items(): byname[(norm_key(v['home']),norm_key(v['away']))]=k
def dec(p): return 1+p/100 if p>0 else 1+100/-p
rows=[];blow=[]
anch=[]
dates=sorted(f[2:12] for f in glob.glob('e_*.jsonl'))
for di,d in enumerate(dates):
    # quote snapshots per (espn id, book)
    raw=collections.defaultdict(list)
    for l in open(f'q_{d}.jsonl'):
        try:r=json.loads(l)
        except Exception: continue
        if r.get('market')!='totals' or r.get('segment')!='full' or r.get('selection') not in('over','under') or r.get('line') is None or r.get('price') is None: continue
        eid=byname.get((norm_key(r['home_team']),norm_key(r['away_team'])))
        if not eid: continue
        raw[(eid,str(r['bookmaker']).lower())].append((ts(r['captured_at']),r['selection'],float(r['line']),int(r['price'])))
    snaps={}
    for k,v in raw.items():
        v.sort(); cur={}; out=[]
        for t,s,L,p in v:
            cur[s]=(L,p)
            if 'over' in cur and 'under' in cur and cur['over'][0]==cur['under'][0]:
                out.append((t,cur['over'][0],cur['over'][1],cur['under'][1]))
        if out: snaps[k]=out
    books=collections.defaultdict(list)
    for (eid,b) in snaps: books[eid].append(b)
    def at(eid,b,t):
        s=snaps[(eid,b)]; i=bisect.bisect_right([x[0] for x in s],t)-1
        if i<0 or t-s[i][0]>600: return None
        return s[i]
    seen=set()
    for l in open(f'e_{d}.jsonl'):
        r=json.loads(l)
        if r['p']!=2 or r['c'] is None or not(60<=r['c']<=600) or r['id'] not in fin or r['id'] not in books or r['h'] is None: continue
        T=ts(r['t'])
        g={'home':r['home'],'away':r['away'],'period':2,'clock_seconds':float(r['c']),'home_pts':r['h'],'away_pts':r['a'],'final':False,'state':'in','updated':r['t']}
        c=CH.calc(g,M)
        if isinstance(c,str): continue
        close=abs(c['margin'])<=5; need=CH.LEAN_EDGE+(CH.CLOSE_EXTRA if close else 0)
        total=fin[r['id']]['total']
        pref=None
        if abs(c['margin'])>=20 and 3<=c['mins']<=7:
            for b in sorted(books[r['id']]):
                s0=at(r['id'],b,T); s1=at(r['id'],b,T+30)
                if s0 and s1 and s0[1]-c['score']>=21 and total!=s1[1]:
                    blow.append(dict(di=di,id=r['id'],b=b,win=total<s1[1],ret=(dec(s1[3])-1 if total<s1[1] else -1),T=T,gap=s1[1]-c['score']))
        for b in sorted(books[r['id']]):
            s0=at(r['id'],b,T)
            if not s0: continue
            _,L,po,pu=s0
            pt=CH.p_over(c,L)
            a,bq=1/dec(po),1/dec(pu); pb=a/(a+bq)
            if b in('draftkings','fanatics') or pref is None: 
                if pref is None or b=='draftkings': pref=(b,L,pt,pb)
            # lean rule per side
            best=None
            for side,pr,pp,be in(('over',po,pt,a),('under',pu,1-pt,bq)):
                e=pp-be
                if best is None or e>best[0]: best=(e,side,pr,pp,be)
            e,side,pr,pp,be=best
            if e>=need:
                s1=at(r['id'],b,T+30)
                if not s1 or s1[0]<T-300: continue
                _,L1,po1,pu1=s1
                if total==L1: continue
                win=(total>L1) if side=='over' else (total<L1)
                pr1=po1 if side=='over' else pu1
                rows.append(dict(d=d,di=di,id=r['id'],b=b,side=side,gap=pp-(pb if side=='over' else 1-pb),edge=e,ptab=pp,pbook=(pb if side=='over' else 1-pb),win=win,ret=(dec(pr1)-1 if win else -1),close=close,lead=abs(c['margin']),mins=c['mins'],L0=L,L1=L1,T=T))
        if pref and r['id'] not in seen or pref and True:
            b,L,pt,pb=pref
            if total!=L: anch.append((di,pt,pb,1 if total>L else 0,r['id']))
json.dump(blow,open('blow.json','w')); json.dump(rows,open('leans.json','w')); json.dump(anch,open('anch.json','w'))
print(len(rows),'lean bets', len({x['id'] for x in rows}),'games;',len(anch),'anchor points')
