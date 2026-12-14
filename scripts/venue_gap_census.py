"""Venue gap census (lane portfolio-monitor, 2026-12-07): for one sport and date, how many Kalshi and Polymarket markets
the board joins match, and why the rest do not. READ-ONLY: reads the book grid, the Kalshi catalogue and the Polymarket
slate from the data root; writes nothing.

Every built default-off venue-join switch is turned ON inside this process (`SW` below), so the counts are the gap
that REMAINS after everything already built is loaded. NBA also gets the team-total and prop-rung rows the board
appends at build time; NHL gets its prop rungs.

Run on the fleet host, at Idle priority (it loads one sport's grid and both venues' slates):
    wsl -d Ubuntu-24.04 -- nice -n 19 ~/.venvs/syndicate/bin/python scripts/venue_gap_census.py nba 2026-12-07
Env: SYNDICATE_DATA_ROOT (default ~/syndicate-prod/data), SYNDICATE_REFRESH_STATE_URL (default the fleet Redis).
Prints unmatched Kalshi markets by series and refusal, and Polymarket by slug prefix:family and refusal."""
import os, sys, collections, re, json, datetime as dt
SW = {'SYNDICATE_COLLEGE_RUNG_ROWS': 'on', 'SYNDICATE_KALSHI_COLLEGE_EITHER_ORDER': 'on', 'SYNDICATE_COLLEGE_SLATE_SEED_ROWS': 'on', 'SYNDICATE_COLLEGE_POLYMARKET_TOKENS': 'on',
      'SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES': 'ncaab,wncaab,nfl,ncaaf,nhl', 'SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES': 'ncaab,wncaab',
      'SYNDICATE_KALSHI_GAME_LINES': '1', 'SYNDICATE_KALSHI_JOIN_SPORT_SCOPE': 'on', 'SYNDICATE_KALSHI_TEAM_TOTALS': 'on',
      'SYNDICATE_KALSHI_CITY_INITIAL_NAMES': 'on', 'SYNDICATE_KALSHI_NBA_SEGMENT_LINES': 'on', 'SYNDICATE_KALSHI_NHL_PERIOD_LINES': 'on',
      'SYNDICATE_POLYMARKET_PROP_LEAGUES': 'nba,nhl,nfl,cbb,cfb,ncaab,ncaaf,wnba,mlb,epl,laliga,seriea,bundesliga,ligue1,ucl,uel,mls',
      'SYNDICATE_POLYMARKET_NHL_PERIOD_LINES': 'on', 'SYNDICATE_POLYMARKET_NBA_DD_TD': 'on', 'SYNDICATE_POLYMARKET_SOCCER_PROPS': 'on',
      'SYNDICATE_POLYMARKET_NHL_CLUB_SAVES': 'on', 'SYNDICATE_POLYMARKET_PROP_TOKEN_VARIANTS': 'on', 'SYNDICATE_POLYMARKET_PROP_RUNG_DROP': 'on',
      'SYNDICATE_POLYMARKET_NBA_SEGMENT_LINES': 'on', 'SYNDICATE_POLYMARKET_NBA_TEAM_TOTALS': 'on',
      'SYNDICATE_NBA_TEAM_TOTAL_PRICE': 'on', 'SYNDICATE_NBA_TEAM_TOTAL_H1_ROWS': 'on',
      'SYNDICATE_NBA_H2_ROWS': os.environ.get('SYNDICATE_NBA_H2_ROWS', 'on'),
      'SYNDICATE_KALSHI_NBA_SEGMENT_WINNERS': os.environ.get('SYNDICATE_KALSHI_NBA_SEGMENT_WINNERS', 'on'),
      'SYNDICATE_POLYMARKET_NBA_SEGMENT_WINNERS': os.environ.get('SYNDICATE_POLYMARKET_NBA_SEGMENT_WINNERS', 'on'),
      'SYNDICATE_KALSHI_NBA_DOUBLES': os.environ.get('SYNDICATE_KALSHI_NBA_DOUBLES', 'on'),
      'SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS': os.environ.get('SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS', 'on'),
      'SYNDICATE_NHL_TEAM_ROWS': os.environ.get('SYNDICATE_NHL_TEAM_ROWS', 'on'),
      'SYNDICATE_NBA_WINNING_MARGIN_ROWS': os.environ.get('SYNDICATE_NBA_WINNING_MARGIN_ROWS', 'on'),
      'SYNDICATE_POLYMARKET_NBA_WINNING_MARGIN': os.environ.get('SYNDICATE_POLYMARKET_NBA_WINNING_MARGIN', 'on'),
      'SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES': os.environ.get('SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES', 'ncaab,wncaab,nhl'),
      'SYNDICATE_POLYMARKET_NHL_THREE_WAY': os.environ.get('SYNDICATE_POLYMARKET_NHL_THREE_WAY', 'on'),
      'SYNDICATE_KALSHI_NHL_PERIOD_WINNERS': os.environ.get('SYNDICATE_KALSHI_NHL_PERIOD_WINNERS', 'on'),
      'SYNDICATE_KALSHI_NHL_TEAM_TOTALS': os.environ.get('SYNDICATE_KALSHI_NHL_TEAM_TOTALS', 'on')}
