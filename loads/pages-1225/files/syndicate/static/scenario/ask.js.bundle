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

  function ask(q, choice) {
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
