"""Test 4b: NBA player-prop rows from every non-kalshi book for the markets combos use. python combo_book_quotes.py <workdir> <date>..."""
import json,subprocess,sys,os
W=sys.argv[1]; os.makedirs(W+'/kq',exist_ok=True)
import glob,re
def pk(name):
    q=[x for x in re.sub(r"[^A-Za-z ]",'',name or '').split() if x.upper() not in('JR','SR','II','III','IV')]
    return (q[0][0]+''.join(q[1:])).upper() if len(q)>1 else None
PL=set()  # player keys seen in NBA combos, so the local file stays small
for f in glob.glob(W+'/combo/*.jsonl'):
    for l in open(f):
        c=json.loads(l)
        if c['sp']==['nba']:
            for t,_ in c['legs']:
                code=t.split('-')[2]; PL.add(code[3:-1] if code[-1].isdigit() else code[3:])
keep=('captured_at','commence_time','home_team','away_team','bookmaker','market','selection','player_name','line','price','event_id')
with open(f'{W}/kq/nba_books.jsonl','a') as out:
    for d in sys.argv[2:]:
        p=f'/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes/{d}.jsonl'
        pr=subprocess.Popen(['ssh','syndicate-ro',f'zcat -f {p}.gz {p} | grep -a -e market.:.player_points_rebounds_assists -e market.:.player_points. -e market.:.player_rebounds. -e market.:.player_assists. -e market.:.player_threes.'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,bufsize=1<<20)
        n=0
        for l in pr.stdout:
            if 'kalshi' in l[:600] and '"bookmaker": "kalshi"' in l or '"bookmaker":"kalshi"' in l: continue
            try: r=json.loads(l)
            except Exception: continue
            if r.get('bookmaker')=='kalshi' or r.get('segment')!='full' or pk(r.get('player_name')) not in PL: continue
            out.write(json.dumps({k:r.get(k) for k in keep})+'\n'); n+=1
        pr.wait(); print(d,n,flush=True)
