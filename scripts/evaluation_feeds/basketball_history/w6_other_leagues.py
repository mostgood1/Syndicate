"""Women's college and NBA late-blowout under (prereg_2026-12-29_late_blowout_under_women_nba.md). Same machinery as w6_independent_check.py, triggers from ESPN (4th quarter <= 5:00, margin >= 20), my own code.
  python w6_other_leagues.py pull  WORKDIR wncaab|nba --start D --end D
  python w6_other_leagues.py count WORKDIR wncaab|nba      # triggers and priced games, NO outcome
  python w6_other_leagues.py read  WORKDIR wncaab|nba      # the registered read (one)"""
import sys, json, subprocess, datetime as dt, collections, argparse, bisect, urllib.request, time
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import w6_independent_check as W6
slc, T, dec, BOOKS, books_at, rep, ssh = W6.slc, W6.T, W6.dec, W6.BOOKS, W6.books_at, W6.rep, W6.ssh
B = W6.B
CFG = {'wncaab': dict(espn='womens-college-basketball', extra='&groups=50', gap=19, seg=('full', 'full_game')), 'nba': dict(espn='nba', extra='', gap=27, seg=('full', 'full_game'))}


def pull(Wd, lg, start, end):
    c = CFG[lg]; Path(Wd).mkdir(parents=True, exist_ok=True); base = f'https://site.api.espn.com/apis/site/v2/sports/basketball/{c["espn"]}/'
    games = []; d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        try: j = json.load(urllib.request.urlopen(base + f'scoreboard?dates={d:%Y%m%d}&limit=500{c["extra"]}', timeout=30))
        except Exception as e: print('espn', d, e); d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            k = e['competitions'][0]
            if not k['status']['type'].get('completed') or (e.get('season') or {}).get('type') not in (2, None): continue
            t = {x['homeAway']: x for x in k['competitors']}
            games.append(dict(id=e['id'], d=str(d), h=slc.norm(t['home']['team']['displayName']), a=slc.norm(t['away']['team']['displayName']), hs=float(t['home']['score']), as_=float(t['away']['score'])))
        d += dt.timedelta(days=1)
    big = [g for g in games if abs(g['hs'] - g['as_']) >= 14 and start <= dt.date.fromisoformat(g['d']) <= end]
    print(lg, 'games', len(games), 'final margin >= 14:', len(big), flush=True)
    spots = {}
    for g in big:
        try: j = json.load(urllib.request.urlopen(base + f'summary?event={g["id"]}', timeout=30))
        except Exception: continue
        time.sleep(0.3)
        for p in j.get('plays', []):
            if p['period']['number'] != 4 or p.get('homeScore') is None or not p.get('wallclock'): continue
            cl = p['clock']['displayValue']; m, s = cl.split(':') if ':' in cl else ('0', cl); left = int(m) * 60 + float(s)
            if left <= 300 and abs(p['homeScore'] - p['awayScore']) >= 20:
                spots[g['id']] = dict(g, t=T(p['wallclock']), left=left, margin=abs(p['homeScore'] - p['awayScore']), score=p['homeScore'] + p['awayScore'], final=g['hs'] + g['as_']); break
    print('triggers', len(spots), flush=True)
    # quote log: map odds events to ESPN games by names and date, keep totals rows of matched events
    names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{lg}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
    q = open(f'{Wd}/q_{lg}.tsv', 'w'); hb = open(f'{Wd}/hb_{lg}.tsv', 'w'); led = open(f'{Wd}/led_{lg}.tsv', 'w'); evmap = {}
    days = sorted({s['d'] for s in spots.values()} | {str(dt.date.fromisoformat(s['d']) + dt.timedelta(days=1)) for s in spots.values()})
    for day in days:
        if not (start <= dt.date.fromisoformat(day) <= end + dt.timedelta(days=1)): continue
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{day}.{ext}' not in names: continue
            for r in ssh(f'zcat -f {B}/{lg}_source/tracking/book_quotes/{day}.{ext} | grep -a totals'):
                if r.get('kind') != 'game' or r.get('market') != 'totals' or r.get('segment') not in c['seg'] or r.get('line') is None: continue
                ev = r['event_id']
                if ev not in evmap:
                    hn, an = slc.norm(r['home_team']), slc.norm(r['away_team']); cd = dt.datetime.fromtimestamp(T(r['commence_time']), dt.timezone.utc).date(); hit = None
                    for sid, s in spots.items():
                        if abs((dt.date.fromisoformat(s['d']) - cd).days) <= 1 and slc.name_match(s['h'], hn) and slc.name_match(s['a'], an): hit = sid; break
                    evmap[ev] = hit
                if evmap[ev]: q.write('\t'.join(map(str, [T(r['captured_at']), ev, r['bookmaker'], r['selection'], r['line'], r['price']])) + '\n')
            break
        for r in ssh(f'cat {B}/{lg}_source/tracking/book_quotes_heartbeat/{day}.jsonl'):
            ev = [x for x in r['events'] if evmap.get(x)]
            if ev: hb.write('\t'.join([str(T(r['captured_at'])), ','.join(ev), ','.join(r['books'])]) + '\n')
        for r in ssh(f'grep -a totals {B}/{lg}_source/data/live_gameline_ledger/live_gameline_ledger_{day}.jsonl | grep -a full'):
            if evmap.get(r['event_id']): led.write('\t'.join(map(str, [r['event_id'], T(r['recorded_at']), r['line'], r.get('books_key')])) + '\n')
        print('day', day, flush=True)
    q.close(); hb.close(); led.close()
    json.dump({'spots': spots, 'evmap': {k: v for k, v in evmap.items() if v}}, open(f'{Wd}/spots_{lg}.json', 'w'))
    print('odds events matched to triggers:', len({v for v in evmap.values() if v}), 'of', len(spots))


