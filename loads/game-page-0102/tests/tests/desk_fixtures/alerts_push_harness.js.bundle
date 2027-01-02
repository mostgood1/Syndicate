// Runs syndicate/static/shared/alerts.js under node with a tiny fake DOM and browser, for each phone sign-up path. Prints one JSON line per scenario: {name, msg, buttonShown, posts, pushDone text}.
const fs = require("fs"), vm = require("vm");
class El {
  constructor(t) { this.tag = t; this.children = []; this.parentNode = null; this._text = ""; this.style = {}; this.className = ""; this.attrs = {}; }
  setAttribute(k, v) { this.attrs[k] = v; }
  get textContent() { return this._text + this.children.map(c => c.textContent).join("|"); }
  set textContent(v) { this._text = String(v); this.children.forEach(c => c.parentNode = null); this.children = []; }
  appendChild(n) { if (n.parentNode) n.parentNode.children = n.parentNode.children.filter(c => c !== n); n.parentNode = this; this.children.push(n); return n; }
  insertBefore(n) { return this.appendChild(n); }
  remove() { if (this.parentNode) { this.parentNode.children = this.parentNode.children.filter(c => c !== this); this.parentNode = null; } }
  all(out = []) { this.children.forEach(c => { out.push(c); c.all(out); }); return out; }
  querySelector(sel) { const cls = sel.replace(/^\./, ""); return this.all().find(n => (" " + n.className + " ").includes(" " + cls + " ")) || null; }
  addEventListener() {}
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function run(name, o) {
  const body = new El("body"); const store = {};
  const posts = []; let subscribeCalls = 0;
  const worker = { state: o.activeNow ? "activated" : "installing", _l: [], addEventListener(ev, f) { this._l.push(f); } };
  const reg = { active: o.activeNow ? worker : null, installing: o.activeNow ? null : worker,
    pushManager: { getSubscription: () => Promise.resolve(o.existingSub || null),
      subscribe: () => { subscribeCalls++; return o.subscribeFails && subscribeCalls <= o.subscribeFails ? Promise.reject(new Error("push service error")) : Promise.resolve({ toJSON: () => ({ endpoint: "https://push.example/abc", keys: { p256dh: "a", auth: "b" } }) }); } } };
  if (!o.activeNow) setTimeout(() => { reg.active = worker; worker.state = "activated"; worker._l.forEach(f => f()); }, 200);
  const sb = { document: { body, hidden: false, createElement: t => new El(t), createTextNode: t => { const n = new El("#t"); n._text = t; return n; }, querySelector: s => body.querySelector(s), dispatchEvent() {} },
    navigator: { userAgent: "Mozilla/5.0 (Linux; Android 10) Chrome/120", serviceWorker: { register: () => Promise.resolve(reg) } }, PushManager: function () {},
    Notification: Object.assign(function () {}, { permission: "default", requestPermission: () => Promise.resolve(o.perm || "granted") }),
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    setInterval: () => 1, clearInterval() {}, setTimeout, clearTimeout, atob: s => Buffer.from(s, "base64").toString("binary"), Uint8Array, Promise, JSON, Date,
    fetch: (u, init) => { if (u.indexOf("/api/ask/alerts") === 0) return Promise.resolve({ ok: true, json: () => Promise.resolve({ on: true, alerts: [], push: { on: true, key: "BPGuAcP_HYaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa" }, push_state: { on: false, text: "Phone alerts: not set up" } }) });
      posts.push(u); return Promise.resolve({ ok: o.postStatus ? o.postStatus < 400 : true, status: o.postStatus || 200, json: () => Promise.resolve(o.postBody || { ok: true, count: 1 }) }); } };
  sb.window = sb; sb.window.matchMedia = () => ({ matches: false }); sb.window.navigator = sb.navigator; sb.window.Notification = sb.Notification; sb.window.document = sb.document;
  if (o.later) store.syn_push_later = "1";
  vm.createContext(sb); vm.runInContext(fs.readFileSync(process.argv[2], "utf8"), sb);
  await sleep(50);
  const btn = () => body.all().find(n => n.tag === "button" && /Get these alerts/.test(n._text));
  const out = { name, buttonBefore: !!btn(), linkBefore: !!body.all().find(n => n.tag === "button" && n._text === "Phone alerts" && n.style.display !== "none") };
  const b = btn();
  if (b && b.onclick) { b.onclick(); await sleep(o.activeNow ? 100 : 400); await sleep(1800); }
  const m = body.querySelector(".syn-pushmsg");
  Object.assign(out, { msg: m ? m._text : null, buttonAfter: !!btn(), posts: posts.length, subscribeCalls });
  console.log(JSON.stringify(out));
}
(async () => {
  await run("granted_ok", {});
  await run("blocked", { perm: "denied" });
  await run("dismissed", { perm: "default" });
  await run("subscribe_fails_twice", { subscribeFails: 2 });
  await run("subscribe_fails_once_then_ok", { subscribeFails: 1 });
  await run("server_says_not_ok", { postBody: { ok: false, why: "off" } });
  await run("server_500", { postStatus: 500, postBody: {} });
  await run("worker_not_active_yet", { activeNow: false });
  await run("not_now_then_link", { later: true });
  await run("already_subscribed", { existingSub: { toJSON: () => ({ endpoint: "https://push.example/abc", keys: { p256dh: "a", auth: "b" } }) } });
  process.exit(0);
})();
