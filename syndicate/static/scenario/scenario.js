(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var out = $("scOut");
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function price(v) { return v == null ? "n/a" : (v > 0 ? "+" + v : String(v)); }
  function pct(x) { return Math.round(x * 100) + "%"; }
  function card(title) { var c = el("section", "card"); c.appendChild(el("h2", null, title)); out.appendChild(c); return c; }
  var lastQuestion = "", lastChoice = {};

  function readMoment() {
    var s = {}, c = {};
    var per = $("scPeriod").value, clk = $("scClock").value.trim();
    if (per) { s.period = parseInt(per, 10); s.clock = clk ? (parseInt(clk.split(":")[0], 10) * 60 + (parseInt(clk.split(":")[1] || "0", 10))) : 0; }
    if ($("scAway").value !== "" || $("scHome").value !== "") { s._away = parseInt($("scAway").value || "0", 10); s._home = parseInt($("scHome").value || "0", 10); }
    if (Object.keys(s).length) c.state = s;
    if ($("scPrice").value.trim()) c.price = parseInt($("scPrice").value, 10);
    if ($("scPre").value.trim()) c.pre_total = parseFloat($("scPre").value);
    return c;
  }

  function ask(question, choice) {
    lastQuestion = question; lastChoice = choice || {};
    out.textContent = "Reading the live board...";
    fetch("/api/scenario/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: question, choice: lastChoice }) })
      .then(function (r) { return r.json(); }).then(render).catch(function () { out.textContent = "Couldn't reach the engine. Nothing was priced."; });
  }

  function render(r) {
    out.textContent = "";
    if (r.error) { out.appendChild(el("div", "warn", r.error)); return; }
    (r.warnings || []).forEach(function (w) { out.appendChild(el("div", "warn", w)); });
    (r.clarify || []).forEach(function (cl) {
      var c = card("One quick question"); c.appendChild(el("div", null, cl.question));
      var box = el("div", "chips"); c.appendChild(box);
      (cl.options || []).forEach(function (o) {
        var b = el("button", "chip", o.label); b.type = "button";
        b.onclick = function () { var ch = JSON.parse(JSON.stringify(lastChoice)); ch[cl.field === "event_id" ? "event_id" : cl.field] = o.value; ask(lastQuestion, ch); };
        box.appendChild(b);
      });
    });
    if (r.game) {
      var rec = r.recommendation || {};
      var c = card(r.game.away + " @ " + r.game.home);
      if (r.text) {
        var v = el("div", "verdict" + (/^LEAN/.test(rec.action || "") ? " lean" : ""), rec.action ? rec.action + (rec.side ? "" : "") : "");
        if (rec.action) c.appendChild(v);
        c.appendChild(el("p", null, r.text));
      }
      (rec.reasons || []).forEach(function (t) { c.appendChild(el("div", "muted", "Why: " + t)); });
      if (rec.label) c.appendChild(el("div", "muted", rec.label));
      if (rec.options) {
        var t = el("table"); var hr = el("tr"); ["Side", "Our chance", "Price seen", "Worst price worth taking"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
        rec.options.forEach(function (o) { var tr = el("tr"); [o.side, pct(o.p), o.price == null ? "-" : price(o.price) + (o.src ? " (" + o.src + ")" : ""), price(o.worst_price)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t.appendChild(tr); });
        c.appendChild(t);
      }
    }
    if (r.state_used && r.state_used.clock) {
      var s = card("State I used");
      s.appendChild(el("div", null, r.state_used.clock + ", score " + r.state_used.away_pts + "-" + r.state_used.home_pts + " (away-home). Source: " + r.state_used.source + "."));
      if (r.state_used.pregame_total != null) s.appendChild(el("div", "muted", "Pregame total used: " + r.state_used.pregame_total + " (" + r.state_used.pregame_total_source + ")"));
    }
    if (r.script && r.script.length) { var sc = card("Script so far"); r.script.forEach(function (l) { sc.appendChild(el("div", null, l)); }); }
    if (r.similar) {
      var sm = card("Similar games");
      sm.appendChild(el("div", null, Math.round(r.similar.effective_games) + " effective games (of " + r.similar.n_games + "): " + pct(r.similar.p_over) + " went over this line, vs " + pct(r.similar.plain_p_over) + " for an average game at the same clock."));
      sm.appendChild(el("div", "muted", "They added " + (r.similar.mean_more_points != null ? r.similar.mean_more_points + " points" : r.similar.mean_more) + " on average (middle 80%: " + r.similar.q10 + " to " + r.similar.q90 + ")."));
      var t2 = el("table"); var h2 = el("tr"); ["Line", "Over", "Under"].forEach(function (h) { h2.appendChild(el("th", null, h)); }); t2.appendChild(h2);
      r.similar.nearby.forEach(function (n) { var tr = el("tr", n.line === (r.parsed.line != null ? r.parsed.line : (r.prop && r.prop.line)) ? "hit" : null); [n.line, pct(n.p_over), pct(1 - n.p_over)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t2.appendChild(tr); });
      sm.appendChild(t2);
    }
    if (r.prop) {
      var pp = card("Player: " + r.prop.player + " (" + r.prop.stat_label + ")");
      pp.appendChild(el("div", null, "So far " + r.prop.so_far + " (" + r.prop.so_far_source + "). Expected for the game: " + r.prop.expectation + " (" + r.prop.expectation_source + "); on pace by now: " + r.prop.pace_expected_by_now + ". Line " + r.prop.line + "."));
      if (r.market_middle && r.market_middle.middle) pp.appendChild(el("div", "muted", "Market's middle number " + r.market_middle.middle + " (lines " + r.market_middle.lo + " to " + r.market_middle.hi + "); ours " + r.market_middle.our_middle + "."));
    }
    if (r.script_effect) {
      var se = card("Game script matters"); var ts = el("table"); var hh = el("tr"); ["If", "Over", "More expected"].forEach(function (h) { hh.appendChild(el("th", null, h)); }); ts.appendChild(hh);
      r.script_effect.forEach(function (x) { var tr = el("tr"); [x.scenario, pct(x.p_over), x.mean_more].forEach(function (v) { tr.appendChild(el("td", null, v)); }); ts.appendChild(tr); });
      se.appendChild(ts);
    }
    if (r.what_changes && r.what_changes.length && !r.prop) {
      var w = card("What would change it"); var ul = el("ul");
      r.what_changes.forEach(function (x) { ul.appendChild(el("li", null, x.event + ": over " + pct(x.p_over) + " (" + (x.move_pp >= 0 ? "+" : "") + x.move_pp + " pts)")); });
      w.appendChild(ul);
    }
    (r.notes || []).forEach(function (n) { out.appendChild(el("div", "muted", n)); });
    if (r.margin) { var m = card("Read only: sides"); m.appendChild(el("div", null, r.text)); }
    if (r.evidence) { var e = card("How much to trust this"); e.appendChild(el("div", "muted", r.evidence.tested)); e.appendChild(el("div", "muted", r.evidence.rules)); }
  }

  $("scForm").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var q = $("scQ").value.trim(); if (!q) return;
    var m = readMoment(), choice = {};
    if (m.price != null) choice.price = m.price;
    if (m.pre_total != null) choice.pre_total = m.pre_total;
    if ($("scSoFar").value.trim()) choice.so_far = parseFloat($("scSoFar").value);
    if ($("scExpect").value.trim()) choice.expect = parseFloat($("scExpect").value);
    if (m.state) { choice.state = {}; if (m.state.period) { choice.state.period = m.state.period; choice.state.clock = m.state.clock; } if (m.state._home != null) choice.state.score_pair = [m.state._away, m.state._home]; }
    ask(q, choice);
  });
  fetch("/api/scenario/examples").then(function (r) { return r.json(); }).then(function (d) {
    var box = $("scChips");
    (d.examples || []).forEach(function (x) { var b = el("button", "chip", x.label); b.type = "button"; b.onclick = function () { $("scQ").value = x.text; }; box.appendChild(b); });
  });
})();
