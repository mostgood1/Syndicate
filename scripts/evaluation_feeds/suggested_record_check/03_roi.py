import json,collections,pickle,random
mine=pickle.load(open('mine.pkl','rb'))
def dec(p): return 1+p/100 if p>0 else 1+100/-p
d=[]
dp=0
for r,row in mine:
    if r['px']!=row['px']: dp+=1
    pnl=(dec(r['px'])-1) if row['y']==1.0 else -1.0
    d.append(dict(r=r,y=row['y'],pnl=pnl,pnl_state=row['pnl'],game=r['sport']+'|'+r['k'].split('|')[0],date=r['ct'][:10],bk=r['bk'],ev=r['ev'],sport=r['sport'],mk=r['k'].split('|')[1]))
print('n',len(d),'px differs',dp)
def clus(rows,B=1000):
    g=collections.defaultdict(list)
    for x in rows: g[x['game']].append(x['pnl'])
    ks=list(g); s={k:sum(v) for k,v in g.items()}; n={k:len(v) for k,v in g.items()}
    tot=sum(s.values()); N=sum(n.values()); random.seed(7)
    bs=[]
    for _ in range(B):
        S=Nn=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; Nn+=n[k]
        bs.append(S/Nn)
    bs.sort(); return tot/N,N,len(ks),bs[int(.025*B)],bs[int(.975*B)]
print('mine all',clus(d))
print('state pnl all', sum(x['pnl_state'] for x in d)/len(d), 'my pnl', sum(x['pnl'] for x in d)/len(d))
print('mean claimed ev', sum(x['ev'] for x in d)/len(d))
by=collections.defaultdict(list)
for x in d: by[x['bk']].append(x)
for k,v in sorted(by.items(),key=lambda kv:-len(kv[1]))[:8]: print(k,len(v),round(100*sum(x['pnl'] for x in v)/len(v),2))
dkf=[x for x in d if x['bk'] in('draftkings','fanatics')]
print('dk+fan',clus(dkf))
pickle.dump(d,open('d.pkl','wb'))
