import pandas as pd,numpy as np,json
d=pd.read_csv('bets_nf.csv').query("phase=='live' and age<=120");rng=np.random.default_rng(20270101)
BOOK={'median_other':'middle','best_other':'best_other','fanatics':'fanatics'};LEAG={'nba':'NBA','ncaab':'NCAAB_M','wncaab':'NCAAB_W'}
rows=[]
for sp in LEAG:
  for seg in ('full','h1','h2','q1','q2','q3','q4'):
    for lb,cond in (('under20',lambda x:x.lead<20),('20plus',lambda x:x.lead>=20)):
      for b,bn in BOOK.items():
        x=d[(d.sport==sp)&(d.segment==seg)&(d.book==b)];x=x[cond(x)].dropna(subset=['ret'])
        if x.game.nunique()<10: continue
        g=x.groupby('game').ret.agg(['sum','count']);s=g['sum'].values;c=g['count'].values;n=len(g);idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/c[idx].sum(1)
        rows.append(dict(league=LEAG[sp],segment=seg,book=bn,lead_band=lb,games=int(n),bets=int(len(x)),hit_rate=round(float((x.ret>0).mean()),4),return_pct=round(100*float(s.sum()/c.sum()),2),lo95_pct=round(100*float(np.percentile(m,2.5)),2),hi95_pct=round(100*float(np.percentile(m,97.5)),2)))
out=dict(schema='alert_records_v1',as_of='2026-12-30',data_window='2026-11-09..2026-12-30 saved readings (seen data; forward record starts 2027-01-01 00:49Z)',rule='gap>=5 vs median main line of >=3 US books (quotes<=300 s); first trigger per game/segment/direction; entry 45 s after; quote age<=120 s; flat unit, push void',book_note='middle = US book nearest the median; fanatics has full-game lines only (no women\'s); best_other = most favourable main line among other books (includes stale lines, not bettable at will)',min_games_to_display=30,status='exploratory_seen_data',rows=rows)
json.dump(out,open('alert_records.json','w'),indent=1);print(len(rows))