_ROOT = os.environ.get('SYNDICATE_DATA_ROOT') or os.path.expanduser('~/syndicate-prod/data')
os.environ.setdefault('SYNDICATE_REFRESH_STATE_BACKEND', 'keyvalue')
os.environ.setdefault('SYNDICATE_REFRESH_STATE_URL', 'redis://127.0.0.1:6379/0')
os.environ.setdefault('SYNDICATE_DATA_ROOT', _ROOT)
os.environ.setdefault('SYNDICATE_REPORTS_ROOT', os.path.join(_ROOT, 'reports'))
os.environ.update(SW)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pathlib import Path
sport, day = sys.argv[1], sys.argv[2]
now = dt.datetime.now(dt.timezone.utc)
from syndicate.features.shared.book_grid_artifact import read_book_grid_artifact
grid = list((read_book_grid_artifact(sport, day) or {}).get('rows') or [])
extra = {}
if sport == 'nba':
    from syndicate.features.shared import nba_team_total_rows as T
    extra['team_totals'] = T.add_team_total_rows(grid, now=now)
    from syndicate.features.shared import nba_winning_margin_rows as WM
    extra['wm_rows'] = WM.add_winning_margin_rows(grid, now=now)
    from syndicate.features.shared import nba_h2_rows as H2
    if H2.enabled():
        extra['h2_rows'] = H2.add_h2_rows(grid, now=now)
    try:
        from syndicate.features.shared.nba_game_projections import load_nba_game_projections
        from syndicate.features.shared.nba_projections import load_nba_prop_projections
        from syndicate.features.shared import nba_prop_rung_rows as nr
        extra['nba_rungs'] = nr.add_nba_prop_rung_rows(grid, load_nba_prop_projections(day, load_nba_game_projections(day)), now=now)
    except Exception as e:
        extra['nba_rungs'] = repr(e)
if sport in ('ncaab', 'wncaab'):
    from syndicate.features.shared import college_game_projections as C
    try:
        extra['college'] = C.attach_college_game_projections(grid, C.load_college_game_projections(day, sport), now)
        extra['college'] = {k: extra['college'].get(k) for k in ('slate_seed_rows', 'slate_seed_games', 'slate_seed_skipped', 'rung_rows', 'rung_rows_added', 'rung_games', 'team_total_rows', 'team_total_rows_added', 'team_total_games', 'team_total_skipped', 'rows_with_probability', 'unmatched_game_rows')}
    except Exception as e:
        extra['college'] = repr(e)
if sport == 'nhl':
    try:
        from syndicate.features.nhl import prop_rungs as P
        from syndicate.features.nhl.prop_projections import load_nhl_prop_projections
        extra['nhl_rungs'] = P.add_nhl_prop_rung_rows(grid, load_nhl_prop_projections(day), now=now)
    except Exception as e:
        extra['nhl_rungs'] = repr(e)
    try:
        from syndicate.features.nhl import model_rungs as MR
        from syndicate.features.nhl.game_projections import load_nhl_game_projections
        if MR.team_rows_enabled():
            extra['nhl_team_rows'] = MR.add_nhl_team_rows(grid, load_nhl_game_projections(day), now=now)
    except Exception as e:
        extra['nhl_team_rows'] = repr(e)