def rows_for(Wd, lg, outcome):
    S = json.load(open(f'{Wd}/spots_{lg}.json')); spots, evmap = S['spots'], S['evmap']; gapmin = CFG[lg]['gap']
    Q = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f'{Wd}/q_{lg}.tsv'):
        t, ev, b, sel, line, px = l.rstrip('\n').split('\t'); Q[(ev, b)][(float(line), sel)].append((float(t), float(line), float(px)))
    for r in Q.values():
        for v in r.values(): v.sort()
    polls = collections.defaultdict(list)
    for l in open(f'{Wd}/hb_{lg}.tsv'):
        t, ev, bk = l.rstrip('\n').split('\t')
        for e in ev.split(','):
            for b in set(bk.split(',')) & set(BOOKS): polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    led = collections.defaultdict(list)
    for l in open(f'{Wd}/led_{lg}.tsv'): ev, t, line, bk = l.rstrip('\n').split('\t'); led[ev].append((float(t), float(line), bk))
    out = []
    for ev, sid in evmap.items():
        sp = spots[sid]
        for b in BOOKS:
            P = next((p for p in polls.get((ev, b), []) if p >= sp['t'] + 30), None)
            if P is None or P - (sp['t'] + 30) > 300: continue
            L = books_at(Q, ev, b, P)
            if not L: continue
            line = min(L, key=lambda ln: abs(dec(L[ln]['over'][2]) - dec(L[ln]['under'][2])))
            fresh = P - max(L[line]['over'][0], L[line]['under'][0]) <= 20
            named = any(P - 20 <= t <= P + 75 and b in (bk or '').split(',') and ln == line for t, ln, bk in led[ev])
            if not (fresh or named): continue
            gap = line - sp['score']
            if gap < gapmin: continue
            win = None if sp['final'] == line else sp['final'] < line
            out.append(dict(ev=sid, book=b, day=sp['d'], lead=sp['margin'], gap=gap, line=line, px=L[line]['under'][2], win=win if outcome else None, final=sp['final'], fresh=fresh))
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('mode', choices=['pull', 'count', 'read']); ap.add_argument('workdir'); ap.add_argument('lg', choices=list(CFG)); ap.add_argument('--start', default='2026-11-05'); ap.add_argument('--end', default='2026-12-21'); a = ap.parse_args()
    if a.mode == 'pull': return pull(a.workdir, a.lg, dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end))
    R = rows_for(a.workdir, a.lg, a.mode == 'read'); S = json.load(open(f'{a.workdir}/spots_{a.lg}.json'))
    print(f'{a.lg}: triggers {len(S["spots"])}, matched to odds events {len(set(S["evmap"].values()))}; bets with gap >= {CFG[a.lg]["gap"]}: {len(R)} in {len({r["ev"] for r in R})} games ({len({r["day"] for r in R})} days)')
    for b in ('draftkings', 'fanduel'): print(f'  {b}: {len({r["ev"] for r in R if r["book"] == b})} games')
    if a.mode == 'read':
        rep(R, f'{a.lg} gap >= {CFG[a.lg]["gap"]}, all books pooled', lambda r: True)
        for b in ('draftkings', 'fanduel'): rep(R, f'{a.lg} {b}', lambda r, b=b: r['book'] == b)


if __name__ == '__main__': main()
