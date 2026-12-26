(function () {
  "use strict";
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function pct(x) { return Math.round(x * 100) + "%"; }
  var SPORT = (new URLSearchParams(location.search).get("sport") || "nfl").toLowerCase();
  var lastQ = "", lastChoice = {};

  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(function (r) { return r.json(); });
  }
  function closeBtn(out, c) { var x = el("button", null, "Close"); x.type = "button"; x.onclick = function () { out.textContent = ""; }; c.appendChild(x); }

  function paintEngine(out, r) {
    var c = el("div", "card");
    if (r.error) c.appendChild(el("div", null, r.error));
    (r.warnings || []).forEach(function (w) { c.appendChild(el("div", "banner", w)); });
    if (r.text) c.appendChild(el("div", "head", r.text));
    (r.notes || []).forEach(function (n) { c.appendChild(el("div", "muted", n)); });
    var alts = (r.alternatives || []).concat((r.clarify || []).reduce(function (a, cl) { return a.concat((cl.options || []).map(function (o) { return { label: o.label, value: o.value, field: cl.field }; })); }, []));
    if (alts.length) {
      var box = el("div", "chips");
      alts.forEach(function (o) { var b = el("button", null, o.label); b.type = "button"; b.onclick = function () { var ch = JSON.parse(JSON.stringify(lastChoice)); ch[o.field] = o.value; ask(lastQ, ch); }; box.appendChild(b); });
      c.appendChild(box);
    }
    if (r.similar && r.similar.nearby) {
      var t = el("table"), hr = el("tr");
      ["Line", "Over", "Under"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
      r.similar.nearby.forEach(function (n) { var tr = el("tr"); [n.line, pct(n.p_over), pct(1 - n.p_over)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t.appendChild(tr); });
      c.appendChild(t);
    }
    closeBtn(out, c); out.appendChild(c);
  }
  function paintParlay(out, r) {
    var c = el("div", "card"); c.appendChild(el("div", "head", r.text));
    var a = el("a", "back", "Open the parlay builder"); a.href = r.link; c.appendChild(a); out.appendChild(c);
  }
  function paintAsk(out, p) {
    var c = el("div", "card"), b = p && p.briefing;
    if (p && p.live_note) { var n = el("div", "banner", p.live_note.text + " "); var l = el("a", "back", "Open the live game"); l.href = p.live_note.link; n.appendChild(l); c.appendChild(n); }
    if (b) {
      if (b.headline) c.appendChild(el("div", "head", b.headline));
      if (b.verdict) c.appendChild(el("div", null, b.verdict));
      if (b.narrative) String(b.narrative).split(/\n+/).forEach(function (t) { c.appendChild(el("p", null, t)); });
      (b.top_picks || []).forEach(function (k) { var d = el("div", "row"); d.appendChild(el("span", "teams", k.selection || "Pick")); if (k.why) d.appendChild(el("span", "muted", k.why)); c.appendChild(d); });
    } else {
      var s = p && (p.summary || p.message || (p.structured_response && p.structured_response.summary));
      c.appendChild(el("div", null, s || "No answer came back for that question."));
    }
    if (p && p.as_of) c.appendChild(el("div", "muted", "Data as of " + p.as_of));
    closeBtn(out, c); out.appendChild(c);
  }

  // ---- ticket conversation (shown only when the server has it on): a chat. State and the message history live here (localStorage); every reply is a few short bubbles with tap buttons.
  var KEY = "ask_talk_state_v2", CHATKEY = "ask_talk_chat_v2", talkOn = false, tstate = null, chat = [], follower = null;
  try { tstate = JSON.parse(localStorage.getItem(KEY) || "null"); chat = JSON.parse(localStorage.getItem(CHATKEY) || "[]") || []; } catch (e) { tstate = null; chat = []; }
  function save() { try { localStorage.setItem(KEY, JSON.stringify(tstate)); localStorage.setItem(CHATKEY, JSON.stringify(chat.slice(-60))); } catch (e) { /* storage off: still works for this visit */ } }
  function pc(x) { return x == null ? "n/a" : Math.round(x * 100) + "%"; }
  function money(v) { return v == null ? "" : (v > 0 ? "+" + v : String(v)); }
  function box() {
    var c = $("aqChat");
    if (!c) { c = el("div", "chat"); c.id = "aqChat"; c.setAttribute("aria-live", "polite"); $("aqForm").insertAdjacentElement("afterend", c); }
    return c;
  }
  function bubbleOf(m) {
    if (m.k === "chips") {
      var row = el("div", "chips");
      m.items.forEach(function (i) { var bt = el("button", null, i.label); bt.type = "button"; bt.onclick = function () { talk(i.turn, null, null, i.label); }; row.appendChild(bt); });
      return row;
    }
    if (m.k === "detail") { var d = el("details", "bub"); d.appendChild(el("summary", null, m.title)); m.lines.forEach(function (l) { d.appendChild(el("div", "muted", l)); }); return d; }
    var b = el("div", "bub " + (m.who === "me" ? "me" : "bot"));
    String(m.text || "").split("\n").forEach(function (ln) { b.appendChild(el("div", null, ln)); });
    if (m.add) { var add = el("button", null, "Add this leg"); add.type = "button"; add.onclick = function () { talk("", "add", m.add); }; b.appendChild(add); }
    return b;
  }
  function paint() {
    var c = box(); c.textContent = "";
    chat.forEach(function (m) { c.appendChild(bubbleOf(m)); });
    if (chat.length) {
      var reset = el("button", "muted", "Start over"); reset.type = "button";
      reset.onclick = function () { tstate = null; chat = []; save(); stopFollow(); paint(); }; c.appendChild(reset);
    }
    c.scrollIntoView && chat.length && c.lastChild.scrollIntoView({ block: "nearest" });
  }
  function addBlocks(blocks) {
    blocks.forEach(function (b) {
      if (b.type === "text") chat.push({ who: "bot", text: localTimes(b.text) });
      else if (b.type === "verdict") chat.push({ who: "bot", text: b.text });
      else if (b.type === "legs") b.items.forEach(function (i) {
        chat.push({ who: "bot", text: (i.lead ? i.lead + "\n" : "") + i.text + ": " + pc(i.p_ours) + (i.p_market != null ? " (books " + pc(i.p_market) + ")" : "") + (i.price != null ? "  " + money(i.price) + " " + (i.book || "") : "") + (i.disagree ? "  (check)" : "") });
      });
      else if (b.type === "detail") chat.push({ k: "detail", title: b.title, lines: b.lines });
      else if (b.type === "pick") { chat.push({ who: "bot", text: b.text, add: b.add }); }
      else if (b.type === "buttons") chat.push({ k: "chips", items: b.items });
    });
  }
  // the server writes a time as {{t:2026-12-26T03:59:58Z}}; it is shown in the viewer's own time zone
  function localTimes(t) {
    return String(t).replace(/\{\{t:([^}]+)\}\}/g, function (m, iso) { var d = new Date(iso); return isNaN(d) ? "just now" : d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" }); });
  }
  function stopFollow() { if (follower) { clearInterval(follower); follower = null; } }
  // follow: every 10 s while the page is open and visible and a live game has a logged ticket or total bet; a hidden tab checks once a minute. Each check reads two small files
  // on the server and does arithmetic: no model, no network.
  var FAST = 10000, SLOW = 60000, lastFollow = 0;
  function followable() { return !!(tstate && (tstate.placed || (tstate.tbet && tstate.tbet.price != null))); }
  function startFollow() {
    stopFollow();
    if (!followable()) return;
    follower = setInterval(function () {
      if (!followable()) { stopFollow(); return; }
      var now = Date.now();
      if (document.hidden && now - lastFollow < SLOW) return;
      lastFollow = now;
      post("/api/ask/talk", { text: "", tap: "follow", state: tstate }).then(function (r) {
        if (!r || !r.ok) return;
        if (r.state) tstate = r.state;
        if (r.blocks && r.blocks.length) { addBlocks(r.blocks); paint(); }
        save();
      }).catch(function () { /* a missed poll is fine: the next one catches up */ });
    }, FAST);
  }
  function talk(text, tap, leg, shown) {
    var c = box();
    if (text || shown) { chat.push({ who: "me", text: shown || text }); paint(); }
    var wait = el("div", "bub bot muted", "..."); c.appendChild(wait);
    return post("/api/ask/talk", { text: text, tap: tap || null, leg: leg || null, state: tstate }).then(function (r) {
      if (!r.ok || !r.enabled) { talkOn = false; wait.remove(); return null; }
      talkOn = true;
      var fall = r.blocks.length === 1 && r.blocks[0].type === "fallthrough";
      if (fall) { if (chat.length && chat[chat.length - 1].who === "me") chat.pop(); paint(); return null; }
      tstate = r.state; addBlocks(r.blocks); save(); paint();
      if (followable() && !follower) startFollow();
      return true;
    }).catch(function () { wait.remove(); return null; });
  }
  post("/api/ask/talk", { text: "", tap: "ping", state: null }).then(function (r) {
    if (r && r.enabled) {
      talkOn = true; paint();
      var b = el("button", null, "Build a ticket"); b.type = "button"; b.onclick = function () { talk("open", null, null, "Build a ticket"); }; $("aqForm").appendChild(b);
      if (followable()) startFollow();
    }
  }).catch(function () { /* off */ });

  function ask(q, choice) {
    if (talkOn) { $("aqQ").value = ""; talk(q).then(function (done) { if (!done) askOld(q, choice); }); return; }
    askOld(q, choice);
  }
  function askOld(q, choice) {
    lastQ = q; lastChoice = choice || {};
    var out = $("aqOut"); out.textContent = "Reading the board...";
    post("/api/ask/route", { question: q, choice: lastChoice, context: { sport: SPORT } }).then(function (r) {
      out.textContent = "";
      if (r.route === "engine") return paintEngine(out, r);
      if (r.route === "parlay") return paintParlay(out, r);
      if (r.route === "nomatch") { var nc = el("div", "card"); nc.appendChild(el("div", "head", r.text)); closeBtn(out, nc); return out.appendChild(nc); }
      return post("/api/syndicate/query", { question: q, context: {} }).then(function (p) {
        out.textContent = ""; paintAsk(out, p);
        if (r.parlay_link) { var a = el("a", "back", "Build a parlay"); a.href = r.parlay_link; out.appendChild(a); }
      });
    }).catch(function () { out.textContent = "Couldn't reach the app."; });
  }
  // a game tapped in the list under the chat starts a chat about that game (the old game page opens only when the chat is off)
  document.addEventListener("click", function (ev) {
    if (!talkOn || !ev.target || !ev.target.closest) return;
    var a = ev.target.closest('a.card[href^="#/g/"]');
    if (!a) return;
    var t = a.querySelector(".teams");
    if (!t) return;
    ev.preventDefault();
    var q = "tell me about " + t.textContent.replace("@", "and");
    talk(q, null, null, t.textContent).then(function (done) { if (!done) { location.hash = a.getAttribute("href"); } });
    var c = $("aqChat"); if (c && c.scrollIntoView) c.scrollIntoView({ block: "start" });
  }, true);
  $("aqForm").addEventListener("submit", function (ev) { ev.preventDefault(); var q = $("aqQ").value.trim(); if (q) ask(q, {}); });
})();