rows = []
for r in grid:
    for s in (r.get('sides') or ['over', 'under']):
        row = {k: r.get(k) for k in ('sport', 'kind', 'event_id', 'market', 'line', 'player_name', 'team', 'home_team', 'away_team', 'commence_time', 'segment', 'margin_lo', 'margin_hi')}
        # THE GRID'S SPREAD LINE IS THE AWAY CLUB'S HANDICAP (home covers when home - away > line; an alt ladder's -33.5
        # row prices away at +3500). Order-path (shortlist) rows carry each SIDE's own handicap, so the home side is the
        # negation -- measured 12-07: 12 shortlist home rows have a grid row only at the negated line, 0 only at the same.
        if str(r.get('market') or '').startswith('spreads') and s == 'home' and r.get('line') is not None:
            row['line'] = -float(r['line'])
        rows.append(row | {'side': s, 'sport': r.get('sport') or sport, 'selected_date': day})
print(f'== {sport} {day}: grid rows {len(grid)} sides {len(rows)} extra {extra}')
# Kalshi
import pipeline.kalshi_odds_refresh as k
k.ensure_series_discovered()
from syndicate.features.shared.refresh_state_store import read_json_file
from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_board_join import join_kalshi_to_board
st = read_json_file(Path(os.environ['SYNDICATE_REPORTS_ROOT']) / 'intelligence' / 'kalshi_markets.json') or {}
kt = dt.date.fromisoformat(day).strftime('%y%b%d').upper()
fam = lambda t: str(t).split('-')[0]
mine, refused = [], collections.Counter()
for m in k.markets_from_state(st, overlay=False):
    if kt not in str(m.get('ticker')):
        continue
    v = cat.classify_market(m)
    s = v.get('sport') or cat.sport_for_series(fam(m.get('ticker')))
    if s != sport:
        continue
    if v.get('status') == 'ok':
        mine.append(m)
    else:
        refused[(fam(m.get('ticker')), v.get('reason'))] += 1
o = join_kalshi_to_board(mine, rows, selected_date=day) if mine else {'matches': []}
mt = {x['ticker'] for x in o.get('matches') or []}
kalshi_matches = o.get('matches') or []
kalshi_tot = {(str(x.get('board_event_id')), float(x['line']), x.get('board_side')): float(x['kalshi_probability']) for x in o.get('matches') or [] if x.get('market') == 'totals' and x.get('line') is not None and x.get('kalshi_probability') is not None}
unm = collections.Counter(fam(m['ticker']) for m in mine if m['ticker'] not in mt)
tot = len(mine) + sum(refused.values())
print(f'KALSHI {sport}: listed {tot}, classified {len(mine)}, matched {len(mt)}, unmatched-classified {len(mine) - len(mt)}, refused {sum(refused.values())}')
print('  join reasons', dict(sorted((o.get('reasons') or {}).items(), key=lambda kv: -kv[1])[:10]))
print('  unmatched by series', unm.most_common(15))
print('  refused by (series, reason)', refused.most_common(15))
if os.environ.get('CENSUS_MATCH_GREP'):  # matched Kalshi tickers containing this text: ticker -> board side and line
    for x in sorted((x for x in o.get('matches') or [] if os.environ['CENSUS_MATCH_GREP'] in x['ticker']), key=lambda x: x['ticker']):
        b = x.get('board_row') or x.get('row') or {}
        print('  MATCHED', x['ticker'], '->', {kk: vv for kk, vv in x.items() if kk not in ('ticker',) and not isinstance(vv, (dict, list))})
