"""Compact extracts of the fleet's college live ledger, per-book quote log, poll times and ESPN finals (read-only).
python pull_college.py WORKDIR   -> WORKDIR/{led,q,hb}_<sport>.tsv, finals.json.  Refuses dates after 2026-12-21 (kept for the 01-05 grade)."""
import subprocess, json, sys, os, datetime as dt, urllib.request
W = sys.argv[1]; os.makedirs(W, exist_ok=True)
B = '/home/mostgood/syndicate-prod/data'
LAST = dt.date(2026, 12, 21)
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''


def cat(path):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', f'zcat -f {path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
    p.wait()


def w(f, *x): f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')


def main():
    for sp in ('wncaab', 'ncaab'):
        L, Q, H = (open(f'{W}/{k}_{sp}.tsv', 'w') for k in ('led', 'q', 'hb'))
        names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sp}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
        d = dt.date(2026, 11, 2); n = [0, 0, 0]
        while d <= LAST:
            for r in cat(f'{B}/{sp}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl'):
                if r.get('segment') != 'full' or r.get('market') not in ('spreads', 'totals', 'h2h'): continue
                w(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r['market'], r['line'], r['model_home_win_prob'], r['market_fair_prob'], r['edge_pp'], int(bool(r.get('priceable'))),
                  r.get('quote_age_seconds'), T(r.get('live_state_as_of')), r.get('state_period'), r.get('state_clock_seconds'), r.get('state_home_score'), r.get('state_away_score'), r.get('home_score'), r.get('away_score'),
                  r.get('model_margin_mean'), r.get('model_total_mean'), r.get('withheld_reason')); n[0] += 1
            for ext in ('jsonl.gz', 'jsonl'):
                if f'{d}.{ext}' not in names: continue
                for r in cat(f'{B}/{sp}_source/tracking/book_quotes/{d}.{ext}'):
                    if r.get('kind') != 'game': continue
                    w(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], T(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], r['market'], r['segment'], r['selection'], r.get('line'), r['price']); n[1] += 1
                break
            for r in cat(f'{B}/{sp}_source/tracking/book_quotes_heartbeat/{d}.jsonl'):
                w(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books'])); n[2] += 1
            d += dt.timedelta(days=1)
        print(sp, n, flush=True)
    fin = {}
    for sp, path in (('ncaab', 'mens-college-basketball'), ('wncaab', 'womens-college-basketball')):
        d = dt.date(2026, 11, 1)
        while d <= LAST:
            u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50'
            try: j = json.load(urllib.request.urlopen(u, timeout=30))
            except Exception as e: print('espn', sp, d, e); d += dt.timedelta(days=1); continue
            for e in j.get('events', []):
                c = e['competitions'][0]; t = {x['homeAway']: x for x in c['competitors']}
                fin.setdefault(sp, []).append({'id': e['id'], 't': T(e['date']), 'done': bool(c['status']['type'].get('completed')), 'conf': c.get('conferenceCompetition'), 'neutral': c.get('neutralSite'),
                    'h': t['home']['team'].get('displayName'), 'a': t['away']['team'].get('displayName'), 'hc': t['home']['team'].get('conferenceId'), 'ac': t['away']['team'].get('conferenceId'),
                    'hs': t['home'].get('score'), 'as': t['away'].get('score'), 'hl': [x.get('value') for x in t['home'].get('linescores', [])], 'al': [x.get('value') for x in t['away'].get('linescores', [])]})
            d += dt.timedelta(days=1)
    json.dump(fin, open(f'{W}/finals.json', 'w')); print({k: len(v) for k, v in fin.items()})


main()
