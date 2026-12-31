// Live lines + fresh-quote live-edge flag on the Games-rail cards (lane layer2-live-rail-edges, todo #781).
//
// A live rail card now shows, per full-game market, our live re-sim number against the book's main live line
// and the quote's age; the card is highlighted, and the rail filter keeps it, ONLY when a live edge was priced
// against a FRESH quote (todo #780 + addendum: every game-line market realises ~0 under 120 s; the "edge" on
// older quotes is the line not having moved). The flag is worded as a disagreement, never as an edge.
// This pins the page's OWN block (extracted from intelligence.html, not restated) and that renderGameCards
// calls it.
//
// Run it directly:   node tests/js/games_rail_live_lines.test.mjs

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

// ---------------------------------------------------------------- extraction
const block = html.match(/ {2}\/\/ ===== LIVE RAIL LINES -- BEGIN[\s\S]*?\/\/ ===== LIVE RAIL LINES -- END =====/);
const formatAgeSrc = html.match(/ {2}function formatAge\(seconds\)[\s\S]*?\n {2}}\n/);
const buildSrc = html.match(/ {2}function boardBuildEpochMs\(response\)[\s\S]*?\n {2}}\n/);
const staleSrc = html.match(/const LIVE_PRICE_STALE_AFTER_SECONDS = (\d+);/);
check('the LIVE RAIL LINES block exists', Boolean(block), true);
check('formatAge / boardBuildEpochMs / LIVE_PRICE_STALE_AFTER_SECONDS exist', Boolean(formatAgeSrc && buildSrc && staleSrc), true);
if (!block || !formatAgeSrc || !buildSrc || !staleSrc) { console.log(`\n${failures} assertion(s) failed`); process.exit(1); }

const escapeHtml = (v) => String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const trimClubAffixes = (name) => String(name || '').trim();
const api = new Function('escapeHtml', 'trimClubAffixes', `
  const LIVE_PRICE_STALE_AFTER_SECONDS = ${Number(staleSrc[1])};
  ${formatAgeSrc[0]}
  ${buildSrc[0]}
  ${block[0]}
  return { liveRailMarketKey, liveRailSegmentKey, liveQuotePricingAgeSeconds, liveQuoteAgeNowSeconds, liveRowFreshEdge, liveRailMainRow,
           liveRailSummary, liveEdgeFilterMatches, liveRailEdgeTier, liveRailCardTierClass, liveRailEdgeBadge, setLiveRailCells, liveRailCellGrade, liveRailCellReason, renderLiveRailLines, tickLiveRailAges, LIVE_RAIL_AGE_TICK_MS,
           mergeLiveRailFresh, liveRailIdentity, LIVE_RAIL_FAST_POLL_MS,
           LIVE_EDGE_FRESH_QUOTE_SECONDS, LIVE_EDGE_MIN_PP, LIVE_PRICE_STALE_AFTER_SECONDS };
`)(escapeHtml, trimClubAffixes);

const text = (out) => out.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();

