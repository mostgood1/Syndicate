/* The Syndicate live desk (display only, OFF unless switched on).
 *
 * One list of every game that is live right now across every sport Ask already reads, ordered by what needs a decision,
 * with the existing game card (our read, books read, "my screen shows") opening beside it on a computer and in place
 * under the tapped row on a phone. It adds no server code and no new numbers: it reads the endpoints ask.js already
 * reads (/api/ask/board_tabs, /api/ask/slate, /api/ask/board) and moves ask.js's own card container (#aqCollege).
 *
 * Switch: /ask?desk=on turns it on in this browser (localStorage "syDesk"), /ask?desk=off turns it off. Absent = off.
 * Hook: when ask.js exposes window.SyndicateAsk.open(league, id) the desk uses it; until then it falls back to the
 * existing buttons (league tab, then the game's button), which works on the loaded ask.js (bundle ask-fix-1231c).
 */
(function () {
  "use strict";

  // sport order inside the same flag rank: the leagues Amyn bets live first
  var LEAGUES = [
    { key: "ncaamb", label: "Men's college", kind: "slate", tab: "Men's" },
    { key: "ncaaw", label: "Women's college", kind: "slate", tab: "Women's" },
    { key: "nba", label: "NBA", kind: "board", tab: "NBA" },
    { key: "nhl", label: "NHL", kind: "board", tab: "NHL" },
    { key: "ncaaf", label: "College football", kind: "board", tab: "College football" },
    { key: "nfl", label: "NFL", kind: "board", tab: "NFL" },
    { key: "soccer", label: "Soccer", kind: "board", tab: "Soccer" }
  ];
  var FLAG_RANK = { qualifies: 0, weaker: 1, fails_fanatics: 2, close: 3 };
  var POLL_MS = 20000;
  var WIDE_PX = 900;

  function money(p) { return p == null ? "price not saved" : (p > 0 ? "+" + p : String(p)); }
  function ago(s) {
    if (s == null || isNaN(s)) return "";
    s = Math.round(s);
    return s < 90 ? s + " s" : Math.round(s / 60) + " min";
  }

  // ---- pure parts (run from node in tests/test_live_desk_js.py) ----

  function leagueIndex(key) {
    for (var i = 0; i < LEAGUES.length; i++) if (LEAGUES[i].key === key) return i;
    return LEAGUES.length;
  }

  // Team names for the row: the feed's own short name when it sends one, else the full name minus a trailing mascot.
  var MASCOTS = ["Black Knights", "Blue Devils", "Fighting Irish", "Golden Eagles", "Red Raiders", "Crimson Tide", "Mean Green", "Blue Jays", "Demon Deacons", "Horned Frogs", "Yellow Jackets", "Golden Gophers", "Scarlet Knights", "Red Storm", "Fighting Illini", "Mountain Hawks", "Big Green", "Red Foxes", "Great Danes", "Sun Devils",
    "Mocs", "Catamounts", "Crusaders", "Knights", "Wildcats", "Bulldogs", "Eagles", "Tigers", "Bears", "Hawks", "Lions", "Panthers", "Huskies", "Cougars", "Cardinals", "Spartans", "Trojans", "Terriers", "Greyhounds", "Hoyas", "Bruins", "Aggies", "Rams", "Owls", "Pirates", "Raiders", "Warriors", "Falcons", "Jayhawks", "Buckeyes", "Wolverines", "Hurricanes", "Seminoles", "Gators", "Mustangs", "Bobcats", "Bison", "Dukes", "Flyers", "Explorers", "Hornets", "Vikings", "Lancers", "Highlanders", "Zips", "Bulls", "Colonials", "Patriots", "Phoenix", "Racers", "Skyhawks", "Minutemen", "Billikens", "Musketeers", "Friars", "Orange", "Rebels", "Gaels", "Dons", "Pilots", "Toreros", "Waves", "Broncos", "Peacocks", "Governors", "Commodores", "Volunteers", "Razorbacks", "Gamecocks", "Boilermakers", "Hoosiers", "Hawkeyes", "Cornhuskers", "Sooners", "Cowboys", "Longhorns", "Utes", "Buffaloes", "Beavers", "Ducks", "Cavaliers", "Hokies", "Tar Heels", "Wolfpack", "Orangemen", "Nittany Lions", "Terrapins", "Badgers", "Gophers", "Golden Bears", "Bearcats", "Mavericks", "Anteaters", "Gauchos", "Matadors", "49ers", "Miners", "Roadrunners", "Thunderbirds", "Lumberjacks", "Antelopes", "Griffins", "Titans", "Penguins", "Redhawks", "Rockets", "Chippewas", "Broncs", "Zips", "Mountaineers", "Jackrabbits", "Coyotes", "Jaguars", "Leopards", "Quakers", "Tribe", "Pride", "Blazers", "Monarchs", "Spiders", "Keydets", "Paladins", "Bengals", "Redbirds", "Salukis", "Sycamores", "Braves", "Vandals", "Thunderwolves"];
  MASCOTS.sort(function (a, b) { return b.length - a.length; });
  function shortName(full, given) {
    if (given) return String(given);
    var n = String(full || "").trim();

    for (var i = 0; i < MASCOTS.length; i++) {
      var m = MASCOTS[i];
      if (n.length > m.length + 2 && n.slice(-(m.length + 1)) === " " + m) return n.slice(0, -(m.length + 1));
    }
    return n;
  }
  function shortTeam(full, given) { return shortName(full, given).replace(/^(\S.*?) University$/, "$1 U"); }

  // The clock text may carry a run line ("ARMY on a 9-1 run"): the period and time stay on their own line.
  function splitClock(text) {
    var parts = String(text || "").split(/\s*[|;\u00b7]\s*|\.\s+|\s[-\u2013\u2014]\s/), run = [], time = [];
    parts.forEach(function (x) { if (!x) return; (/\brun\b/i.test(x) ? run : time).push(x.trim()); });
    return { time: time.join(" "), run: run.join(" ") };
  }

  // Age of the score in the feed, when the feed states one. Never guessed.
  function scoreAge(g) {
    var s = g.score_age_s != null ? g.score_age_s : g.age_s;
    if (s == null) {
      var t = g.as_of || g.updated || g.seen_at;
      if (t != null) { var ms = typeof t === "number" ? (t < 1e12 ? t * 1000 : t) : Date.parse(t); if (!isNaN(ms)) s = Math.max(0, (Date.now() - ms) / 1000); }
    }
    return s == null || isNaN(s) ? null : s;
  }

  // One row per live game. `g` is a row from /api/ask/slate or /api/ask/board.
  function deskRow(league, g) {
    var q = g.quote || null, line = "";
    if (league.kind === "slate") {
      if (!q) line = "Fanatics total not in our feed right now: check your screen";
      else if (q.gone) line = "Total not offered in our latest check";
      else if (q.stale) line = "Total is old (" + ago(q.age_s) + "): not shown";
      else line = (q.fanatics ? "Fanatics total " : "Fanatics: none; " + (q.book || "another book") + " (not Fanatics) total ") + q.line +
        " (over " + money(q.over) + ", under " + money(q.under) + ")" + (q.age_s != null ? ", " + ago(q.age_s) + " old" : "");
    } else {
      line = g.has_lines ? "Lines saved: open the read for the Fanatics numbers" : "No lines saved for this game yet";
    }
    var flag = g.flag && g.flag.state ? g.flag : null;
    var ck = splitClock(g.clock || g.detail || ""), age = scoreAge(g);
    var awayS = shortTeam(g.away, g.away_short), homeS = shortTeam(g.home, g.home_short);
    var hasScore = g.away_pts != null && g.home_pts != null;
    return {
      awayShort: awayS, homeShort: homeS,
      shortTitle: awayS + " @ " + homeS,
      scoreText: hasScore ? awayS + " " + g.away_pts + ", " + homeS + " " + g.home_pts : "score not in our feed",
      timeText: ck.time || "clock not in our feed: check your screen",
      run: ck.run,
      ageText: age == null ? "feed age not stated: the TV may be ahead" : "feed " + ago(age) + " behind: the TV may be ahead",
      league: league.key,
      sport: league.label,
      id: String(g.id),
      title: g.away + " @ " + g.home,
      score: (g.away_pts == null ? "" : g.away_pts) + " - " + (g.home_pts == null ? "" : g.home_pts),
      clock: g.clock || g.detail || "",
      line: line,
      flagState: flag ? flag.state : null,
      flagTitle: flag ? flag.title : "",
      rank: flag && FLAG_RANK[flag.state] != null ? FLAG_RANK[flag.state] - (flag.alt ? 0.5 : 0) : 9
    };
  }

  // Merge every league's live games into one list: flagged first (the rail's own order), then sport, then name.
  function deskRows(results) {
    var rows = [];
    LEAGUES.forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      r.games.forEach(function (g) { if (g.status === "live") rows.push(deskRow(lg, g)); });
    });
    rows.sort(function (a, b) {
      if (a.rank !== b.rank) return a.rank - b.rank;
      var la = leagueIndex(a.league), lb = leagueIndex(b.league);
      if (la !== lb) return la - lb;
      return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
    });
    return rows;
  }

  // "Not started today: Men's college 36, NBA 6 ..." so nothing is hidden, only one tap away in the read panel's tabs.
  function notStarted(results) {
    var out = [];
    LEAGUES.forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      var n = r.games.filter(function (g) { return g.status !== "live" && g.status !== "final"; }).length;
      if (n) out.push(lg.label + " " + n);
    });
    return out;
  }

  var api = { shortName: shortName, splitClock: splitClock, LEAGUES: LEAGUES, deskRow: deskRow, deskRows: deskRows, notStarted: notStarted };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  window.SyndicateDesk = api;

  // ---- browser part ----
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function enabled() {
    try {
      var q = new URLSearchParams(location.search).get("desk");
      if (q === "on") localStorage.setItem("syDesk", "1");
      else if (q === "off") localStorage.removeItem("syDesk");
      return localStorage.getItem("syDesk") === "1";
    } catch (e) { return false; }
  }
  if (!enabled()) return;

  var S = { rows: [], notStarted: [], sel: null, wrap: null, list: null, read: null, panel: null, loaded: false };

  function getJSON(url) { return fetch(url).then(function (r) { return r.json(); }).catch(function () { return null; }); }

  function load() {
    return getJSON("/api/ask/board_tabs").then(function (t) {
      var tabs = (t && t.tabs) || {}, jobs = [], keys = [];
      LEAGUES.forEach(function (lg) {
        if (lg.kind === "board" && !(tabs[lg.key] && tabs[lg.key].have_file)) return;
        keys.push(lg.key);
        jobs.push(getJSON(lg.kind === "slate" ? "/api/ask/slate?league=" + lg.key : "/api/ask/board?league=" + lg.key));
      });
      return Promise.all(jobs).then(function (rs) {
        var results = {};
        keys.forEach(function (k, i) { results[k] = rs[i]; });
        S.rows = deskRows(results);
        S.notStarted = notStarted(results);
        S.loaded = true;
        paint();
      });
    });
  }

  function narrow() { return !S.wrap || S.wrap.getBoundingClientRect().width < WIDE_PX; }

  // Open a game's read in ask.js's own card. Uses the hook when it exists, else the existing buttons.
  function openGame(row, rowEl) {
    S.sel = row.league + ":" + row.id;
    if (window.SyndicateAsk && window.SyndicateAsk.open) {
      window.SyndicateAsk.open((row.league === "nba" ? "nbalive" : row.league), row.id);
    } else {
      var tab = null, want = null;
      LEAGUES.forEach(function (lg) { if (lg.key === row.league) want = lg.tab; });
      [].forEach.call(S.read.querySelectorAll(".cp-tabs button"), function (b) { if (want && b.textContent.indexOf(want) === 0) tab = b; });
      if (tab && !tab.classList.contains("on")) tab.click();
      var tries = 0, t = setInterval(function () {
        tries++;
        var btn = null;
        [].forEach.call(S.read.querySelectorAll("button.cp-open"), function (b) { if (b.textContent === row.title) btn = b; });
        if (btn) { clearInterval(t); btn.click(); }
        else if (tries > 20) clearInterval(t);
      }, 250);
    }
    paint(rowEl);
  }

  // Phone: the read sits right under the tapped row. Computer: it stays in the side panel.
  function placeRead(rowEl) {
    if (narrow() && rowEl && rowEl.parentNode) {
      rowEl.parentNode.insertBefore(S.read, rowEl.nextSibling);
      if (S.read.scrollIntoView) S.read.scrollIntoView({ block: "nearest" });
    } else if (S.read.parentNode !== S.panel) {
      S.panel.appendChild(S.read);
    }
  }

  function paint(openedRow) {
    var list = S.list;
    if (!list) return;
    // lift the read out of the list while it repaints, then put it back under the selected row
    if (S.read.parentNode === list) list.removeChild(S.read);
    list.textContent = "";
    list.appendChild(el("h2", "sy-desk__head", "Live now" + (S.loaded ? " (" + S.rows.length + ")" : "")));
    if (S.loaded && !S.rows.length) list.appendChild(el("div", "sy-desk__empty", "No game is live right now in any sport we read."));
    var selEl = null;
    S.rows.forEach(function (r) {
      var key = r.league + ":" + r.id, on = S.sel === key;
      var b = el("button", "sy-desk__row" + (on ? " is-on" : ""));
      b.type = "button";
      b.setAttribute("aria-pressed", on ? "true" : "false");
      var top = el("span", "sy-desk__top");
      top.appendChild(el("span", "sy-desk__sport", r.sport));
      if (r.flagTitle) top.appendChild(el("span", "sy-desk__flag sy-desk__flag--" + r.flagState, r.flagTitle));
      b.appendChild(top);
      b.appendChild(el("span", "sy-desk__title", r.shortTitle));
      b.appendChild(el("span", "sy-desk__score", r.scoreText));
      b.appendChild(el("span", "sy-desk__clock", r.timeText));
      if (r.run) b.appendChild(el("span", "sy-desk__run", r.run));
      b.appendChild(el("span", "sy-desk__age", r.ageText));
      b.appendChild(el("span", "sy-desk__line", r.line));
      b.onclick = function () { openGame(r, b); };
      list.appendChild(b);
      if (on) selEl = b;
    });
    if (S.notStarted.length) list.appendChild(el("div", "sy-desk__more", "Not started today: " + S.notStarted.join(" \u00b7 ") + ". The tabs in the read panel list them."));
    if (S.sel) placeRead(narrow() ? (selEl || openedRow) : null);
  }

  function mount() {
    var box = document.getElementById("aqCollege");
    if (document.getElementById("syDesk")) return true;
    if (!box) return false;
    var wrap = el("section", "sy-desk"); wrap.id = "syDesk";
    wrap.appendChild(el("div", "sy-desk__kicker", "Live desk"));
    var grid = el("div", "sy-desk__grid");
    var list = el("div", "sy-desk__list"), panel = el("div", "sy-desk__panel");
    grid.appendChild(list); grid.appendChild(panel); wrap.appendChild(grid);
    box.parentNode.insertBefore(wrap, box);
    panel.appendChild(box);
    S.wrap = wrap; S.list = list; S.panel = panel; S.read = box;
    paint();
    load();
    setInterval(function () { if (!document.hidden) load(); }, POLL_MS);
    return true;
  }

  var tries = 0, boot = setInterval(function () {
    tries++;
    if (mount() || tries > 40) clearInterval(boot);
  }, 300);
})();
