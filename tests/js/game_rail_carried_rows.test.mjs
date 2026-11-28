// After midnight CT the carried card of a game from the evening before that is still live shows that game's own
// live rows (and so its flags), from the rail's own live-rail reads -- and nothing else changes.
//
// Measured by the rail monitor (findings 2026-11-28): after the 06:00Z roll the two late 11-27 NCAAB games were
// priced only in TODAY's in-play overlay (LIVE_GAMELINE_BUILD date=2026-11-28 index=2). `/api/board/live-rail`
// returned their rows, and `mergeLiveRailFresh` dropped them because the board shows no such identity, so the card
// carried by `8455f25c0` showed the scoreboard only. User 2026-11-28 "1: Yes" to "should the after-midnight card
// also show the game's live rows and flags?". This checks `withCarriedRailRows` with the page's real chip join, rail
// derivation and live-rail merge.
//
// Run:  node tests/js/game_rail_carried_rows.test.mjs
// Discrimination: RAIL_TEMPLATE=<pre-change intelligence.html> node tests/js/game_rail_carried_rows.test.mjs
// must FAIL (there is no withCarriedRailRows there).

import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const template = process.env.RAIL_TEMPLATE || path.resolve(here, '../../syndicate/templates/intelligence.html');
const html = fs.readFileSync(template, 'utf8');
function slice(fromMarker, toMarker) {
  const a = html.indexOf(fromMarker);
  const b = html.indexOf(toMarker, a + 1);
  if (a < 0 || b < 0 || b <= a) throw new Error(`slice ${fromMarker} .. ${toMarker} not found in ` + template);
  return html.slice(a, b);
}
let src;
try {
  src = [
    slice('const CLUB_AFFIXES', '// `layer2-board-chip-race`. The FIRST call to `renderGameCards`'),
    slice('function chipForGame', 'function chipTeamRow'),
    slice('function deriveGameCards', 'function renderGameCards'),
    slice('function liveRailNum', 'function liveRailSegmentKey'),
    slice('const LIVE_RAIL_FAST_POLL_MS', '// RAIL SPORT SELECTOR'),
  ].join(String.fromCharCode(10));
  if (!src.includes('function withCarriedRailRows')) throw new Error('no withCarriedRailRows in ' + template);
} catch (error) {
  console.log('FAIL ' + error.message);
  process.exit(1);
}

let state = { sport: 'all', date: '2026-11-28' };
let gameChipsById = new Map();
let gameChipsByMatchup = new Map();
let gameChipsByCanonical = new Map();
let gameChipsByMatchupLoose = new Map();
let gameKeyMergeMap = new Map();
const gameKey = (i) => `${i.sport_slug || i.sport}|${i.event_id}`;
const displayMatchup = (i) => i.matchup || '';
const recommendationState = (i) => i.market_state || 'pregame';
const fn = new Function('state','gameChipsById','gameChipsByMatchup','gameChipsByCanonical','gameChipsByMatchupLoose','gameKeyMergeMap','gameKey','displayMatchup','recommendationState',
  src + '; return { deriveGameCards, withCarriedRailRows, mergeLiveRailFresh, railCarriedFromDates };');
const { deriveGameCards, withCarriedRailRows, mergeLiveRailFresh, railCarriedFromDates } =
  fn(state,gameChipsById,gameChipsByMatchup,gameChipsByCanonical,gameChipsByMatchupLoose,gameKeyMergeMap,gameKey,displayMatchup,recommendationState);

function mkChip(sport, key, away, home, st, start, extra) {
  return Object.assign({ sport, game_key: key, matchup: `${away} @ ${home}`, state: st, start_time_utc: start,
    away: { abbr: away, name: away }, home: { abbr: home, name: home } }, extra || {});
}
const CARRY = { carried_from_date: '2026-11-27', carried_onto: '2026-11-28' };
function seat(list) {
  gameChipsById.clear(); gameChipsByMatchup.clear(); gameChipsByCanonical.clear(); gameChipsByMatchupLoose.clear();
  for (const c of list) {
    gameChipsById.set(`${c.sport}|${c.game_key}`, c);
    gameChipsByMatchup.set(`${c.sport}|${c.matchup.toLowerCase()}`, [c]);
  }
}
const chips = [
  mkChip('ncaab', 'today-live', 'AAA', 'BBB', 'live', '2026-11-28T18:00:00Z'),
  // 11-27's late games: Creighton @ Gonzaga carried while live; San Diego St's game has ended.
  mkChip('ncaab', 'crei-gonz', 'CREI', 'GONZ', 'live', '2026-11-28T04:30:00Z', CARRY),
  mkChip('ncaab', 'ttu-sdsu', 'TTU', 'SDSU', 'final', '2026-11-28T04:40:00Z', CARRY),
];
function row(eventId, matchup, market, side, gameDate, sport, generated, extra) {
  return Object.assign({ kind: 'game', market_state: 'live', is_live: true, sport, sport_slug: sport, event_id: eventId,
    matchup, market, segment: 'full', side, line: market === 'h2h' ? null : -2.5, odds: -110, game_date: gameDate,
    live_model_probability: 0.62, price_grid_generated_at: generated, quote: { fair_probability: 0.5, book_age_seconds: 20 } },
    extra || {});
}
const T1 = '2026-11-28T06:20:00Z';
const T2 = '2026-11-28T06:21:30Z';
// The board: today's own live game only (the 11-28 board keeps today's games; #779).
const boardRows = [row('today-live', 'AAA @ BBB', 'spreads', 'home', '2026-11-28', 'ncaab', T1)];
// Today's live-rail read: today's game, plus the carried game's rows priced in today's overlay, plus an ended
// carried game's row and a different sport's row of the carried date.
const fresh = { rows: [
  row('today-live', 'AAA @ BBB', 'spreads', 'home', '2026-11-28', 'ncaab', T2),
  row('crei-gonz', 'CREI @ GONZ', 'spreads', 'home', '2026-11-27', 'ncaab', T1),
  row('crei-gonz', 'CREI @ GONZ', 'totals', 'over', '2026-11-27', 'ncaab', T1),
  row('ttu-sdsu', 'TTU @ SDSU', 'spreads', 'home', '2026-11-27', 'ncaab', T1),
  row('nba-late', 'SAS @ POR', 'spreads', 'home', '2026-11-27', 'nba', T1),
] };
// The previous date's own read: a NEWER spreads group for the carried game, and its moneyline.
const carriedRead = { rows: [
  row('crei-gonz', 'CREI @ GONZ', 'spreads', 'home', '2026-11-27', 'ncaab', T2, { line: -3.5 }),
  row('crei-gonz', 'CREI @ GONZ', 'h2h', 'home', '2026-11-27', 'ncaab', T2),
] };

