// Loads static/nba/cards_source.js in a stubbed browser and prints the rendered HTML of each game as JSON.
// usage: node nba_cards_render_harness.js <cards_source.js> <utils.js> <payload.json>
const fs = require('fs');
const vm = require('vm');
const [, , srcPath, utilsPath, payloadPath] = process.argv;
const handler = { get: (t, k) => (k in t ? t[k] : (k === Symbol.toPrimitive ? () => '' : proxy())), set: (t, k, v) => { t[k] = v; return true; }, apply: () => proxy() };
function proxy() { return new Proxy(function () {}, handler); }
const el = () => proxy();
const doc = { getElementById: el, querySelector: el, querySelectorAll: () => [], body: el(), documentElement: el(), addEventListener() {}, createElement: el, readyState: 'complete', hidden: false };
const win = { location: { search: '' }, addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }), innerWidth: 1280, requestAnimationFrame: (f) => 0, setTimeout, clearTimeout, setInterval: () => 0, localStorage: { getItem: () => null, setItem() {} }, history: { replaceState() {} } };
const ctx = { window: win, document: doc, console, URLSearchParams, Intl, Date, Math, JSON, fetch: () => new Promise(() => {}), setTimeout, clearTimeout, setInterval: () => 0, navigator: { userAgent: 'node' }, CSS: { escape: (s) => s }, getComputedStyle: () => ({}) };
ctx.globalThis = ctx; win.window = win; win.document = doc;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(utilsPath, 'utf8'), ctx);
win.SyndicateCardsUtils = ctx.SyndicateCardsUtils || win.SyndicateCardsUtils;
let src = fs.readFileSync(srcPath, 'utf8');
src = src.replace(/  setupPolling\(\);\n  loadBoard\(\{ silent: false \}\);\n\}\)\(\);\s*$/, '  window.__t = { renderGameCard, renderScoreboardItem, buildGameLensRows, state };\n})();');
if (!src.includes('window.__t')) { console.error('could not inject'); process.exit(2); }
vm.runInContext(src, ctx);
const payload = JSON.parse(fs.readFileSync(payloadPath, 'utf8'));
const out = payload.games.map((g) => {
  const t = win.__t;
  const folded = String(t.renderGameCard(g));
  t.state.openCardId = (g.sim && g.sim.game_id) || `${g.away_tri}@${g.home_tri}`;
  const opened = String(t.renderGameCard(g));
  t.state.openCardId = null;
  return { away: g.away_tri, home: g.home_tri, card: opened, folded, strip: String(t.renderScoreboardItem(g)) };
});
process.stdout.write(JSON.stringify(out));
