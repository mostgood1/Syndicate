// A tiny fake DOM so the desk's browser part can run under node (no browser on the build laptop). It supports only what live_desk.js uses.
const fs = require("fs");
class El {
  constructor(tag) { this.tag = String(tag).toLowerCase(); this.className = ""; this.children = []; this.parentNode = null; this.id = ""; this.hidden = false; this._text = ""; this.style = {}; this.attrs = {}; this.onclick = null; this.type = ""; }
  get classList() { const s = this; return { contains: c => s.className.split(/\s+/).includes(c), add: c => { if (!s.className.split(/\s+/).includes(c)) s.className += " " + c; } }; }
  setAttribute(k, v) { this.attrs[k] = v; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(" "); }
  set textContent(v) { this._text = String(v); this.children = []; }
  appendChild(n) { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; this.children.push(n); return n; }
  removeChild(n) { this.children = this.children.filter(c => c !== n); n.parentNode = null; return n; }
  insertBefore(n, ref) { if (n.parentNode) n.parentNode.removeChild(n); n.parentNode = this; const i = ref ? this.children.indexOf(ref) : -1; if (i < 0) this.children.push(n); else this.children.splice(i, 0, n); return n; }
  get nextSibling() { const p = this.parentNode; if (!p) return null; return p.children[p.children.indexOf(this) + 1] || null; }
  click() { if (this.onclick) this.onclick({}); }
  getBoundingClientRect() { return { width: global.__width || 1200 }; }
  scrollIntoView() {}
  _all(out) { this.children.forEach(c => { out.push(c); if (c._all) c._all(out); }); return out; }
  _match(tok) { const m = /^([a-z0-9]*)((?:\.[\w-]+)*)$/.exec(tok); if (!m) return false; if (m[1] && m[1] !== this.tag) return false; return m[2].split(".").filter(Boolean).every(c => this.className.split(/\s+/).includes(c)); }
  querySelectorAll(sel) {
    const toks = sel.trim().split(/\s+/); const all = this._all([]);
    return all.filter(n => { if (!n._match(toks[toks.length - 1])) return false; let p = n.parentNode, i = toks.length - 2; while (i >= 0 && p && p !== this.parentNode) { if (p._match && p._match(toks[i])) i--; p = p.parentNode; } return i < 0; });
  }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
const body = new El("body");
global.document = { body, hidden: false, createElement: t => new El(t), createTextNode: t => { const n = new El("#text"); n._text = String(t); return n; },
  getElementById: id => body._all([]).find(n => n.id === id) || null };
global.location = { search: "?desk=on" };
global.localStorage = { getItem: () => "1", setItem() {}, removeItem() {} };
global.URLSearchParams = URLSearchParams;
const opened = [];
global.window = global; global.SyndicateAsk = { open: (l, i) => opened.push([l, i]) };
const fx = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
global.fetch = u => { const hit = Object.keys(fx).find(k => u.indexOf(k) === 0 || u.indexOf(k) >= 0); const b = hit ? fx[hit] : null; return Promise.resolve({ ok: b !== null && b !== "refuse", json: () => Promise.resolve(b) }); };
let bootRan = false;
global.setInterval = (fn, ms) => { if (ms === 300 && !bootRan) { bootRan = true; setTimeout(fn, 0); } return 1; };
global.clearInterval = () => {};
const hero = new El("div"); hero.className = "hero"; body.appendChild(hero);
const box = new El("section"); box.id = "aqCollege"; box.className = "cp"; hero.appendChild(box);
const tabs = new El("div"); tabs.className = "cp-tabs"; box.appendChild(tabs);
["Men's", "Women's", "NBA live", "NHL"].forEach(t => { const b = new El("button"); b._text = t; b.onclick = () => opened.push(["tab", t]); tabs.appendChild(b); });
global.__width = Number(process.argv[4] || 1200);
require("vm").runInThisContext(fs.readFileSync(process.argv[2], "utf8"), { filename: process.argv[2] });
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  await wait(60);
  const wrap = document.getElementById("syDesk");
  const out = { mounted: !!wrap, text: wrap ? wrap.textContent.replace(/\s+/g, " ") : "", rows: wrap ? wrap.querySelectorAll(".sy-desk__row").length : 0 };
  if (wrap && process.argv[5] === "click") { const r = wrap.querySelectorAll(".sy-desk__row")[0]; r.click(); await wait(10); out.opened = opened.slice(); out.readUnderRow = !!(box.parentNode && box.parentNode.className !== "sy-desk__panel"); out.readInPanel = box.parentNode && box.parentNode.className === "sy-desk__panel"; }
  if (wrap && process.argv[5] === "blank") {      // Ask's own card never shows up: the panel must still say something
    box.textContent = ""; box.hidden = true;
    wrap.querySelectorAll(".sy-desk__row")[0].click(); await wait(1100);
    out.text = wrap.textContent.replace(/\s+/g, " "); out.fallbackShown = !wrap.querySelectorAll(".sy-desk__fallback")[0].hidden;
  }
  if (wrap && process.argv[5] === "alert") { const g = wrap.querySelectorAll(".sy-desk__go")[0]; if (g) { g.click(); await wait(10); } out.opened = opened.slice(); }
  if (wrap && process.argv[5] === "showmore") {
    const stageBtn = wrap.querySelectorAll(".sy-desk__stage").find(b => /All possible bets/.test(b.textContent));
    stageBtn.click(); await wait(10);
    const rows = () => wrap.querySelectorAll(".sy-desk__fbody .sy-desk__row").length;
    out.clicks = [];
    for (let i = 0; i < 4; i++) {
      const more = wrap.querySelectorAll(".sy-desk__chip").find(b => b.textContent === "Show more");
      if (!more) break;
      out.clicks.push({ rowsBefore: rows() }); more.click(); await wait(30);
    }
    out.rowsAfter = rows(); out.text = wrap.textContent.replace(/\s+/g, " ");
  }
  process.stdout.write(JSON.stringify(out));
})();
