(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function pct(x) { return Math.round(x * 100) + "%"; }
  function price(v) { return v == null ? "n/a" : (v > 0 ? "+" + v : String(v)); }
  function ageText(s) { if (s == null) return ""; if (s < 90) return Math.round(s) + "s old"; return (s / 60).toFixed(1) + " min old"; }
  function ago(s) { return s < 90 ? Math.round(s) + "s ago" : (s / 60).toFixed(1) + " min ago"; }
  var view = $("scView"), openMarket = null, timer = null;

  var SPORT = (new URLSearchParams(location.search).get("sport") || "nfl").toLowerCase();
  if (SPORT !== "nfl" && $("scForm")) $("scForm").hidden = true;     // the typed shortcut understands NFL teams only for now
  function get(url) { return fetch(url + (url.indexOf("?") < 0 ? "?" : "&") + "sport=" + SPORT).then(function (r) { return r.json(); }); }
  function banner(text) { var b = $("scBanner"); b.textContent = ""; if (text) b.appendChild(el("div", "banner", text)); }

  function kickoff(iso) { if (!iso) return ""; var d = new Date(iso); return isNaN(d) ? "" : d.toLocaleString([], { weekday: "short", hour: "numeric", minute: "2-digit" }); }

  function renderHome(r) {
    view.textContent = "";
    $("scHome").hidden = true; $("scTitle").textContent = "Games"; if ($("scScout")) $("scScout").textContent = "";
    var tabs = el("div", "chips");
    [["nfl", "NFL"], ["nba", "NBA"]].forEach(function (sp) { var a = el("a", null, sp[1]); a.href = "/scenario?sport=" + sp[0]; a.style.fontWeight = sp[0] === SPORT ? "700" : "400"; a.style.marginRight = "16px"; tabs.appendChild(a); });
    view.appendChild(tabs);
    if (!r.ok) { if ($("aqForm")) { $("scTitle").parentNode.hidden = true; $("scTitle").parentNode.style.display = "none"; view.textContent = ""; banner(""); return; } banner(r.missing); return; }   // on Ask: no snapshot means no Games block at all
    $("scAge").textContent = "Updated " + ago(r.age_seconds) + (r.source === "replay" ? " - REPLAY of recorded data" : "");
    banner(r.stale ? "This snapshot is " + ageText(r.age_seconds) + ", older than 3 minutes. Live numbers may be behind; check your book." : (r.source === "replay" ? "Replay mode: recorded prices and scores, not live." : ""));
    var groups = [["live", "Live now"], ["soon", "Starting soon"], ["final", "Final"]];
    groups.forEach(function (g) {
      var items = r.games.filter(function (x) { return x.status === g[0]; });
      if (!items.length) return;
      view.appendChild(el("h2", null, g[1]));
      items.forEach(function (x) {
        var a = el("a", "card"); a.href = "#/g/" + x.event_id;
        var row = el("div", "row"); row.appendChild(el("div", "teams", x.away + " @ " + x.home));
        if (x.status === "live") row.appendChild(el("span", "pill live", x.clock || "Live"));
        else if (x.status === "soon") row.appendChild(el("span", "pill", kickoff(x.commence)));
        a.appendChild(row);
        if (x.status !== "soon" && x.away_pts != null) a.appendChild(el("div", "score", x.away_pts + " - " + x.home_pts));
        if (x.down_distance || x.possession) a.appendChild(el("div", "muted", [x.possession, x.down_distance].filter(Boolean).join(" | ")));
        if (x.missing) a.appendChild(el("div", "muted", x.missing[0]));
        else if (x.top) a.appendChild(el("div", null, x.top));
        if (x.markets) { var meta = el("div", "muted", x.markets + (x.markets === 1 ? " market read" : " markets read") + (x.leans ? " | " + x.leans + " lean" + (x.leans > 1 ? "s" : "") : " | no leans")); a.appendChild(meta); }
        view.appendChild(a);
      });
    });
    if (!r.games.length) banner("No games are on the price board right now.");
  }

  function marketCard(m, gid) {
    var rec = m.recommendation || {}, lean = /^LEAN/.test(rec.action || "");
    var c = el("div", "card mk"); var head = el("div", "row");
    head.appendChild(el("div", "head", m.label));
    head.appendChild(el("span", "pill " + (lean ? "lean" : ""), lean ? rec.action.split(" (")[0] : "No bet"));
    c.appendChild(head); c.appendChild(el("div", null, m.headline || ""));
    var p = (m.similar && m.similar.p_over != null) ? m.similar.p_over : (m.p_cover != null ? m.p_cover : m.p_home_win);
    if (p != null) { var b = el("div", "bar"); var i = el("i"); i.style.width = Math.round(p * 100) + "%"; b.appendChild(i); c.appendChild(b); }
    var meta = [];
    if (m.price_age_seconds != null) meta.push("price " + ageText(m.price_age_seconds));
    if (m.similar) meta.push(Math.round(m.similar.effective_games) + " similar games");
    if (meta.length) c.appendChild(el("div", "muted", meta.join(" | ")));
    if (m.stale) c.appendChild(el("span", "pill warn", "stale price"));
    if (openMarket === m.id) c.appendChild(detail(m));
    c.onclick = function () { openMarket = (openMarket === m.id) ? null : m.id; paintGame(window.__game); };
    return c;
  }

  function detail(m) {
    var d = el("div", "detail"), s = m.similar || {}, rec = m.recommendation || {};
    (rec.reasons || []).forEach(function (t) { d.appendChild(el("div", null, "Why: " + t)); });
    if (rec.label) d.appendChild(el("div", "muted", rec.label));
    if (rec.options) {
      var t = el("table"), hr = el("tr"); ["Side", "Our chance", "Price seen", "Worst price worth taking"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr);
      rec.options.forEach(function (o) { var tr = el("tr"); [o.side, pct(o.p), o.price == null ? "-" : price(o.price) + (o.age != null ? " (" + ageText(o.age) + ")" : ""), price(o.worst_price)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t.appendChild(tr); });
      d.appendChild(t);
    }
    if (s.nearby) {
      d.appendChild(el("div", null, "Similar games: " + pct(s.p_over) + " went over " + m.line + " (" + pct(s.plain_p_over) + " for an average game at this clock). Needs " + s.points_needed_to_go_over + " more; they added " + s.mean_more_points + " on average (middle 80%: " + s.q10 + " to " + s.q90 + ")."));
      var t2 = el("table"), h2 = el("tr"); ["Line", "Over", "Under"].forEach(function (h) { h2.appendChild(el("th", null, h)); }); t2.appendChild(h2);
      s.nearby.forEach(function (n) { var tr = el("tr", n.line === m.line ? "hit" : null); [n.line, pct(n.p_over), pct(1 - n.p_over)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t2.appendChild(tr); });
      d.appendChild(t2);
    }
    if (m.what_changes && m.what_changes.length) { d.appendChild(el("div", "muted", "What would change it")); var ul = el("ul"); m.what_changes.forEach(function (x) { ul.appendChild(el("li", null, x.event + ": over " + pct(x.p_over) + " (" + (x.move_pp >= 0 ? "+" : "") + x.move_pp + " pts)")); }); d.appendChild(ul); }
    d.appendChild(el("div", "muted", "Leans are switched off: on 88 recorded live games the model beat the market late in games but its disagreements did not win more than the market implied."));
    return d;
  }

  function paintGame(r) {
    view.textContent = "";
    $("scHome").hidden = false;
    if (!r.ok) { $("scTitle").textContent = "Game"; banner(r.missing); return; }
    var g = r.game; window.__game = r;
    $("scTitle").textContent = g.away + " @ " + g.home;
    $("scAge").textContent = "Updated " + ago(r.age_seconds) + (r.source === "replay" ? " - REPLAY" : "");
    banner(r.stale ? "This snapshot is " + ageText(r.age_seconds) + " old. Live numbers may be behind." : (r.source === "replay" ? "Replay mode: recorded prices and scores, not live." : ""));
    (g.warnings || []).forEach(function (w) { view.appendChild(el("div", "banner", w)); });
    if (g.missing) { view.appendChild(el("div", "banner", g.missing[0])); return; }
    if (g.final) { view.appendChild(el("div", "card", "Final: " + g.away + " " + g.final.away_pts + ", " + g.home + " " + g.final.home_pts)); return; }
    var u = g.state_used || {};
    var top = el("div", "card"); var tr = el("div", "row"); tr.appendChild(el("div", "score", g.away + " " + u.away_pts + "  -  " + u.home_pts + " " + g.home)); tr.appendChild(el("span", "pill live", u.clock)); top.appendChild(tr);
    if (g.pregame) top.appendChild(el("div", "muted", g.pregame.text));
    view.appendChild(top);
    var scout = $("scScout") || view;                      // on /ask the block sits above the question box
    if (scout !== view) scout.textContent = "";
    if (g.scouting && g.scouting.notes && g.scouting.notes.length) {
      scout.appendChild(el("h2", null, g.scouting.title));
      g.scouting.notes.forEach(function (n) {
        var c = el("div", "card");
        var cl = n.claim ? (n.claim.shift != null ? ": " + (n.claim.shift >= 0 ? "+" : "") + n.claim.shift + " " + n.claim.unit : (n.claim.value != null ? ": " + n.claim.value : "")) : "";
        c.appendChild(el("div", null, n.headline + cl));
        c.appendChild(el("div", "muted", n.why + " Record: " + n.record + "."));
        scout.appendChild(c);
      });
      scout.appendChild(el("div", "muted", g.scouting.footer));
    }
    view.appendChild(el("h2", null, "Script so far")); var s1 = el("div", "card"); (g.script || []).forEach(function (l) { s1.appendChild(el("div", null, l)); }); view.appendChild(s1);
    view.appendChild(el("h2", null, "Projected script")); var s2 = el("div", "card"); (g.projected_script || []).forEach(function (l) { s2.appendChild(el("div", null, l)); }); view.appendChild(s2);
    view.appendChild(el("h2", null, "Markets, best supported first"));
    (g.markets || []).forEach(function (m) { view.appendChild(marketCard(m, g.event_id)); });
    if (g.tonight && g.tonight.lines && g.tonight.lines.length) {
      view.appendChild(el("h2", null, "Tonight so far")); var tn = el("div", "card"); g.tonight.lines.forEach(function (l) { tn.appendChild(el("div", null, l)); }); view.appendChild(tn);
    }
    if (g.angles) {
      var A = g.angles;
      view.appendChild(el("h2", null, "Angles"));
      view.appendChild(el("div", "muted", A.verdict));
      if (A.team_text) view.appendChild(el("div", null, A.team_text));
      view.appendChild(el("div", "muted", A.setting_text));
      A.groups.forEach(function (grp, i) {
        var d = el("details", "book"); if (i < 2) d.open = true;
        d.appendChild(el("summary", null, grp.title + " (" + grp.lines.filter(function (x) { return x.on; }).length + " on, moves the total " + grp.moves.toFixed(1) + " pts)"));
        grp.lines.forEach(function (x) {
          var row = el("div", "card");
          row.appendChild(el("div", null, x.label + ": " + (x.on ? "applies tonight" : "not in play tonight") + " | " + x.tag + (x.on ? " | " + (x.shift_points >= 0 ? "+" : "") + x.shift_points + " pts" : "")));
          row.appendChild(el("div", "muted", (x.record ? x.record + ". " : "") + (x.seasons_helped ? "Helped in " + x.seasons_helped + "." : "")));
          d.appendChild(row);
        });
        view.appendChild(d);
      });
      view.appendChild(el("div", "muted", A.tried));
      (A.missing || []).forEach(function (t) { view.appendChild(el("div", "muted", "Not included: " + t)); });
    }
    if (g.decided && g.decided.length) view.appendChild(el("div", "muted", "Decided: " + g.decided.map(function (d) { return d.label + " (" + d.note + ")"; }).join("; ")));
    view.appendChild(el("div", "muted", "Player props are added once the live box score is in the snapshot."));
  }

  function route() {
    clearInterval(timer);
    var h = location.hash || "#/", m = h.match(/^#\/g\/([^/]+)/);
    var load = function () {
      if (m) get("/api/scenario/game/" + encodeURIComponent(m[1])).then(paintGame).catch(function () { banner("Can't reach the app."); });
      else get("/api/scenario/board").then(renderHome).catch(function () { banner("Can't reach the app."); });
    };
    if (!m) openMarket = null;
    load(); timer = setInterval(load, 20000);
  }
  window.addEventListener("hashchange", route);

  // ---- shortcut box: understand, answer, offer other readings as one-tap choices
  var lastQ = "", lastChoice = {};
  function ask(q, choice) {
    lastQ = q; lastChoice = choice || {};
    var out = $("scAsk"); out.textContent = "Reading the board...";
    fetch("/api/scenario/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q, choice: lastChoice }) })
      .then(function (r) { return r.json(); }).then(function (r) {
        out.textContent = "";
        var c = el("div", "card");
        if (r.error) c.appendChild(el("div", null, r.error));
        (r.warnings || []).forEach(function (w) { c.appendChild(el("div", "banner", w)); });
        if (r.text) c.appendChild(el("div", "head", r.text));
        (r.notes || []).forEach(function (n) { c.appendChild(el("div", "muted", n)); });
        var alts = (r.alternatives || []).concat((r.clarify || []).reduce(function (a, cl) { return a.concat((cl.options || []).map(function (o) { return { label: o.label, value: o.value, field: cl.field }; })); }, []));
        if (alts.length) { var box = el("div", "chips"); alts.forEach(function (o) { var b = el("button", null, o.label); b.type = "button"; b.onclick = function () { var ch = JSON.parse(JSON.stringify(lastChoice)); ch[o.field] = o.value; ask(lastQ, ch); }; box.appendChild(b); }); c.appendChild(box); }
        if (r.similar && r.similar.nearby) { var t = el("table"), hr = el("tr"); ["Line", "Over", "Under"].forEach(function (h) { hr.appendChild(el("th", null, h)); }); t.appendChild(hr); r.similar.nearby.forEach(function (n) { var tr = el("tr"); [n.line, pct(n.p_over), pct(1 - n.p_over)].forEach(function (x) { tr.appendChild(el("td", null, x)); }); t.appendChild(tr); }); c.appendChild(t); }
        var x = el("button", null, "Close"); x.type = "button"; x.onclick = function () { out.textContent = ""; }; c.appendChild(x);
        out.appendChild(c);
      }).catch(function () { out.textContent = "Couldn't reach the engine."; });
  }
  if ($("scForm")) $("scForm").addEventListener("submit", function (ev) {
    ev.preventDefault(); var q = $("scQ").value.trim(); if (!q) return;
    var ch = {}; if ($("scPrice").value.trim()) ch.price = parseInt($("scPrice").value, 10); if ($("scLine").value.trim()) ch.line = parseFloat($("scLine").value);
    ask(q, ch);
  });
  route();
})();
