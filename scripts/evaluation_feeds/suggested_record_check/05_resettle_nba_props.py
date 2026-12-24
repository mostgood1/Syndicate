import json,pickle,collections,re,datetime as dt
exec(open('s1.py').read().split("res=collections.Counter()")[0])
box=json.load(open('nba_box.json'))
def num(s,k):
    v=s.get(k)
    if v in (None,'','--'): return None
    return float(v.split('-')[0]) if '-' in v else float(v)
def stat(pl,mk):
    s=pl['st']
    if not s or pl['dnp']: return None
    if (num(s,'MIN') or 0)==0: return None
    P,R,A=num(s,'PTS'),num(s,'REB'),num(s,'AST')
    m={'player_points':P,'player_rebounds':R,'player_assists':A,'player_threes':num(s,'3PT'),'player_steals':num(s,'STL'),'player_blocks':num(s,'BLK'),
       'player_points_rebounds_assists':P+R+A,'player_points_rebounds':P+R,'player_points_assists':P+A,'player_rebounds_assists':R+A}
    if mk in m: return m[mk]
    if mk in('player_double_double','player_triple_double'):
        n=sum(1 for v in (P,R,A,num(s,'STL'),num(s,'BLK')) if v is not None and v>=10)
        return n
    return 'x'
res=collections.Counter(); bad=[]; mm=[]
for x in d:
    r=x['r']
    if r['sport']!='nba': continue
    p=r['k'].split('|'); mk=p[1]
    if not mk.startswith('player_'): continue
    e=find('nba',r['ht'],r['at'],r['ct'])
    if not e or e['id'] not in box: res['nobox']+=1; continue
    pl=box[e['id']].get(norm(p[2]))
    if not pl: res['noplayer']+=1; continue
    v=stat(pl,mk)
    if v=='x': res['unk_market:'+mk]+=1; continue
    if v is None: res['dnp_but_state_graded']+=1; bad.append((r['k'],x['y'])); continue
    side=p[4]; line=float(p[5]) if p[5] else None
    if mk=='player_double_double': o= (v>=2) if side in('over','yes') else (v<2)
    elif mk=='player_triple_double': o=(v>=3) if side in('over','yes') else (v<3)
    else:
        if v==line: res['push_but_state_graded']+=1; continue
        o=(v>line) if side=='over' else (v<line)
    res['cmp']+=1
    if float(o)!=x['y']: res['DISAGREE']+=1; mm.append((r['k'],x['y'],v))
print(res); print(mm[:8]); print(bad[:5])
