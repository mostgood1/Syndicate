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

  // ---- ticket conversation (shown only when the server has it on): state lives here and in localStorage, blocks have tap buttons
  var KEY = "ask_talk_state_v1", talkOn = false, tstate = null;
  try { tstate = JSON.parse(localStorage.getItem(KEY) || "null"); } catch (e) { tstate = null; }
  function saveState() { try { localStorage.setItem(KEY, JSON.stringify(tstate)); } catch (e) { /* storage off: still works for this visit */ } }
  function pc(x) { return x == null ? "n/a" : Math.round(x * 100) + "%"; }
  function money(v) { return v == null ? "" : (v > 0 ? "+" + v : String(v)); }
  function paintBlocks(out, r) {
    r.blocks.forEach(function (b) {
      if (b.type === "text") out.appendChild(el("div", "card", b.text));
      else if (b.type === "verdict") { var v = el("div", "card head", b.text); v.style.borderColor = b.yes ? "green" : "crimson"; out.appendChild(v); }
      else if (b.type === "legs") {
        var c = el("div", "card");
        b.items.forEach(function (i) {
          var row = el("div", null, i.text + ": " + pc(i.p_ours) + (i.p_market != null ? " (books " + pc(i.p_market) + ")" : "") + (i.price != null ? "  " + money(i.price) + " " + (i.book || "") : "") + (i.disagree ? "  check" : ""));
          if (i.lead) row.appendChild(el("div", "muted", i.lead));
          var why = el("div", "muted", i.strength); row.appendChild(why); c.appendChild(row);
        });
        out.appendChild(c);
      } else if (b.type === "detail") { var d = el("details", "card"); d.appendChild(el("summary", null, b.title)); b.lines.forEach(function (l) { d.appendChild(el("div", "muted", l)); }); out.appendChild(d); }
      else if (b.type === "pick") {
        var p = el("div", "card"); p.appendChild(el("div", null, b.text));
        var add = el("button", null, "Add this leg"); add.type = "button"; add.onclick = function () { talk("", "add", b.add); }; p.appendChild(add);
        var dd = el("details"); dd.appendChild(el("summary", "muted", "Why this one")); (b.detail || []).forEach(function (l) { dd.appendChild(el("div", "muted", l)); }); p.appendChild(dd);
        out.appendChild(p);
      } else if (b.type === "buttons") {
        var box = el("div", "chips");
        b.items.forEach(function (i) { var bt = el("button", null, i.label); bt.type = "button"; bt.onclick = function () { talk(i.turn); }; box.appendChild(bt); });
        out.appendChild(box);
      }
    });
  }
  function talk(text, tap, leg) {
    var out = $("aqOut"); out.textContent = "Working it out...";
    return post("/api/ask/talk", { text: text, tap: tap || null, leg: leg || null, state: tstate }).then(function (r) {
      out.textContent = "";
      if (!r.ok || !r.enabled) { talkOn = false; return null; }
      talkOn = true;
      var fall = r.blocks.length === 1 && r.blocks[0].type === "fallthrough";
      if (fall) return null;
      tstate = r.state; saveState();
      var q = el("div", "muted", text || (tap === "add" ? "Add that leg" : "")); if (q.textContent) out.appendChild(q);
      paintBlocks(out, r);
      var reset = el("button", null, "Start over"); reset.type = "button"; reset.onclick = function () { tstate = null; saveState(); out.textContent = ""; }; out.appendChild(reset);
      return true;
    }).catch(function () { out.textContent = ""; return null; });
  }
  post("/api/ask/talk", { text: "", tap: "ping", state: null }).then(function (r) {
    if (r && r.enabled) { talkOn = true; var b = el("button", null, "Build a ticket"); b.type = "button"; b.onclick = function () { talk("open"); }; $("aqForm").appendChild(b); }
  }).catch(function () { /* off */ });

  function ask(q, choice) {
    if (talkOn) { talk(q).then(function (done) { if (!done) askOld(q, choice); }); return; }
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
  $("aqForm").addEventListener("submit", function (ev) { ev.preventDefault(); var q = $("aqQ").value.trim(); if (q) ask(q, {}); });
})();
