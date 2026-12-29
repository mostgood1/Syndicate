"""Test 3 step 2: settle exchange contracts (ESPN finals for game lines in nba/ncaab/ncaaf/nfl/wncaab, ESPN box scores for NBA player props).
python exch_settle.py <workdir>  -> <workdir>/settled.json"""
import json,sys,re,collections,datetime as dt,urllib.request,os
W=sys.argv[1]
fin=json.load(open(f'{W}/finals.json')); rows=json.load(open(f'{W}/contracts.json'))
def norm(s): return re.sub(r'[^a-z0-9 ]','',(s or '').lower().replace('&','and')).replace(' st ',' state ')
idx=collections.defaultdict(list)
for sp,evs in fin.items():
    for e in evs: idx[(sp,norm(e['h']),norm(e['a']))].append(e)
def find(sp,h,a,ct):
    c=[e for e in idx.get((sp,norm(h),norm(a)),[]) if abs(dt.datetime.fromisoformat(e['date'].replace('Z','+00:00')).timestamp()-ct)<36*3600]
    return c[0] if c else None
box={}
bp=f'{W}/nba_box.json'
if os.path.exists(bp): box=json.load(open(bp))
def getbox(eid):
    if eid in box: return box[eid]
    try: j=json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}",timeout=30))
    except Exception: box[eid]=None; return None
    pl={}
    for tm in j['boxscore']['players']:
        for grp in tm['statistics']:
            for a in grp['athletes']:
                pl[norm(a['athlete']['displayName'])]={'st':dict(zip(grp['labels'],a['stats'])) if a['stats'] else {},'dnp':a.get('didNotPlay')}
    box[eid]=pl; return pl
def num(s,k):
    v=s.get(k)
    if v in (None,'','--'): return None
    return float(v.split('-')[0]) if '-' in v else float(v)
def prop_val(pl,mk):
    s=pl['st']
    if not s or pl['dnp'] or (num(s,'MIN') or 0)==0: return 'dnp'
    P,R,A=num(s,'PTS'),num(s,'REB'),num(s,'AST')
    m={'player_points':P,'player_rebounds':R,'player_assists':A,'player_threes':num(s,'3PT'),'player_steals':num(s,'STL'),'player_blocks':num(s,'BLK'),
       'player_points_rebounds_assists':P+R+A,'player_points_rebounds':P+R,'player_points_assists':P+A,'player_rebounds_assists':R+A}
    return m.get(mk,'x')
cnt=collections.Counter(); out=[]
for r in rows:
    sp=r['sp']; y=None; why=None
    if r['kind']=='game' and sp in('nba','ncaab','ncaaf','nfl','wncaab') and r['seg']=='full' and r['mk'] in('h2h','spreads','totals'):
        e=find(sp,r['home'],r['away'],r['ct'])
        if not e: why='no_final_match'
        elif not e['done']: why='not_final'
        else:
            hs,as_=float(e['hs']),float(e['as']); sel=r['sel']; L=r['L']
            if r['mk']=='h2h': y=None if hs==as_ else float((hs>as_) if sel=='home' else (as_>hs))
            elif r['mk']=='spreads':
                v=((hs-as_) if sel=='home' else (as_-hs))+L; y=None if v==0 else float(v>0)
            else:
                t=hs+as_; y=None if t==L else float((t>L) if sel=='over' else (t<L))
            if y is None: why='push'
    elif sp=='nba' and r['kind']=='prop' and r['seg']=='full' and (r['mk'].startswith('player_')):
        e=find('nba',r['home'],r['away'],r['ct'])
        if not e or not e['done']: why='no_final_match'
        else:
            pl=getbox(e['id']); p=(pl or {}).get(norm(r['player'])) if pl else None
            if not p: why='player_not_in_box'
            else:
                v=prop_val(p,r['mk'])
                if v=='dnp': why='dnp_void'
                elif v=='x': why='market_not_settled'
                elif r['L'] is None: why='no_line'
                elif v==r['L']: why='push'
                else: y=float((v>r['L']) if r['sel']=='over' else (v<r['L']))
    else: why='not_settled_here:'+sp+':'+r['kind']
    cnt[why or 'settled']+=1
    if y is not None: out.append({**r,'y':y,'game':sp+'|'+r['eid']})
json.dump(box,open(bp,'w')); json.dump(out,open(f'{W}/settled.json','w'))
for k,v in cnt.most_common(20): print(k,v)
print('settled',len(out))
