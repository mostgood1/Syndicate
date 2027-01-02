import json,sys,importlib.util
sp=importlib.util.spec_from_file_location("g","pregame_gap_grader.py");_a=sys.argv;sys.argv=[_a[0]];G=importlib.util.module_from_spec(sp);sp.loader.exec_module(G)
G.US=("nflverse",);G.NEED=1
pub=json.load(open('nfl_v6.frames.json'));reb=json.load(open('../nfl_asof/asof2.rebuilt.frames.json'))
AGE=7*86400
rec=[f for f in pub if f['kick']-f['gen_at']<=AGE]
rk={f['game'] for f in rec}
old=[f for f in pub if f['game'] not in rk]
rb={f["game"]:f for f in reb if f["game"] not in rk}
print('old-in-rebuilt',sum(1 for f in old if f['game'] in {g['game'] for g in reb}));print('pub',len(pub),'record(<=7d)',len(rec),'old pub (preseason version)',len(old),'rebuilt',len(reb),'rebuilt not in record',len(rb),'old pub also in rebuilt',sum(1 for f in old if f['game'] in rb),'union games',len(rk|set(rb)|{f['game'] for f in old}))
import collections;print('record weeks',sorted(collections.Counter(f['week'] for f in rec).items()));print('rebuilt weeks',sorted(collections.Counter(f['week'] for f in rb.values()).items()))
def rep(lab,fr,noguard=False):
    fl=[] if noguard else None
    if not noguard: fr,dr,fl=G.guard(fr,'close')
    res=G.grade(fr,99,books=("nflverse",),views=("close",))
    print('\n==',lab,len(fr),'games; guard flags',fl)
    for k,v in res['accuracy'].items():
        for mk in('margin','total'):
            d=v[mk]
            if d and k[1]=='regular':print(f"  accuracy {mk} n {d['games']} ours {d['ours']:.2f} line {d['market']:.2f} diff {d['diff']:+.2f} [{d['lo']:+.2f},{d['hi']:+.2f}]")
    for r in res['rows']:
        if r['period']=='all' and r['side']=='both' and r['band']=='all' and r['group']=='regular':print(f"  {r['market']:9s} {r['games']:3d}g {r['wins']:3d}w {100*r['ret']:+6.1f}% [{100*(r['lo'] or 0):+5.1f},{100*(r['hi'] or 0):+5.1f}]")
rep('RECORD: saved within 7 days before kickoff',rec)
rep('REBUILT after the game (Monday files), each game once',list(rb.values()),True)
rep('OLD preseason version (08-01), not in record and not in Monday set',[f for f in old if f['game'] not in rb])
rep('OLD preseason version, all 48',old)
