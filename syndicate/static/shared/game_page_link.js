/* Links to the single game page (display only). The page is off until its switch says on, so nothing shows until then: this asks /api/game-page/status once and every link
 * appears only when it answers on. A link needs a supported sport and a numeric ESPN id (a chip whose id is not one gets no link, never a guessed one). */
(function () {
  var SPORTS = { nba: 1, nhl: 1, ncaaf: 1, ncaab: 1, wncaab: 1, nfl: 1, soccer: 1 };
  var G = (window.SyGamePage = window.SyGamePage || { on: false, ready: null });
  function href(sport, id) {
    sport = String(sport || "").toLowerCase(); id = String(id || "").trim();
    if (!(SPORTS[sport] && /^\d+$/.test(id))) return null;
    // once the status has answered, only a game that is on the saved board has a page; before it answers the link is not shown anyway
    if (G.on && G.games && (G.games[sport] || []).indexOf(id) < 0) return null;
    return "/game/" + sport + "/" + id;
  }
  G.href = href;
  // for string templates: "" until the status has said on. `hint` ({away, home, start}) is for surfaces whose own ids are not ESPN's: the link is then a placeholder the
  // page resolves (by sport, BOTH teams and start time) through /api/game-page/resolve and shows only when exactly one game fits.
  var seq = 0;
  G.html = function (sport, id, label, hint) {
    var h = G.on && href(sport, id), style = 'style="font-size:11px;text-decoration:underline;cursor:pointer;opacity:.85"', text = label || "Open the game page";
    if (h) return '<span class="game-page-link" role="link" tabindex="0" data-game-page="' + h + '" ' + style + ">" + text + "</span>";
    if (G.on && hint && hint.away && hint.home && SPORTS[String(sport || "").toLowerCase()]) {
      var d = { k: "r" + (++seq), sport: String(sport).toLowerCase(), away: hint.away, home: hint.home, start: hint.start || null };
      return '<span class="game-page-link" role="link" tabindex="0" hidden data-game-resolve="' + String(JSON.stringify(d)).replace(/&/g, "&amp;").replace(/"/g, "&quot;") + '" ' + style + ">" + text + "</span>";
    }
    return "";
  };
  var scanning = false;
  G.scan = function () {
    if (scanning || !G.on) return;
    var nodes = Array.prototype.slice.call(document.querySelectorAll("[data-game-resolve]"));
    if (!nodes.length) return;
    scanning = true;
    var items = nodes.map(function (n) { var d = JSON.parse(n.getAttribute("data-game-resolve")); d.k = d.k + "_" + nodes.indexOf(n); n._gpk = d.k; return d; });
    fetch("/api/game-page/resolve", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ items: items.slice(0, 200) }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        nodes.forEach(function (n) {
          var id = d && d.ids && d.ids[n._gpk], sp = JSON.parse(n.getAttribute("data-game-resolve")).sport;
          n.removeAttribute("data-game-resolve");
          if (id) { n.setAttribute("data-game-page", "/game/" + sp + "/" + id); n.hidden = false; } else { n.parentNode && n.parentNode.removeChild(n); }
        });
      }).catch(function () { nodes.forEach(function (n) { n.removeAttribute("data-game-resolve"); n.parentNode && n.parentNode.removeChild(n); }); })
      .then(function () { scanning = false; });
  };
  var t = null;
  function later() { clearTimeout(t); t = setTimeout(G.scan, 250); }
  if (window.MutationObserver && document.body !== undefined) {
    var start = function () { new MutationObserver(later).observe(document.body, { childList: true, subtree: true }); };
    if (document.body) start(); else document.addEventListener("DOMContentLoaded", start);
  }
  // for DOM builders: appends a link to `box` when on (waits for the status)
  G.link = function (box, sport, id, label) {
    var h = href(sport, id); if (!h) return;
    G.ready.then(function () {
      if (!G.on) return;
      var a = document.createElement("a"); a.href = h; a.className = "cp-sub game-page-link"; a.textContent = label || "Open the game page"; box.appendChild(a);
    });
  };
  document.addEventListener("click", function (e) {
    var t = e.target && e.target.closest && e.target.closest("[data-game-page]");
    if (!t) return;
    e.preventDefault(); e.stopPropagation(); window.location.href = t.getAttribute("data-game-page");
  }, true);
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    var t = e.target && e.target.closest && e.target.closest("[data-game-page]");
    if (t) { e.preventDefault(); window.location.href = t.getAttribute("data-game-page"); }
  });
  G.ready = fetch("/api/game-page/status").then(function (r) { return r.json(); }).then(function (d) { G.on = !!(d && d.on); G.games = (d && d.games) || null; later(); }).catch(function () { G.on = false; });
})();
