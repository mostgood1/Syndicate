import json,glob,random,statistics as st,math
random.seed(7)
files=sorted(glob.glob('/home/syndicate-dev/scratch_nba/nba_source/data/processed/smart_sim_2026-12-31_*.json'))
def draws(h):  # histogram {value: count} -> list
    out=[]
    for k,c in h.items(): out+= [float(k)]*int(c)
    return out
res={}
for f in files:
    d=json.load(open(f)); seg=d['score']['dist']['segments']['full']
    m=draws(seg['margin']); t=draws(seg['total'])
    print(f.split("_")[-2], len(m), len(t)) if len(m)!=100 else None
    # pair margin/total unknown (separate histograms) -> treat separately; win = margin>0
    name=f.split('_')[-2]+'@'+f.split('_')[-1][:3]
    row={'mean_m':st.mean(m),'mean_t':st.mean(t),'sd_m':st.pstdev(m),'sd_t':st.pstdev(t),'p':sum(x>0 for x in m)/100}
    for n in (100,400,1000,2500):
        mm=[];tt=[];pp=[]
        for _ in range(1500):
            s=[random.choice(m) for _ in range(n)]
            mm.append(st.mean(s)); pp.append(sum(x>0 for x in s)/n)
            tt.append(st.mean(random.choice(t) for _ in range(n)))
        row[n]=(st.pstdev(mm),st.pstdev(tt),st.pstdev(pp))
    res[name]=row
print('game        sd_m  sd_t | SE of mean margin / total / home win at n=100,400,1000,2500')
agg={n:[0,0,0] for n in (100,400,1000,2500)}
for k,r in res.items():
    print(f"{k:9} {r['sd_m']:5.1f} {r['sd_t']:5.1f} | "+' | '.join(f"{r[n][0]:.2f}/{r[n][1]:.2f}/{100*r[n][2]:.1f}pp" for n in (100,400,1000,2500)))
    for n in agg:
        for i in range(3): agg[n][i]+=r[n][i]/len(res)
print('avg SE   ', ' | '.join(f"n={n}: margin {a[0]:.2f}, total {a[1]:.2f}, win {100*a[2]:.1f}pp" for n,a in agg.items()))
