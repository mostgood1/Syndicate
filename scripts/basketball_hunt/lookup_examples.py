"""How the tonight numbers were read. python lookup_examples.py mens_late_game_spots.csv womens_quarter_scores.csv
Men's: P(remaining points >= k) at a spot, games with margin in [lo, hi]. Women's: halftime-lead bucket -> first/second-half totals."""
import csv, sys, numpy as np
rows = list(csv.DictReader(open(sys.argv[1])))
def mens(spot, lo, hi, ks):
    r = np.array([float(x['rem_points']) for x in rows if int(x['spot_clock_s']) == spot and lo <= float(x['margin_abs']) <= hi])
    print(f'men spot {spot}s margin {lo}-{hi}: n {len(r)} mean {r.mean():.2f} sd {r.std():.2f}', {k: round(float((r >= k).mean()), 3) for k in ks})
mens(308, 0, 5, (20, 23)); mens(242, 0, 2, (13, 18)); mens(183, 0, 3, (9, 12)); mens(137, 0, 3, (2, 12))
w = list(csv.DictReader(open(sys.argv[2])))
A = np.array([[float(x[k]) for k in ('h_q1','h_q2','h_q3','h_q4','a_q1','a_q2','a_q3','a_q4')] for x in w])
h1 = A[:,0]+A[:,1]+A[:,4]+A[:,5]; h2 = A[:,2]+A[:,3]+A[:,6]+A[:,7]; lead = abs(A[:,0]+A[:,1]-A[:,4]-A[:,5])
m = (lead >= 17) & (lead <= 26) & (h1 >= 56) & (h1 <= 68)
print('women: halftime lead 17-26 and h1 56-68:', int(m.sum()), 'games; P(total<126.5)', round(float(((h1+h2)[m] < 126.5).mean()), 3), 'P(total<129.5)', round(float(((h1+h2)[m] < 129.5).mean()), 3))
