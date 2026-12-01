// The Games rail's stale-state hold (lane live-state-freshness-guard, user 2026-11-29 "solve the staleness issue
// across all areas"): a row carrying `live_stale_hold` never gets the MODEL != LINE box, and a box needs the quote's
// age NOW <= 180 s. Pins the page's OWN block, extracted from intelligence.html.
//
// Run it directly:   node tests/js/rail_stale_hold.test.mjs

import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const template = process.env.TEMPLATE || path.join(here, '..', '..', 'syndicate', 'templates', 'intelligence.html');
const html = fs.readFileSync(template, 'utf8').split('\r\n').join('\n');

let failures = 0;
function check(label, actual, expected) {
  const ok = actual === expected;
  if (!ok) failures += 1;
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${ok ? '' : `  (got ${JSON.stringify(actual)}, want ${JSON.stringify(expected)})`}`);
}

const block = html.match(/ {2}\/\/ ===== LIVE RAIL LINES -- BEGIN[\s\S]*?\/\/ ===== LIVE RAIL LINES -- END =====/);
const formatAgeSrc = html.match(/ {2}function formatAge\(seconds\)[\s\S]*?\n {2}}\n/);
const buildSrc = html.match(/ {2}function boardBuildEpochMs\(response\)[\s\S]*?\n {2}}\n/);
const staleSrc = html.match(/const LIVE_PRICE_STALE_AFTER_SECONDS = (\d+);/);
if (!block || !formatAgeSrc || !buildSrc || !staleSrc) { console.log('extraction failed'); process.exit(1); }
const api = new Function('escapeHtml', 'trimClubAffixes', `
  const LIVE_PRICE_STALE_AFTER_SECONDS = ${Number(staleSrc[1])};
  ${formatAgeSrc[0]}
  ${buildSrc[0]}
  ${block[0]}
  return { liveRowFreshEdge, liveRailSummary, LIVE_EDGE_MAX_AGE_NOW_SECONDS };
`)((v) => String(v), (n) => String(n || ''));

const NOW = Date.parse('2026-11-29T23:30:00Z');
const response = { state_meta: { read_at: '2026-11-29T23:30:00Z' } };
const at = (secondsAgo) => new Date(NOW - secondsAgo * 1000).toISOString();
const row = (extra = {}) => ({
  kind: 'game', market_state: 'live', is_live: true, segment: 'full', market: 'spreads', side: 'home',
  away_team: 'Boston Celtics', home_team: 'San Antonio Spurs', line: -3.5, odds: -110,
  live_model_probability: 0.6, book_age_seconds: 40, quote: { fair_probability: 0.5 },
  price_grid_generated_at: at(20), ...extra,
});

check('the age-now ceiling is 180 s', api.LIVE_EDGE_MAX_AGE_NOW_SECONDS, 180);
check('a fresh, unheld 10 pp gap flags', Boolean(api.liveRowFreshEdge(row(), response, NOW)), true);
check('the same row carrying a hold does not flag',
  api.liveRowFreshEdge(row({ live_stale_hold: 'end_game_state_stale', live_state_age_s: 413 }), response, NOW), null);
// 40 s at pricing + time since the build: 180 s now flags, 181 s does not (300 s used to).
check('age now 180 s flags', Boolean(api.liveRowFreshEdge(row({ price_grid_generated_at: at(140) }), response, NOW)), true);
check('age now 181 s does not', api.liveRowFreshEdge(row({ price_grid_generated_at: at(141) }), response, NOW), null);
check('age now 260 s (the NBA overlay lag) does not', api.liveRowFreshEdge(row({ price_grid_generated_at: at(220) }), response, NOW), null);

const chip = { sport: 'nba', state: 'live', away: { abbr: 'BOS' }, home: { abbr: 'SAS' }, intervals: null };
const unheld = api.liveRailSummary([row()], chip, response, NOW);
const held = api.liveRailSummary([row({ live_stale_hold: 'lane_older_than_ceiling' })], chip, response, NOW);
check('the game card flags without a hold', unheld.hasFreshEdge, true);
check('the game card does not flag with one', held.hasFreshEdge, false);

// NFL display-only margin (user 2026-12-01 "do the follow up"): a chip block marked display_only fills the spread
// OURS from its projected margin even though no row carries a live probability; it still never flags.
const nflChip = { sport: 'nfl', state: 'live', away: { abbr: 'CAR', key: 'carolina panthers' },
  home: { abbr: 'TB', key: 'tampa bay buccaneers' },
  intervals: { source: 'live_resim', display_only: 'uninformative_probability', periods: [],
    final: { away: 18.5, home: 15.2, total: 33.7, home_margin: -3.3, home_win_prob: null } } };
const nflRow = (extra = {}) => ({ kind: 'game', market_state: 'live', is_live: true, segment: 'full', market: 'spreads',
  side: 'home', team: 'Tampa Bay Buccaneers', home_key: 'tampa bay buccaneers', away_key: 'carolina panthers',
  home_team: 'Tampa Bay Buccaneers', away_team: 'Carolina Panthers', line: -1.5, odds: -110, book_age_seconds: 40,
  quote: { fair_probability: 0.5 }, price_grid_generated_at: at(20), ...extra });
const nflSum = api.liveRailSummary([nflRow()], nflChip, response, NOW);
const sprd = nflSum.markets.find((m) => m.key === 'spreads');
check('display-only NFL spread OURS shows the projected margin (TB +3.3)', sprd ? String(sprd.ours) : null, 'TB +3.3');
check('display-only NFL never flags', nflSum.hasFreshEdge, false);
const plainChip = { ...nflChip, intervals: { ...nflChip.intervals, display_only: undefined } };
const plainSprd = api.liveRailSummary([nflRow()], plainChip, response, NOW).markets.find((m) => m.key === 'spreads');
check('without display_only and no live probability, spread OURS stays blank', plainSprd ? plainSprd.ours : null, null);

console.log(`\n${failures ? `${failures} assertion(s) failed` : 'all passed'}`);
process.exit(failures ? 1 : 0);
