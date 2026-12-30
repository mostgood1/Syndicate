"""Does the board's own projection matter for its suggested props? Join step (read-only; outcomes are NOT read until `--grade`).
Candidate files: layer2/order_candidates/order_candidates_<date>.json (rows: event_id, market, segment, player_name, side, line, is_live, projection.projected, suggested).
Graded rows: the suggested-set grader's per-bet state (suggested_set_state.json). Window: board dates 2026-12-07..2026-12-21 only; 12-22 onward is never read.
  python board_projection_join.py STATE.json CANDIDATE_DIR --coverage      # counts only, no outcome field touched
  python board_projection_join.py STATE.json CANDIDATE_DIR --out joined.json
Key: (event_id, market, segment, side, player lower, line to 2 dp)."""
import sys, json, collections, argparse
ap = argparse.ArgumentParser(); ap.add_argument('state'); ap.add_argument('cdir'); ap.add_argument('--coverage', action='store_true'); ap.add_argument('--out'); a = ap.parse_args()
LO, HI = '2026-12-07', '2026-12-21'; SPORTS = ('nba', 'nhl', 'nfl')


def ident(ev, market, seg, side, player, line):
    try: ln = None if line is None or line != line else round(float(line), 2)
    except Exception: ln = None
    return (ev, str(market).lower(), seg or 'full', side, (player or '').strip().lower(), ln)


def rows_of(path):
    txt = open(path).read(); d = json.JSONDecoder(); i = txt.index('"graded"') + len('"graded"'); i = txt.index('{', i) + 1
    while True:
        while txt[i] in ', \n': i += 1
        if txt[i] == '}': return
        key, i = d.raw_decode(txt, i); i = txt.index(':', i) + 1
        while txt[i] in ' \n': i += 1
        val, i = d.raw_decode(txt, i); yield key, val['row']


cand = {}; cstat = collections.Counter()
for day in range(7, 22):
    dd = '2026-12-%02d' % day
    try: d = json.load(open(f'{a.cdir}/oc_12-{day:02d}.json'))
    except Exception as e: print(dd, 'unreadable', e); continue
    for r in d['rows']:
        if r['sport'] not in SPORTS or r.get('kind') != 'prop': continue
        pr = r.get('projection') or {}
        k = ident(r['event_id'], r['market'], r.get('segment'), r['side'], r.get('player_name'), r.get('line'))
        cstat[(dd, r['sport'], 'rows')] += 1
        if r.get('suggested'): cstat[(dd, r['sport'], 'suggested')] += 1
        cand[(dd, k)] = dict(projected=pr.get('projected'), pside=pr.get('side'), lean=pr.get('lean'), suggested=bool(r.get('suggested')), live=bool(r.get('is_live')), line=r.get('line'), side=r['side'], ev_basis=r.get('ev_basis'), generated=d.get('generated_at'))
print('candidate rows (nba/nhl/nfl props):', len(cand), ' suggested:', sum(1 for v in cand.values() if v['suggested']))
byd = collections.defaultdict(lambda: collections.Counter())
for (dd, sp, what), n in cstat.items(): byd[dd][f'{sp}:{what}'] = n
for dd in sorted(byd): print(dd, dict(byd[dd]))
S = []; n_all = 0; miss = collections.Counter(); hit = collections.Counter()
for key, r in rows_of(a.state):
    if r['sport'] not in SPORTS or not (LO <= r['date'] <= HI) or r['family'] != 'prop' and 'player' not in r['market'] and not r.get('player'): continue
    if not r.get('player'): continue
    n_all += 1
    k = ident(r['game'].split('|')[1], r['market'], r['segment'], r['side'], r['player'], r['line'])
    c = cand.get((r['date'], k)) or cand.get((r['date'][:8] + '%02d' % (int(r['date'][8:]) + 1), k))
    (hit if c else miss)[(r['sport'], r['phase'])] += 1
    if c: S.append(dict(r, cand=c))
print('graded prop rows in window (board 12-07..12-21):', n_all, ' joined:', len(S), ' by sport/phase joined', dict(hit), ' missing', dict(miss))
print('joined with a numeric projected:', sum(1 for s in S if isinstance(s['cand']['projected'], (int, float))))
print('joined and candidate-file suggested flag true:', sum(1 for s in S if s['cand']['suggested']))
if a.out and not a.coverage: json.dump(S, open(a.out, 'w'))
