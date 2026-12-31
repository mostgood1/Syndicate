import csv,glob,statistics as st,collections,math
rows=[]
for gc in sorted(glob.glob('/tmp/nbahist/game_cards_*.csv')):
    d=gc.split('_')[-1][:-4]
    try: rg={ (r['home_tri'],r['away_tri']):r for r in csv.DictReader(open(f'/tmp/nbahist/recon_games_{d}.csv'))}
    except FileNotFoundError: continue
    for r in csv.DictReader(open(gc)):
        k=(r['home_tri'],r['away_tri'])
        if k not in rg: continue
        try:
            fin=float(rg[k]['total_actual']); pt=float(r['pred_total']); bt=float(r['total']); 
        except: continue
        if pt<=1 or bt<=1: continue
        rows.append((d,fin,pt,bt))
print(len(rows),'games with sim total, book total and final', rows[0][0],'..',rows[-1][0])
def rep(name,rs):
    if not rs: return
    f=[r[1] for r in rs];p=[r[2] for r in rs];b=[r[3] for r in rs]
    print(f"{name:12} n={len(rs):3} final {st.mean(f):.1f} | sim {st.mean(p):.1f} (sim-final {st.mean(x-y for x,y in zip(p,f)):+.2f}, MAE {st.mean(abs(x-y) for x,y in zip(p,f)):.2f}) | book {st.mean(b):.1f} (book-final {st.mean(x-y for x,y in zip(b,f)):+.2f}, MAE {st.mean(abs(x-y) for x,y in zip(b,f)):.2f}) | sim-book {st.mean(x-y for x,y in zip(p,b)):+.2f}")
    sd=st.pstdev([x-y for x,y in zip(p,f)])/math.sqrt(len(rs)); print(f"{'':12} se of sim-final mean {sd:.2f}; sim closer than book in {100*sum(abs(x-y)<abs(z-y) for x,y,z in zip(p,f,b))/len(rs):.0f}% of games")
rep('all',rows)
for m in ('2026-10','2026-11','2026-12'): rep(m,[r for r in rows if r[0].startswith(m)])
rep('Dec 1-15',[r for r in rows if '2026-12-01'<=r[0]<='2026-12-15'])
rep('Dec 16-30',[r for r in rows if '2026-12-16'<=r[0]<='2026-12-31'])
print('=== split at the 12-08 load (file written 08:30Z; 12-08 games and later are exact-target)')
rep('before 12-08',[r for r in rows if r[0]<'2026-12-08'])
rep('12-08 on',[r for r in rows if r[0]>='2026-12-08'])
