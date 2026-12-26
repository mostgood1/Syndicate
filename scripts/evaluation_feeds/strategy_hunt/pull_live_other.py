"""One shard of live ledger + DraftKings/Fanatics in-play quotes + poll times (read-only).  python pull_live_other.py WORKDIR sport shard nshards"""
import sys, json, subprocess, datetime as dt
W, sp, i, n = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); B = '/home/mostgood/syndicate-prod/data'
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
def cat(cmd):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
def w(f, *x): f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')
L, Q, H = (open(f'{W}/{k}_{sp}.tsv.{i}', 'w') for k in ('led', 'dkfa', 'hb')); names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sp}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
days = [dt.date(2026, 10, 20) + dt.timedelta(days=k) for k in range(63)]; assert max(days) == dt.date(2026, 12, 21)
for d in days[i::n]:
    last = {}
    for r in cat(f'cat {B}/{sp}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl'):
        if r.get('segment') != 'full' or r.get('market') not in ('spreads', 'totals') or r.get('model_margin_mean') is None: continue
        k = (r['event_id'], r['market'], r['recorded_at'])     # one row per game, market and build is enough
        if last.get(k[:2]) == k[2]: continue
        last[k[:2]] = k[2]
        w(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r['market'], r['line'], r['model_home_win_prob'], r['market_fair_prob'], r['edge_pp'], int(bool(r.get('priceable'))), r.get('quote_age_seconds'), T(r.get('live_state_as_of')), r.get('state_period'),
          r.get('state_clock_seconds'), r.get('state_home_score'), r.get('state_away_score'), r.get('home_score'), r.get('away_score'), r.get('model_margin_mean'), r.get('model_total_mean'), r.get('withheld_reason'))
    f = next((f'{d}.{e}' for e in ('jsonl.gz', 'jsonl') if f'{d}.{e}' in names), None)
    if f:
        g = ' '.join(f"-e 'bookmaker.:.{b}.,.market.:.{m}.,.segment.:.full'" for b in ('draftkings', 'fanatics') for m in ('spreads', 'totals'))
        for r in cat(f'zcat -f {B}/{sp}_source/tracking/book_quotes/{f} | grep -a {g}'):
            if r.get('kind') == 'game' and T(r['captured_at']) > T(r['commence_time']): w(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], T(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], r['market'], r['segment'], r['selection'], r.get('line'), r['price'])
    for r in cat(f'cat {B}/{sp}_source/tracking/book_quotes_heartbeat/{d}.jsonl'): w(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books']))
