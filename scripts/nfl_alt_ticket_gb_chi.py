"""One-off planning calculator for the Packers at Bears alternate-line boost tickets (2026-12-25). Uses scripts/nfl_alt_lines_model.py output (~/ml_run/nfl_alt_resid.pkl). Read-only; prints chances and the lowest price worth taking."""
import pickle,numpy as np,sys
sys.path.insert(0,'.')
from syndicate.features.shared import most_likely as m
R=pickle.load(open('/home/syndicate-dev/ml_run/nfl_alt_resid.pkl','rb'))
def F(arr):
    r=np.sort(arr-np.median(arr)); return lambda x: float(np.searchsorted(r,x,side='left'))/len(r)
Fp,Fr,Ft,Fm=F(R['pass']),F(R['rec']),F(R['tres']),F(R['mres'])
shr=lambda p:0.5+0.7*(p-0.5)   # haircut for player legs: past-weeks check showed 5-9 pts overconfidence
LOVE,WAT,TOT,SPR=270.5,75.5,47.75,3.2   # main (consensus middle); Bears favoured by 3.2
def love_u(L): return shr(Fp((L-LOVE)/LOVE))
def wat_u(L): return shr(Fr((L-WAT)/WAT))
def tot_u(T): return Ft(T-TOT)
def gb_cover(x): return Fm(x-SPR)       # GB +x covers: Bears margin < x
def chi_cover(x): return 1-Fm(x-SPR)    # Bears -x covers: margin > x
print('Love under:',[(L,round(love_u(L),2)) for L in (250.5,260.5,270.5,280.5,290.5,300.5,310.5)])
print('Watson under:',[(L,round(wat_u(L),2)) for L in (65.5,75.5,85.5,95.5,105.5,115.5)])
print('Total under:',[(T,round(tot_u(T),2)) for T in (47.5,51.5,53.5,55.5,57.5,60.5)])
print('GB +x:',[(x,round(gb_cover(x),2)) for x in (3.5,6.5,7.5,9.5,10.5,13.5)],' Bears -x:',[(x,round(chi_cover(x),2)) for x in (0.5,3.5,6.5)])
def ticket(name,love,wat,other):
    # other: (label, chance) independent leg(s)
    pa,pb=love_u(love),wat_u(wat)
    j=m.joint_two(pa,pb,0.33)
    q=j
    for lab,p in other: q*=p
    ind=pa*pb
    for lab,p in other: ind*=p
    need=lambda q_:1+(1/q_-1)/1.25
    am=m.decimal_to_american_str
    print(f"\n{name}: Love under {love} ({pa:.0%}), Watson under {wat} ({pb:.0%}), "+", ".join(f"{l} ({p:.0%})" for l,p in other))
    print(f"   joint {q:.1%} (independent {ind:.1%}); fair before boost {am(1/q)}; LOWEST price {am(need(q))}; with 2-pt margin {am(need(q-0.02))}; boost-adjusted worth at fair price: {(q*(1+(1/q-1)*1.25)-1):+.1%}")
for nm,l,w,tt in (("A near +100",300.5,105.5,55.5),("A2",290.5,95.5,53.5),("B around +200",280.5,85.5,51.5),("B2",280.5,85.5,53.5)):
    ticket(nm,l,w,[(f"Under {tt} total",tot_u(tt))])
# side-based: Packers alt spread + total alt + one player leg
for nm,x,tt,pl in (("C1: GB +9.5, under 53.5, Love under 290.5",9.5,53.5,("Love under 290.5",love_u(290.5))),("C2: GB +7.5, under 51.5, Watson under 85.5",7.5,51.5,("Watson under 85.5",wat_u(85.5))),("C3: Bears -0.5? (ML-ish), under 51.5, Love under 280.5",-0.5,51.5,("Love under 280.5",love_u(280.5)))):
    p1=gb_cover(x) if x>0 else chi_cover(-x)
    q=p1*tot_u(tt)*pl[1]; need=1+(1/q-1)/1.25; am=m.decimal_to_american_str
    print(f"\n{nm}: legs {p1:.0%}, {tot_u(tt):.0%}, {pl[1]:.0%} independent -> joint {q:.1%}; fair {am(1/q)}; LOWEST {am(need)}; with 2-pt margin {am(1+(1/(q-0.02)-1)/1.25)}")
print('\n--- 75-80% legs')
print('Love under:',[(L,round(love_u(L),2)) for L in (320.5,330.5,340.5,350.5)])
print('Watson under:',[(L,round(wat_u(L),2)) for L in (125.5,135.5,150.5)])
print('Total under:',[(T,round(tot_u(T),2)) for T in (57.5,58.5,59.5)],' GB +:',[(x,round(gb_cover(x),2)) for x in (10.5,11.5,12.5)])
ticket("A3 near +100 (players capped by haircut)",340.5,135.5,[("Under 58.5 total",tot_u(58.5))])
ticket("A4 two team legs + one player: GB +10.5, under 57.5, Love under 320.5",320.5,125.5,[("Under 57.5 total",tot_u(57.5))])
p=gb_cover(10.5)*tot_u(57.5)*love_u(320.5); print('A5 GB +10.5 (%.0f%%), under 57.5 (%.0f%%), Love under 320.5 (%.0f%%): joint %.1f%%, fair %s, lowest %s, +2pt %s'%(gb_cover(10.5)*100,tot_u(57.5)*100,love_u(320.5)*100,p*100,m.decimal_to_american_str(1/p),m.decimal_to_american_str(1+(1/p-1)/1.25),m.decimal_to_american_str(1+(1/(p-.02)-1)/1.25)))
