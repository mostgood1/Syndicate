from grade import *
PRE=('0000','2026-11-08'); POST=('2026-11-09','9999')
for nm,(lo,hi) in (('pre 11-08 (before lane-age gate ON)',PRE),('post 11-09',POST)):
    grade(sel(strict=True,qa=30,lo=lo,hi=hi),f'G5 strict {nm}')
    grade(sel(strict=True,qa=120,lo=lo,hi=hi),f'gap10 qa<=120 strict {nm}')
    grade(sel(strict=True,qa=120,gap=0,lo=lo,hi=hi),f'all rows qa<=120 strict {nm}')
g5=sel(strict=True,qa=30,lo=POST[0],hi=POST[1])
ds=collections.Counter(); 
for d in sorted({r['date'] for r in g5}):
    grade([r for r in g5 if r['date']==d],f'  G5 post date {d}',B=300)
print('--- leave-one-date-out, G5 strict post-11-09')
for d in sorted({r['date'] for r in g5}):
    grade([r for r in g5 if r['date']!=d],f'  without {d}',B=500)
