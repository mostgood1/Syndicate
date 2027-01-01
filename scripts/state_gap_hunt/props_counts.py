"""COUNTS ONLY (no returns): how many games, players and priced bets each NBA pregame prop scenario would have, earlier vs later set. Printed before any test."""
import sys, collections
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from props_common import *
recs = build(); print('records', len(recs), 'games', len({r['e'] for r in recs}))
SPL = '2026-12-08'
def top(rs):   # per (event, team side, market): the player with the highest median line
    g = collections.defaultdict(list)
    for r in rs: g[(r['e'], r['side'], r['mk'])].append(r)
    return [max(v, key=lambda r: r['med']) for v in g.values()]
SC = {'P1 fav>=10 top scorer points under': lambda r: r['mk'] == 'player_points' and r['fav'] and r['size'] >= 10,
      'P2 fav>=10 top rebounder rebounds under': lambda r: r['mk'] == 'player_rebounds' and r['fav'] and r['size'] >= 10,
      'P3 fav>=10 top assister assists under': lambda r: r['mk'] == 'player_assists' and r['fav'] and r['size'] >= 10,
      'P4 underdog>=10 top scorer points under': lambda r: r['mk'] == 'player_points' and (not r['fav']) and r['size'] >= 10,
      'P5 any team, spread>=10 (either), top scorer points under': lambda r: r['mk'] == 'player_points' and r['size'] >= 10}
for nm, f in SC.items():
    sel = top([r for r in recs if f(r)])
    for lab, ss in (('earlier', [r for r in sel if r['d'] < SPL]), ('later', [r for r in sel if r['d'] >= SPL])):
        print(f'{nm:<62} {lab:<8} games {len({r["e"] for r in ss}):4d} players {len({r["pl"] for r in ss}):3d} bets(player-games) {len(ss):4d} priced under quotes {sum(len(r["under"]) for r in ss):5d} dnp {sum(r["dnp"] for r in ss)}')
