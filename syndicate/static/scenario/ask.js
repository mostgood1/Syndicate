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
      c.appendChild(el("div", null, s || "I couldn't answer that one. Tap Build a ticket, or name a game (for example: Browns Ravens)."));
    }
    if (p && p.as_of && (b || (p.summary || p.message))) c.appendChild(el("div", "muted", "Data as of " + p.as_of));
    var cl = el("a", "back", "Charts and full edge list"); cl.href = "/syndicate?view=classic"; c.appendChild(cl);   // the old page, until its charts and edge list move into /ask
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
    if (m.k === "placedform") {
      var f = el("div", "placedform");
      f.appendChild(el("div", "pf-h", "I placed this ticket"));
      var r1 = el("label", "pf-r", "Stake $"), st = el("input"); st.type = "number"; st.min = "1"; st.step = "any"; st.inputMode = "decimal"; st.placeholder = "100"; r1.appendChild(st); f.appendChild(r1);
      var r2 = el("label", "pf-r", "Odds (American)"), od = el("input"); od.type = "text"; od.inputMode = "numeric"; od.placeholder = "+381"; r2.appendChild(od); f.appendChild(r2);
      var r3 = el("label", "pf-c"), bo = el("input"); bo.type = "checkbox"; r3.appendChild(bo); r3.appendChild(document.createTextNode(" These odds are boosted")); f.appendChild(r3);
      var msg = el("div", "pf-m", ""); f.appendChild(msg);
      var go = el("button", null, "Save"); go.type = "button";
      go.onclick = function () {
        var stake = parseFloat(st.value), o = String(od.value || "").replace(/\s/g, "");
        if (!(stake > 0) || !/^[+-]?\d{3,4}$/.test(o)) { msg.textContent = "Enter the stake in dollars and the odds, like +381 or -110."; return; }
        if (!/^[+-]/.test(o)) o = "+" + o;
        var txt = "I bet $" + stake + " at " + o + (bo.checked ? " boosted" : "");
        chat = chat.filter(function (x) { return x !== m; }); paint();
        talk(txt, null, null, txt);
      };
      f.appendChild(go);
      return f;
    }
    if (m.k === "chips") {
      var row = el("div", "chips");
      var picked = [];
      m.items.forEach(function (i) {
        var bt = el("button", null, i.label); bt.type = "button";
        if (m.multi) {
          bt.onclick = function () { var k = picked.indexOf(i); if (k >= 0) { picked.splice(k, 1); bt.className = ""; bt.setAttribute("aria-pressed", "false"); } else { picked.push(i); bt.className = "on"; bt.setAttribute("aria-pressed", "true"); } };
          row.appendChild(bt); return;
        }
        if (i.placed_form) { bt.onclick = function () { if (!chat.some(function (x) { return x.k === "placedform"; })) { chat.push({ k: "placedform" }); save(); paint(); } }; row.appendChild(bt); return; }
        bt.onclick = function () {
          if (i.fun && i.turn === "funnel:watch") { watchBet(i.fun); return; }
          if (i.fun) { chat.push({ who: "me", text: i.label }); paint(); fetch("/api/ask/funnel/bet?why=place&key=" + encodeURIComponent(i.fun.key) + "&game_key=" + encodeURIComponent(i.fun.game_key || "")).then(function (r) { return r.json(); }).then(function (r) { if (r.blocks) { addBlocks(r.blocks); save(); paint(); } }); return; }
          talk(i.turn, null, null, i.label);
        };
        row.appendChild(bt);
      });
      if (m.multi) {
        var dn = el("button", "done", m.multi.done || "Done"); dn.type = "button";
        dn.onclick = function () { if (!picked.length) return; talk((m.multi.prefix || "") + picked.map(function (x) { return x.turn; }).join(" "), null, null, "Keep: " + picked.map(function (x) { return x.label; }).join(", ")); };
        row.appendChild(dn);
      }
      return row;
    }
    if (m.k === "ticket") { var tk = el("div", "tk", m.text); return tk; }
    if (m.k === "leg") {
      var i = m.item, card = el("div", "legc" + (i.disagree ? " chk" : ""));
      var top = el("div", "legtop");
      top.appendChild(el("div", "legname", i.text));
      var bookmain = i.main === "book" && i.p_market != null;           // option A: the book's chance is the main number, ours sits beside it
      var nonum = bookmain || (i.p_ours == null && i.p_market != null);      // no tested number (an anytime touchdown): the book's chance is shown as the book's, not as ours
      var big = el("div", "legp" + (nonum ? " bk" : ""), nonum ? pc(i.p_market) + " book" : pc(i.p_ours)); top.appendChild(big); card.appendChild(top);
      var meta = el("div", "legmeta");
      if (i.p_market != null && !nonum) meta.appendChild(el("span", null, "books " + pc(i.p_market)));
      if (bookmain && i.p_ours != null) meta.appendChild(el("span", null, "ours " + pc(i.p_ours) + " (no better)"));
      else if (nonum) meta.appendChild(el("span", null, "no tested number"));
      if (i.price == null) meta.appendChild(el("span", "legprice", "no price saved"));
      if (i.price != null) meta.appendChild(el("span", "legprice", money(i.price) + " " + bookName(i.book) + (i.pulled_min != null ? " \u00b7 pulled " + i.pulled_min + " min ago" : "")));
      if (i.disagree) meta.appendChild(el("span", "legchk", "check"));
      card.appendChild(meta);
      var bar = el("div", "bar"), fill = el("i"); fill.style.width = Math.round(((nonum ? i.p_market : i.p_ours) || 0) * 100) + "%"; bar.appendChild(fill); card.appendChild(bar);
      if (i.alert) card.appendChild(el("div", "legalert", i.alert));
      if (i.lead) card.appendChild(el("div", "legwhy", i.lead));
      return card;
    }
    if (m.k === "story") {
      var st = el("div", "story");
      m.lines.forEach(function (l) { var r = el("div", "stline"); if (l.label) r.appendChild(el("span", "stl", l.label)); r.appendChild(el("span", "stt", cap(l.text))); st.appendChild(r); });
      return st;
    }
    if (m.k === "detail") { var d = el("details", "bub"); d.appendChild(el("summary", null, m.title)); m.lines.forEach(function (l) { d.appendChild(el("div", "muted", l)); }); return d; }
    var lt = m.who === "me" ? null : liveShape(String(m.text || ""));
    if (lt) return lt;
    var b = el("div", "bub " + (m.who === "me" ? "me" : "bot"));
    String(m.text || "").split("\n").forEach(function (ln) { b.appendChild(el("div", null, ln)); });
    if (m.add) { var add = el("button", null, "Add this leg"); add.type = "button"; add.onclick = function () { talk("", "add", m.add); }; b.appendChild(add); }
    return b;
  }
  // Live replies are plain text from the server. The ticket's own lines are laid out as the pregame ones are (one card per leg, the ticket line on top); the words and
  // numbers are the server's, only moved. Anything that does not match exactly stays an ordinary bubble.
  function liveShape(t) {
    var lines = t.split("\n"), legRe = /^([^:]+): (has [^.]*?(?:\.[^.]*?)*?)\.? About (\d+)%(, from about \d+ close past spots)?\.?$/;
    if (/^(Ticket: about \d+%|All \d+ together: about \d+%)/.test(t) && lines.length === 1) return el("div", "tk", t);
    if (/^[A-Z][A-Za-z .]+ \d+, [A-Z][A-Za-z .]+ \d+, /.test(t) && lines.length === 1) return el("div", "bub bot score", t);
    var doneRe = /^([^:]+): (lost|made)\b(.*)$/;
    if (!lines.length || !lines.every(function (l) { return legRe.test(l) || doneRe.test(l); })) return null;
    var wrap = el("div", "legs");
    lines.forEach(function (l) {
      var dm = doneRe.exec(l);
      if (dm && !legRe.test(l)) {
        var dc = el("div", "legc " + (dm[2] === "lost" ? "lost" : "made")), dt = el("div", "legtop");
        dt.appendChild(el("div", "legname", dm[1])); dt.appendChild(el("div", "legp", dm[2] === "lost" ? "Lost" : "Made")); dc.appendChild(dt);
        dc.appendChild(el("div", "legwhy", cap(dm[3].trim().replace(/^\((\d+)\);?\s*/, "Finished with $1; ").replace(/^[;:,] ?/, "")) || cap(l)));
        wrap.appendChild(dc); return;
      }
      var mm = legRe.exec(l), card = el("div", "legc"), top = el("div", "legtop");
      top.appendChild(el("div", "legname", mm[1])); top.appendChild(el("div", "legp", mm[3] + "%")); card.appendChild(top);
      var bar = el("div", "bar"), fill = el("i"); fill.style.width = mm[3] + "%"; bar.appendChild(fill); card.appendChild(bar);
      card.appendChild(el("div", "legwhy", cap(mm[2]) + "." + (mm[4] ? " Early in the game: " + mm[4].replace(/^, /, "") + "." : "")));
      wrap.appendChild(card);
    });
    return wrap;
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
  // A reply that carries a ticket is laid out ticket first: the "All N together" line on top, one card per leg (player, line, our chance, the books' chance, the price and
  // where it is from, the reason), then the game reasons under it as short labelled lines. Every number is the server's own text, only moved: nothing is recomputed here.
  function cap(x) { x = String(x || ""); return x.charAt(0).toUpperCase() + x.slice(1); }
  function bookName(b) { b = String(b || ""); return b.toLowerCase() === "draftkings" ? "DraftKings" : cap(b); }
  function storyLines(t) {
    var parts = String(t).split(/(?=(?:Run game|Pass game|Weather|Injuries):)/), out = [];
    parts.forEach(function (seg, i) {
      seg = seg.trim(); if (!seg) return;
      var m = /^(Run game|Pass game|Weather|Injuries):\s*([\s\S]*)$/.exec(seg);
      out.push(m ? { label: m[1], text: m[2].trim() } : { label: i === 0 ? "The game" : "", text: seg });
    });
    return out;
  }
  function addBlocks(blocks) {
    var hasLegs = blocks.some(function (b) { return b.type === "legs"; }), before = [], after = [], seenLegs = false;
    if (hasLegs) {
      blocks.forEach(function (b) { if (b.type === "legs") seenLegs = true; else if (!seenLegs && b.type === "text") before.push(b); else after.push(b); });
      var head = null; after = after.filter(function (b) { if (!head && b.type === "text" && /^All \d+ together/.test(b.text)) { head = b; return false; } return true; });
      var legsBlock = blocks.filter(function (b) { return b.type === "legs"; })[0];
      if (head) chat.push({ k: "ticket", text: head.text });
      legsBlock.items.forEach(function (i) { chat.push({ k: "leg", item: i }); });
      before.forEach(function (b) { chat.push({ k: "story", lines: storyLines(localTimes(b.text)) }); });
      blocks = after;
    }
    blocks.forEach(function (b) {
      if (b.type === "text") chat.push({ who: "bot", text: localTimes(b.text) });
      else if (b.type === "verdict") chat.push({ who: "bot", text: b.text });
      else if (b.type === "legs") b.items.forEach(function (i) { chat.push({ k: "leg", item: i }); });
      else if (b.type === "detail") chat.push({ k: "detail", title: b.title, lines: b.lines });
      else if (b.type === "pick") { chat.push({ who: "bot", text: b.text, add: b.add }); }
      else if (b.type === "buttons") chat.push({ k: "chips", items: b.items, multi: b.multi || null });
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
      if (r.blocks.length === 1 && r.blocks[0].type === "text" && /^Which game\?/.test(r.blocks[0].text)) r.blocks = [{ type: "text", text: "No NFL or NBA games are available to build a ticket on right now." }];   // never a question with nothing to tap
      tstate = r.state; addBlocks(r.blocks); save(); paint(); $("aqOut").textContent = "";   // the chat answered: drop a stale old-engine panel
      if (followable() && !follower) startFollow();
      return true;
    }).catch(function () { wait.remove(); return null; });
  }
  post("/api/ask/talk", { text: "", tap: "ping", state: null }).then(function (r) {
    if (r && r.enabled) {
      talkOn = true; paint();
      var b = el("button", "alt", "Build a ticket"); b.type = "button"; b.onclick = function () { talk("open", null, null, "Build a ticket"); }; $("aqForm").appendChild(b);
      if (followable()) startFollow();
      cpStart();
    }
  }).catch(function () { /* off */ });

  // ---- LIVE COLLEGE TOTALS: always at the top of Ask (own panel, not mixed with NFL/NBA). The list of games -> ONE game card that updates in place -> bet buttons
  // (Fanatics line and price filled in) -> the bet answer in a panel under the read. Display only; the card never makes a bet call.
  var CP = { league: "ncaamb", sel: null, seg: "g", showAll: false, manual: false, list: null, card: null, timer: null };
  var CP_PRE_SHOWN = 12; CP.tick = 0;
  function fmtP(p) { return p == null ? "price not saved" : (p > 0 ? "+" + p : String(p)); }
  function cpBox() {
    var b = $("aqCollege");
    if (!b) { b = el("section", "cp"); b.id = "aqCollege"; var sub = document.querySelector(".hero .sub"); if (sub) sub.insertAdjacentElement("afterend", b); else $("aqForm").insertAdjacentElement("beforebegin", b); }
    return b;
  }
  function cpBtn(label, cls, fn) { var b = el("button", cls || null, label); b.type = "button"; b.onclick = fn; return b; }
  function cpTip(g) { return g.tip ? new Date(g.tip).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "time not listed"; }
  function ageAgo(s) { return ageShort(s).replace(" old", " ago"); }
  // "last moved X ago, checked Y ago" when the writer records our check time; else the old single age. A book our latest pull did not list is "not offering it".
  function cpAge(o) {
    if (o.gone) return "not offering this total in our latest check";
    if (o.seen_age_s != null && o.age_s != null) return "last moved " + ageAgo(o.age_s) + ", checked " + ageAgo(o.seen_age_s);
    return o.age_s != null ? ageShort(o.age_s) : "";
  }
  function cpQuote(q, live) {
    if (!q) return live ? "Fanatics total not in our feed right now: check your screen" : "Fanatics total not in our feed yet: check your screen";
    if (q.gone) return (q.fanatics ? "Fanatics" : (q.book || "Another book") + " (not Fanatics)") + " is not offering a total in our latest check";
    if (q.stale) return (q.fanatics ? "Fanatics" : "Another book (not Fanatics)") + " total is " + ageShort(q.age_s) + ": not shown";
    return (q.fanatics ? "Fanatics total " : "Fanatics total not in our feed; " + (q.book || "another book") + " (not Fanatics) total ") + q.line + " (over " + fmtP(q.over) + ", under " + fmtP(q.under) + ")" + (q.age_s != null ? ", " + cpAge(q) : "");
  }
  var CP_FLAG_RANK = { qualifies: 0, weaker: 1, fails_fanatics: 2, close: 3 };
  function cpFlag(fl, full) {
    if (!fl) return null;
    var d = el("div", "cp-flag cp-flag-" + fl.state); d.appendChild(el("div", "cp-flag-t", fl.title));
    (full ? fl.lines : (fl.still_s ? fl.lines.slice(0, 2) : [fl.lines[0]])).forEach(function (t) { d.appendChild(el("p", null, t)); });
    if (!fl.alt) return d;
    var w = el("div", "cp-flagwrap"); w.appendChild(d);
    var a = el("div", "cp-flag cp-flag-alt" + (fl.alt.outlier ? " cp-flag-outlier" : "")); a.appendChild(el("div", "cp-flag-t", fl.alt.title));
    (full ? fl.alt.lines : [fl.alt.lines[0]].concat(fl.alt.outlier ? [fl.alt.lines[fl.alt.lines.length - 2]] : [])).forEach(function (t) { a.appendChild(el("p", null, t)); });
    w.appendChild(a); return w;
  }
  function cpPreName(row, g) {      // a college basketball pregame row with a simulation opens its card; every other row stays text
    if ((CP.league === "ncaamb" || CP.league === "ncaaw") && g.pregame_read) row.appendChild(cpBtn(g.away + " @ " + g.home, "cp-open", function () { CP.sel = g.id; CP.pregame = true; CP.card = null; cpLoadCard(); }));
    else row.appendChild(el("div", "cp-name", g.away + " @ " + g.home));
  }
  function cpPaintList(box, r) {
    var live = r.games.filter(function (g) { return g.status === "live"; }), preAll = r.games.filter(function (g) { return g.status !== "live"; });
    var later = preAll.filter(function (g) { return g.day === "later"; }), pre = preAll.filter(function (g) { return g.day !== "later"; });     // `day` comes with the line fix; absent = all of today's list as before
    var nToday = r.counts && r.counts.today != null ? r.counts.today : pre.length, nLater = r.counts && r.counts.later != null ? r.counts.later : later.length;
    if (!live.length) box.appendChild(el("div", "cp-empty", "No " + (CP.league === "ncaaflive" ? "college football" : CP.league === "nhllive" ? "NHL" : CP.league === "nbalive" ? "NBA" : CP.league === "ncaaw" ? "women's college" : "men's college") + " game is live right now." + (pre.length ? " Next tip: " + cpTip(pre[0]) + "." : "")));
    live.sort(function (a, b) { var ra = a.flag ? CP_FLAG_RANK[a.flag.state] - (a.flag.alt ? 0.5 : 0) : 9, rb = b.flag ? CP_FLAG_RANK[b.flag.state] - (b.flag.alt ? 0.5 : 0) : 9; return ra - rb; });
    live.forEach(function (g) {
      var row = el("div", "cp-game");
      var b = cpBtn(g.away + " @ " + g.home, "cp-open", function () { CP.sel = g.id; CP.seg = "g"; CP.pv = null; cpLoadCard(); });
      row.appendChild(b);
      row.appendChild(el("div", "cp-score", g.away_pts + " - " + g.home_pts + "   " + g.clock));
      row.appendChild(el("div", "cp-sub", cpQuote(g.quote, true)));
      var fb = cpFlag(g.flag, false); if (fb) row.appendChild(fb);
      box.appendChild(row);
    });
    if (pre.length) {
      var d = el("details", "cp-pre"); var sm = el("summary", null, "Not started today (" + nToday + "): tip time and Fanatics pregame total, not live, no bet call"); d.appendChild(sm);
      pre.slice(0, CP.showAll ? pre.length : CP_PRE_SHOWN).forEach(function (g) {
        var row = el("div", "cp-pregame"); cpPreName(row, g);
        if (g.pregame_read) row.appendChild(el("div", "cp-sub", g.pregame_read));      // our number first, then the books' (when the server has a simulation for the game)
        row.appendChild(el("div", "cp-sub", "NOT LIVE. Tips " + cpTip(g) + ". " + cpQuote(g.quote, false) + "."));
        d.appendChild(row);
      });
      if (!CP.showAll && pre.length > CP_PRE_SHOWN) d.appendChild(cpBtn("Show all " + pre.length, "alt", function () { CP.showAll = true; d.open = true; cpPaint(); }));
      box.appendChild(d);
    }
    if (later.length) {          // later days, kept out of today's count
      var dl = el("details", "cp-pre"); dl.appendChild(el("summary", null, "Later days (" + nLater + ")"));
      later.slice(0, 40).forEach(function (g) { var row = el("div", "cp-pregame"); cpPreName(row, g); if (g.pregame_read) row.appendChild(el("div", "cp-sub", g.pregame_read)); row.appendChild(el("div", "cp-sub", "NOT LIVE. Tips " + cpTip(g) + ". " + cpQuote(g.quote, false) + ".")); dl.appendChild(row); });
      box.appendChild(dl);
    }
  }
  CP.pv = null; CP.stake = null; CP.typed = { side: "under", line: "", price: "", stake: "" };
  function cpRowsInto(parent, res) {
    var t = el("div", "cp-rows");
    (res.rows || []).forEach(function (r) { var row = el("div", "cp-row"); row.appendChild(el("span", "cp-rl", r.label)); row.appendChild(el("span", "cp-rt", r.text)); t.appendChild(row); });
    parent.appendChild(t);
    if (res.details && res.details.length) { var md = el("details", "cp-more"); md.appendChild(el("summary", null, "More detail (" + res.details.length + ")")); res.details.forEach(function (x) { md.appendChild(el("p", null, x)); }); parent.appendChild(md); }
  }
  function cpRowsUrl(b) {
    return "/api/ask/card_bet?league=ncaamb&id=" + encodeURIComponent(b.id || b.game) + "&seg=" + b.seg + "&side=" + b.side + "&line=" + encodeURIComponent(b.line) + "&price=" + (b.price == null ? "" : b.price) + "&stake=" + (b.stake || "");
  }
  function cpPreview(p) { CP.pv = p; CP.pv.res = null; cpPaint(); cpPreviewFetch(); }
  function cpPreviewFetch() {
    var p = CP.pv; if (!p) return;
    fetch(cpRowsUrl(p)).then(function (r) { return r.json(); }).then(function (r) {
      if (CP.pv !== p) return;
      p.res = r.available ? r : { rows: [{ label: "Chance", text: "That game is not live any more." }], details: [] }; cpPaint();
    }).catch(function () { if (CP.pv === p) { p.err = "Couldn't reach the app."; cpPaint(); } });
  }
  function fmtLine(x) { return (x > 0 ? "+" : "") + x; }
  function cpPaintSpread(box, c) {
    var sp = c.spreads || {}, keys = Object.keys(sp);
    if (!keys.length) { box.appendChild(el("div", "cp-empty", "No spread lines in our quotes for this game right now.")); return; }
    if (!sp[CP.seg]) CP.seg = keys[0];
    var tabs = el("div", "chips cp-tabs");
    keys.forEach(function (k) { tabs.appendChild(cpBtn(sp[k].label, k === CP.seg ? "on" : null, function () { CP.seg = k; cpPaint(); })); });
    box.appendChild(tabs);
    var s = sp[CP.seg], f = el("div", "cp-fan"), fan = s.fanatics;
    f.appendChild(el("div", "cp-fanlabel", "Fanatics " + s.label.toLowerCase() + " spread"));
    if (fan && !fan.gone) {
      f.appendChild(el("div", "cp-fanline", c.home_team + " " + fmtLine(fan.home_line) + "   |   " + c.away_team + " " + fmtLine(-fan.home_line)));
      f.appendChild(el("div", "cp-fanprices", c.home_team + " " + fmtP(fan.home_price) + "     " + c.away_team + " " + fmtP(fan.away_price)));
      f.appendChild(el("div", "cp-sub", fan.age_s != null ? "Fanatics: " + cpAge(fan) : ""));
    } else {
      f.appendChild(el("div", "cp-nofan", fan ? "Fanatics is not offering this spread in our latest check." : "Fanatics spread not in our feed right now: check your screen (it may be offered there)."));
      f.appendChild(el("div", "cp-sub", s.books.length ? "Other books are in the table below; they are NOT Fanatics, so check your Fanatics screen." : "No book has a fresh spread for this yet."));
    }
    box.appendChild(f);
    if (s.books_read && s.books_read.lines && s.books_read.lines.length) {
      var bp = el("div", "cp-read cp-booksread"); bp.appendChild(el("div", "cp-h", "What the BOOKS say" + (s.books_read.old ? " (all quotes old)" : "")));
      s.books_read.lines.forEach(function (x) { bp.appendChild(el("p", null, x)); }); box.appendChild(bp);
    }
    if (s.read && fan && !fan.gone) { var rd = el("div", "cp-read"); rd.appendChild(el("div", "cp-h", "Our read (no bet call)")); s.read.forEach(function (x) { rd.appendChild(el("p", null, x)); }); box.appendChild(rd); }
    box.appendChild(el("div", "cp-sub", "Spreads here are for reading the game only: no chance, no cash-out and no bet preview yet."));
    var d = el("details", "cp-books"); d.appendChild(el("summary", null, "All books for the " + s.label.toLowerCase() + " spread (" + s.books.length + ")"));
    if (s.books.length) {
      var t = el("table"), hr = el("tr"); ["Book", c.home_team, c.away_team, "Age"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
      s.books.forEach(function (b) { var tr = el("tr", b.fanatics ? "fan" : null); [b.book, fmtLine(b.home_line) + " (" + fmtP(b.home_price) + ")", fmtLine(-b.home_line) + " (" + fmtP(b.away_price) + ")", b.gone ? "not offering" : cpAge(b)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t.appendChild(tr); });
      d.appendChild(t);
    } else d.appendChild(el("div", "cp-sub", "No fresh quotes."));
    box.appendChild(d);
  }
  CP.mine = null; CP.saving = false; CP.savedMsg = null;
  function cpLoadMine() {
    return fetch("/api/ask/college_bets", { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (r) { CP.saving = !!r.saving; CP.mine = r.bets || []; }).catch(function () { /* keep */ });
  }
  function cpSaveRow(p) {      // an explicit tap writes ONE row to Ask's ledger (record only); nothing is placed
    var w = el("div", "cp-save");
    var sel = el("select"); [["fanatics", "Fanatics"], ["draftkings", "DraftKings"], ["fanduel", "FanDuel"], ["betmgm", "BetMGM"], ["other", "Another book"]].forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; sel.appendChild(op); });
    var info = el("div", "cp-sub", "Only tap this if you really placed it. It saves the bet to your Ask record (market, line, price, stake, book, time). Saving the same bet twice keeps one row." + (p.seg === "h1" ? " First-half totals are saved but not graded yet." : ""));
    var b = cpBtn("I placed this: save it", null, function () {
      b.disabled = true;
      fetch("/api/ask/card_bet/save", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id: p.id, seg: p.seg, side: p.side, line: p.line, price: p.price, stake: p.stake, book: sel.value, away: CP.card && CP.card.away || null, home: CP.card && CP.card.home || null }) })   // the names let a finished game still be saved (server reads them last)
        .then(function (r) { return r.json(); }).then(function (r) { CP.savedMsg = r.saved ? "Saved: " + r.selection : "Not saved: " + (r.why || "try again"); return cpLoadMine(); }).then(cpPaint)
        .catch(function () { CP.savedMsg = "Not saved: couldn't reach the app."; b.disabled = false; cpPaint(); });
    });
    w.appendChild(info); w.appendChild(sel); w.appendChild(b);
    if (CP.savedMsg) w.appendChild(el("div", "cp-sub", CP.savedMsg));
    return w;
  }
  function cpPaintMine(box) {
    if (!CP.saving || !CP.mine || !CP.mine.length) return;
    var d = el("details", "cp-mine"); d.appendChild(el("summary", null, "My saved college bets (" + CP.mine.length + ")"));
    CP.mine.forEach(function (m) { d.appendChild(el("div", "cp-sub", (m.selection || "") + " at " + fmtP(m.odds) + ", $" + m.stake + (m.book ? " at " + m.book : "") + ": " + m.result)); });
    box.appendChild(d);
  }
  // "My screen shows": type the score and clock from your screen; every chance on the card recalculates from them (the feed runs behind the real game).
  // a score box's placeholder: the team's name without its last word (the mascot), so the label is not cut off
  function shortSide(n) { n = String(n == null ? "" : n); return /^\d+$/.test(n) ? n : (n.replace(/\s+\S+$/, "") || n); }
  function cpScreenBox(box, c) {
    var w = el("details", "cp-screen"); var sc = CP.scr || {};
    if (CP.scr || CP.scrOpen) w.open = true;     // folded until asked for; stays open while the card is recalculated from what you typed
    w.addEventListener("toggle", function () { CP.scrOpen = w.open; });
    w.appendChild(el("summary", "cp-h", "My screen shows" + (CP.scr ? " (card recalculated from what you typed)" : " (the feed runs behind: type what you see)")));
    function inp(ph, v, wd) { var i = document.createElement("input"); i.type = "text"; i.inputMode = "numeric"; i.placeholder = ph; i.value = v == null ? "" : v; i.style.width = wd; i.style.marginRight = "6px"; return i; }
    var gm = ((CP.list && CP.list.games) || []).filter(function (x) { return String(x.id) === String(c.id || CP.sel); })[0] || {};     // the list row carries the short names
    var ia = inp(c.away_short || gm.away_short || shortSide(c.away), sc.a, "9em"), ih = inp(c.home_short || gm.home_short || shortSide(c.home), sc.h, "9em"), ic = inp("clock 12:34", sc.clock, "6em");
    var ip = document.createElement("select"); (CP.league === "ncaamb" ? [["1", "1st half"], ["2", "2nd half"]] : CP.league === "ncaaflive" ? [["1", "Q1"], ["2", "Q2"], ["3", "Q3"], ["4", "Q4"]] : CP.league === "nhllive" ? [["1", "P1"], ["2", "P2"], ["3", "P3"]] : [["1", "Q1"], ["2", "Q2"], ["3", "Q3"], ["4", "Q4"]]).forEach(function (o) { var op = document.createElement("option"); op.value = o[0]; op.textContent = o[1]; ip.appendChild(op); }); ip.value = sc.p || "1";
    [ia, ih, ic, ip].forEach(function (x) { w.appendChild(x); });
    w.appendChild(cpBtn("Recalculate", "on", function () {
      var a = ia.value.trim(), h = ih.value.trim(), k = ic.value.trim();
      if (!/^\d{1,3}$/.test(a) || !/^\d{1,3}$/.test(h) || !/^\d{1,2}:\d{2}$/.test(k)) { cpNote(w, "Type both scores as numbers and the clock like 12:34."); return; }
      CP.scr = { a: a, h: h, clock: k, p: ip.value }; cpLoadCard();
    }));
    if (CP.scr) w.appendChild(cpBtn("Back to the feed", null, function () { CP.scr = null; cpLoadCard(); }));
    box.appendChild(w);
  }
  function cpNote(w, t) { var n = w.querySelector(".cp-note"); if (!n) { n = el("div", "cp-sub cp-note"); w.appendChild(n); } n.textContent = t; }
  // A paragraph of our read with the key numbers bold and ranges, sample sizes and calibration notes small and muted. Text nodes only, never HTML.
  function cpRichP(text) {
    var p = el("p", null);
    var parts = window.SyBoardCard && window.SyBoardCard.readParts ? window.SyBoardCard.readParts(text) : [{ t: String(text), b: false, m: false }];
    parts.forEach(function (x) {
      if (x.b) p.appendChild(el("strong", null, x.t));
      else if (x.m) p.appendChild(el("span", "cp-muted", x.t));
      else p.appendChild(document.createTextNode(x.t));
    });
    return p;
  }
  // The first line of the read: our number against the market line, larger, with the server's bold parts. No headline from the server, no line.
  function cpHeadline(box, h) {
    if (!h || !h.parts || !h.parts.length) return;
    var d = el("div", "cp-headline");
    h.parts.forEach(function (x) { d.appendChild(x.b ? el("strong", null, x.t) : document.createTextNode(String(x.t))); });
    box.appendChild(d);
    if (h.note) box.appendChild(el("div", "cp-sub cp-headnote", String(h.note)));
    ["detail", "disagree"].forEach(function (k) { if (typeof h[k] === "string" && h[k]) box.appendChild(el("div", "cp-sub cp-headnote", h[k])); });
  }
  // "I placed a bet" on this game, every sport, live or not: the one shared form (desk/placed_form.js), kept alive across repaints, game filled in.
  function cpPlacedForm(box, away, home) {
    var PL = window.SyPlaced; if (!PL || !CP.sel) return;
    var wrap = el("div", "cp-placed");
    PL.mount(wrap, CP.league + ":" + CP.sel, { league: CP.league, gameId: CP.sel, away: away, home: home, seg: CP.seg });
    box.appendChild(wrap);
  }
  function cpPaintPregame(box, c) {
    box.appendChild(cpBtn("\u2190 All games", "cp-back", function () { CP.sel = null; CP.card = null; CP.pregame = false; cpPaint(); }));
    if (!c || !c.available) { box.appendChild(el("div", "cp-empty", (c && c.why) || "Loading...")); return; }
    box.appendChild(el("div", "cp-title", c.away + " @ " + c.home));
    box.appendChild(el("div", "cp-sub", "Starts at " + cpTip(c) + ". Not started yet."));
    cpPlacedForm(box, c.away, c.home);
    ((c.our_number && c.our_number.sections) || []).forEach(function (sec) { var oc = el("div", "cp-card"); oc.appendChild(el("div", "cp-flag-t", sec.h)); (sec.lines || []).forEach(function (t) { oc.appendChild(el("div", "cp-sub", t)); }); box.appendChild(oc); });
    if (c.season_record && c.season_record.lines) { var sr = el("div", "cp-card"); sr.appendChild(el("div", "cp-flag-t", c.season_record.title || "Our record so far")); c.season_record.lines.forEach(function (t) { sr.appendChild(el("div", "cp-sub", t)); }); box.appendChild(sr); }
  }
  function cpPaintCard(box, c) {
    if (CP.pregame) return cpPaintPregame(box, c);
    box.appendChild(cpBtn("\u2190 All live games", "cp-back", function () { CP.sel = null; CP.card = null; CP.scr = null; cpPaint(); }));
    if (!c || !c.available) { box.appendChild(el("div", "cp-empty", (c && c.why) || "That game is not on right now.")); return; }
    box.appendChild(el("div", "cp-title", c.away + " @ " + c.home));
    box.appendChild(el("div", "cp-bigscore", c.away_pts + " - " + c.home_pts));
    box.appendChild(el("div", "cp-sub", c.clock + ". " + c.points + " points so far." + (c.final ? " Not live any more." : "")));
    cpPlacedForm(box, c.away, c.home);
    if (!c.final) cpScreenBox(box, c);
    var cf = cpFlag(c.flag, true); if (cf) box.appendChild(cf);
    var mk = el("div", "chips cp-mkt");      // Total or Spread (display only; bets are previewed on the total)
    [["total", "Total"], ["spread", "Spread"]].forEach(function (o) { mk.appendChild(cpBtn(o[1], (CP.mkt || "total") === o[0] ? "on" : null, function () { CP.mkt = o[0]; CP.pv = null; cpPaint(); })); });
    box.appendChild(mk);
    if (CP.mkt === "spread") { cpPaintSpread(box, c); return; }
    var segs = c.segments || {}, keys = Object.keys(segs);
    if (!segs[CP.seg]) CP.seg = keys[0];
    var tabs = el("div", "chips cp-tabs");
    keys.forEach(function (k) { var t = cpBtn(segs[k].label, k === CP.seg ? "on" : null, function () { CP.seg = k; CP.pv = null; cpPaint(); }); tabs.appendChild(t); });
    box.appendChild(tabs);
    var s = segs[CP.seg]; if (!s) return;
    cpHeadline(box, s.headline);
    var fanGone = !!(s.fanatics && s.fanatics.gone), fan = fanGone ? null : s.fanatics, f = el("div", "cp-fan");
    if (fan) {
      f.appendChild(el("div", "cp-fanlabel", "Fanatics " + s.label.toLowerCase() + " total"));
      f.appendChild(el("div", "cp-fanline", String(fan.line)));
      f.appendChild(el("div", "cp-fanprices", "Over " + fmtP(fan.over) + "     Under " + fmtP(fan.under)));
      f.appendChild(el("div", "cp-sub", fan.gone ? "Fanatics is not offering this total in our latest check: the number above is its last one, not live." : (fan.age_s != null ? "Fanatics: " + cpAge(fan) : "")));
    } else {
      f.appendChild(el("div", "cp-fanlabel", "Fanatics " + s.label.toLowerCase() + " total"));
      f.appendChild(el("div", "cp-nofan", fanGone ? "Fanatics is not offering this total in our latest check." : "Fanatics total not in our feed right now: check your screen (it may be offered there)."));
      f.appendChild(el("div", "cp-sub", s.books.length ? "Other books are in the table below; they are NOT Fanatics, so check your Fanatics screen." : "No book has a fresh line for this yet."));
    }
    box.appendChild(f);
    // `chosen` comes with the line fix: its own note says which book's line is shown and why. null = no sportsbook has a line. Absent = the page is exactly as before.
    if (s.chosen && s.chosen.note) box.appendChild(el("div", "cp-sub cp-chosen", String(s.chosen.note)));
    else if (s.chosen === null) box.appendChild(el("div", "cp-sub cp-chosen", "No sportsbook has a line for this segment right now."));
    if (s.basis) box.appendChild(el("div", "cp-sub cp-basis", s.basis));
    if (s.ours && s.ours.length) {       // OUR data first: this game, our pregame number, our past-game table; then the books
      var op = el("div", "cp-read cp-ours"); op.appendChild(el("div", "cp-h", "What OUR data says (not shown to beat the books)"));
      var tr = { early: false, fouls: false }; CP.tidySeen = tr; (window.SyBoardCard ? window.SyBoardCard.tidyRead(s.ours, tr) : s.ours).forEach(function (x) { op.appendChild(cpRichP(x)); }); box.appendChild(op);
    }
    if (s.books_read && s.books_read.lines && s.books_read.lines.length) {
      var bp = el("div", "cp-read cp-booksread"); bp.appendChild(el("div", "cp-h", "What the BOOKS say" + (s.books_read.old ? " (all quotes old)" : "")));
      s.books_read.lines.forEach(function (x) { bp.appendChild(el("p", null, x)); }); box.appendChild(bp);
    }
    var rd = el("div", "cp-read"); rd.appendChild(el("div", "cp-h", "Pace read (no bet call)"));
    (window.SyBoardCard ? window.SyBoardCard.tidyRead(s.read, (s.ours && s.ours.length && CP.tidySeen) || { early: false, fouls: false }) : s.read).forEach(function (x) { rd.appendChild(el("p", null, x)); });
    box.appendChild(rd);
    // bet buttons: tapping only PREVIEWS (nothing is saved or logged); saving to the Ask ledger comes later
    if (CP.league === "ncaaw" || CP.league === "nbalive" || CP.league === "nhllive" || CP.league === "ncaaflive") { box.appendChild(el("div", "cp-sub", (CP.league === "ncaaflive" ? "College football games: " : CP.league === "nhllive" ? "NHL games: " : CP.league === "nbalive" ? "NBA games: " : "Women's games: ") + "a Fanatics line is shown only when it is in our feed (it may still be offered on your screen), and bet previews are not built for these games yet. This card is the pace read and the books' totals only.")); var wd = el("details", "cp-books"); wd.appendChild(el("summary", null, "All books for the " + s.label.toLowerCase() + " (" + s.books.length + ")")); s.books.forEach(function (b) { wd.appendChild(el("div", "cp-sub", b.book + ": " + b.line + " (over " + fmtP(b.over) + ", under " + fmtP(b.under) + "), " + (b.gone ? "not offering" : cpAge(b)))); }); box.appendChild(wd); return; }
    var bet = el("div", "cp-bet"); bet.appendChild(el("div", "cp-h", fan ? "Bet on this total" : "What does Fanatics show you?"));
    var line = fan ? fan.line : null;
    function stakeRow() {
      var st = el("div", "chips"); st.appendChild(el("span", "cp-sub", "Stake "));
      [25, 50, 100, 250].forEach(function (n) { st.appendChild(cpBtn("$" + n, CP.stake === n ? "on" : null, function () { CP.stake = n; if (CP.pv) { CP.pv.stake = n; cpPreviewFetch(); } else cpPaint(); })); });
      return st;
    }
    if (!fan && !CP.manualTouched) CP.manual = true;      // no Fanatics line: open the type-it-in form straight away
    if (fan && !CP.manual) {
      var sides = el("div", "chips");
      [["under", "Under " + fan.line + " (" + fmtP(fan.under) + ")", fan.under], ["over", "Over " + fan.line + " (" + fmtP(fan.over) + ")", fan.over]].forEach(function (o) {
        sides.appendChild(cpBtn(o[1], CP.pv && CP.pv.side === o[0] && CP.pv.seg === CP.seg ? "on" : null, function () { cpPreview({ id: c.id, seg: CP.seg, side: o[0], line: fan.line, price: o[2], stake: CP.stake }); }));
      });
      bet.appendChild(sides); bet.appendChild(stakeRow());
    } else if (!fan && !CP.manual) { bet.appendChild(el("div", "cp-sub", "Type the line and price you see on Fanatics: you get the chance range, what the price needs and a price check BEFORE you bet. If you bet, one tap saves it.")); }
    bet.appendChild(cpBtn(CP.manual ? (fan ? "Use the Fanatics line instead" : "Close") : (fan ? "Type a different line and price" : "Type the Fanatics line and price"), "alt", function () { CP.manualTouched = true; CP.manual = !CP.manual; CP.pv = null; cpPaint(); }));
    if (CP.manual) {
      var form = el("div", "cp-form");
      var iSide = el("select"); ["under", "over"].forEach(function (x) { var o = el("option", null, x); o.value = x; iSide.appendChild(o); }); iSide.value = CP.typed.side || "under";
      var iLine = el("input"); iLine.type = "text"; iLine.inputMode = "decimal"; iLine.placeholder = "Line, e.g. " + (line != null ? line : "71.5"); iLine.value = CP.typed.line;
      var iPrice = el("input"); iPrice.type = "text"; iPrice.inputMode = "numeric"; iPrice.placeholder = "Price, e.g. -110"; iPrice.value = CP.typed.price;
      var iStake = el("input"); iStake.type = "text"; iStake.inputMode = "decimal"; iStake.placeholder = "Stake, e.g. 50"; iStake.value = CP.typed.stake;
      [iSide, iLine, iPrice, iStake].forEach(function (x) { form.appendChild(x); });
      form.appendChild(cpBtn("Check this price", null, function () {
        CP.typed = { side: iSide.value, line: iLine.value, price: iPrice.value, stake: iStake.value };
        var l = parseFloat(iLine.value), p = String(iPrice.value).replace(/\s/g, ""), sk = parseFloat(iStake.value);
        if (isNaN(l) || !/^[+-]?\d{3,4}$/.test(p) || isNaN(sk)) { CP.pv = { id: c.id, seg: CP.seg, err: "Type the line (a number), the price (like -110) and the stake." }; cpPaint(); return; }
        cpPreview({ id: c.id, seg: CP.seg, side: iSide.value, line: l, price: parseInt(p, 10), stake: sk });
      }));
      bet.appendChild(form);
    }
    box.appendChild(bet);
    if (CP.pv && CP.pv.seg === CP.seg) {
      var pv = el("div", "cp-ans"); pv.appendChild(el("div", "cp-h", "Preview: nothing is saved"));
      if (CP.pv.err) pv.appendChild(el("p", null, CP.pv.err));
      else if (!CP.pv.res) pv.appendChild(el("p", null, "Working it out..."));
      else {
        pv.appendChild(el("div", "cp-sub", (CP.pv.seg === "h1" ? "1st half " : "Full game ") + CP.pv.side + " " + CP.pv.line + (CP.pv.price != null ? " at " + fmtP(CP.pv.price) : "") + (CP.pv.stake ? ", $" + CP.pv.stake : ", no stake chosen")));
        cpRowsInto(pv, CP.pv.res);
        if (!CP.pv.stake) pv.appendChild(el("div", "cp-sub", "Pick a stake to see the cash-out and hedge."));
        else if (CP.pv.price != null && CP.saving) pv.appendChild(cpSaveRow(CP.pv));
      }
      box.appendChild(pv);
    }
    // other books, small table
    var d = el("details", "cp-books"); d.appendChild(el("summary", null, "All books for the " + s.label.toLowerCase() + " (" + s.books.length + ")"));
    if (s.books.length) {
      var t = el("table"), hr = el("tr"); ["Book", "Line", "Over", "Under", "Age"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
      s.books.forEach(function (b) { var tr = el("tr", b.fanatics ? "fan" : null); [b.book, b.line, fmtP(b.over), fmtP(b.under), b.gone ? "not offering" : cpAge(b)].forEach(function (x) { tr.appendChild(el("td", null, String(x))); }); t.appendChild(tr); });
      d.appendChild(t);
    } else d.appendChild(el("div", "cp-sub", "No fresh quotes."));
    box.appendChild(d);
    box.appendChild(el("div", "cp-sub cp-updates", "Updates by itself every 15 seconds. College quotes can be a minute or more behind the book."));
  }
  // ---- all-sports opening list: games and lines from saved data, Fanatics first, no picks ----
  var BD = { nba: 1, nhl: 1, ncaaf: 1, nfl: 1, soccer: 1 };
  function bdPrice(p) { return p == null ? "-" : (p > 0 ? "+" + Math.round(p) : String(Math.round(p))); }
  function bdSgn(x) { return x == null ? "" : (x > 0 ? "+" + x : String(x)); }
  function bdStart(g) { var st = g.start || g.commence; return st ? new Date(st).toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }) : "time not listed"; }
  function bdWhen(v) { return v && v.seen_age_s != null ? ", checked " + ageAgo(v.seen_age_s) + (v.stale ? " (old)" : "") : ""; }
  function bdText(g, k, v) {
    var r = v.fanatics, who = "Fanatics";
    if (!r && v.other) { r = v.other; who = "Fanatics line not in our feed (check your screen); " + (r.book_name || r.book) + " (not Fanatics)"; }
    if (!r) return null;
    var body;
    if (k === "ml") body = g.away + " " + bdPrice(r.away) + ", " + g.home + " " + bdPrice(r.home) + (r.draw != null ? ", draw " + bdPrice(r.draw) : "");
    else if (k === "spread") body = g.home + " " + bdSgn(r.home_line) + " (" + bdPrice(r.home_price) + "), " + g.away + " " + bdSgn(r.home_line == null ? null : -r.home_line) + " (" + bdPrice(r.away_price) + ")";
    else body = "total " + r.line + " (over " + bdPrice(r.over) + ", under " + bdPrice(r.under) + ")";
    if (g.board_only) who = "Board price (book not named)";
    return who + ": " + body + bdWhen(r);
  }
  var BD_LABEL = { ml: "Moneyline", spread: "Spread", total: "Total" };
  function bdLines(parent, g) {
    if (!g.has_lines) { parent.appendChild(el("div", "cp-sub", CP.league === "nba" && g.status === "pre" ? "No lines saved yet: NBA lines post overnight." : "No lines saved for this game yet.")); return; }
    ["ml", "spread", "total"].forEach(function (k) {
      var v = g.lines[k], t = bdText(g, k, v);
      parent.appendChild(el("div", "cp-sub", t ? BD_LABEL[k] + " - " + t : BD_LABEL[k] + " - Fanatics line not in our feed, check your screen"));
    });
  }
  function bdPaintList(box, r) {
    if (!r || !r.available) { box.appendChild(el("div", "cp-empty", (r && r.why) || "This sport's board has not been written yet.")); return; }
    if (!r.games.length) box.appendChild(el("div", "cp-empty", "No games on the saved schedule right now."));
    ["live", "pre", "later", "final"].forEach(function (st) {
      // `day` ("today" | "later") and `counts` come with the line fix; absent = the list as before
      var gs = r.games.filter(function (g) { return st === "later" ? (g.status === "pre" && g.day === "later") : st === "pre" ? (g.status === "pre" && g.day !== "later") : g.status === st; }); if (!gs.length) return;
      var n = st === "pre" && r.counts && r.counts.today != null ? r.counts.today : st === "later" && r.counts && r.counts.later != null ? r.counts.later : gs.length;
      box.appendChild(el("div", "cp-sub", { live: "Live now", pre: (r.counts || r.games.some(function (g) { return g.day; })) ? "Not started today" : "Not started", later: "Later days", final: "Finished" }[st] + " (" + n + ")"));
      gs.forEach(function (g) {
        var row = el("div", "cp-game");
        row.appendChild(cpBtn(g.away + " @ " + g.home, "cp-open", function () { CP.sel = g.id; CP.pv = null; bdLoadCard(); }));
        row.appendChild(el("div", "cp-score", st === "pre" ? bdStart(g) : g.away_pts + " - " + g.home_pts + "   " + (g.detail || "")));
        bdLines(row, g);
        box.appendChild(row);
      });
    });
    box.appendChild(el("div", "cp-sub", r.no_rule));
  }
  function bdPaintCard(box, c) {
    box.appendChild(cpBtn("Back to the list", "alt cp-backlist", function () { CP.sel = null; CP.card = null; cpPaint(); }));
    if (!c || !c.available) { box.appendChild(el("div", "cp-empty", (c && c.why) || "Loading...")); return; }
    var g = c.game; box.appendChild(el("h3", null, g.away + " @ " + g.home));
    box.appendChild(el("div", "cp-sub", g.status === "pre" ? "Starts " + bdStart(g) : g.away_pts + " - " + g.home_pts + "   " + (g.detail || "")));
    if (window.SyGamePage) window.SyGamePage.link(box, CP.league, g.id, "Full game page");   // right under the teams and score; shows only when the page is on and has this game
    cpPlacedForm(box, g.away, g.home);
    if (!g.has_lines) box.appendChild(el("div", "cp-sub", "No lines saved for this game yet."));
    var BC = window.SyBoardCard, an = BC && BC.ageNote(g.lines);
    if (c.pregame_read) { var pr = el("div", "cp-card"); pr.appendChild(el("div", "cp-flag-t", "Our read")); pr.appendChild(el("div", "cp-sub", String(c.pregame_read))); box.appendChild(pr); }   // shows only when the server sends one
    [c.our_live, c.our_number].forEach(function (blk) {      // our number first, then the books' number and the gap, then why and how it has measured (the server sends these only when it has our number)
      if (!blk || !blk.sections) return;
      blk.sections.forEach(function (sec) { var oc = el("div", "cp-card"); oc.appendChild(el("div", "cp-flag-t", sec.h)); (sec.lines || []).forEach(function (t) { oc.appendChild(el("div", "cp-sub", t)); }); box.appendChild(oc); });
    });
    if (c.availability && c.availability.lines) { var av = el("div", "cp-card"); av.appendChild(el("div", "cp-flag-t", c.availability.title || "Who is out")); c.availability.lines.forEach(function (t) { av.appendChild(el("div", "cp-sub", t)); }); box.appendChild(av); }
    if (c.season_record && c.season_record.lines) { var sr = el("div", "cp-card"); sr.appendChild(el("div", "cp-flag-t", c.season_record.title || "Our season record")); c.season_record.lines.forEach(function (t) { sr.appendChild(el("div", "cp-sub", t)); }); box.appendChild(sr); }      // hidden until the evaluation file exists
    if (an) box.appendChild(el("div", "cp-sub" + (an.old ? " cp-bad" : ""), an.text));
    ["ml", "spread", "total"].forEach(function (k) {
      var v = g.lines[k]; if (!v.all || !v.all.length) return;
      var d = el("div", "cp-card"); d.appendChild(el("div", "cp-flag-t", BD_LABEL[k]));
      var mr = BC && BC.marketRow(g, k, v.summary);
      if (mr) {
        d.appendChild(el("div", "cp-sub fan", mr.fanatics)); mr.others.forEach(function (t) { d.appendChild(el("div", "cp-sub", t)); }); if (mr.note) d.appendChild(el("div", "cp-sub", mr.note));
        var det = el("details", "cp-books"); det.appendChild(el("summary", null, "All " + v.all.length + " books"));
        v.all.forEach(function (r) { var tr = el("div", "cp-sub" + (String(r.book).toLowerCase() === "fanatics" ? " fan" : "")); var t = bdText(g, k, { fanatics: r, other: null }); tr.textContent = (String(r.book).toLowerCase() === "fanatics" ? "Fanatics" : (r.book_name || r.book)) + ": " + (t || "").replace(/^[^:]*: /, ""); det.appendChild(tr); });
        d.appendChild(det); box.appendChild(d); return;
      }
      v.all.forEach(function (r) {
        var tr = el("div", "cp-sub" + (String(r.book).toLowerCase() === "fanatics" ? " fan" : ""));
        var one = { fanatics: r, other: null }; var t = bdText(g, k, one);
        tr.textContent = (String(r.book).toLowerCase() === "fanatics" ? "" : (r.book_name || r.book) + " (not Fanatics): ") + (t || "").replace(/^[^:]*: /, "");
        d.appendChild(tr);
      });
      box.appendChild(d);
    });
    if (!c.season_record) { var nr = el("div", "cp-sub cp-norule", c.no_rule); nr.style.fontSize = "0.8em"; nr.style.opacity = "0.7"; box.appendChild(nr); }      // small, and gone wherever a record is shown
  }
  function bdLoadCard() {
    return fetch("/api/ask/board_card?league=" + CP.league + "&id=" + encodeURIComponent(CP.sel)).then(function (r) { return r.json(); }).then(function (c) { CP.card = c; cpPaint(); }).catch(function () { /* keep */ });
  }
  function bdLoadList() {
    fetch("/api/ask/board_tabs").then(function (r) { return r.json(); }).then(function (t) { CP.tabs = (t && t.tabs) || null; if (!CP.sel) cpPaint(); }).catch(function () { /* off */ });
    return fetch("/api/ask/board?league=" + CP.league).then(function (r) { return r.json(); }).then(function (r) { CP.list = r; if (CP.sel) bdLoadCard(); else cpPaint(); }).catch(function () { /* off */ });
  }
  function cpPaint() {
    var box = cpBox(); var open = box.querySelector("details.cp-books"), wasOpen = open && open.open;
    box.textContent = "";
    var isBd = !!BD[CP.league];
    if (!isBd && (!CP.list || !CP.list.enabled || !CP.list.available)) { if (!(CP.tabs && !CP.sel)) { box.hidden = true; return; } }
    box.hidden = false;
    var TITLES = { ncaamb: "Men's college: live totals", ncaaw: "Women's college: live totals", nbalive: "NBA live", nhllive: "NHL live", ncaaflive: "College football live", nba: "NBA games and lines", nhl: "NHL games and lines", ncaaf: "College football games and lines", nfl: "NFL games and lines", soccer: "Soccer games and lines" };
    box.appendChild(el("h2", "cp-head", (TITLES[CP.league] || (isBd ? "Games and lines" : "Live college totals")) + (!isBd && CP.list && CP.list.live ? " (" + CP.list.live + " live)" : "")));
    if (!CP.sel) {      // men's and women's lists (women's: the blowout-under flag only, any sportsbook, no bet preview yet)
      var lg = el("div", "chips cp-tabs");
      // One set of sport tabs: a sport's live card and its pregame list are the same tab (the live card while a game is live, else the day's list). Counts are today's games, Central time.
      var tabs = [["ncaamb", "Men's"], ["ncaaw", "Women's"]], LIVE = { nba: "nbalive", nhl: "nhllive", ncaaf: "ncaaflive" };
      [["nba", "NBA"], ["nhl", "NHL"], ["ncaaf", "College football"], ["nfl", "NFL"], ["soccer", "Soccer"]].forEach(function (o) {
        var t = CP.tabs && CP.tabs[o[0]];
        if (CP.tabs && !(t && t.have_file)) { if (LIVE[o[0]]) tabs.push([LIVE[o[0]], o[1], o[0]]); return; }
        var n = t ? (t.counts && t.counts.today != null ? t.counts.today : t.today != null ? t.today : t.games) : 0;
        tabs.push([LIVE[o[0]] && t && t.live > 0 ? LIVE[o[0]] : o[0], o[1] + (n ? " (" + n + " today)" : ""), o[0]]);
      });
      tabs.forEach(function (o) { lg.appendChild(cpBtn(o[1], CP.league === o[0] || CP.league === o[2] || (o[2] && CP.league === LIVE[o[2]]) ? "on" : null, function () { CP.league = o[0]; CP.list = null; CP.pregame = false; CP.sel = null; cpLoadList(); })); });
      box.appendChild(lg);
    }
    if (isBd) { if (CP.sel) bdPaintCard(box, CP.card); else bdPaintList(box, CP.list); }
    else if (!CP.list || !CP.list.enabled || !CP.list.available) box.appendChild(el("div", "cp-empty", "Loading this list..."));
    else { if (CP.sel) cpPaintCard(box, CP.card); else cpPaintList(box, CP.list); cpPaintMine(box); }
    if (wasOpen) { var nd = box.querySelector("details.cp-books"); if (nd) nd.open = true; }
  }
  function cpLoadCard() {
    if (!CP.sel) return Promise.resolve();
    if (BD[CP.league]) return bdLoadCard();
    if (CP.pregame) return fetch("/api/ask/pregame_card?league=" + CP.league + "&id=" + encodeURIComponent(CP.sel)).then(function (r) { return r.json(); }).then(function (c) { CP.card = c; cpPaint(); }).catch(function () { /* keep */ });
    var sq = CP.scr ? "&a=" + CP.scr.a + "&h=" + CP.scr.h + "&clock=" + encodeURIComponent(CP.scr.clock) + "&p=" + CP.scr.p : "";
    return fetch("/api/ask/card?league=" + CP.league + "&id=" + encodeURIComponent(CP.sel) + sq).then(function (r) { return r.json(); }).then(function (c) { CP.card = c; cpPaint(); }).catch(function () { /* keep the last card */ });
  }
  function cpLoadList() {
    if (BD[CP.league]) return bdLoadList();
    fetch("/api/ask/board_tabs").then(function (r) { return r.json(); }).then(function (t) { CP.tabs = (t && t.tabs) || null; if (!CP.sel) cpPaint(); }).catch(function () { /* off */ });
    return fetch("/api/ask/slate?league=" + CP.league).then(function (r) { return r.json(); }).then(function (r) { CP.list = r; if (CP.sel) cpLoadCard(); else cpPaint(); }).catch(function () { /* off */ });
  }
  function cpStart() {
    var want = null; try { want = new URLSearchParams(location.search).get("game"); } catch (e) { /* no deep link */ }
    try { var lq = new URLSearchParams(location.search).get("league"); if (lq === "ncaaw" || lq === "nbalive" || lq === "nhllive" || lq === "ncaaflive" || BD[lq]) CP.league = lq; } catch (e) { /* no deep link */ }
    if (want && !CP.sel) { CP.sel = String(want).replace(/[^0-9A-Za-z_-]/g, ""); CP.seg = "g"; }      // /ask?game=<id>: the link in a blowout alert opens that game's card
    cpLoadMine().then(cpPaint);
    cpLoadList();
    if (CP.timer) return;
    CP.timer = setInterval(function () {
      if (document.hidden) return;
      var ae = document.activeElement; if (ae && (ae.tagName === "INPUT" || ae.tagName === "SELECT" || ae.tagName === "TEXTAREA") && cpBox().contains(ae)) return;      // do not wipe what is being typed
      if (CP.sel) {
        cpLoadCard().then(function () { if (CP.pv && CP.pv.res) cpPreviewFetch(); });
      } else cpLoadList();
    }, 8000);
  }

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

  // ---- the betting funnel at the front: ALL POSSIBLE BETS -> OPPORTUNITY -> PLACE THIS BET, from the shared scored list (shown only when the server has it on).
  var fSel = { stage: "all", sport: "", phase: "", type: "" }, fTimer = null;
  function fQuery() { var q = []; ["sport", "phase", "type"].forEach(function (k) { if (fSel[k]) q.push(k + "=" + encodeURIComponent(fSel[k])); }); return q.length ? "?" + q.join("&") : ""; }
  function ageShort(s) { if (s == null) return ""; return s < 90 ? Math.round(s) + " s old" : s < 5400 ? Math.round(s / 60) + " min old" : s < 129600 ? Math.round(s / 3600) + " h old" : Math.round(s / 86400) + " days old"; }
  function fChips(row, key, opts) {
    var d = el("div", "chips");
    opts.forEach(function (o) { var b = el("button", fSel[key] === o[0] ? "on" : null, o[1]); b.type = "button"; b.onclick = function () { fSel[key] = o[0]; loadFunnel(); }; d.appendChild(b); });
    row.appendChild(d);
  }
  var fOpen = null, WKEY = "ask_funnel_watch_v1", watching = {};
  try { watching = JSON.parse(localStorage.getItem(WKEY) || "{}") || {}; } catch (e) { watching = {}; }
  function saveWatch() { try { localStorage.setItem(WKEY, JSON.stringify(watching)); } catch (e) { /* storage off */ } }
  function stageName(s) { return s === "place" ? "Place this bet" : s === "opportunity" ? "Opportunity for betting" : "All possible bets"; }
  function watchBet(f) {
    watching[f.key] = { game_key: f.game_key, stage: f.stage || null, label: f.label }; saveWatch();
    chat.push({ who: "me", text: "Tell me if it moves" }); chat.push({ who: "bot", text: "OK. I'll tell you here if " + f.label + " moves to another list. This page has to be open to see it." }); save(); paint(); checkWatched();
  }
  function checkWatched() {
    var keys = Object.keys(watching); if (!keys.length) return;
    fetch("/api/ask/funnel/stages", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ watch: keys.map(function (k) { return { key: k, game_key: watching[k].game_key }; }) }) })
      .then(function (r) { return r.json(); }).then(function (r) {
        if (!r.stages) return;
        keys.forEach(function (k) {
          var now = r.stages[k]; if (!now) return;
          var w = watching[k];
          if (w.stage == null) { w.stage = now.stage; return; }
          if (now.stage !== w.stage) { chat.push({ who: "bot", text: w.label + " moved from " + stageName(w.stage) + " to " + stageName(now.stage) + "." }); w.stage = now.stage; save(); paint(); }
        });
        saveWatch();
      }).catch(function () { /* off */ });
  }
  var LOGRE = /\b(?:i |we )?(?:bet|took|placed|played|got)\b.*?([+-]\s?\d{3,4}).*?\$\s?(\d+(?:\.\d+)?)|\b(?:i |we )?(?:bet|took|placed|played)\b.*?\$\s?(\d+(?:\.\d+)?).*?([+-]\s?\d{3,4})/i;
  // "I placed / I bet / I took ... over|under N": the sentence goes to the placed-bet route and the app's own answer shows in the box.
  function placedSentence(q) {
    var PL = window.SyPlaced; if (!PL || !PL.looksLikePlaced(q)) return false;
    var out = $("aqOut"); out.textContent = "Saving...";
    function show(r) {
      var v = PL.replyView(r); out.textContent = ""; var d = el("div", "card"); d.appendChild(el("div", "head", v.text));
      if (v.kind === "which_game") v.choices.forEach(function (c) { var b = el("button", null, c.label); b.type = "button"; b.onclick = function () { send({ league: c.league, game_id: c.game_id }); }; d.appendChild(b); });
      if (v.kind === "duplicate") { var b = el("button", null, "Yes, save another copy"); b.type = "button"; b.onclick = function () { send({ confirm_duplicate: true }); }; d.appendChild(b); }
      out.appendChild(d);
      if (v.kind === "saved") document.dispatchEvent(new CustomEvent("sy-bet-saved", { detail: v.row }));
    }
    function send(extra) {
      post("/api/ask/placed", Object.assign({ text: q }, extra)).then(show).catch(function () { out.textContent = "Not saved: could not reach the app."; });
    }
    send({}); return true;
  }
  function funnelLog(q) {
    if (!fOpen) return false;
    var m = LOGRE.exec(q); if (!m) return false;
    var price = (m[1] || m[4] || "").replace(/\s/g, ""), stake = m[2] || m[3];
    chat.push({ who: "me", text: q }); paint();
    fetch("/api/ask/funnel/log", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: fOpen.key, game_key: fOpen.game_key, price: price, stake: stake, ref: fOpen.ref }) })
      .then(function (r) { return r.json(); }).then(function (r) { if (r.blocks) { addBlocks(r.blocks); if (fOpen && !watching[fOpen.key]) watching[fOpen.key] = { game_key: fOpen.game_key, stage: fOpen.stage || null, label: fOpen.label }; saveWatch(); save(); paint(); } });
    return true;
  }
  function openBet(b) {
    fOpen = { key: b.key, game_key: b.game_key, label: b.label, stage: b.stage, ref: Math.random().toString(36).slice(2, 12) + Date.now().toString(36) };
    chat.push({ who: "me", text: b.label }); paint();
    fetch("/api/ask/funnel/bet?key=" + encodeURIComponent(b.key) + "&game_key=" + encodeURIComponent(b.game_key || "")).then(function (r) { return r.json(); }).then(function (r) {
      if (r.blocks) { addBlocks(r.blocks.map(function (x) { if (x.type === "buttons") { x.items = x.items.map(function (i) { return { label: i.label, turn: i.turn, fun: { key: b.key, game_key: b.game_key, label: b.label, stage: b.stage } }; }); } return x; })); save(); paint(); }
    });
  }
  function paintFunnel(r) {
    var box = $("aqFunnel"); if (!box) { box = el("div", "funnel"); box.id = "aqFunnel"; $("aqForm").insertAdjacentElement("beforebegin", box); }
    box.textContent = "";
    if (!r || !r.enabled || !r.available) { return; }
    if (r.unproven) box.appendChild(el("div", "banner", "Unproven: no signal has been proven yet, so every chance here is the market's own. " + (r.sample ? "(Sample data.)" : "")));
    if (r.stale) box.appendChild(el("div", "banner", "Not current: the list was written " + ageShort(r.age_s) + "."));
    r.funnel.forEach(function (f) {
      var max = Math.max(1, r.funnel[0].n), w = Math.max(f.n ? 8 : 4, Math.round(100 * f.n / max));
      var bar = el("button", "fbar" + (fSel.stage === f.stage ? " on" : "")); bar.type = "button";
      var fill = el("span", "fill"); fill.style.width = w + "%"; bar.appendChild(fill);
      bar.appendChild(el("span", "fl", f.label)); bar.appendChild(el("span", "fn", String(f.n)));
      bar.onclick = function () { fSel.stage = f.stage; paintFunnel(r); };
      box.appendChild(bar);
    });
    var filt = el("div", "ffilt");
    fChips(filt, "sport", [["", "All sports"]].concat((r.sports || []).map(function (s) { return [s, s.toUpperCase()]; })));
    fChips(filt, "phase", [["", "Pregame + live"], ["pregame", "Pregame"], ["live", "Live"]]);
    fChips(filt, "type", [["", "Games + props"], ["game", "Games"], ["prop", "Props"]]);
    box.appendChild(filt);
    var list = r.lists[fSel.stage] || [];
    if (!list.length) box.appendChild(el("div", "muted", (r.why_empty && r.why_empty[fSel.stage]) || "Nothing here for this filter."));
    list.forEach(function (b) {
      var row = el("button", "fbet"); row.type = "button";
      row.appendChild(el("span", "fb1", b.label));
      row.appendChild(el("span", "fb2", (b.p != null ? Math.round(b.p * 100) + "% market" : "") + (b.price != null ? " | " + (b.price > 0 ? "+" : "") + b.price + " " + (b.book || "") + (b.age_s != null ? " (" + ageShort(b.age_s) + ")" : "") : "")));
      row.onclick = function () { openBet(b); };
      box.appendChild(row);
    });
    box.appendChild(el("div", "muted", "Updated " + ageShort(r.age_s) + ". Tap a bet to talk about it."));
  }
  function loadFunnel() {
    fetch("/api/ask/funnel" + fQuery()).then(function (r) { return r.json(); }).then(function (r) { paintFunnel(r); if (r && r.enabled && !fTimer) fTimer = setInterval(function () { if (!document.hidden) loadFunnel(); }, 15000); }).catch(function () { /* off */ });
  }
  loadFunnel();
  setInterval(function () { if (!document.hidden) checkWatched(); }, 15000);

  // a game tapped in the list under the chat starts a chat about that game (the old game page opens only when the chat is off)
  document.addEventListener("click", function (ev) {
    if (!talkOn || !ev.target || !ev.target.closest) return;
    var a = ev.target.closest('a.card[href^="#/g/"]');
    if (!a) return;
    var t = a.querySelector(".teams");
    if (!t) return;
    ev.preventDefault();
    var q = "tell me about " + t.textContent.replace("@", "and");
    talk(q, null, null, t.textContent.replace(/\s*@\s*/, " at ")).then(function (done) { if (!done) { location.hash = a.getAttribute("href"); } });
    var c = $("aqChat"); if (c && c.scrollIntoView) c.scrollIntoView({ block: "start" });
  }, true);
  $("aqForm").addEventListener("submit", function (ev) { ev.preventDefault(); var q = $("aqQ").value.trim(); if (q && funnelLog(q)) { $("aqQ").value = ""; return; } if (q && placedSentence(q)) { $("aqQ").value = ""; return; } if (q) ask(q, {}); });
  // Hook for the live desk (static/desk/live_desk.js): open one live game's card in place.
  window.SyndicateAsk = { open: function (league, id) { CP.league = league; CP.sel = String(id); CP.seg = "g"; CP.pv = null; CP.card = null; CP.scr = null; cpLoadCard(); } };
})();
