// Runs the placed-bet form's browser part against a tiny fake DOM and a faked fetch. usage: node placed_dom.js placed_form.js '<replies json>'
class El {
  constructor(t) { this.tag = t; this.children = []; this.parentNode = null; this._text = ""; this.value = ""; this.checked = false; this.hidden = false; this.className = ""; this.attrs = {}; }
  setAttribute(k, v) { this.attrs[k] = v; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join(" "); }
  set textContent(v) { this._text = String(v); this.children = []; }
  get childNodes() { return this.children; }
  appendChild(n) { if (n.parentNode) n.parentNode.children = n.parentNode.children.filter(c => c !== n); n.parentNode = this; this.children.push(n); return n; }
  all(o = []) { this.children.forEach(c => { o.push(c); c.all(o); }); return o; }
}
const events = [];
global.document = { createElement: t => new El(t), createTextNode: t => { const n = new El("#t"); n._text = t; return n; }, dispatchEvent: e => events.push(e.detail) };
global.CustomEvent = function (n, o) { this.detail = o.detail; };
const replies = JSON.parse(process.argv[3]), sent = [];
global.fetch = (u, o) => { sent.push([u, JSON.parse(o.body)]); const r = replies.shift(); return Promise.resolve({ json: () => Promise.resolve(r) }); };
const P = require(process.argv[2]);
const wait = ms => new Promise(r => setTimeout(r, ms));
(async () => {
  const f = P.build({ league: "ncaamb", gameId: "401", away: "A", home: "B", open: true });
  const by = (tag, txt) => f.all().find(n => n.tag === tag && (txt == null || n._text === txt));
  const sels = f.all().filter(n => n.tag === "select"), ins = f.all().filter(n => n.tag === "input");
  sels[0].value = "under"; ins[0].value = "146.5"; ins[1].value = "-110"; ins[2].value = "250";
  by("button", "Save it").onclick(); await wait(10);
  const first = f.textContent;
  // a "which game" reply: press the choice and the second call carries it
  const ch = f.all().find(n => n.tag === "button" && n.className === "sy-pl__choice");
  if (ch) { ch.onclick(); await wait(10); }
  process.stdout.write(JSON.stringify({ sent, first, after: f.textContent, events: events.length, boxes: sels.length }));
})();