let failures = 0;
function check(label, ok, detail) {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${label}${detail ? ' -- ' + detail : ''}`);
  if (!ok) failures += 1;
}
// The same grouping renderGameCards does: rows of the rail's items, through the live-rail merge, by game key.
function railRowsByGame(items) {
  const out = new Map();
  for (const item of mergeLiveRailFresh(items, fresh)) {
    const raw = gameKey(item);
    const key = gameKeyMergeMap.get(raw) || raw;
    if (!out.has(key)) out.set(key, []);
    out.get(key).push(item);
  }
  return out;
}

seat(chips);
check('the carried dates are read off the chips', JSON.stringify([...railCarriedFromDates()].map(([d, s]) => [d, [...s]])) === JSON.stringify([['2026-11-27', ['ncaab']]]));

// 1. Before: with no carried rows the carried game's card has no rows (the 11-28 R-M reading).
const beforeGames = deriveGameCards(boardRows);
const beforeCard = beforeGames.find((g) => (g.ownGameKey || g.key) === 'crei-gonz' || g.key === 'ncaab|crei-gonz');
check('without the carry the carried card is chip-only (count 0)', Boolean(beforeCard) && beforeCard.count === 0, beforeCard ? `count=${beforeCard.count}` : 'no card');

// 2. With them: the carried card has its own rows, the newer group per identity.
const railItems = withCarriedRailRows(boardRows, [fresh, carriedRead]);
const games = deriveGameCards(railItems);
const card = games.find((g) => g.key === 'ncaab|crei-gonz');
check('the carried game seats ONE card, joined to its carried chip', Boolean(card) && games.filter((g) => String(g.key).includes('crei-gonz')).length === 1,
  games.map((g) => g.key).join(','));
const byGame = railRowsByGame(railItems);
const cardRows = byGame.get('ncaab|crei-gonz') || [];
const markets = cardRows.map((r) => r.market).sort();
check('the carried card has its spreads, totals and moneyline rows', JSON.stringify(markets) === JSON.stringify(['h2h', 'spreads', 'totals']), markets.join(','));
const spread = cardRows.find((r) => r.market === 'spreads');
check("the newer read's spreads group wins (line -3.5, priced 06:21:30Z)", Boolean(spread) && spread.line === -3.5 && spread.price_grid_generated_at === T2,
  spread ? `${spread.line} ${spread.price_grid_generated_at}` : 'none');

// 3. Nothing else is added.
// Its rows may ride along (same sport and date as the carried game), but the rail's own date filter seats no card
// for a game whose chip is no longer live, so nothing shows them.
check('an ended carried game gets no card', !games.some((g) => String(g.key).includes('ttu-sdsu')), games.map((g) => g.key).join(','));
check("another sport's row of the carried date is not added", !railItems.some((r) => r.event_id === 'nba-late'));
check("today's own rows are not duplicated (the board already shows them)", railItems.filter((r) => r.event_id === 'today-live').length === 1);
check('the board rows are untouched (a new list; the input is not mutated)', boardRows.length === 1 && railItems !== boardRows);

// 4. No carried chip (the carry switched off, or no late game): the same list back, unchanged.
seat(chips.filter((c) => !c.carried_onto));
check('with no carried chip the rail items are the board rows themselves', withCarriedRailRows(boardRows, [fresh, carriedRead]) === boardRows);

// 5. The carried chip names the day it was carried ONTO: on another tab no row is carried.
seat(chips);
state.date = '2026-11-29';
check('on a later tab nothing is carried', withCarriedRailRows(boardRows, [fresh, carriedRead]) === boardRows);
state.date = '2026-11-28';

console.log(failures ? `\n${failures} FAILED` : '\nall passed');
process.exit(failures ? 1 : 0);
