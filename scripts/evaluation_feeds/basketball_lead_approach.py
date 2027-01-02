# needs lead_report.py (setup block) from the gap workdir; looking-back analysis, no price spent
exec(open('lead_report.py').read().split("out=[]; P=out.append")[0])
import collections
out=[]; P=out.append
def run(sp,lab,cond,xl,grow=3,keys=('mid_ret',)):
    S=[r for r in rows if r['sport']==sp]; byg=collections.defaultdict(list)
    for r in S: byg[r['game']].append(r)
    for g in byg: byg[g].sort(key=lambda r:-r['x'])
    Bset={}; Aset={}; reach={}
    for g,rs in byg.items():
        reach[g]=any(r['lead']>=20 for r in rs)
        for r in rs:
            a=r['mid_age']
            if r['mid_ret'] is None or a is None or a>=45 or not cond(r) or not xl(r): continue
            prev=[q for q in rs if 2.5<=q['x']-r['x']<=5.5]
            pl=prev[-1]['lead'] if prev else 9   # no earlier reading with lead>=10 -> it was under 10
            if 15<=r['lead']<=19 and r['lead']-pl>=grow and g not in Bset: Bset[g]=(g,r['mid_ret'])
            if r['lead']>=20 and g not in Aset: Aset[g]=(g,r['mid_ret'])
    P(f"\n== {lab} (lead 15-19 and up {grow}+ over the previous 3-5 game minutes; quote seen after reading; middle book)")
    P(L('B: bet on the approach (15-19 growing)',list(Bset.values())))
    P(L('A: wait for 20, games that triggered B only',[Aset[g] for g in Bset if g in Aset]))
    P(L('B on those games that later reached 20',[Bset[g] for g in Bset if g in Aset]))
    P(L('B on games that never reached 20',[Bset[g] for g in Bset if not reach[g]]))
    P(L('A: wait for 20, all games',list(Aset.values())))
    nb=len(Bset); ub=sum(v for _,v in Bset.values()); ua=sum(Aset[g][1] for g in Bset if g in Aset)
    P(f"   per {nb} B-triggered games: B bets {nb}, units {ub:+.1f}; A bets {sum(1 for g in Bset if g in Aset)}, units {ua:+.1f} ({sum(1 for g in Bset if not reach[g])} games never reached 20)")
for sp,lab in (('wncaab',"WOMEN'S"),('ncaab',"MEN'S")):
  for gl in (None,):
    for cn,cd in (('any gap',lambda r:True),('ours >=3 under',lambda r:r['gap']<=-3)):
        run(sp,f"{lab} whole game, {cn}",cd,lambda r:True)
        run(sp,f"{lab} 2nd half/Q4 only (x<=20 women's / <=20 men's), {cn}",cd,lambda r:r['x']<=(10 if sp=='wncaab' else 10))
# direct Q4 4-7 women's 15-19
S=[r for r in rows if r['sport']=='wncaab' and r['period']==4 and 4<=r['x']<=7 and 15<=r['lead']<=19]
P("\n== WOMEN'S Q4 4:00-7:00 left, lead 15-19, first reading per game, quote seen after")
P(L('any gap, middle book',[v for v in __import__('builtins').list(map(lambda t:t,[]))]) if False else L('any gap, middle',list({r['game']:(r['game'],r['mid_ret']) for r in sorted(S,key=lambda r:r['x']) if r['mid_ret'] is not None and r['mid_age'] is not None and r['mid_age']<45}.values())))
for nm,c in (('ours>=3 under',lambda r:r['gap']<=-3),('ours>=0 under',lambda r:r['gap']<0)):
    P(L(nm+' middle',list({r['game']:(r['game'],r['mid_ret']) for r in sorted([r for r in S if c(r)],key=lambda r:r['x']) if r['mid_ret'] is not None and r['mid_age'] is not None and r['mid_age']<45}.values())))
P(L('DraftKings any gap',list({r['game']:(r['game'],r['draftkings_ret']) for r in sorted(S,key=lambda r:r['x']) if r['draftkings_ret'] is not None and r['draftkings_age'] is not None and r['draftkings_age']<45}.values())))
open('approach.txt','w').write("\n".join(out)); print("\n".join(out))
