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
  // for string templates: "" until the status has said on
  G.html = function (sport, id, label) {
    var h = G.on && href(sport, id);
    return h ? '<span class="game-page-link" role="link" tabindex="0" data-game-page="' + h + '" style="font-size:11px;text-decoration:underline;cursor:pointer;opacity:.85">' + (label || "Open the game page") + "</span>" : "";
  };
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
  G.ready = fetch("/api/game-page/status").then(function (r) { return r.json(); }).then(function (d) { G.on = !!(d && d.on); G.games = (d && d.games) || null; }).catch(function () { G.on = false; });
})();