if os.environ.get('CENSUS_H2_GAP'):  # NBA second-half rows (nba_h2_rows) vs Kalshi KXNBA2H*: |Kalshi - our side prob|
    h2p = {(r.get('event_id'), str(r.get('market') or '').replace('_alt', ''), float(r['line'])):
           (r.get('projection') or {}).get('model_prob_over') for r in grid
           if r.get('segment') == 'h2' and r.get('source', r.get('synthetic')) and isinstance(r.get('line'), (int, float))}
    gaps, kp = [], {}
    for x in o.get('matches') or []:
        if not str(x.get('ticker') or '').startswith('KXNBA2H') or x.get('kalshi_probability') is None:
            continue
        side, line = x.get('board_side'), float(x['line'])
        grid_line = -line if side == 'home' else line
        p = h2p.get((x.get('board_event_id'), x.get('market'), grid_line))
        if p is None:
            continue
        mine = p if side in ('over', 'home') else 1 - p
        gaps.append((round(x['kalshi_probability'] - mine, 3), x['ticker'], side, line))
        kp.setdefault(x['ticker'], []).append((x['kalshi_probability'], mine))
    gaps.sort()
    ab = sorted(abs(g[0]) for g in gaps)
    q = lambda f: ab[min(int(f * len(ab)), len(ab) - 1)] if ab else None
    print('  h2 vs KALSHI n', len(gaps), 'mean signed', round(sum(g[0] for g in gaps) / len(gaps), 3) if gaps else None,
          'median |gap|', q(0.5), 'p90', q(0.9), 'max', q(0.999))
    for g in gaps[:4] + gaps[-4:]:
        print('  H2GAP', g)
    # Devigged per ticker (yes and no priced together): the gap left is the price, not Kalshi's overround.
    sg = [(t, a[0] / (a[0] + b[0]) - a[1], a[1]) for t, (a, b) in ((t, v) for t, v in kp.items() if len(v) == 2)]
    dv = sorted(abs(g) for _, g, _ in sg)
    for fam in ('KXNBA2HTOTAL', 'KXNBA2HSPREAD'):
        for lo, hi in ((0.0, 0.3), (0.3, 0.7), (0.7, 1.0)):
            cell = [g for t, g, m in sg if t.startswith(fam + '-') and lo <= m < hi]
            if cell:
                print('  h2 devig signed', fam, f'ours {lo}-{hi}', 'n', len(cell), 'mean', round(sum(cell) / len(cell), 3))
    print('  h2 vs KALSHI devigged n', len(dv), 'median', dv[len(dv) // 2] if dv else None,
          'p90', dv[int(0.9 * len(dv))] if dv else None, 'max', dv[-1] if dv else None)
if os.environ.get('CENSUS_LIST_UNMATCHED'):  # one line per unmatched Kalshi ticker, for the owning sport to classify
    for m in sorted((m for m in mine if m['ticker'] not in mt), key=lambda m: m['ticker']):
        print('  UNMATCHED', m['ticker'], '|', str(m.get('title') or '')[:90], '|', m.get('yes_sub_title') or m.get('subtitle') or '')
# Polymarket
import syndicate.features.shared.polymarket_board_join as j
PM = {'nba': {'nba'}, 'nhl': {'nhl'}, 'nfl': {'nfl'}, 'ncaab': {'cbb', 'ncaab'}, 'ncaaf': {'cfb', 'ncaaf'}, 'wnba': {'wnba'}, 'mlb': {'mlb'}, 'wncaab': {'wcbb', 'wncaab'}}
m, _ = j.load_polymarket_markets(overlay=False)
def lg(s):
    p = str(s).split('-'); return p[1] if len(p) > 1 else ''
NON = {'wcbb', 'nba', 'nhl', 'nfl', 'cbb', 'cfb', 'mlb', 'wnba', 'ncaab', 'ncaaf', 'lol', 'cs2', 'val', 'dota2', 'mma', 'ufc', 'atp', 'wta', 'pga', 'f1', 'box'}
pm = [x for x in m if day in str(x.get('slug')) and ((lg(x['slug']) in PM[sport]) if sport in PM else (lg(x['slug']) not in NON))]
o = j.join_polymarket_to_board(pm, rows, selected_date=day) if pm else {'matches': []}
ms_list = o.get('matches') or []
ms = {x.get('polymarket_slug') for x in ms_list}
def pf(s):
    mm = re.search(r'\d{4}-\d{2}-\d{2}-?([a-z0-9]*)', str(s)); 
    pre = str(s).split('-')[0]
    return pre + ':' + (mm.group(1) if mm and mm.group(1) else 'game')
unp = collections.Counter(pf(x['slug']) for x in pm if x['slug'] not in ms)
print(f'POLYMARKET {sport}: listed {len(pm)}, matched {len(ms)}, unmatched {len(pm) - len(ms)}')
if os.environ.get('CENSUS_PM_MATCH_GREP'):  # matched Polymarket markets whose slug contains this text: slug -> board side
    for x in ms_list:
        if os.environ['CENSUS_PM_MATCH_GREP'] in str(x.get('polymarket_slug')):
            print('  PM_MATCHED', x.get('polymarket_slug'), '->', {k: v for k, v in x.items()
                  if k in ('market', 'segment', 'side', 'board_side', 'polymarket_probability', 'board_event_id')})
if os.environ.get('CENSUS_PM_UNMATCHED_GREP'):  # unmatched Polymarket markets whose slug contains this text
    for x in pm:
        if x['slug'] not in ms and os.environ['CENSUS_PM_UNMATCHED_GREP'] in x['slug']:
            print('  PM_UNMATCHED', x['slug'], '|', str(x.get('question'))[:90], '|', str(x.get('outcomes'))[:60],
                  str(x.get('outcomePrices') or x.get('outcome_prices'))[:50], '|', x.get('sportsMarketTypeV2') or x.get('sportsMarketType'))
print('  refusals', dict(sorted((o.get('refusals') or {}).items(), key=lambda kv: -kv[1])[:10]))
if os.environ.get('CENSUS_TOTALS_GAP'):  # matched full-game totals: |venue - board fair| per side, and side flips
    fair = {}
    for r in grid:
        if r.get('market') in ('totals', 'totals_alt') and (r.get('segment') or 'full') in ('full', 'full_game') and r.get('line') is not None:
            pr = r.get('projection') or {}
            f = pr.get('market_fair_prob_over') or pr.get('model_prob_over')
            if f is not None:
                fair.setdefault((str(r.get('event_id')), float(r['line'])), float(f))
    gaps, flips = [], 0
    for x in ms_list:
        if x.get('market') not in ('totals', 'totals_alt') or x.get('segment') or x.get('line') is None:
            continue
        f = fair.get((str(x.get('board_event_id') or x.get('event_id')), float(x['line'])))
        if f is None:
            continue
        f = f if x.get('side') == 'over' else 1 - f
        pp = float(x['polymarket_probability'])
        gaps.append(abs(pp - f))
        flips += (pp - 0.5) * (f - 0.5) < 0 and abs(pp - f) > 0.25
    kg, kflip = [], 0
    for x in ms_list:
        if x.get('market') not in ('totals', 'totals_alt') or x.get('segment') or x.get('line') is None:
            continue
        kp = kalshi_tot.get((str(x.get('event_id')), float(x['line']), x.get('side')))
        if kp is None:
            continue
        pp = float(x['polymarket_probability'])
        kg.append(abs(pp - kp)); kflip += (pp - 0.5) * (kp - 0.5) < 0 and abs(pp - kp) > 0.15
    kg.sort()
    print('  totals vs KALSHI n', len(kg), 'median', kg[len(kg)//2] if kg else None, 'p90', kg[int(0.9*len(kg))] if kg else None, 'flips>0.15', kflip)
    gaps.sort()
    q = lambda a: round(gaps[min(len(gaps) - 1, int(a * len(gaps)))], 3) if gaps else None
    print('  totals gap n', len(gaps), 'median', q(0.5), 'p90', q(0.9), 'max', q(0.999), 'flips>0.25', flips)
if os.environ.get('CENSUS_TT_GAP'):  # matched team totals: venue (devigged per contract) vs our row's model_prob_over
    tp = {(str(r.get('event_id')), str(r.get('team') or '').lower(), float(r['line'])): (r.get('projection') or {}).get('model_prob_over')
          for r in grid if r.get('market') == 'team_totals' and r.get('line') is not None}
    per = {}
    for x in ms_list:
        if x.get('market') != 'team_totals' or x.get('line') is None:
            continue
        per.setdefault(x.get('polymarket_slug'), {})[x.get('side')] = (float(x['polymarket_probability']), x)
    gaps = []
    for slug, sides in per.items():
        if 'over' not in sides or 'under' not in sides:
            continue
        po, x = sides['over']; pu = sides['under'][0]
        mine = tp.get((str(x.get('board_event_id') or x.get('event_id')), str(x.get('team') or '').lower(), float(x['line'])))
        if mine is None or po + pu <= 0:
            continue
        gaps.append((round(po / (po + pu) - mine, 3), slug, round(mine, 3)))
    gaps.sort()
    ab = sorted(abs(g[0]) for g in gaps)
    print('  tt vs POLYMARKET devigged n', len(ab), 'mean signed', round(sum(g[0] for g in gaps) / len(gaps), 3) if gaps else None,
          'median', ab[len(ab) // 2] if ab else None, 'p90', ab[int(0.9 * len(ab))] if ab else None, 'max', ab[-1] if ab else None)
    for g in gaps[:3] + gaps[-3:]:
        print('  TTGAP', g)
if os.environ.get('CENSUS_PROP_RUNG_GAP'):  # rung rows by basis vs each venue, devigged per contract (Kalshi o, Polymarket ms_list)
    from syndicate.features.shared.market_keys import canonical_market_key as _ck
    _pk = lambda ev, mk, pl, ln: (str(ev), _ck(sport, str(mk or '').lower()) or str(mk or '').lower(), str(pl or '').strip().lower(), float(ln))
    rung = {}
    for r in grid:
        pr = r.get('projection') or {}
        if r.get('kind') == 'prop' and r.get('player_name') and r.get('line') is not None and pr.get('model_prob_over') is not None and pr.get('basis'):
            fam_ = 'blocks' if 'block' in str(r.get('market')).lower() else 'other'
            rung[_pk(r.get('event_id'), r.get('market'), r.get('player_name'), r['line'])] = (float(pr['model_prob_over']), str(pr['basis']), fam_, str((pr.get('rung_anchor') or r.get('rung_anchor') or {}).get('level_source') or '-'))
    for venue, recs, cid, ev, side_k, prob_k in (('KALSHI', kalshi_matches, 'ticker', 'board_event_id', 'board_side', 'kalshi_probability'),
                                                  ('POLYMARKET', ms_list, 'polymarket_slug', 'event_id', 'side', 'polymarket_probability')):
        per = {}
        for x in recs:
            if not x.get('player_name') or x.get('line') is None or x.get(prob_k) is None:
                continue
            per.setdefault(x[cid], {})[str(x.get(side_k)).lower()] = (float(x[prob_k]), x)
        cells = collections.defaultdict(list)
        cells_b = collections.defaultdict(list)
        for c, sides in per.items():
            if 'over' not in sides or 'under' not in sides:
                continue
            po, x = sides['over']; pu = sides['under'][0]
            hit = rung.get(_pk(x.get(ev) or x.get('event_id'), x.get('market'), x.get('player_name'), x['line']))
            if hit is None or po + pu <= 0:
                continue
            cells[(hit[1], hit[2])].append(po / (po + pu) - hit[0])
            q = min(hit[0], 1 - hit[0])  # OUR probability of the less likely side; gap signed on THAT side
            g_long = (po / (po + pu) - hit[0]) * (1 if hit[0] <= 0.5 else -1)
            band = '<10' if q < 0.10 else ('10-30' if q < 0.30 else '30-50')
            cells_b[(hit[1], hit[2], band, hit[3])].append(g_long)
        for (basis, fam_), g in sorted(cells.items()):
            ab = sorted(abs(v) for v in g)
            print(f'  RUNGGAP {venue} {basis} {fam_}: n {len(g)} mean signed {sum(g)/len(g):+.3f} median {ab[len(ab)//2]:.3f} p90 {ab[int(0.9*len(ab))]:.3f}')
        for (basis, fam_, band, lsrc), g in sorted(cells_b.items()):
            g = sorted(g)
            print(f'  RUNGBAND {venue} {basis} {fam_} src {lsrc} ours {band}%: n {len(g)} venue-minus-ours on the longshot side mean {sum(g)/len(g):+.3f} median {g[len(g)//2]:+.3f}')
if os.environ.get('CENSUS_WM_GAP'):  # matched NBA winning-margin legs: venue Yes devigged per contract vs our model_prob
    wp = {(str(r.get('event_id')), str(r.get('team') or '').lower(), r.get('margin_lo')): (r.get('projection') or {}).get('model_prob')
          for r in grid if r.get('market') == 'winning_margin'}
    per = {}
    for x in ms_list:
        if x.get('market') == 'winning_margin':
            per.setdefault(x.get('polymarket_slug'), {})[x.get('side')] = (float(x['polymarket_probability']), x)
    gaps = []
    for slug, sd in per.items():
        if 'yes' in sd and 'no' in sd:
            py, x = sd['yes']; pn = sd['no'][0]
            mine = wp.get((str(x.get('event_id')), str(x.get('team') or '').lower(), x.get('margin_lo')))
            if mine is not None:
                gaps.append((round(py / (py + pn) - mine, 3), slug.split('-wm-')[-1], round(mine, 3)))
    ab = sorted(abs(g[0]) for g in gaps)
    print('  wm vs POLYMARKET devigged n', len(gaps), 'mean signed', round(sum(g[0] for g in gaps) / len(gaps), 3) if gaps else None,
          'median', ab[len(ab) // 2] if ab else None, 'max', ab[-1] if ab else None)
    for g in sorted(gaps):
        print('  WMGAP', g)
if os.environ.get('CENSUS_LADDERS'):
    print('  ladder_counts', o.get('ladder_counts'))
    for smp in o.get('ladder_samples') or []:
        print('  LADDER', smp)
print('  prop classes', dict(list((o.get('prop_unmatched_classes') or {}).items())[:8]))
print('  unmatched by prefix:family', unp.most_common(15))
