import json,collections,random,datetime,statistics as st
def dec(a): return 1+a/100 if a>0 else 1+100/abs(a)
def iso(s): return datetime.datetime.fromisoformat(str(s).replace("Z","+00:00")).replace(tzinfo=None)
close={}
for line in open("pl.jsonl"):
    r=json.loads(line)
    sp,ev,mk,seg,pl,sd,ln=(r["k"].split("|")+[""]*7)[:7]
    k=(sp,f"{ev}|{mk}|{pl}|{seg}|{sd}|{ln}")
    c=close.get(k)
    if c is None or r["lt"]>c["lt"]: close[k]=r
best=collections.defaultdict(dict)  # (date,sport)-> k -> (rowA,rowB)
nrows=0
for line in open("pop12.jsonl"):
    r=json.loads(line)
    if r["sc"] is None or r["px"] is None or r["ev"] is None: continue
    nrows+=1
    fee=0.0
    if r["fb"] not in (None,"none") and r["n2"] is not None: fee=max(0.0,r["ev"]-r["n2"])
    sc=r["sc"]; vp=r["vp"]
    if fee>0:
        scn=(vp-fee)*(sc/vp) if vp and vp>0 else sc-fee
    else: scn=sc
    r["fee"]=fee; r["scn"]=scn
    d=(r["t"][:10],r["sport"]); b=best[d]
    cur=b.get(r["k"])
    if cur is None: b[r["k"]]=[r,r]
    else:
        if sc>cur[0]["sc"]: cur[0]=r
        if scn>cur[1]["scn"]: cur[1]=r
print("rows",nrows,"slates",len(best))
def edge(r):
    sp=r["sport"]; c=close.get((sp,r["k"]))
    if not c or c["last"]["pm"] is None or not c["last"]["two"] or not c.get("ct"): return None
    if (iso(c["ct"])-iso(c["lt"])).total_seconds()/60>120: return None
    if r["t"]>=c["lt"]: return None
    return 100*(c["last"]["pm"]*dec(r["px"])-1)-r["fee"]
res=[]; changed_tot=0; picks_tot=0; unev=0
Aonly=[];Bonly=[];Aall=[];Ball=[]
bookA=collections.Counter(); bookB=collections.Counter()
for (date,sport),b in sorted(best.items()):
    if date<"2026-12-01": continue
    ks=list(b)
    topA=sorted(ks,key=lambda k:-b[k][0]["sc"])[:25]
    topB=sorted(ks,key=lambda k:-b[k][1]["scn"])[:25]
    sa,sb=set(topA),set(topB)
    picks_tot+=len(topA)
    # evaluate each set with the row each ranking chose
    for k in topA:
        e=edge(b[k][0]); 
        if e is not None: Aall.append((k.split("|")[0],e,date))
    for k in topB:
        e=edge(b[k][1]); 
        if e is not None: Ball.append((k.split("|")[0],e,date))
    # changed picks: key leaves or key stays but book changes
    for k in sa-sb:
        e=edge(b[k][0]); bookA[b[k][0]["bk"]]+=1
        if e is not None: Aonly.append((k.split("|")[0],e))
    for k in sb-sa:
        e=edge(b[k][1]); bookB[b[k][1]["bk"]]+=1
        if e is not None: Bonly.append((k.split("|")[0],e))
    changed_tot+=len(sa-sb)
    both=[k for k in sa&sb if b[k][0]["bk"]!=b[k][1]["bk"]]
    for k in both:
        ea,eb=edge(b[k][0]),edge(b[k][1])
        res.append((k.split("|")[0],ea,eb,b[k][0]["bk"],b[k][1]["bk"]))
print("top25 slots",picks_tot,"keys dropped from top25",changed_tot,"same key, different book",len(res))
def mean(x): return sum(x)/len(x) if x else float("nan")
def boot(pairs_a,pairs_b,B=2000):
    ga=collections.defaultdict(list);gb=collections.defaultdict(list)
    for g,e in pairs_a: ga[g].append(e)
    for g,e in pairs_b: gb[g].append(e)
    games=sorted(set(ga)|set(gb)); out=[]
    random.seed(1)
    for _ in range(B):
        s=[random.choice(games) for _ in games]
        a=[e for g in s for e in ga.get(g,[])]; bb=[e for g in s for e in gb.get(g,[])]
        if a and bb: out.append(mean(bb)-mean(a))
    out.sort(); return out[int(.025*len(out))],out[int(.975*len(out))]
print("A top25 with close:",len(Aall),"mean net close edge",round(mean([e for _,e,_ in Aall]),2))
print("B top25 with close:",len(Ball),"mean",round(mean([e for _,e,_ in Ball]),2))
a=[(g,e) for g,e,_ in Aall]; bb=[(g,e) for g,e,_ in Ball]
print("B-A pooled",round(mean([e for _,e in bb])-mean([e for _,e in a]),2),boot(a,bb))
print("dropped (A only) n",len(Aonly),"mean",round(mean([e for _,e in Aonly]),2),"| added (B only) n",len(Bonly),"mean",round(mean([e for _,e in Bonly]),2))
if Aonly and Bonly: print("added-dropped",round(mean([e for _,e in Bonly])-mean([e for _,e in Aonly]),2),boot(Aonly,Bonly))
print("dropped by book",bookA.most_common(8)); print("added by book",bookB.most_common(8))
rr=[(g,ea,eb) for g,ea,eb,_,_ in res if ea is not None and eb is not None]
print("book swaps with close",len(rr),"mean A",round(mean([x[1] for x in rr]),2),"mean B",round(mean([x[2] for x in rr]),2))
print("swap pairs",collections.Counter((x[3],x[4]) for x in res).most_common(6))
# by half
for lo,hi in (("2026-12-01","2026-12-12"),("2026-12-12","2026-12-25")):
    a2=[(g,e) for g,e,d in Aall if lo<=d<hi]; b2=[(g,e) for g,e,d in Ball if lo<=d<hi]
    print(lo,"A",len(a2),round(mean([e for _,e in a2]),2),"B",len(b2),round(mean([e for _,e in b2]),2))
