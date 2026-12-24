import json,pickle,collections,re,datetime as dt
d=pickle.load(open('d.pkl','rb')); fin=json.load(open('finals.json'))
def norm(s): return re.sub(r'[^a-z0-9 ]','',(s or '').lower().replace('&','and')).replace(' st ',' state ')
def T(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00'))
idx=collections.defaultdict(list)
for sp,evs in fin.items():
    for e in evs: idx[(sp,norm(e['h']),norm(e['a']))].append(e)
def find(sp,h,a,ct):
    c=idx.get((sp,norm(h),norm(a)),[])
    c=[e for e in c if abs((T(e['date'])-T(ct)).total_seconds())<36*3600]
    if len(c)==1: return c[0]
    if len(c)>1: return min(c,key=lambda e:abs((T(e['date'])-T(ct)).total_seconds()))
def dec(p): return 1+p/100 if p>0 else 1+100/-p
res=collections.Counter(); out=[]
for x in d:
    r=x['r']; sp=r['sport']; p=r['k'].split('|'); mk=p[1]
    if sp not in fin or p[3]!='full' or mk not in('h2h','spreads','totals','spreads_alt','totals_alt'): continue
    e=find(sp,r['ht'],r['at'],r['ct'])
    if not e: res['nomatch']+=1; continue
    if not e['done']: res['notdone']+=1; continue
    hs,as_=float(e['hs']),float(e['as']); side=p[4]; line=float(p[5]) if p[5] else None
    if mk=='h2h': o=1 if (hs>as_ if side=='home' else as_>hs) else (0.5 if hs==as_ else 0)
    elif mk.startswith('spreads'):
        m=(hs-as_) if side=='home' else (as_-hs); v=m+line; o=1 if v>0 else (0.5 if v==0 else 0)
    else:
        t=hs+as_; o=1 if (t>line if side=='over' else t<line) else (0.5 if t==line else 0)
    mine=None if o==0.5 else float(o)
    res['settled']+=1
    out.append((x,mine))
    if mine is None:
        res['push_mine']+=1; res['push_but_state_graded']+= 1
    elif mine!=x['y']: res['DISAGREE']+=1; res['dis_'+sp]+=1
print(res)
dis=[(x['r']['k'],x['y'],m) for x,m in out if m is not None and m!=x['y']][:8]; print(dis)
pickle.dump(out,open('gl.pkl','wb'))
