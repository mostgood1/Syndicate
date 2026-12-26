"""Test 3 step 1: last pregame quote per exchange contract. python exch_contracts.py <workdir>"""
import json,glob,sys,collections,datetime as dt
W=sys.argv[1]
def T(s):
    try: return dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
    except Exception: return None
def imp(p): return 100/(p+100) if p>0 else -p/(-p+100)
last={}; first={}
for fn in glob.glob(f'{W}/exch/*.jsonl'):
    for l in open(fn,errors='replace'):
        try: r=json.loads(l)
        except Exception: continue
        if r['bookmaker'] not in('kalshi','polymarket'): continue
        t=T(r['captured_at']); ct=T(r['commence_time'])
        if t is None or ct is None or t>=ct-60: continue
        line=r.get('line'); line=None if line is None or line!=line else line
        k=(r['bookmaker'],r['sport'],r['event_id'],r['market'],r['segment'],r['selection'],r.get('player_name'),line)
        if k not in last or t>last[k][0]: last[k]=(t,r['price'],ct,r['home_team'],r['away_team'],r['kind'])
        if k not in first or t<first[k][0]: first[k]=(t,r['price'])
rows=[]
for k,(t,px,ct,h,a,kind) in last.items():
    rows.append({'venue':k[0],'sp':k[1],'eid':k[2],'mk':k[3],'seg':k[4],'sel':k[5],'player':k[6],'L':k[7],'px':px,'p':imp(px),'t':t,'ct':ct,'home':h,'away':a,'kind':kind,'px_first':first[k][1],'t_first':first[k][0]})
json.dump(rows,open(f'{W}/contracts.json','w')); print(len(rows))
c=collections.Counter((r['sp'],r['kind'],r['mk'] if r['kind']=='game' else 'prop') for r in rows)
for k,v in c.most_common(25): print(k,v)
print(collections.Counter(r['venue'] for r in rows))
print('p bands',collections.Counter('<.25' if r['p']<.25 else '.25-.5' if r['p']<.5 else '.5-.7' if r['p']<.7 else '>=.7' for r in rows))
