# needs lead_report.py (setup block) from the gap workdir; looking-back analysis, no price spent
exec(open('lead_report.py').read().split("out=[]; P=out.append")[0])
out=[]; P=out.append
BANDS=((10,13),(13,16),(16,18),(18,20),(20,25),(25,30),(30,99))
BL=[(10,12),(13,15),(16,17),(18,19),(20,24),(25,29),(30,99)]
def first_per_game(sub,key='mid_ret',seen=True,agelim=120):
    seen_g={}; 
    for r in sorted(sub,key=lambda r:(r['game'],-r['x'])):
        if r['game'] in seen_g: continue
        v=r[key]; a=r[key.replace('ret','age')] if key!='mid_ret' else r['mid_age']
        if v is None or a is None: continue
        if (seen and a>=45) or (not seen and a>agelim): continue
        seen_g[r['game']]=(r['game'],v)
    return list(seen_g.values())
def table(S,title,cond=lambda r:True,keys=(('middle book','mid_ret'),),xl=None):
    P(f"\n=== {title}")
    for lab,key in keys:
        P(f"-- {lab}, quote seen after the reading, first qualifying reading per game per band")
        for lo,hi in BL:
            sub=[r for r in S if lo<=r['lead']<=hi and cond(r) and (xl is None or xl(r))]
            P(L(f'lead {lo}-{hi}' if hi<99 else 'lead 30+',first_per_game(sub,key)))
for sp,lab,keys in (('wncaab',"WOMEN'S",(('middle book','mid_ret'),('DraftKings','draftkings_ret'))),('ncaab',"MEN'S",(('middle book','mid_ret'),('Fanatics','fanatics_ret')))):
    S=[r for r in rows if r['sport']==sp]
    for tl,xl in (('whole game',None),('last 6 minutes of the game',lambda r:r['x']<=6),('4th quarter/2nd half 4:00-7:00 left' if sp=='wncaab' else 'last 7:00-4:00',lambda r:4<=r['x']<=7)):
        table(S,f"{lab} {tl}: ANY gap",xl=xl,keys=keys)
        table(S,f"{lab} {tl}: our number >=3 under",cond=lambda r:r['gap']<=-3,xl=xl,keys=keys)
open('bands.txt','w').write("\n".join(out)); print("\n".join(out))
