#!/usr/bin/env python3
"""Paper log for the NFL blowout Q4 under (prereg_2027-01-01_nfl_blowout_q4_under_paper.md). Nothing is bet.
  live   : python nfl_q4_paper_log.py live [UNTIL_ISO]   (default stops Mon 2027-01-04 09:00Z; clean stop anytime: kill -TERM $(cat ~/hunt_1230/paper/nfl_q4_logger.pid); heartbeat every 5 min in paper/nfl_q4_heartbeat.log; run on the laptop during games; polls ESPN's free scoreboard every 30 s, ssh syndicate-ro reads only)
  replay : python nfl_q4_paper_log.py replay DATE   (runs the same trigger + record code on a past day from saved data, to test it)
Trigger: first poll in Q4 with lead >= 17 (and a second record at <= 5:00 left). Record: per US book the UNDER line/price standing at the trigger and at the first recorder poll listing the book >= 45 s later (book's own time), plus the median-line book and Fanatics. Output: ~/hunt_1230/paper/nfl_q4_under.jsonl"""
import sys, os, json, time, re, bisect, subprocess, datetime as dt, urllib.request, statistics
H = os.path.expanduser('~/hunt_1230'); OUT = f'{H}/paper/nfl_q4_under.jsonl'; os.makedirs(f'{H}/paper', exist_ok=True)
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365'}
FLEET = '/home/mostgood/syndicate-prod/data/nfl_source/tracking'
def norm(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
def ts(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def make_record(qrows, hb, t):
    """qrows: dicts with c (captured ts), bu (book ts or None), bk, sel, line, price for ONE event's full-game totals. hb: sorted [(poll ts, set(books))]. t: trigger time (ts)."""
    by = {}
    for r in qrows:
        if r['bk'] in US and r['sel'] == 'under': by.setdefault(r['bk'], []).append(r)
    for v in by.values(): v.sort(key=lambda r: r['c'])
    def standing(v, at):
        i = bisect.bisect_right([min(r['c'], r['bu'] or r['c']) for r in v], at) - 1
        return (v[i]['line'], v[i]['price']) if i >= 0 else None
    out = {}; times = [x[0] for x in hb]
    for bk, v in by.items():
        trig = standing(v, t)
        if not trig or (t - min(v[max(0, bisect.bisect_right([r['c'] for r in v], t) - 1)]['c'], (v[max(0, bisect.bisect_right([r['c'] for r in v], t) - 1)]['bu'] or 1e18))) > 1800: pass
        j = bisect.bisect_left(times, t + 45)
        while j < len(hb) and hb[j][0] <= t + 300 and bk not in hb[j][1]: j += 1
        late = standing(v, hb[j][0]) if j < len(hb) and hb[j][0] <= t + 300 else None
        out[bk] = dict(trigger=trig, delayed=late, delay_s=(hb[j][0] - t) if late else None)
    lines = [v['delayed'][0] for v in out.values() if v['delayed']]
    med = statistics.median(lines) if lines else None
    pick = min((b for b, v in out.items() if v['delayed']), key=lambda b: (abs(out[b]['delayed'][0] - med), -out[b]['delayed'][1]), default=None) if lines else None
    return dict(books=out, n_books_delayed=len(lines), median_line=med, median_book=pick, fanatics=out.get('fanatics'))
def ssh(cmd):
    return subprocess.run(['ssh', 'syndicate-ro', cmd], capture_output=True, text=True, timeout=120).stdout
def fleet_rows(date, event_id, n=30000):
    rows = []
    for l in ssh(f'tail -n {n} {FLEET}/book_quotes/{date}.jsonl').splitlines():
        try: r = json.loads(l)
        except ValueError: continue
        if r.get('event_id') == event_id and r.get('kind') == 'game' and r.get('market') == 'totals' and r.get('segment') == 'full' and r.get('line') is not None:
            rows.append(dict(c=ts(r['captured_at']), bu=ts(r['book_updated_at']) if r.get('book_updated_at') else None, bk=r['bookmaker'], sel=r['selection'], line=float(r['line']), price=int(r['price'])))
    hb = []
    for l in ssh(f'tail -n 6000 {FLEET}/book_quotes_heartbeat/{date}.jsonl').splitlines():
        try: r = json.loads(l)
        except ValueError: continue
        if event_id in r.get('events', []): hb.append((ts(r['captured_at']), set(r['books'])))
    hb.sort(key=lambda x: x[0]); return rows, hb
def fleet_event_index(date):
    """event_id -> (home, away, commence) for NFL games on that file date, from the last rows of the quote log."""
    idx = {}
    for l in ssh(f'tail -n 6000 {FLEET}/book_quotes/{date}.jsonl').splitlines():
        try: r = json.loads(l)
        except ValueError: continue
        idx[r['event_id']] = (norm(r['home_team']), norm(r['away_team']), r['commence_time'])
    return idx
def espn_live():
    j = json.load(urllib.request.urlopen('https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard', timeout=30)); out = []
    for e in j.get('events', []):
        c = e['competitions'][0]; st = c['status']
        if st['type']['state'] != 'in': continue
        t = {x['homeAway']: x for x in c['competitors']}
        out.append(dict(id=e['id'], h=norm(t['home']['team']['displayName']), a=norm(t['away']['team']['displayName']), per=st['period'], clk=float(st.get('clock', 0)), hs=int(t['home']['score']), as_=int(t['away']['score']), date=e['date']))
    return out
def central_date(iso):
    return (dt.datetime.fromisoformat(iso.replace('Z', '+00:00')) - dt.timedelta(hours=6)).strftime('%Y-%m-%d')
def log(rec):
    with open(OUT, 'a') as f: f.write(json.dumps(rec) + '\n'); print('LOGGED', rec['game'], rec['kind'], 'lead', rec['lead'], 'median', rec['result']['median_line'], 'n', rec['result']['n_books_delayed'], flush=True)
def live(until):
    seen = set(); pending = []; last_hb = 0; PID = f'{H}/paper/nfl_q4_logger.pid'; HBF = f'{H}/paper/nfl_q4_heartbeat.log'
    open(PID, 'w').write(str(os.getpid()))
    import signal; stop = []
    signal.signal(signal.SIGTERM, lambda *a: stop.append(1))
    while not stop and time.time() < until:
        if time.time() - last_hb >= 300:
            last_hb = time.time(); open(HBF, 'a').write(f"{dt.datetime.utcnow().isoformat()}Z alive; in-progress games tracked; triggers so far {len(seen)}; pending {len(pending)}\n")
        try: games = espn_live()
        except Exception as e: print('espn error', e, flush=True); time.sleep(30); continue
        now = time.time()
        for g in games:
            lead = abs(g['hs'] - g['as_'])
            if g['per'] == 4 and lead >= 17:
                for kind, ok in (('Q4', True), ('E4', g['clk'] <= 300)):
                    if ok and (g['id'], kind) not in seen: seen.add((g['id'], kind)); pending.append((now, g, kind, lead))
        for item in list(pending):
            t, g, kind, lead = item
            if now < t + 100: continue            # wait until the recorder has polled at least once after trigger+45 s
            pending.remove(item)
            d = central_date(g['date']); idx = fleet_event_index(d); eid = next((k for k, v in idx.items() if v[0] == g['h'] and v[1] == g['a']), None)
            if not eid: print('no fleet event for', g['h'], g['a'], flush=True); continue
            rows, hb = fleet_rows(d, eid)
            log(dict(game=f"{g['a']}@{g['h']}", espn_id=g['id'], kind=kind, trigger_ts=t, lead=lead, score=[g['hs'], g['as_']], clock=g['clk'], result=make_record(rows, hb, t)))
        time.sleep(30)
    open(HBF, 'a').write(f"{dt.datetime.utcnow().isoformat()}Z stopped ({'signal' if stop else 'until reached'})\n")
    try: os.remove(PID)
    except OSError: pass
def replay(date):
    """Same record code, run on a past day from saved data (ledger_pbp state + quotes.tsv + hb.tsv), not from the fleet tail."""
    ev = {}
    for l in open(f'{H}/nfl/ledger_pbp.tsv'):
        d, t, e, h, a, gs, per, clk, hs, as_, _, _, lsa = l.rstrip('\n').split('\t')
        if d != date: continue
        ev.setdefault(e, []).append((float(t), int(per), int(clk), int(hs), int(as_), h, a))
    Q = {}; 
    for l in open(f'{H}/nfl/quotes.tsv'):
        c, bu, e, bk, sel, line, price, d = l.rstrip('\n').split('\t')
        if d == date and e in ev and line not in ('', 'nan'): Q.setdefault(e, []).append(dict(c=float(c), bu=float(bu) if bu else None, bk=bk, sel=sel, line=float(line), price=int(float(price))))
    HB = {}
    for l in open(f'{H}/nfl/hb.tsv'):
        c, evs, bks, d = l.rstrip('\n').split('\t')
        for e in evs.split(','):
            if e in ev: HB.setdefault(e, []).append((float(c), set(bks.split(','))))
    n = 0
    for e, rows in ev.items():
        rows.sort(); seen = set()
        for t, per, clk, hs, as_, h, a in rows:
            lead = abs(hs - as_)
            if per == 4 and lead >= 17:
                for kind, ok in (('Q4', True), ('E4', clk <= 300)):
                    if ok and kind not in seen:
                        seen.add(kind); rec = dict(game=f'{a}@{h}', espn_id=None, kind=kind, trigger_ts=t, lead=lead, score=[hs, as_], clock=clk, result=make_record(Q.get(e, []), sorted(HB.get(e, []), key=lambda x: x[0]), t))
                        print('REPLAY', rec['game'], kind, 'lead', lead, 'median', rec['result']['median_line'], 'n books', rec['result']['n_books_delayed'], 'fanatics', rec['result']['fanatics'], flush=True); n += 1
    print('replay triggers', n)
if __name__ == '__main__':
    if sys.argv[1] == 'live':
        until = dt.datetime.fromisoformat(sys.argv[2].replace('Z', '+00:00')).timestamp() if len(sys.argv) > 2 else dt.datetime(2027, 1, 4, 9, 0, tzinfo=dt.timezone.utc).timestamp()
        live(until)
    elif sys.argv[1] == 'replay': replay(sys.argv[2])