// ---------------------------------------------------------------- the stated defaults
check('fresh-quote threshold is 120 s (#780 addendum: ~0 under 120 s in every market; MLB join ceiling)', api.LIVE_EDGE_FRESH_QUOTE_SECONDS, 120);
check('minimum live edge is 3 points', api.LIVE_EDGE_MIN_PP, 3);
check('the block states the #780 reason in code', /#780/.test(block[0]) && /under 120 s/.test(block[0]) && /180-300 s/.test(block[0]), true);
check('the block says a flag is a disagreement, not an edge', /A FLAG IS A DISAGREEMENT, NOT A PROVEN EDGE/.test(block[0]), true);
check('the join ceiling is named as another lane\'s, and the flag is never looser', /_MAX_QUOTE_AGE_BY_SPORT/.test(block[0]) && /never looser than that ceiling/.test(block[0]), true);

// ---------------------------------------------------------------- fixtures (shaped like served rows, 2026-11-10 23:45Z)
const NOW = Date.parse('2026-11-10T23:45:00Z');
const BUILT = '2026-11-10T23:44:40Z'; // the overlay's own grid build, 20 s ago
const response = { state_meta: { read_at: '2026-11-10T23:45:00Z', newest_age_seconds: 60 } };
const chip = {
  sport: 'ncaab', state: 'live',
  away: { abbr: 'FLA', key: 'florida' }, home: { abbr: 'FSU', key: 'florida state' },
  intervals: { source: 'live_resim', final: { total: 145.9, home_margin: -10.2, home_win_prob: null } },
};
const base = {
  kind: 'game', market_state: 'live', is_live: true, segment: 'full',
  away_key: 'florida', home_key: 'florida state', away_team: 'Florida Gators', home_team: 'Florida St Seminoles',
  price_grid_generated_at: BUILT,
};
const totals = (line, side, fair, extra = {}) => ({
  ...base, market: 'totals', line, side, odds: -110, live_total: 145.92,
  book_age_seconds: 12, quote: { fair_probability: fair, books_quoting: 6, book_age_seconds: 12 }, ...extra,
});
const fresh = () => [
  totals(147.5, 'over', 0.497),
  totals(147.5, 'under', 0.503),
  totals(149.0, 'under', 0.56, { live_aware: true, model_edge_pct: 10.29 }),
  totals(149.0, 'over', 0.44, { live_aware: true, model_edge_pct: -10.29 }),
  totals(145.5, 'over', 0.45),
  { ...base, market: 'spreads', side: 'home', team: 'Florida St Seminoles', line: 8.5, odds: -110, live_model_probability: 0.32,
    book_age_seconds: 40, quote: { fair_probability: 0.5, books_quoting: 5 } },
  { ...base, market: 'spreads', side: 'away', team: 'Florida Gators', line: -8.5, odds: -110, live_model_probability: 0.68,
    book_age_seconds: 40, quote: { fair_probability: 0.5, books_quoting: 5 } },
  { ...base, market: 'h2h', side: 'home', team: 'Florida St Seminoles', odds: 575, live_model_probability: 0.142,
    book_age_seconds: 104.5, quote: { fair_probability: 0.155 } },
  // A first-half total, as college interval rows are served: a display-only live number, NO priced edge
  // (segment pricing is off, #763). It gets its own interval row and never flags.
  { ...base, market: 'totals', segment: 'h1', segment_label: '1st half', line: 61.0, side: 'over', live_total: 62.3,
    live_model_probability: 0.56, book_age_seconds: 5, quote: { fair_probability: 0.5 } },
];

// ---------------------------------------------------------------- row selection
check('a live full-game total is a rail row', api.liveRailMarketKey(fresh()[0]), 'totals');
check('a first-half total is a rail row too, in its own interval', `${api.liveRailMarketKey(fresh()[8])}|${api.liveRailSegmentKey(fresh()[8])}`, 'totals|h1');
check('a full-game row is segment "full"', api.liveRailSegmentKey(fresh()[0]), 'full');
check('an NBA alt interval line is the same family', api.liveRailMarketKey({ ...fresh()[8], market: 'totals_alt' }), 'totals');
check('a three-way interval moneyline is not', api.liveRailMarketKey({ ...fresh()[8], market: 'h2h_3_way' }), null);
check('a pregame row is not', api.liveRailMarketKey({ ...fresh()[0], market_state: 'pregame', is_live: false }), null);
check('a prop row is not', api.liveRailMarketKey({ ...fresh()[0], kind: 'prop' }), null);
const mainTotal = api.liveRailMainRow(fresh().slice(0, 5), 'totals');
check('main total = the line priced closest to even', mainTotal.line, 147.5);
const mainSpread = api.liveRailMainRow(fresh().slice(5, 7), 'spreads');
check('main spread names the favourite side of the line', mainSpread.line, -8.5);

// ---------------------------------------------------------------- the live line renders for a live game with a priced row
const live = api.liveRailSummary(fresh(), chip, response, NOW);
check('the full game first, then the interval', live.markets.map((m) => `${m.segment}:${m.key}`).join(','), 'full:spreads,full:totals,full:h2h,h1:totals');
const out = text(api.renderLiveRailLines(live));
check('header: LIVE OURS BOOK AGE', /^LIVE OURS BOOK AGE/.test(out), true);
check('total: the table row shows the line the callout names (u149), with our re-sim and the quote age NOW (12 s + 20 s since the build)', /Total 145\.9 149 32s/.test(out), true);
check('spread: our margin restated for the line\'s team vs the book line', /Sprd FLA −10\.2 FLA −8\.5 60s/.test(out), true);
check('moneyline: our live % vs the book price', /ML FSU 14% FSU \+575 2m/.test(out), true);
check('the callout reads in the card\'s units: our score for the line, then sim vs book as percentages', /≠ Total u149: ours 145\.9 · sim 66% vs book 56%/.test(out), true);
check('no callout speaks in "pts" any more (it meant probability points beside a table in score points)', /pts/.test(out), false);
check('the flag never calls itself an edge', /EDGE|edge/.test(out), false);
check('interval row: no PROJ block on this chip, so OURS is the row\'s own live total', /1H Total 62\.3 61 25s/.test(out), true);
check('a display-only interval gets a callout too: the rail is information, sim vs book (#803)', /≠ 1H Total o61: ours 62\.3 · sim 56% vs book 50%/.test(out), true);

// ---------------------------------------------------------------- intervals against the card's own PROJ box
const withBox = (periods) => ({ ...chip, intervals: { ...chip.intervals, periods } });
const collegeBox = withBox([
  { key: 'h1', label: '1H', away: 30, home: 32.4, state: 'in_progress' },
  { key: 'h2', label: '2H', away: 35, home: 38, state: 'ahead' },
]);
const h2Row = { ...fresh()[8], segment: 'h2', segment_label: '2nd half', line: 74.5, live_total: 72.0 };
const boxOut = text(api.renderLiveRailLines(api.liveRailSummary([...fresh(), h2Row], collegeBox, response, NOW)));
check('1H OURS = the PROJ box\'s 1H (30 + 32.4), not the row', /1H Total 62\.4 61 25s/.test(boxOut), true);
check('2H follows 1H, OURS = the box\'s 2H (35 + 38)', /1H Total 62\.4 61 25s 2H Total 73\.0 74\.5 25s/.test(boxOut), true);
const settledBox = withBox([
  { key: 'h1', label: '1H', away: 31, home: 29, state: 'settled' },
  { key: 'h2', label: '2H', away: 35, home: 38, state: 'in_progress' },
]);
const settledOut = text(api.renderLiveRailLines(api.liveRailSummary([...fresh(), h2Row], settledBox, response, NOW)));
check('a SETTLED interval is skipped even if a build still carries its row', /1H/.test(settledOut), false);
check('...and the open one still shows', /2H Total 73\.0 74\.5/.test(settledOut), true);
// A quarter-period card (NBA): the 1H market = Q1 as played + Q2 as projected.
const nbaBox = { ...chip, sport: 'nba', intervals: { source: 'live_resim', final: { total: 228.0, home_margin: 6.0 }, periods: [
  { key: 'q1', away: 25, home: 30, state: 'settled' }, { key: 'q2', away: 27.5, home: 28.5, state: 'in_progress' },
  { key: 'q3', away: 28, home: 29, state: 'ahead' }, { key: 'q4', away: 27, home: 28, state: 'ahead' } ] } };
const nbaH1 = [
  { ...fresh()[8], market: 'totals_alt', line: 110.5, live_total: 109.0, quote: { fair_probability: 0.5 } },
  { ...fresh()[8], market: 'spreads_alt', side: 'home', team: 'Florida St Seminoles', line: -5.5, live_model_probability: 0.55,
    live_total: undefined, quote: { fair_probability: 0.5 } },
];
const nbaOut = text(api.renderLiveRailLines(api.liveRailSummary(nbaH1, nbaBox, response, NOW)));
check('NBA 1H total = Q1 + Q2 from the box (55 + 56)', /1H Total 111\.0 110\.5/.test(nbaOut), true);
check('NBA 1H spread = Q1 + Q2 home margin (5 + 1), named for the line\'s team', /1H Sprd FSU −6\.0 FSU −5\.5/.test(nbaOut), true);
// A PRICED interval (e.g. MLB F5, or any interval the join prices) flags like any line, and counts in its family.
const pricedH1 = fresh().map((row) => (row.segment === 'h1' ? { ...row, live_aware: true, model_edge_pct: 6.5 } : { ...row, live_aware: undefined }));
const pricedSummary = api.liveRailSummary(pricedH1, chip, response, NOW);
check('a priced interval gap on a fresh quote flags', pricedSummary.hasFreshEdge, true);
check('...named with its interval, read off its own numbers', /≠ 1H Total o61: ours 62\.3 · sim 56% vs book 50%/.test(text(api.renderLiveRailLines(pricedSummary))), true);
check('...and counts toward the Total filter', api.liveEdgeFilterMatches(pricedSummary, 'totals'), true);
const staleH1 = pricedH1.map((row) => (row.segment === 'h1' ? { ...row, book_age_seconds: 200 } : row));
check('the same interval gap on a 200 s quote does not', api.liveRailSummary(staleH1, chip, response, NOW).markets.find((m) => m.segment === 'h1').edge, null);
check('summary: fresh gaps in spreads and totals (the spread is sim 68% vs book 50% on a 40 s quote)', JSON.stringify(live.freshEdges), '{"spreads":true,"totals":true}');
check('card highlight fires on a fresh-quote edge', live.hasFreshEdge, true);
check('age cell: the age NOW, green while 120 s or less, with the two numbers it ticks from', /game-mini-card__live-age is-fresh" data-rail-age-priced="12" data-rail-built-at="\d+" title="Quote 12s old when the board priced it; ≈32s now">32s</.test(api.renderLiveRailLines(live)), true);
check('a 40 s quote served 20 s later is green too (60 s now)', /is-fresh[^>]*>60s</.test(api.renderLiveRailLines(live)), true);
check('a 104.5 s quote served 20 s later is past the fresh line: not green', /game-mini-card__live-age"[^>]*>2m</.test(api.renderLiveRailLines(live)), true);

// ---------------------------------------------------------------- the filter
check('filter all keeps it', api.liveEdgeFilterMatches(live, 'all'), true);
check('filter any keeps it', api.liveEdgeFilterMatches(live, 'any'), true);
check('filter totals keeps it', api.liveEdgeFilterMatches(live, 'totals'), true);
check('filter spreads keeps it', api.liveEdgeFilterMatches(live, 'spreads'), true);
check('filter h2h drops it', api.liveEdgeFilterMatches(live, 'h2h'), false);
check('a non-live game (no summary) only survives "all"', api.liveEdgeFilterMatches(null, 'all') && !api.liveEdgeFilterMatches(null, 'any'), true);

// ---------------------------------------------------------------- STALE: the same edge priced against an old quote
const staleRows = fresh().map((row) => ({ ...row, book_age_seconds: 237, quote: { ...row.quote, book_age_seconds: 237 } }));
const stale = api.liveRailSummary(staleRows, chip, response, NOW);
check('stale quote: NO highlight', stale.hasFreshEdge, false);
check('stale quote: filter any drops the game', api.liveEdgeFilterMatches(stale, 'any'), false);
check('stale quote: filter totals drops the game', api.liveEdgeFilterMatches(stale, 'totals'), false);
const staleOut = text(api.renderLiveRailLines(stale));
check('stale quote: no flag line anywhere on the card', /≠|pts/.test(staleOut), false);
check('stale quote: the line still renders, with its age', /Total 145\.9 147\.5 4m/.test(staleOut), true);
check('the boundary: 120 s is fresh, 121 s is not',
  Boolean(api.liveRowFreshEdge({ ...fresh()[2], book_age_seconds: 120 }, response, NOW))
  && !api.liveRowFreshEdge({ ...fresh()[2], book_age_seconds: 121, quote: {} }, response, NOW), true);
check('a 46.8 s quote counts (the 11-10 RUTG o149.5 row)', Boolean(api.liveRowFreshEdge({ ...fresh()[2], book_age_seconds: 46.8 }, response, NOW)), true);
check('a 153.5 s quote does not (the 11-10 RUTG o147.5 row)', api.liveRowFreshEdge({ ...fresh()[2], book_age_seconds: 153.5, quote: {} }, response, NOW), null);

// Fresh at pricing, but the board has not been rebuilt for 10 minutes: the page already calls that price stale.
const frozen = fresh().map((row) => ({ ...row, price_grid_generated_at: '2026-11-10T23:35:00Z' }));
check('fresh at pricing but served 10 min later: NO highlight', api.liveRailSummary(frozen, chip, response, NOW).hasFreshEdge, false);
check('...and its age cell shows the age NOW, in orange', /is-stale"[^>]*title="Quote 12s old when the board priced it; ≈10m now">10m</.test(api.renderLiveRailLines(api.liveRailSummary(frozen, chip, response, NOW))), true);

// A pregame model edge on a live row (no live join) is never a live edge.
const pregameEdge = fresh().map((row) => ({ ...row, live_aware: undefined, live_model_probability: undefined }));
check('model_edge_pct without live_aware or a live sim probability: NO highlight', api.liveRailSummary(pregameEdge, chip, response, NOW).hasFreshEdge, false);
const liveProbOnly = fresh().map((row) => ({ ...row, live_aware: undefined, model_edge_pct: undefined }));
check('a live sim probability on its own is enough: the comparison is information, priced or not', api.liveRailSummary(liveProbOnly, chip, response, NOW).hasFreshEdge, true);
// Below the vig.
const small = fresh().map((row) => {
  const out = row.model_edge_pct ? { ...row, model_edge_pct: Math.sign(row.model_edge_pct) * 2.0 } : { ...row };
  const fair = (row.quote || {}).fair_probability;
  if (typeof row.live_model_probability === 'number' && typeof fair === 'number') out.live_model_probability = fair + 0.02;
  return out;
});
check('a 2-point edge is under the 3-point minimum: NO highlight', api.liveRailSummary(small, chip, response, NOW).hasFreshEdge, false);
// Unknown age is never fresh.
const noAge = fresh().map((row) => ({ ...row, book_age_seconds: null, quote: { ...row.quote, book_age_seconds: undefined } }));
const noAgeSummary = api.liveRailSummary(noAge, chip, response, NOW);
check('no quote age: NO highlight', noAgeSummary.hasFreshEdge, false);
check('no quote age: AGE reads ?', /Total 145\.9 147\.5 \?/.test(text(api.renderLiveRailLines(noAgeSummary))), true);
// A shortlist row (no own grid stamp) is aged from the page's build time.
const shortlistRow = { ...fresh()[2], price_grid_generated_at: undefined };
check('no row stamp: age now = priced age + time since the page build', api.liveQuoteAgeNowSeconds(shortlistRow, response, NOW), 72);

// ---------------------------------------------------------------- spreads with no live number stay blank (NFL / NHL decisions)
const nflChip = { ...chip, sport: 'nfl' };
const noLiveSpread = fresh().map((row) => (row.market === 'spreads' ? { ...row, live_model_probability: undefined } : row));
check('spread with no live number upstream: OURS is blank, not the chip margin',
  /Sprd – FLA −8\.5/.test(text(api.renderLiveRailLines(api.liveRailSummary(noLiveSpread, nflChip, response, NOW)))), true);

// ---------------------------------------------------------------- no chip block: fall back to the row's own live total
const noBlock = { ...chip, intervals: { source: 'pregame_pace', final: { total: 150.0 } } };
check('pace block is not a re-sim: totals OURS comes from the live row',
  /Total 145\.9 149/.test(text(api.renderLiveRailLines(api.liveRailSummary(fresh(), noBlock, response, NOW)))), true);
check('pace block: no margin, so the spread shows the cover probability',
  /Sprd 68% cover FLA −8\.5/.test(text(api.renderLiveRailLines(api.liveRailSummary(fresh(), noBlock, response, NOW)))), true);

// ---------------------------------------------------------------- a chip whose home/away disagree with the book
const flipped = {
  ...chip, away: { abbr: 'FSU', key: 'florida state' }, home: { abbr: 'FLA', key: 'florida' },
  intervals: { source: 'live_resim', final: { total: 145.9, home_margin: 10.2 } },
};
check('flipped chip: team and margin follow the canonical keys',
  /Sprd FLA −10\.2 FLA −8\.5/.test(text(api.renderLiveRailLines(api.liveRailSummary(fresh(), flipped, response, NOW)))), true);

// ---------------------------------------------------------------- no live rows: nothing renders
check('a live game with no live rows renders no line', api.renderLiveRailLines(api.liveRailSummary([], chip, response, NOW)), '');

// ---------------------------------------------------------------- todo #803: one line per market, the card's units
// GT @ CLE, the served board 2026-11-14 19:16Z (full-game totals; our live total 34.508). The table used to read the
// line priced closest to even at any age while the callout named the biggest fresh gap: two different lines.
const gtCle = [
  totals(37.5, 'over', 0.5, { book_age_seconds: 108.5, live_model_probability: 0.4118, live_total: 34.508 }),
  totals(39.5, 'over', 0.511, { book_age_seconds: 305.5, live_model_probability: 0.4118, live_total: 34.508 }),
  totals(37.5, 'under', 0.5, { book_age_seconds: 305.5, live_model_probability: 0.5881, live_total: 34.508 }),
  totals(38.5, 'under', 0.499, { book_age_seconds: 64.5, live_model_probability: 0.5881, live_total: 34.508 }),
  totals(39.5, 'under', 0.488, { book_age_seconds: 351.5, live_model_probability: 0.5881, live_total: 34.508 }),
].map((row) => ({ ...row, quote: { ...row.quote, book_age_seconds: row.book_age_seconds } }));
const ncaafChip = { ...chip, sport: 'ncaaf', intervals: { source: 'live_resim', final: { total: 34.5, home_margin: -9.9 } } };
const gtSummary = api.liveRailSummary(gtCle, ncaafChip, response, NOW);
const gtTotal = gtSummary.markets.find((m) => m.key === 'totals');
check('GT @ CLE: the callout is the 64 s under 38.5 (the 305 s under 37.5 is not fresh)', gtTotal.edge && gtTotal.edge.side, 'u38.5');
check('GT @ CLE: the table row shows that same line', gtTotal.book, '38.5');
check('GT @ CLE: and its age', gtTotal.pricedAge, 64.5);
check('GT @ CLE: the callout reads off the cells above it',
  /≠ Total u38\.5: ours 34\.5 · sim 59% vs book 50%/.test(text(api.renderLiveRailLines(gtSummary))), true);

// With no callout, the table's line comes from the FRESH quotes: an old quote keeps the fair it had when it was the
// main line (the 41.5 that had stood 13 min while the books were at 38.5).
const oldMain = [
  totals(41.5, 'over', 0.5, { book_age_seconds: 780 }),
  totals(38.5, 'over', 0.52, { book_age_seconds: 30 }),
  totals(37.5, 'over', 0.56, { book_age_seconds: 30 }),
];
check('main line: a fresh quote beats an old one priced closer to even', api.liveRailMainRow(oldMain, 'totals').line, 38.5);
check('main line: with no fresh quote, the closest to even of what there is', api.liveRailMainRow(oldMain.map((r) => ({ ...r, book_age_seconds: 400, quote: { ...r.quote, book_age_seconds: 400 } })), 'totals').line, 41.5);

// Every flagged market: the callout's line is the table row's line.
const sameLine = (summary) => summary.markets.filter((m) => m.edge).every((m) => (m.key === 'totals'
  ? m.edge.side.slice(1) === m.book
  : m.key === 'spreads' ? m.edge.side === m.book : m.book.startsWith(m.edge.side)));
check('same line, every flagged market (fixture)', sameLine(live) && live.markets.some((m) => m.edge), true);
check('same line, every flagged market (GT @ CLE)', sameLine(gtSummary), true);

// A spread callout says our margin for the line's team; a moneyline callout says the probabilities only.
const spreadOut = text(api.renderLiveRailLines(live));
check('spread callout: our margin for the line\'s team, then sim vs book', /≠ Spread FLA −8\.5: ours FLA −10\.2 · sim 68% vs book 50%/.test(spreadOut), true);
const mlRows = [{ ...base, market: 'h2h', side: 'away', team: 'Florida Gators', odds: -383, live_model_probability: 0.8387,
  book_age_seconds: 13, quote: { fair_probability: 0.779, book_age_seconds: 13 } }];
const mlOut = text(api.renderLiveRailLines(api.liveRailSummary(mlRows, chip, response, NOW)));
check('moneyline callout: sim vs book, no OURS repeat', /≠ Moneyline FLA: sim 84% vs book 78%/.test(mlOut), true);

// The gap is against the book's NO-VIG fair only: a row with just a price never flags off its vig-inclusive odds.
const noFair = [{ ...base, market: 'totals', line: 150.5, side: 'over', odds: -110, live_model_probability: 0.6, book_age_seconds: 10, quote: { book_age_seconds: 10 } }];
check('no no-vig fair on the row: no callout from the price\'s own (vig) probability', api.liveRailSummary(noFair, chip, response, NOW).hasFreshEdge, false);

// ---------------------------------------------------------------- a flagged total's OURS is its own row's (rail monitor 11-25 R20)
// Liberty @ Princeton o134.5, 11-25 22:22Z: the flagged row's p 0.59 came from its own live total 137.74, while the
// chip's PROJ box carried the NEXT re-sim (134.3, 2.5 s newer). OURS read 134.3 beside an OVER 134.5 flag: the box
// and the probability on opposite sides of the line, from two ticks of one re-sim (user 2026-11-26 "Yes, fix it here").
const r20Chip = { ...chip, intervals: { source: 'live_resim', final: { total: 134.3, home_margin: -1.0 } } };
const r20 = (extra = {}) => [
  totals(134.5, 'over', 0.5, { live_total: 137.74, live_model_probability: 0.59, book_age_seconds: 37.5, ...extra }),
  totals(134.5, 'under', 0.5, { live_total: 137.74, live_model_probability: 0.41, book_age_seconds: 37.5, ...extra }),
].map((row) => ({ ...row, quote: { ...row.quote, book_age_seconds: row.book_age_seconds } }));
const r20Total = api.liveRailSummary(r20(), r20Chip, response, NOW).markets.find((m) => m.key === 'totals');
check('R20: the over 134.5 is flagged', r20Total.edge && r20Total.edge.side, 'o134.5');
check('R20: OURS is the flagged row\'s own live total, not the PROJ box', r20Total.ours, '137.7');
check('R20: the callout reads off it', /≠ Total o134\.5: ours 137\.7 · sim 59% vs book 50%/.test(text(api.renderLiveRailLines(
  api.liveRailSummary(r20(), r20Chip, response, NOW)))), true);
check('R20: the tooltip names the PROJ box\'s other tick', r20Total.oursTip,
  'Live total 137.7: the re-sim this line\'s probability came from. The PROJ box shows 134.3, from another re-sim tick');
check('R20: the OURS cell carries that tooltip', /game-mini-card__live-ours" title="Live total 137\.7: [^"]*PROJ box shows 134\.3/.test(
  api.renderLiveRailLines(api.liveRailSummary(r20(), r20Chip, response, NOW))), true);
// off != on: the same rows UNFLAGGED (a 200 s quote) keep the PROJ box, so the flagged branch is what moved OURS.
const r20Stale = api.liveRailSummary(r20({ book_age_seconds: 200 }), r20Chip, response, NOW).markets.find((m) => m.key === 'totals');
check('R20 unflagged (200 s quote): no flag', r20Stale.edge, null);
check('R20 unflagged: OURS stays the PROJ box', `${r20Stale.ours}|${r20Stale.oursTip}`, '134.3|null');
check('R20: flagged and unflagged OURS differ (the branch is reached)', r20Total.ours !== r20Stale.ours, true);
// When the box and the row agree to the shown decimal there is nothing to explain: no tooltip.
const r20Same = api.liveRailSummary(r20({ live_total: 134.32 }), r20Chip, response, NOW).markets.find((m) => m.key === 'totals');
check('flagged, own = box to one decimal: OURS 134.3 and no tooltip', `${r20Same.ours}|${r20Same.oursTip}`, '134.3|null');
// No re-sim box on the chip: the flagged row's own number, as before, with no tooltip.
const r20NoBox = api.liveRailSummary(r20(), { ...chip, intervals: null }, response, NOW).markets.find((m) => m.key === 'totals');
check('flagged, no PROJ box: OURS is the row\'s own, no tooltip', `${r20NoBox.ours}|${r20NoBox.oursTip}`, '137.7|null');
// A flagged row with no live total of its own falls back to the box, as before.
const r20NoOwn = api.liveRailSummary(r20({ live_total: undefined }), r20Chip, response, NOW).markets.find((m) => m.key === 'totals');
check('flagged, no own live total: OURS falls back to the PROJ box', `${r20NoOwn.ours}|${r20NoOwn.oursTip}`, '134.3|null');
// Full game only: a FLAGGED interval keeps the PROJ box's period (the 2026-11-11 INTERVALS decision).
const r20H1 = { ...fresh()[8], live_total: 60.1 };
const r20H1Box = withBox([{ key: 'h1', label: '1H', away: 30, home: 32.4, state: 'in_progress' }]);
const r20H1Out = api.liveRailSummary([r20H1], r20H1Box, response, NOW).markets.find((m) => m.segment === 'h1');
check('a flagged 1H total keeps the box\'s 1H (62.4), not its own 60.1', `${Boolean(r20H1Out.edge)}|${r20H1Out.ours}|${r20H1Out.oursTip}`, 'true|62.4|null');

// ---------------------------------------------------------------- todo #803: the age NOW, counting between refreshes
const liveHtml = api.renderLiveRailLines(live);
check('the callout says how old its quote is now', /≠ Total u149: ours 145\.9 · sim 66% vs book 56% · 32s old/.test(text(liveHtml)), true);
check('a callout on a quote still inside 120 s is not faded', /class="game-mini-card__live-edge(?: game-mini-card__live-edge--\w+)?" data-rail-age-priced="12"[^>]* title=/.test(liveHtml), true);
// Priced on a 100 s quote, served 40 s later: 140 s old now. Still called out (the rule tests the age at pricing
// and the 300 s stale line), but faded.
const agedRows = fresh().map((row) => (row.line === 149.0 && row.side === 'under'
  ? { ...row, book_age_seconds: 100, quote: { ...row.quote, book_age_seconds: 100 }, price_grid_generated_at: '2026-11-10T23:44:20Z' } : row));
const agedHtml = api.renderLiveRailLines(api.liveRailSummary(agedRows, chip, response, NOW));
check('aged callout: still shown', /≠ Total u149/.test(text(agedHtml)), true);
check('aged callout: faded, with its age now', /class="game-mini-card__live-edge(?: game-mini-card__live-edge--\w+)?"[^>]*style="opacity:0\.55"[^>]*>≠ Total u149[^<]*<span class="game-mini-card__live-edge-age">2m old<\/span>/.test(agedHtml), true);

// The ticker: a fake DOM of one age cell and one callout, rendered at NOW, ticked 60 s later.
function fakeEl(cls, attrs, text0, child) {
  const classes = new Set(cls.split(' '));
  return {
    textContent: text0, style: { opacity: '' }, attrs,
    classList: { contains: (c) => classes.has(c), toggle: (c, on) => { if (on) classes.add(c); else classes.delete(c); }, has: (c) => classes.has(c) },
    getAttribute: (k) => attrs[k], querySelector: () => child || null,
  };
}
const builtMs = String(Date.parse(BUILT));
const ageCell = fakeEl('game-mini-card__live-age is-fresh', { 'data-rail-age-priced': '12', 'data-rail-built-at': builtMs }, '32s');
const edgeAge = { textContent: '32s old' };
const callout = fakeEl('game-mini-card__live-edge', { 'data-rail-age-priced': '12', 'data-rail-built-at': builtMs }, '', edgeAge);
const root = { querySelectorAll: () => [ageCell, callout] };
check('the ticker updates both elements', api.tickLiveRailAges(root, NOW + 60000), 2);
check('...the age cell now reads 92 s (formatAge: 2m), still green', `${ageCell.textContent}|${ageCell.classList.has('is-fresh')}`, '2m|true');
check('...the callout\'s age follows', edgeAge.textContent, '2m old');
api.tickLiveRailAges(root, NOW + 120000);
check('a tick past 120 s (152 s): the age cell leaves green', `${ageCell.textContent}|${ageCell.classList.has('is-fresh')}|${ageCell.classList.has('is-stale')}`, '3m|false|false');
check('...and the callout fades', callout.style.opacity, '0.55');
api.tickLiveRailAges(root, NOW + 300000);
check('a tick past 300 s: orange', ageCell.classList.has('is-stale'), true);
check('the ticker runs every 5 s and fetches nothing', api.LIVE_RAIL_AGE_TICK_MS === 5000 && !/fetch\(/.test(block[0].split('function tickLiveRailAges')[1] || ''), true);
check('a row with no build time carries no tick attributes', /data-rail-built-at/.test(api.renderLiveRailLines(api.liveRailSummary(fresh().map((r) => ({ ...r, price_grid_generated_at: undefined })), chip, {}, NOW))), false);

// ---------------------------------------------------------------- todo #803: the rail's own 15 s refresh
const OLDER = '2026-11-10T23:44:00Z';
const NEWER = '2026-11-10T23:44:50Z';
const boardRows = () => [
  { ...totals(149.0, 'over', 0.44), sport: 'ncaab', event_id: 'ev1', price_grid_generated_at: OLDER },
  { ...totals(149.0, 'under', 0.56), sport: 'ncaab', event_id: 'ev1', price_grid_generated_at: OLDER },
  { ...base, market: 'spreads', side: 'home', line: 8.5, odds: -110, sport: 'ncaab', event_id: 'ev1', price_grid_generated_at: OLDER,
    quote: { fair_probability: 0.5 } },
  { kind: 'prop', market: 'player_points', sport: 'ncaab', event_id: 'ev1', line: 18.5, player_name: 'X' },
];
// The book moved the total to 150.5: the fresh group for that identity carries only the new line.
const freshTotals = [
  { ...totals(150.5, 'over', 0.48), sport: 'ncaab', event_id: 'ev1', price_grid_generated_at: NEWER },
  { ...totals(150.5, 'under', 0.52), sport: 'ncaab', event_id: 'ev1', price_grid_generated_at: NEWER },
];
const freshNewGame = [{ ...totals(130.5, 'over', 0.5), sport: 'ncaab', event_id: 'ev9', price_grid_generated_at: NEWER }];
check('the rail polls every 15 s', api.LIVE_RAIL_FAST_POLL_MS, 15000);
check('identity is game, market, segment, player -- not line or side (the server merge\'s)',
  api.liveRailIdentity(freshTotals[0]) === api.liveRailIdentity(boardRows()[1]), true);
const merged = api.mergeLiveRailFresh(boardRows(), { rows: [...freshTotals, ...freshNewGame] });
const mergedTotals = merged.filter((r) => r.market === 'totals');
check('a moved line replaces the identity\'s whole group: only 150.5 remains', JSON.stringify(mergedTotals.map((r) => `${r.side}${r.line}`).sort()), '["over150.5","under150.5"]');
check('an identity the fresh poll does not carry is kept (the spread)', merged.some((r) => r.market === 'spreads' && r.line === 8.5), true);
check('a non-rail row is never touched (the prop)', merged.some((r) => r.kind === 'prop'), true);
check('an identity the board does not show is not added (waits for the whole-board poll)', merged.some((r) => r.event_id === 'ev9'), false);
const staleFresh = freshTotals.map((r) => ({ ...r, price_grid_generated_at: '2026-11-10T23:43:00Z' }));
check('older fresh rows never overwrite newer board rows', JSON.stringify(api.mergeLiveRailFresh(boardRows(), { rows: staleFresh })
  .filter((r) => r.market === 'totals').map((r) => r.line)), '[149,149]');
const unchanged = boardRows();
check('no fresh rows: the board\'s own list, untouched', api.mergeLiveRailFresh(unchanged, null) === unchanged
  && api.mergeLiveRailFresh(unchanged, { rows: [] }) === unchanged, true);
// Through the summary: the rail reads the fresh line.
const railFresh = api.liveRailSummary(api.mergeLiveRailFresh(boardRows().filter((r) => r.kind !== 'prop'), { rows: freshTotals }), null, response, NOW);
check('the rail\'s total row reads the fresh line', railFresh.markets.find((m) => m.key === 'totals').book, '150.5');

// The page wiring (source checks): renderGameCards merges, the poller is the shared one, the off switch stops it,
// and the strip keeps its scroll.
// `railItems`: the board's rows plus a carried game's own live rows (withCarriedRailRows, 2026-11-28).
check('renderGameCards builds the rail rows through the merge', /for \(const item of mergeLiveRailFresh\((?:items|railItems), liveRailFresh\)\)/.test(html), true);
check('renderGameCards records whether the rail shows a live game', /liveRailHasLive = liveSummaries\.size > 0;/.test(html), true);
const loader = html.match(/ {2}async function loadLiveRail\(\)[\s\S]*?\n {2}}\n/);
check('loadLiveRail exists', Boolean(loader), true);
const ld = loader ? loader[0] : '';
check('it polls only while the rail shows a live game', /if \(!liveRailHasLive\) return;/.test(ld), true);
check('it reads the light endpoint, uncached', /fetch\("\/api\/board\/live-rail", \{ cache: "no-store" \}\)/.test(ld), true);
check('the server\'s off switch stops it for good', /body\.enabled === false[\s\S]*liveRailPoller\.stop\(\)/.test(ld), true);
// From 2026-11-28 the carried game's own read must be unchanged too (`carriedSame`).
check('nothing new (same newest overlay): no re-render', /previous\.newest === liveRailFresh\.newest(?: && carriedSame)?(?: && !cellsArrived)?\) return;/.test(ld), true);
check('the re-render keeps the strip\'s horizontal scroll', /scrollLeft = strip \? strip\.scrollLeft : 0[\s\S]*after\.scrollLeft = scrollLeft/.test(ld), true);
check('the poller is the shared one, paused when hidden and idle, its own interval',
  /SyndicatePolling\.start\(\{\s*intervalMs: LIVE_RAIL_FAST_POLL_MS,\s*onTick: loadLiveRail,\s*skipWhenHidden: true,[\s\S]*idleTimeoutMs: 15 \* 60 \* 1000,/.test(html), true);

// ---------------------------------------------------------------- wiring in renderGameCards
const render = html.match(/ {2}function renderGameCards\(items\)[\s\S]*?\n {2}}\n/);
check('renderGameCards exists', Boolean(render), true);
const r = render ? render[0] : '';
check('it builds one summary per live game', /liveRailSummary\(liveRowsByGame\.get\(game\.key\) \|\| \[\], chip, lastResponseForActions, nowMs\)/.test(r), true);
check('rows are keyed through the #165 merge map', /gameKeyMergeMap\.get\(raw\) \|\| raw/.test(r), true);
check('a live chip card renders the live lines', /\$\{isLive \? renderLiveRailLines\(liveSummary\) : ""\}/.test(r), true);
check('a chip-less live card renders them too', /\$\{game\.hasLive \? renderLiveRailLines\(liveSummary\) : ""\}/.test(r), true);
check('the card highlight is the fresh-edge flag, coloured by its tier', /const liveEdgeClass = liveRailCardTierClass\(liveSummary\);/.test(r)
  && (r.match(/\$\{liveEdgeClass\}/g) || []).length === 2, true);
check('the rail is filtered by the live-edge filter (and the rail sport, #806)', /const edgeMatch = \(game\) => liveOnlyMatch\(game\) && liveEdgeFilterMatches\(liveSummaries\.get\(game\.key\), liveFilter\);/.test(r)
  && /games\.filter\(\(game\) => game\.key === state\.game \|\| \(railSportMatches\(game, railSport\) && edgeMatch\(game\)( && colorMatch\(game\))?\)\)/.test(r), true);
check('the filter tabs are rendered', /data-live-edge-filter=/.test(r), true);
check('the empty note speaks of a fresh line, not an edge', r.includes('No live game has our model off a fresh ${liveFilter === "any" ? "" :'), true);
check('the card badge comes from the tier helper, never EDGE', /const edgeBadge = liveRailEdgeBadge\(liveSummary\);/.test(r) && !/>▲ EDGE</.test(r), true);
check('the legacy badge still reads MODEL ≠ LINE', /MODEL ≠ LINE<\/span>/.test(api.liveRailEdgeBadge({ hasFreshEdge: true, tier: 'legacy' })), true);

// ---------------------------------------------------------------- RAIL TIERS (user Amyn 2026-12-04: red no bet, yellow borderline, green bet; no colour on NBA)
const T = api.liveRailEdgeTier;
check('tier: every NBA line has no colour', [T('nba', 'totals', 'full', { market: 'totals' }, 20), T('nba', 'spreads', 'full', { market: 'spreads' }, 15), T('nba', 'h2h', 'q1', { market: 'h2h' }, 5)].every((t) => t === 'none'), true);
check('tier: an alt line is red', T('ncaab', 'totals', 'full', { market: 'totals_alt' }, 20), 'red');
check('tier: an interval is red', T('ncaab', 'totals', 'h1', { market: 'totals' }, 20), 'red');
check('tier: no line is green until a cell passes a forward grade', ['ncaab', 'ncaaf', 'nhl', 'wncaab'].some((sp) => T(sp, 'totals', 'full', { market: 'totals' }, 30) === 'green'), false);
check('tier: NCAAB full total at 8+ is yellow', [T('ncaab', 'totals', 'full', { market: 'totals' }, 10.3), T('ncaab', 'totals', 'full', { market: 'totals' }, 25)].join('|'), 'yellow|yellow');
check('tier: NCAAB full total under 8 is red', T('ncaab', 'totals', 'full', { market: 'totals' }, 5), 'red');
check('tier: NCAAF full total at 12+ is yellow', T('ncaaf', 'totals', 'full', { market: 'totals' }, 14), 'yellow');
check('tier: NHL full total is yellow', T('nhl', 'totals', 'full', { market: 'totals' }, 4), 'yellow');
check('tier: WNCAAB full total is yellow', T('wncaab', 'totals', 'full', { market: 'totals' }, 4), 'yellow');
check('tier: college full spread at 12+ is yellow', ['ncaab', 'wncaab', 'ncaaf'].every((s) => T(s, 'spreads', 'full', { market: 'spreads' }, 13) === 'yellow'), true);
check('tier: college full spread under 12 is red', T('ncaab', 'spreads', 'full', { market: 'spreads' }, 11.9), 'red');
check('tier: a moneyline is red', T('ncaab', 'h2h', 'full', { market: 'h2h' }, 15), 'red');
check('card class: green keeps the green outline', api.liveRailCardTierClass({ hasFreshEdge: true, tier: 'green' }), ' game-mini-card--live-edge');
check('card class: yellow / red get their own outline', [api.liveRailCardTierClass({ hasFreshEdge: true, tier: 'yellow' }), api.liveRailCardTierClass({ hasFreshEdge: true, tier: 'red' })].join('|'), ' game-mini-card--tier-yellow| game-mini-card--tier-red');
check('card class: NBA (none) has no outline', api.liveRailCardTierClass({ hasFreshEdge: true, tier: 'none' }), '');
check('badge text by tier', ['green', 'yellow', 'red'].map((t) => text(api.liveRailEdgeBadge({ hasFreshEdge: true, tier: t }))).join('|'), 'SIM EDGE|BORDERLINE|NO BET');
check('a price-edge green says PRICE EDGE, in its own colour', text(api.liveRailEdgeBadge({ hasFreshEdge: true, tier: 'green', basis: 'price' })) === 'PRICE EDGE'
  && api.liveRailCardTierClass({ hasFreshEdge: true, tier: 'green', basis: 'price' }) === ' game-mini-card--tier-green-price', true);

// ---------------------------------------------------------------- GREEN BY GRADED GROUP (switch off in this harness: RAIL_EDGE_REASONS_ON undefined)
const G = api.liveRailCellGrade;
check('grade: sim beats the market -> green (sim)', JSON.stringify(G({ sim: { verdict: 'beats_market' } })), '{"tier":"green","basis":"sim"}');
check('grade: price edge holds with its range above 0 -> green (price)', JSON.stringify(G({ sim: { verdict: 'parity' }, price: { verdict: 'edge_holds', realised_roi: 0.115, roi_ci95: [0.032, 0.186] } })), '{"tier":"green","basis":"price"}');
check('grade: sim parity -> yellow', G({ sim: { verdict: 'parity' } }).tier, 'yellow');
check('grade: positive but unproven price -> yellow (price)', JSON.stringify(G({ sim: { verdict: 'loses_to_market' }, price: { verdict: 'unproven', realised_roi: 0.05, roi_ci95: [-0.02, 0.1] } })), '{"tier":"yellow","basis":"price"}');
check('grade: sim worse and price negative -> red', G({ sim: { verdict: 'loses_to_market' }, price: { verdict: 'unproven', realised_roi: -0.01 } }).tier, 'red');
check('grade: no grade at all -> red', G(null).tier, 'red');
api.setLiveRailCells({ ok: true, generated_at: '2026-12-03T11:30:01Z', window_dates: { from: '2026-11-05', to: '2026-12-02' }, cells: {} });
const why = api.liveRailCellReason({ price: { verdict: 'edge_holds', realised_roi: 0.11517, roi_ci95: [0.03178, 0.18613], games: 313 } }, { tier: 'green', basis: 'price' }, 'WNCAAB live full-game total');
check('the price reason is plain English: cents per dollar, games, dates, a price edge not the model, how sure',
  why.split(' Details: ')[0], 'WNCAAB live full-game total: A bet at the best book\'s price made about 12 cents per dollar (anywhere from 3 to 19 cents) over 313 finished games (11-05 to 12-02). That is the book\'s price being generous, not our model\'s opinion, so shop for the best price. We are fairly sure that is real, not luck.');
check('the price reason keeps the exact numbers under Details', why.split(' Details: ')[1], 'WNCAAB live full-game total: +11.5% at the shown price [+3%, +19%], 313 games, 11-05..12-02, graded 12-03 11:30Z -- a price edge (best book vs fair), not the sim\'s lean');
check('the sim reason keeps the Brier against the market under Details', /Details: X: sim beats the market \(Brier −0\.004\), 120 games, 11-05\.\.12-02/.test(api.liveRailCellReason({ sim: { verdict: 'beats_market', brier_diff: -0.0041, games: 120 } }, { tier: 'green', basis: 'sim' }, 'X')), true);
api.setLiveRailCells(null);
const nbaChip = { ...chip, sport: 'nba' };
const nbaSummary = api.liveRailSummary(fresh(), nbaChip, response, NOW);
check('an NBA card still lists its flagged line, uncoloured', nbaSummary.hasFreshEdge && nbaSummary.tier === 'none' && /game-mini-card__live-edge--none/.test(api.renderLiveRailLines(nbaSummary)), true);
const ncaabSummary = api.liveRailSummary(fresh(), chip, response, NOW);
check('the card takes its best line tier (NCAAB u149 at a 10-point gap: yellow)', ncaabSummary.tier, 'yellow');
check('the first filter tab is "Model ≠ line"', /\{ value: "any", label: "Model ≠ line" \}/.test(block[0]), true);
check('the filter is in the URL', /url\.searchParams\.set\("live_edge", state\.liveEdge\)/.test(html), true);
check('the filter is NOT a board-row default (rail-only view)', /FILTER_DEFAULTS = \{[^}]*liveEdge/.test(html), false);

// ---------------------------------------------------------------- CERTIFIED SIM-EDGE RULE (accuracy thread 2026-12-04): NCAAB live full totals
const on = new Function('escapeHtml', 'trimClubAffixes', `
  const RAIL_EDGE_REASONS_ON = true;
  const LIVE_PRICE_STALE_AFTER_SECONDS = ${Number(staleSrc[1])};
  ${formatAgeSrc[0]}
  ${buildSrc[0]}
  ${block[0]}
  return { liveRailSummary, renderLiveRailLines, setLiveRailCells, liveRailEdgeBadge, railColorKey, railColorOf, railColorMatches, toggleRailColor, railColorFilter, setRailPregameOn, setRailPregameCells, railPregameGrade, renderPregameGrades, setLiveRailBookOff, setLiveRailEdgeCap, setLiveRailEdgeK, setLiveRailB1Green, setLiveRailS2Green };
`)(escapeHtml, trimClubAffixes);
on.setLiveRailCells({ ok: true, generated_at: '2026-12-03T11:30:01Z', window_dates: {}, cells: { 'ncaab|totals|full': { sim: { verdict: 'parity', brier_diff: 0.006, games: 876 } } } });
const simRow = (build, model, extra = {}) => ({ ...base, event_id: 'e1', market: 'totals', line: 149.0, side: 'under', odds: -110, live_model_probability: model,
  book_age_seconds: 12, price_grid_generated_at: build, quote: { fair_probability: 0.5, books_quoting: 6, book_age_seconds: 12 }, ...extra });
const h1 = { ...chip, linescore: { away: [30], home: [28] } };
const h2 = { ...chip, linescore: { away: [30, 10], home: [28, 12] } };
const s1 = on.liveRailSummary([simRow(BUILT, 0.62)], h1, response, NOW);
check('sim rule: first sighting of a 12-point NCAAB full-total gap is SIM EDGE green', `${s1.tier}|${s1.basis}`, 'green|sim');
check('sim rule: the card explains the record in plain English', /SIM EDGE: Act quickly: the book catches up within about 2 minutes\. Our model puts the chance 12 percentage points above what the book's price implies, on a price 12 seconds old\. Our win chances were closer to what really happened than the books' own chances were over 406 finished games \(11-05 to 12-02\)\. That is about accuracy, not wins: the error score was 0\.033 lower \(smaller is better\)\. We are fairly sure that is real, not luck\. The books move toward our number within about 2 minutes, so check that the price is still there before you bet\./.test(text(on.renderLiveRailLines(s1))), true);
check('sim rule: the exact record sits behind a details toggle', /<details class="game-mini-card__live-details"><summary>details<\/summary>12 points off a 12s quote\. NCAAB live totals, 10\+ points, quote 30 s or less, first sighting: sim beats market since 11-19 on 281 games/.test(on.renderLiveRailLines(s1)), true);
check('sim rule: a Brier record never claims wins', /won about/.test(text(on.renderLiveRailLines(s1))), false);
const later = '2026-11-10T23:44:50Z';
const LATER_NOW = Date.parse('2026-11-10T23:45:10Z');
const s2 = on.liveRailSummary([simRow(later, 0.62)], h1, response, LATER_NOW);
check('sim rule: a later sighting in the first half falls back to the group grade (yellow)', s2.tier, 'yellow');
const s3 = on.liveRailSummary([simRow(later, 0.62)], h2, response, LATER_NOW);
check('sim rule: a later sighting in the second half is green', `${s3.tier}|${s3.basis}`, 'green|sim');
const s4 = on.liveRailSummary([simRow(BUILT, 0.58, { event_id: 'e2' })], h1, response, NOW);
check('sim rule: under 10 points it does not fire', s4.tier, 'yellow');
const s5 = on.liveRailSummary([simRow(BUILT, 0.62, { event_id: 'e3', market: 'totals_alt' })], h1, response, NOW);
check('sim rule: an alt line does not fire', s5.tier === 'green', false);
on.setLiveRailCells({ ok: true, revoked_rules: ['G1_ncaab_totals_repeat'], cells: {} });
const s6 = on.liveRailSummary([simRow(later, 0.62)], h2, response, LATER_NOW);
check('sim rule: a revoked rule never fires', s6.tier === 'green', false);
const s7 = on.liveRailSummary([simRow(later, 0.62, { sport: 'nba' })], { ...h2, sport: 'nba' }, response, LATER_NOW);
check('sim rule: never on NBA', s7.tier, 'none');
on.setLiveRailCells({ ok: true, generated_at: '2026-12-03T11:30:01Z', window_dates: {}, cells: {} });
const g3Chip = (token, quarters) => ({ ...chip, sport: 'nba', status_token: token, linescore: { away: Array(quarters).fill(25), home: Array(quarters).fill(25) } });
const g3Spread = (build, ev, extra = {}) => simRow(build, 0.65, { event_id: ev, sport: 'nba', market: 'spreads', line: -4.5, side: 'home', ...extra });
const nbaG3 = (ev, token, quarters) => { on.liveRailSummary([g3Spread(BUILT, ev)], g3Chip(token, quarters), response, NOW); return on.liveRailSummary([g3Spread(later, ev)], g3Chip(token, quarters), response, LATER_NOW); };
const g3ok = nbaG3('n1', 'Q3 6:10', 3);
check('PULLED 12-04 (flipped spread grade): a later NBA spread sighting in Q3 is NOT coloured', g3ok.tier, 'none');
check('PULLED: no NBA spread record on the card', /NBA live spreads, 10\+ points/.test(text(on.renderLiveRailLines(g3ok))), false);
check('PULLED: Q4 NBA spread is not coloured', nbaG3('n2', 'Q4 7:45', 4).tier, 'none');
check('G3: never in the last 5 minutes of Q4', nbaG3('n3', 'Q4 4:59', 4).tier, 'none');
check('G3: never in the last 5 minutes (sub-minute clock)', nbaG3('n4', 'Q4 45.3', 4).tier, 'none');
check('G3: never in overtime', nbaG3('n5', 'Q5 3:00', 5).tier, 'none');
check('G3: Q4 with no readable clock is treated as late', nbaG3('n6', 'Q4', 4).tier, 'none');
check('G3: never in Q1', nbaG3('n7', 'Q1 6:00', 1).tier, 'none');
const g3first = on.liveRailSummary([g3Spread(BUILT, 'n8')], g3Chip('Q3 6:10', 3), response, NOW);
check('G3: never on the first sighting', g3first.tier, 'none');
on.liveRailSummary([g3Spread(BUILT, 'n9')], g3Chip('Q3 6:10', 3), response, NOW);
const g3ext = on.liveRailSummary([g3Spread(later, 'n9', { live_model_probability: 0.95, quote: { fair_probability: 0.80, books_quoting: 6, book_age_seconds: 12 } })], g3Chip('Q3 6:10', 3), response, LATER_NOW);
check('G3: never past sim P 0.90', g3ext.tier, 'none');
on.liveRailSummary([g3Spread(BUILT, 'n10', { market: 'spreads_alt' })], g3Chip('Q3 6:10', 3), response, NOW);
check('G3: never on an NBA alt spread', on.liveRailSummary([g3Spread(later, 'n10', { market: 'spreads_alt' })], g3Chip('Q3 6:10', 3), response, LATER_NOW).tier, 'none');
on.setLiveRailS2Green(false); // the 12-04 G2 pull is pinned with the S2 green off; S2 has its own block below
const spreadRow = (build, extra = {}) => simRow(build, 0.65, { event_id: 'sp1', market: 'spreads', line: -4.5, side: 'home', ...extra });
const g2first = on.liveRailSummary([spreadRow(BUILT)], h2, response, NOW);
check('G2: an NCAAB spread on its FIRST sighting is not green (first sightings lose)', g2first.tier === 'green', false);
const g2later = on.liveRailSummary([spreadRow(later)], h2, response, LATER_NOW);
check('PULLED 12-04: a later NCAAB spread sighting in the second half is not sim-green', g2later.tier === 'green' && g2later.basis === 'sim', false);
const g2h1 = on.liveRailSummary([spreadRow(later, { event_id: 'sp2' }), ], h1, response, LATER_NOW);
check('G2: never in the first half', g2h1.tier === 'green', false);
on.liveRailSummary([spreadRow(BUILT, { event_id: 'sp3' })], h2, response, NOW); // first sighting
const g2ext = on.liveRailSummary([spreadRow(later, { event_id: 'sp3', live_model_probability: 0.95, quote: { fair_probability: 0.80, books_quoting: 6, book_age_seconds: 12 } })], h2, response, LATER_NOW);
check('G2: a spread whose sim P is past 0.90 is never green (the extremes lose)', g2ext.tier === 'green', false);
on.liveRailSummary([spreadRow(BUILT, { event_id: 'sp4' })], h2, response, NOW); // first sighting
const g2edge = on.liveRailSummary([spreadRow(later, { event_id: 'sp4', live_model_probability: 0.88, quote: { fair_probability: 0.74, books_quoting: 6, book_age_seconds: 12 } })], h2, response, LATER_NOW);
check('PULLED: a spread at sim P 0.88 is not sim-green', g2edge.tier === 'green' && g2edge.basis === 'sim', false);
check('G2: a spread card does not say act now (spreads hold)', /Act now/.test(text(on.renderLiveRailLines(g2later))), false);
const ten = on.liveRailSummary([simRow(BUILT, 0.6, { event_id: 'ten' })], h1, response, NOW);
check('G1: a gap of exactly 10 points (0.60 vs 0.50, a float 9.999...) is green', `${ten.tier}|${ten.basis}`, 'green|sim');
const q60 = on.liveRailSummary([simRow(BUILT, 0.62, { event_id: 'q60', book_age_seconds: 60, quote: { fair_probability: 0.5, books_quoting: 6, book_age_seconds: 60 } })], h1, response, NOW);
check('G1: a 31-120 s quote is yellow (probation), not green', `${q60.tier}|${q60.basis}`, 'yellow|sim');
const fb = on.liveRailSummary([simRow(BUILT, 0.62, { event_id: 'f1' })], { ...h1, sport: 'ncaaf' }, response, NOW);
check('G5: an NCAAF total at 10+ points on a fresh quote is green on any sighting', `${fb.tier}|${fb.basis}`, 'green|sim');
const ncaafSpread = on.liveRailSummary([spreadRow(later, { event_id: 'f2' })], { ...h2, sport: 'ncaaf' }, response, LATER_NOW);
check('NCAAF spreads are never sim-green', ncaafSpread.tier === 'green' && ncaafSpread.basis === 'sim', false);

const key = on.railColorKey();
check('colour key: five entries, in tier order', (key.match(/class="game-rail-key__item"/g) || []).length, 5);
check('colour key: names SIM EDGE, PRICE EDGE, BORDERLINE, NO BET, MODEL ≠ LINE', /SIM EDGE[\s\S]*PRICE EDGE[\s\S]*BORDERLINE[\s\S]*NO BET[\s\S]*MODEL ≠ LINE/.test(key), true);

// ---- colour filter (multiselect)
const g1card = on.liveRailSummary([simRow(BUILT, 0.62, { event_id: 'cf1' })], h1, response, NOW);
check('colour filter: a SIM EDGE card is "green"', on.railColorOf(g1card), 'green');
check('colour filter: a pregame card (no summary) is "none"', on.railColorOf(undefined), 'none');
check('colour filter: nothing picked shows every card', on.railColorMatches(undefined), true);
on.toggleRailColor('green'); on.toggleRailColor('yellow');
check('colour filter: green + yellow picked shows the green card', on.railColorMatches(g1card), true);
check('colour filter: green + yellow picked hides an uncoloured card', on.railColorMatches(undefined), false);
check('colour filter: tabs mark both picks active', (on.railColorFilter({ all: 3, green: 1, yellow: 1, none: 1 }).match(/is-active/g) || []).length, 2);
on.toggleRailColor('green');
check('colour filter: un-picking green leaves yellow only', on.railColorMatches(g1card), false);
on.toggleRailColor('all');
check('colour filter: "Any colour" clears the picks', on.railColorMatches(undefined), true);

// ---------------------------------------------------------------- LATE-GAME BOOK OFF (default off, 2026-12-07)
const oldTotal = (extra = {}) => totals(147.5, 'over', 0.5, { book_age_seconds: 600, quote: { fair_probability: 0.5, books_quoting: 3, book_age_seconds: 600 }, ...extra });
const nflQ4 = { ...chip, sport: 'nfl', status_token: 'Q4 3:12' };
const nflQ2 = { ...chip, sport: 'nfl', status_token: 'Q2 3:12' };
const offCell = (s) => /game-mini-card__live-book--off/.test(on.renderLiveRailLines(s));
check('book off: switched ON in the shipped page', /let LIVE_RAIL_BOOK_OFF_ON = true;/.test(html), true);
on.setLiveRailBookOff(false);
check('book off: switched off, a 10-min-old Q4 line still shows', offCell(on.liveRailSummary([oldTotal()], nflQ4, response, NOW)), false);
on.setLiveRailBookOff(true);
check('book off: on, a 10-min-old line in Q4 reads "off"', offCell(on.liveRailSummary([oldTotal()], nflQ4, response, NOW)), true);
check('book off: the old line stays in the tooltip', /Book off: its last line here \([^)]*147\.5[^)]*\) is/.test(on.renderLiveRailLines(on.liveRailSummary([oldTotal()], nflQ4, response, NOW))), true);
check('book off: the same line in Q2 still shows (not late)', offCell(on.liveRailSummary([oldTotal()], nflQ2, response, NOW)), false);
check('book off: a fresh Q4 line still shows', offCell(on.liveRailSummary([totals(147.5, 'over', 0.5)], nflQ4, response, NOW)), false);
check('book off: overtime counts as late', offCell(on.liveRailSummary([oldTotal()], { ...chip, sport: 'nba', status_token: 'OT 2:10' }, response, NOW)), true);
check('book off: NCAAB 2nd half is the last period', offCell(on.liveRailSummary([oldTotal()], { ...chip, sport: 'ncaab', status_token: '2nd 4:10' }, response, NOW)), true);
check('book off: a sport with no period rule (soccer) never reads off', offCell(on.liveRailSummary([oldTotal()], { ...chip, sport: 'soccer', status_token: "88'" }, response, NOW)), false);
on.setLiveRailBookOff(false);

// ---------------------------------------------------------------- SHOWN-EDGE CAP + HAIRCUT (default off, 2026-12-07)
check('edge cap: switched ON in the shipped page', /let LIVE_RAIL_EDGE_CAP_ON = true;/.test(html), true);
const capOff = text(on.renderLiveRailLines(on.liveRailSummary(fresh(), chip, response, NOW)));
check('edge cap: off, the callout is unchanged', /≠ Total u149: ours 145\.9 · sim 66% vs book 56%/.test(capOff), true);
on.setLiveRailEdgeCap(true, {});
const capOn = on.liveRailSummary(fresh(), chip, response, NOW);
check('edge cap: on, a 10-point gap under the cap reads the same', /sim 66% vs book 56%/.test(text(on.renderLiveRailLines(capOn))), true);
check('edge cap: the tiers still read the raw gap', (on.setLiveRailEdgeCap(false), on.liveRailSummary(fresh(), chip, response, NOW).tier) === capOn.tier, true);
on.setLiveRailEdgeCap(true, {});
const bigGap = { ...capOn, markets: capOn.markets.map((m) => (m.edge ? { ...m, edge: { ...m.edge, edge: 31, model: 0.87, shown: { gap: 20, capped: true, kept: 1 } } } : m)) };
const bigOut = on.renderLiveRailLines(bigGap);
check('edge cap: a gap over 20 points reads "20+" above the book', /sim 76%\+ vs book 56%/.test(text(bigOut)), true);
check('edge cap: the tooltip keeps the raw sim and says why', /capped at 20\+ points \(raw sim 87%\)/.test(bigOut), true);
on.setLiveRailEdgeCap(true, { 'ncaab|totals|full': 0.41 });
const cut = on.renderLiveRailLines(on.liveRailSummary(fresh(), chip, response, NOW));
check('edge cap: the cell k shrinks the shown sim toward the book (logit, k 0.41: 66% -> 60%)', /sim 60% vs book 56%/.test(text(cut)) && /graded k 0\.41/.test(cut), true);
check('edge cap: a k keyed to another cell does nothing here', (on.setLiveRailEdgeCap(true, { 'nba|totals|full': 0.5 }), /sim 66% vs book 56%/.test(text(on.renderLiveRailLines(on.liveRailSummary(fresh(), chip, response, NOW))))), true);
check('edge cap: the live k table loads from its route payload', on.setLiveRailEdgeK({ ok: true, cells: { 'ncaab|totals|full': 0.41 } }) && /sim 60% vs book 56%/.test(text(on.renderLiveRailLines(on.liveRailSummary(fresh(), chip, response, NOW)))), true);
check('edge cap: a not-ok k payload is ignored', on.setLiveRailEdgeK({ ok: false, cells: {} }), false);
on.setLiveRailEdgeK({ ok: true, cells: { 'ncaab|spreads|full': 0.31 } });
check('edge cap: a raw spread gap is shrunk by its cell k', /Shown as [0-9.]+ points, shrunk toward the book by this group's graded k 0\.31 \(raw sim 68%\)/.test(on.renderLiveRailLines(on.liveRailSummary(fresh(), chip, response, NOW))), true);
const calRow = fresh().map((r) => (r.market === 'spreads' && r.live_model_probability != null ? { ...r, live_model_probability_cal: r.live_model_probability > 0.5 ? 0.6 : 0.4, live_cal_k: 0.31 } : r));
check('edge cap: a row the join already calibrated is not shrunk twice', /Shown as 10\.0 points \(raw sim 68%\)/.test(on.renderLiveRailLines(on.liveRailSummary(calRow, chip, response, NOW))), true);
on.setLiveRailEdgeCap(false, {});

// ---------------------------------------------------------------- PREGAME GRADES (opt-in, 2026-12-06)
check('pregame grades: off by default, nothing rendered', on.renderPregameGrades('nfl'), '');
check('pregame grades: the colour key carries the opt-in box, unticked', /data-rail-pregame>/.test(on.railColorKey()), true);
on.setRailPregameOn(true);
check('pregame grades: on but no grades loaded yet -> nothing', on.renderPregameGrades('nfl'), '');
on.setRailPregameCells({ ok: true, generated_at: '2026-12-06T11:30:00Z', window_dates: { from: '2026-11-08', to: '2026-12-05' }, cells: {
  'nfl|h2h|full': { sim: { verdict: 'loses_to_market', brier_diff: 0.052608, ci95: [0.020657, 0.081384], games: 58 } },
  'nfl|spreads|full': { sim: { verdict: 'parity', brier_diff: 0.012373, ci95: [-0.019883, 0.050937], games: 43 } },
} });
const nflPre = on.renderPregameGrades('NFL');
check('pregame grades: NFL moneyline is red, "don\'t follow it"', /cell--red"[^>]*><b>ML<\/b> worse than the market: don(&#39;|&#x27;|')t follow it/.test(nflPre), true);
check('pregame grades: NFL spread is yellow (about even)', /cell--yellow"[^>]*><b>Spread<\/b> about as good as the market, no edge/.test(nflPre), true);
check('pregame grades: an ungraded market says so, uncoloured', /cell--none"[^>]*><b>Total<\/b> not graded/.test(nflPre), true);
check('pregame grades: the tooltip explains it in plain English and keeps the exact record', /Pregame ML: our win chances were less accurate than the books' own, over 58 finished games \(11-08 to 12-05\)\. Do not follow our number here\. Details: Pregame ML: sim worse than the market \(Brier \+0\.053\), 58 games, 11-08\.\.12-05/.test(nflPre), true);
check('pregame grades: a sim equal to the market reads "no own view"', on.railPregameGrade({ sim: { verdict: 'parity', brier_diff: 0, ci95: [0, 0] } }).text, 'no view of our own (it just copies the market)');
check('pregame grades: the box is ticked once on', /data-rail-pregame checked/.test(on.railColorKey()), true);
on.setRailPregameOn(false);
check('pregame grades: switched off again -> nothing', on.renderPregameGrades('nfl'), '');
check('pregame grades render only on pregame cards', /chip\.state === "pregame" \? renderPregameGrades\(/.test(html), true);
check('pregame grades load only while switched on', /if \(!railPregameOn \|\| Date\.now\(\) - railPregameCellsFetchedAt < 600000\) return;/.test(html), true);

// ---------------------------------------------------------------- B1 forward green (WNCAAB live totals, 12+ pts), DEFAULT OFF
const wChip = { ...h1, sport: 'wncaab' };
const b1Row = (build, model, id, extra = {}) => simRow(build, model, { event_id: id, ...extra });
on.setLiveRailB1Green(false);
const b1off = on.liveRailSummary([b1Row(BUILT, 0.64, 'w1')], wChip, response, NOW);
check('B1: off by default -> a 14-point WNCAAB total is yellow (probation), not green', b1off.tier, 'yellow');
on.setLiveRailB1Green(true);
const b1on = on.liveRailSummary([b1Row(BUILT, 0.64, 'w2')], wChip, response, NOW);
check('B1: on -> a first-sighting 14-point WNCAAB total on a fresh quote is green (sim)', `${b1on.tier}|${b1on.basis}`, 'green|sim');
check('B1: the card carries the pre-registered record, the one-window caveat and the fade', /\+9\.5 points \[\+1\.6, \+17\.1\] over 145 games.*ONE two-week window.*fades fast/.test(text(on.renderLiveRailLines(b1on))), true);
const b1ten = on.liveRailSummary([b1Row(BUILT, 0.61, 'w3')], wChip, response, NOW);
check('B1: on, but an 11-point gap is below the 12-point bar -> still yellow', b1ten.tier, 'yellow');
const b1stale = on.liveRailSummary([b1Row(BUILT, 0.64, 'w4', { book_age_seconds: 60, quote: { fair_probability: 0.5, books_quoting: 6, book_age_seconds: 60 } })], wChip, response, NOW);
check('B1: on, but a 60 s quote is not green', b1stale.tier === 'green', false);
on.liveRailSummary([b1Row(BUILT, 0.64, 'w5')], wChip, response, NOW);
const b1repeat = on.liveRailSummary([b1Row(later, 0.64, 'w5')], wChip, response, LATER_NOW);
check('B1: on, a later (non-first) sighting is not green', b1repeat.tier, 'yellow');
const ncaabUnder = on.liveRailSummary([b1Row(BUILT, 0.64, 'n1')], h1, response, NOW);
check('B1: never touches NCAAB (its own G1 rule decides)', `${ncaabUnder.tier}|${ncaabUnder.basis}`, 'green|sim');
on.setLiveRailB1Green(false);
check('B1: switched off again -> yellow', on.liveRailSummary([b1Row(BUILT, 0.64, 'w6')], wChip, response, NOW).tier, 'yellow');

// ---------------------------------------------------------------- S2 forward green (NCAAB live main spreads, 10+ pts), DEFAULT OFF
const s2Row = (build, id, extra = {}) => simRow(build, 0.65, { event_id: id, market: 'spreads', line: -4.5, side: 'home', ...extra });
const withScores = (hs, as, extra = {}) => ({ live_gameline: { state_home_score: hs, state_away_score: as, ...extra } });
const scoreChip = (hs, as) => ({ ...h1, home: { ...(h1.home || {}), score: hs }, away: { ...(h1.away || {}), score: as } });
on.setLiveRailS2Green(false);
const s2off = on.liveRailSummary([s2Row(BUILT, 's0')], h1, response, NOW);
check('S2: off by default -> an NCAAB first-sighting spread is not green', s2off.tier === 'green', false);
on.setLiveRailS2Green(true);
const s2on = on.liveRailSummary([s2Row(BUILT, 's1')], h1, response, NOW);
check('S2: on -> a first-sighting 15-point NCAAB main spread on a fresh quote is green (sim)', `${s2on.tier}|${s2on.basis}`, 'green|sim');
check('S2: the card carries the registered record, the one-window caveat, the under-10-s note and no "act now" (spreads hold)', /\+14\.4 points \[\+8\.9, \+19\.9\] over 175 games.*ONE two-week window.*under 10 s old showed almost no edge/.test(text(on.renderLiveRailLines(s2on))) && !/Act now/.test(text(on.renderLiveRailLines(s2on))), true);
check('S2: a 9-point gap is not green', on.liveRailSummary([simRow(BUILT, 0.59, { event_id: 's2', market: 'spreads', line: -4.5, side: 'home' })], h1, response, NOW).tier === 'green', false);
check('S2: a 60 s quote is not green', on.liveRailSummary([s2Row(BUILT, 's3', { book_age_seconds: 60, quote: { fair_probability: 0.5, books_quoting: 6, book_age_seconds: 60 } })], h1, response, NOW).tier === 'green', false);
on.liveRailSummary([s2Row(BUILT, 's4')], h1, response, NOW);
check('S2: a later (non-first) sighting is not green', on.liveRailSummary([s2Row(later, 's4')], h1, response, LATER_NOW).tier === 'green', false);
check('S2: an ALT spread is never green', on.liveRailSummary([s2Row(BUILT, 's5', { market: 'spreads_alt' })], h1, response, NOW).tier === 'green', false);
check('S2: the first half and the second half both count (any period)', on.liveRailSummary([s2Row(BUILT, 's6')], h2, response, NOW).tier, 'green');
const teamChip = (home, away) => ({ ...h1, home: { ...(h1.home || {}), key: home, abbr: home.toUpperCase() }, away: { ...(h1.away || {}), key: away, abbr: away.toUpperCase() } });
const tf = (side, line, id) => s2Row(BUILT, id, { side, line });
on.liveRailSummary([tf('home', -4.5, 'sw1')], teamChip('duke', 'unc'), response, NOW);
const sameTeamFlipped = on.liveRailSummary([{ ...tf('away', 4.5, 'sw1'), price_grid_generated_at: later }], teamChip('unc', 'duke'), response, LATER_NOW);
check('S2: a home/away label flip does NOT make a second first sighting for the same team and line', sameTeamFlipped.tier === 'green', false);
on.liveRailSummary([tf('home', -4.5, 'sw2')], teamChip('duke', 'unc'), response, NOW);
const otherTeam = on.liveRailSummary([{ ...tf('away', -4.5, 'sw2'), price_grid_generated_at: later }], teamChip('duke', 'unc'), response, LATER_NOW);
check('S2: the other team in the game is its own first sighting (green)', otherTeam.tier, 'green');
check('S2: scores on the row play no part (a state mismatch is not a guard)', on.liveRailSummary([s2Row(BUILT, 's11', { live_gameline: { state_home_score: 62, state_away_score: 48 }, live_run: { as_of: BUILT, home: 62, away: 48 } })], { ...h1, home: { ...(h1.home || {}), score: 48 }, away: { ...(h1.away || {}), score: 62 } }, response, NOW).tier, 'green');
check('S2: never touches WNCAAB or NBA spreads', ['wncaab', 'nba'].every((sp, i) => on.liveRailSummary([s2Row(BUILT, `s12${i}`)], { ...h1, sport: sp }, response, NOW).tier !== 'green'), true);
on.setLiveRailS2Green(false);
check('S2: switched off again -> not green', on.liveRailSummary([s2Row(BUILT, 's13')], h1, response, NOW).tier === 'green', false);

// ---------------------------------------------------------------- PLAIN-ENGLISH TRACK RECORDS (12-22)
on.setLiveRailB1Green(true); on.setLiveRailS2Green(true);
const b1plain = text(on.renderLiveRailLines(on.liveRailSummary([b1Row(BUILT, 0.64, 'pl1')], wChip, response, NOW)));
check('plain B1: wins per 100 over FAIR odds before the cut, what the cut leaves, the low end that does not clear it, games, early, single stretch, fade, 01-05, comes off', /Bets like this won about 9 more times per 100 than fair odds \(the price with the book's cut removed\) would predict over 145 finished games \(12-08 to 12-21, one two-week stretch\)\. The cut takes about 2 per 100 at a normal -110 price, leaving about 7 per 100\. The low end of our range does not clear the cut, so it may not beat the real price yet\. That looks real but the record is still short, so treat it as early\..*single stretch.*next check is 01-05.*this green comes off.*fades fast/.test(b1plain), true);
const s2plain = text(on.renderLiveRailLines(on.liveRailSummary([s2Row(BUILT, 'pl2')], h1, response, NOW)));
check('plain S2: 14 more per 100 over fair before the cut, about 12 left, the low end clears it, under-10-seconds warning', /won about 14 more times per 100 than fair odds.*over 175 finished games.*leaving about 12 per 100\. Even the low end of our range clears the cut\..*single stretch.*above fair odds at the next price.*prices under 10 seconds old showed almost no edge/.test(s2plain), true);
check('plain: never says "than the price needed to break even" (that was the post-cut claim; the measure is vs fair)', /price needed to break even/.test(`${b1plain}${s2plain}`), false);
check('plain: no jargon on the new greens (pre-registered, bracket ranges, rule ids, bare "points" of edge)', /pre-registered|\[\+|B1_|S2_ncaab|Brier/.test(`${b1plain.split('details')[0]}${s2plain.split('details')[0]}`), false);
check('plain: the details toggle holds the exact numbers', /<summary>details<\/summary>[^<]*\+9\.5 points \[\+1\.6, \+17\.1\] over 145 games/.test(on.renderLiveRailLines(on.liveRailSummary([b1Row(BUILT, 0.64, 'pl3')], wChip, response, NOW))), true);
on.setLiveRailB1Green(false); on.setLiveRailS2Green(false);
check('plain: a record with a CI that crosses zero says it cannot be told from luck', /cannot yet tell that apart from luck/.test(api.liveRailCellReason({ sim: { verdict: 'beats_market', brier_diff: -0.004, ci95: [-0.01, 0.002], games: 60 } }, { tier: 'green', basis: 'sim' }, 'X')), true);
check('plain: an edge-over-fair record says "won about N more times per 100", a Brier record does not', /won about/.test(api.liveRailCellReason({ sim: { verdict: 'beats_market', brier_diff: -0.02, ci95: [-0.03, -0.01], games: 150 } }, { tier: 'green', basis: 'sim' }, 'X')), false);
check('plain: the colour key explains each colour without jargon', /Brier|Kelly|CI95|probation/.test(on.railColorKey()), false);

// ---------------------------------------------------------------- B1 / S2 CARD TEXT: about 45 words, the rest under "details"
on.setLiveRailB1Green(true); on.setLiveRailS2Green(true);
const cardOf = (summary) => { const html = on.renderLiveRailLines(summary); const m = /live-reason[^>]*>(.*?)<details/s.exec(html); return m ? text(m[1]) : ''; };
const b1card = cardOf(on.liveRailSummary([b1Row(BUILT, 0.64, 'cd1')], wChip, response, NOW));
const s2card = cardOf(on.liveRailSummary([s2Row(BUILT, 'cd2')], h1, response, NOW));
check('card B1: short, generated from the numbers, honest about the cut and the luck', b1card, "SIM EDGE: Bet small and act fast. Bets like this won about 7 more per 100 than needed after the book's cut, over 145 games in two weeks. That's early, and it could still be luck. The edge mostly fades within 2 minutes, so check the price is still there.");
check('card S2: short, promising-but-early, the under-10-second warning', s2card, "SIM EDGE: Promising but early. Bets like this won about 12 more per 100 than needed after the book's cut, over 175 games in two weeks. One stretch, not yet confirmed on new games. Prices under 10 seconds old showed almost no edge (only 28 games), so don't rush those; check the price is still there.");
check('card: both stay under 60 words', [b1card, s2card].every((c) => c.split(' ').length < 60), true);
const b1html = on.renderLiveRailLines(on.liveRailSummary([b1Row(BUILT, 0.64, 'cd3')], wChip, response, NOW));
check('card B1: the long version, the cut, the low end, 01-05 and "comes off" are under details', /<summary>details<\/summary>[^<]*than fair odds \(the price with the book's cut removed\)[^<]*does not clear the cut[^<]*next check is 01-05[^<]*this green comes off[^<]*Exact record: 14 points|<summary>details<\/summary>Our model puts the chance 14 percentage points[^<]*fair odds[^<]*does not clear the cut[^<]*this green comes off[^<]*Exact record:/.test(b1html), true);
on.setLiveRailB1Green(false); on.setLiveRailS2Green(false);

console.log(`\n${failures ? `${failures} assertion(s) failed` : 'all passed'}`);
process.exit(failures ? 1 : 0);
