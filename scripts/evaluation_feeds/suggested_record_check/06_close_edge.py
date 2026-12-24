import json,pickle,collections,random,datetime as dt
d=pickle.load(open('d.pkl','rb'))
def dec(p): return 1+p/100 if p>0 else 1+100/-p
def T(s): return dt.datetime.fromisoformat(s.replace('Z','+00:00'))
cl={}
for l in open('pl.jsonl'):
    r=json.loads(l)
    if r['k'] not in cl or r['lt']>cl[r['k']]['lt']: cl[r['k']]=r
print('close keys',len(cl))
def key(x):
    r=x['r']; p=r['k'].split('|'); return '|'.join([r['sport'],p[0],p[1],p[3],p[2],p[4],p[5]])
n=0
for x in d:
    c=cl.get(key(x))
    x['cl']=c
    if c and c['pm'] is not None:
        x['pmc']=c['pm']; x['gap']=(T(x['r']['ct'])-T(c['lt'])).total_seconds()/60
        x['mins']=(T(x['r']['ct'])-T(x['r']['t'])).total_seconds()/60
        x['evc']=100*(c['pm']*dec(x['r']['px'])-1)
        n+=1
print('joined',n)
# sanity: first fair vs pf
dd=[abs(x['cl']['pf']-x['r']['fp']) for x in d if x['cl'] and x['cl']['pf'] is not None and x['r']['fp'] is not None]
print('first-fair diff mean',sum(dd)/len(dd),len(dd))
def clus(rows,f,B=1000):
    g=collections.defaultdict(list)
    for x in rows: g[x['game']].append(f(x))
    ks=list(g); s={k:sum(v) for k,v in g.items()}; nn={k:len(v) for k,v in g.items()}
    N=sum(nn.values()); tot=sum(s.values()); random.seed(7); bs=[]
    for _ in range(B):
        S=M=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; M+=nn[k]
        bs.append(S/M)
    bs.sort(); return round(tot/N,2),N,len(ks),round(bs[int(.025*B)],2),round(bs[int(.975*B)],2)
J=[x for x in d if 'evc' in x]
print('all joined: claimed',clus(J,lambda x:x['r']['ev']))
print('close edge (any gap)',clus(J,lambda x:x['evc']))
J2=[x for x in J if 0<=x['gap']<=120]
print('gap<=120',len(J2)); print(' claimed',clus(J2,lambda x:x['r']['ev'])); print(' close',clus(J2,lambda x:x['evc'])); print(' realized',clus(J2,lambda x:100*x['pnl']))
print('realized same set as all',clus(J,lambda x:100*x['pnl']))
# within 3h vs rest
for lab,f in [('<=3h',lambda x:0<=x['mins']<=180),('3-12h',lambda x:180<x['mins']<=720),('>12h',lambda x:x['mins']>720)]:
    S=[x for x in J2 if f(x)]
    if len(S)>50: print(lab,len(S),'claimed',clus(S,lambda x:x['r']['ev'])[0],'close',clus(S,lambda x:x['evc']),'realized',clus(S,lambda x:100*x['pnl']))
print('share kept <=3h', )
pickle.dump(d,open('d2.pkl','wb'))
