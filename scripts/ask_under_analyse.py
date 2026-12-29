import pandas as pd, numpy as np
df=pd.read_csv(__import__("sys").argv[1])
df["u_win"]=(df.actual<df.line).astype(float)
df["o_win"]=(df.actual>df.line).astype(float)
df["push"]=(df.actual==df.line)
def dec(a): return np.where(a>0,1+a/100,1+100/-a.where(a<0,-1) if hasattr(a,'where') else 1)
df["dec_u"]=np.where(df.price_u>0,1+df.price_u/100,1+100/np.abs(df.price_u))
df["dec_o"]=np.where(df.price_o>0,1+df.price_o/100,1+100/np.abs(df.price_o))
d=df[~df.push].copy()
d["roi_u"]=np.where(d.u_win==1,d.dec_u-1,-1.0)
d["roi_o"]=np.where(d.o_win==1,d.dec_o-1,-1.0)
d["gap_u"]=d.ours_u-d.book_u; d["gap_o"]=d.ours_o-d.book_o
d["main"]=d.groupby(["date","player","stat"]).book_u.transform(lambda s:(s-0.5).abs()==(s-0.5).abs().min())
print("pairs",len(d),"main-line only",d.main.sum(),"weeks",d.week.min(),d.week.max(),"games-days",d.date.nunique())
def rep(x,name):
    if len(x)<30: print(f"{name:42s} n={len(x)} (too few)"); return
    se=x.roi_u.std()/np.sqrt(len(x)) if "u" in name[:1] else 0
    print(f"{name:42s} n={len(x):5d} ours {x.sc_ours.mean():.2f} book {x.sc_book.mean():.2f} hit {x.sc_win.mean():.3f}  ROI {x.sc_roi.mean()*100:+.1f}% (±{2*x.sc_roi.std()/np.sqrt(len(x))*100:.1f})")
for side in ("u","o"):
    x=d.copy()
    x["sc_ours"]=x["ours_"+side]; x["sc_book"]=x["book_"+side]; x["sc_win"]=x[side+"_win"]; x["sc_roi"]=x["roi_"+side]; x["sc_gap"]=x["gap_"+side]
    print("\n=== side:", "UNDER" if side=="u" else "OVER")
    print("-- calibration of our number (all lines), by band")
    for lo,hi in ((0,.3),(.3,.5),(.5,.58),(.58,.7),(.7,.85),(.85,1.01)):
        m=(x.sc_ours>=lo)&(x.sc_ours<hi); rep(x[m],f"ours {lo:.2f}-{hi:.2f}")
    print("-- legs we would lead with (ours >= 58%), by gap to the book")
    for nm,m in (("gap <= 10 pts (current rule)",(x.sc_ours>=.58)&(x.sc_gap.abs()<=.10)),
                 ("ours above book by >10 pts",(x.sc_ours>=.58)&(x.sc_gap>.10)),
                 ("ours above book by >15 pts",(x.sc_ours>=.58)&(x.sc_gap>.15)),
                 ("ours above book by >20 pts",(x.sc_ours>=.58)&(x.sc_gap>.20)),
                 ("ours BELOW book by >10 pts",(x.sc_ours>=.58)&(x.sc_gap<-.10)),
                 ("ours >= 58% any gap",(x.sc_ours>=.58))):
        rep(x[m],nm); rep(x[m&x.main],"   main line only")
    print("-- by stat, ours>=58% and gap<=10")
    for s in sorted(x.stat.unique()):
        m=(x.stat==s)&(x.sc_ours>=.58)&(x.sc_gap.abs()<=.10); rep(x[m],"  "+s)
    print("-- the BOOK's own calibration on those same ours>=58% & gap>10 rows: book hit vs book number")
    m=(x.sc_ours>=.58)&(x.sc_gap>.10); print(f"   book said {x[m].sc_book.mean():.3f}  ours said {x[m].sc_ours.mean():.3f}  actual {x[m].sc_win.mean():.3f} n={m.sum()}")
