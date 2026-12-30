// "Live games" button on the games rail (Amyn 2026-12-23). Pins the page's own code: what counts as live, what
// stays when the status is unknown, that it composes with the sport/edge/colour filters, is remembered, and only hides.
// Run: node tests/js/rail_live_games_filter.test.mjs
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';
const here = path.dirname(fileURLToPath(import.meta.url));
const html = fs.readFileSync(path.join(here, '..', '..', 'syndicate', 'templates', 'intelligence.html'), 'utf8').split('\r\n').join('\n');
let failures = 0;
const check = (label, actual, expected) => { const ok = actual === expected; if (!ok) failures += 1; console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${ok ? '' : `  (got ${JSON.stringify(actual)}, want ${JSON.stringify(expected)})`}`); };

const block = html.match(/ {2}const RAIL_LIVE_ONLY_STORE[\s\S]*?\n {2}function railLiveButton[\s\S]*?\n {2}}\n/);
check('the live-only block exists', Boolean(block), true);
const store = {};
const api = new Function('chipStartMs', 'localStorage', `${block[0]}; return { railLiveStatus, railLiveButton, setRailLiveOnly, get on() { return railLiveOnly; } };`)(
  (v) => (v ? Date.parse(v) : null),
  { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } });
const NOW = Date.parse('2026-12-23T20:00:00Z');
const st = (chip, game = {}) => api.railLiveStatus(chip, game, NOW);
check('live chip is live', st({ state: 'live' }), 'live');
check('halftime/delay stay live (chip state live, any token)', st({ state: 'live', status_token: 'HALF' }), 'live');
check('suspended counts as live', st({ state: 'suspended' }), 'live');
check('final hides', st({ state: 'final' }), 'not_live');
check('postponed hides', st({ state: 'postponed' }), 'not_live');
check('cancelled hides', st({ state: 'cancelled' }), 'not_live');
check('pregame before start hides', st({ state: 'pregame', start_time_utc: '2026-12-23T23:00:00Z' }), 'not_live');
check('pregame 5 min past start still hides (not yet stale)', st({ state: 'pregame', start_time_utc: '2026-12-23T19:55:00Z' }), 'not_live');
check('pregame well past start is UNKNOWN, so it stays', st({ state: 'pregame', start_time_utc: '2026-12-23T18:00:00Z' }), 'unknown');
check('pregame with no start time hides', st({ state: 'pregame' }), 'not_live');
check('no chip, rows say live', st(null, { hasLive: true }), 'live');
check('no chip, nothing known is UNKNOWN (stays)', st(null, { hasLive: false, allFinal: true }), 'unknown');
check('a state the page has never seen is UNKNOWN', st({ state: 'weird' }), 'unknown');

check('off by default', api.on, false);
api.setRailLiveOnly(true);
check('remembered', store['syndicate:rail-live-only'], '1');
api.setRailLiveOnly(false);
check('and cleared', store['syndicate:rail-live-only'], '0');
check('button carries a live count, aria-pressed and a hook', /aria-pressed="false"[\s\S]*data-rail-live-only[\s\S]*>Live games<span class="board-tab-count">3</.test(api.railLiveButton(3)), true);

// wiring in renderGameCards: composes with the other filters, selected game stays, nothing but display
check('edge filter composes with live-only', html.includes('const edgeMatch = (game) => liveOnlyMatch(game) && liveEdgeFilterMatches('), true);
check('sport counts and colour counts read edgeMatch (so they follow live-only)', html.includes('railSportOptions(games.filter(edgeMatch), railSport)') && html.includes('if (!railSportMatches(game, railSport) || !edgeMatch(game) || !railCountable(game, nowMs)) continue;'), true);
check('selected game still always shown', html.includes('game.key === state.game || (railSportMatches(game, railSport) && edgeMatch(game) && colorMatch(game))'), true);
check('plain empty message when nothing is live', html.includes('No games are live right now') && html.includes('Turn off "Live games"'), true);
check('click handler re-renders the rail only', /data-rail-live-only\]"\)\.forEach[\s\S]{0,200}setRailLiveOnly\(!railLiveOnly\);\s*renderGameCards\(items\);/.test(html), true);
const body = block[0];
check('no fetch / POST / pick / bet in the live-only code', /fetch\(|method: "POST"|placeBet|slip/.test(body), false);
console.log(failures ? `\n${failures} assertion(s) failed` : '\nall passed');
process.exit(failures ? 1 : 0);
