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
    { key: "nbalive", label: "NBA", kind: "slate", tab: "NBA live" },
    { key: "nhl", label: "NHL", kind: "board", tab: "NHL" },
    { key: "ncaaf", label: "College football", kind: "board", tab: "College football" },
    { key: "nfl", label: "NFL", kind: "board", tab: "NFL" },
    { key: "soccer", label: "Soccer", kind: "board", tab: "Soccer" }
  ];
  var HOOK_LEAGUES = ["ncaamb", "ncaaw", "nbalive"];   // the leagues Ask's open() hook knows; the board sports open through Ask's own buttons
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
  var MASCOTS = ["Chargers", "Trail Blazers", "Black Knights", "Blue Devils", "Fighting Irish", "Golden Eagles", "Red Raiders", "Crimson Tide", "Mean Green", "Blue Jays", "Demon Deacons", "Horned Frogs", "Yellow Jackets", "Golden Gophers", "Scarlet Knights", "Red Storm", "Fighting Illini", "Mountain Hawks", "Big Green", "Red Foxes", "Great Danes", "Sun Devils",
    "Mocs", "Catamounts", "Crusaders", "Knights", "Wildcats", "Bulldogs", "Eagles", "Tigers", "Bears", "Hawks", "Lions", "Panthers", "Huskies", "Cougars", "Cardinals", "Spartans", "Trojans", "Terriers", "Greyhounds", "Hoyas", "Bruins", "Aggies", "Rams", "Owls", "Pirates", "Raiders", "Warriors", "Falcons", "Jayhawks", "Buckeyes", "Wolverines", "Hurricanes", "Seminoles", "Gators", "Mustangs", "Bobcats", "Bison", "Dukes", "Flyers", "Explorers", "Hornets", "Vikings", "Lancers", "Highlanders", "Zips", "Bulls", "Colonials", "Patriots", "Phoenix", "Racers", "Skyhawks", "Minutemen", "Billikens", "Musketeers", "Friars", "Orange", "Rebels", "Gaels", "Dons", "Pilots", "Toreros", "Waves", "Broncos", "Peacocks", "Governors", "Commodores", "Volunteers", "Razorbacks", "Gamecocks", "Boilermakers", "Hoosiers", "Hawkeyes", "Cornhuskers", "Sooners", "Cowboys", "Longhorns", "Utes", "Buffaloes", "Beavers", "Ducks", "Cavaliers", "Hokies", "Tar Heels", "Wolfpack", "Orangemen", "Nittany Lions", "Terrapins", "Badgers", "Gophers", "Golden Bears", "Bearcats", "Mavericks", "Anteaters", "Gauchos", "Matadors", "49ers", "Miners", "Roadrunners", "Thunderbirds", "Lumberjacks", "Antelopes", "Griffins", "Titans", "Penguins", "Redhawks", "Rockets", "Chippewas", "Broncs", "Zips", "Mountaineers", "Jackrabbits", "Coyotes", "Jaguars", "Leopards", "Quakers", "Tribe", "Pride", "Blazers", "Monarchs", "Spiders", "Keydets", "Paladins", "Bengals", "Redbirds", "Salukis", "Sycamores", "Braves", "Vandals", "Thunderwolves",
    "Celtics", "Nets", "Hornets", "Bulls", "Cavaliers", "Mavericks", "Nuggets", "Pistons", "Rockets", "Pacers", "Grizzlies", "Heat", "Bucks", "Timberwolves", "Pelicans", "Knicks", "Thunder", "Magic", "76ers", "Suns", "Spurs", "Raptors", "Jazz", "Wizards", "Maple Leafs", "Bruins", "Sabres", "Red Wings", "Lightning", "Canadiens", "Senators", "Blue Jackets", "Devils", "Islanders", "Rangers", "Flyers", "Penguins", "Capitals", "Blackhawks", "Avalanche", "Stars", "Wild", "Predators", "Blues", "Jets", "Flames", "Oilers", "Canucks", "Ducks", "Kraken", "Golden Knights", "Sharks"];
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
  function shortTeam(full, given) {
    var n = shortName(full, given);
    if (!given && /^Los Angeles (Lakers|Clippers)$/.test(String(full || "").trim())) return "LA " + String(full).trim().split(" ")[2];   // two teams share the city
    return n.replace(/^(\S.*?) University$/, "$1 U");
  }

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
      ageText: age == null ? "" : "feed " + ago(age) + " behind: the TV may be ahead",
      ageKnown: age != null,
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

  // ---- My live bets (pure parts) ----
  // A saved Ask bet reads "Under 141.5 Away @ Home (Full game)". Only open ones count; nothing is graded or recomputed here.
  var BET_RE = /^(Over|Under) (\d+(?:\.\d+)?) (.+) @ (.+) \((Full game|1st half)\)$/;
  function parseBet(b) {
    var m = BET_RE.exec(String((b && b.selection) || ""));
    if (!m) return null;
    return { side: m[1].toLowerCase(), line: parseFloat(m[2]), away: m[3], home: m[4], seg: m[5] === "1st half" ? "h1" : "g",
      odds: b.odds, stake: b.stake, book: b.book || "", selection: b.selection };
  }
  function openBets(list) {
    var out = [];
    (list || []).forEach(function (b) { if (b && b.result === "open") { var p = parseBet(b); if (p) out.push(p); } });
    return out;
  }
  // The live row (men's college slate) the bet is on, by the two team names; null when the game is not live in our feed.
  function matchBet(bet, rows) {
    for (var i = 0; i < rows.length; i++) if (rows[i].league === "ncaamb" && rows[i].title === bet.away + " @ " + bet.home) return rows[i];
    return null;
  }
  // The server's own rows for the bet, kept word for word. `to_go` is shown only when the server sends it.
  function betLines(res) {
    var want = { "Needs": 1, "Fair cash-out": 1 }, out = [];
    ((res && res.rows) || []).forEach(function (r) { if (want[r.label]) out.push({ label: r.label, text: r.text }); });
    if (res && res.to_go != null) out.splice(1, 0, { label: "Normally still to come", text: res.to_go + " points" });
    return out;
  }
  // Owner only: the saved-bets answer counts only when it is a real JSON answer that says saving is on (a guest or a signed-out visitor gets a refusal or a login page).
  function betsVisible(answer) { return !!(answer && answer.ok === true && answer.saving === true && answer.bets && answer.bets.length); }

  // ---- Alerts (pure parts) ----
  // The server's own blowout alerts (/api/ask/alerts). Only open ones; the league comes from the rule (women's rule ends _w).
  function alertRows(answer) {
    if (!answer || answer.on !== true) return [];
    var out = [];
    (answer.alerts || []).forEach(function (a) {
      if (!a || a.status !== "open" || a.id == null) return;
      out.push({ key: a.key || a.id, league: /_w$/.test(String(a.rule || "")) ? "ncaaw" : "ncaamb", id: String(a.id), title: a.title || "Alert", text: a.text || "",
        fired_at: a.fired_at, fanatics: a.fanatics || null, alt: a.alt || null, stake: a.stake != null ? a.stake : (a.size != null ? a.size : null) });
    });
    return out;
  }

  // The numbers an alert carries, with their price and age, in words. Nothing is rounded or recomputed.
  function alertLines(a, nowMs) {
    var out = [];
    if (a.fanatics && a.fanatics.line != null) out.push("Fanatics total " + a.fanatics.line + ", under " + money(a.fanatics.under) + (a.fanatics.age_s != null ? " (quote " + ago(a.fanatics.age_s) + " old when it fired)" : ""));
    if (a.alt && a.alt.line != null) out.push(a.alt.book + " (not Fanatics) total " + a.alt.line + ", under " + money(a.alt.under) + (a.alt.outlier ? " (3+ points above the other books: may move soon)" : ""));
    if (a.fired_at != null && nowMs != null) { var m = Math.max(0, Math.round((nowMs / 1000 - a.fired_at) / 60)); out.push("Fired " + (m < 1 ? "under a minute" : m + " min") + " ago"); }
    if (a.stake != null) out.push("Suggested size: $" + a.stake);
    return out;
  }

  // An alert is "current" only while its game is on the live list and it fired within the last 10 minutes.
  var ALERT_FRESH_S = 600;
  function alertCurrent(a, onList, nowMs) {
    if (!onList) return false;
    if (a.fired_at == null || nowMs == null) return true;
    return (nowMs / 1000 - a.fired_at) <= ALERT_FRESH_S;
  }

  // The desk's funnel strip is ON by default whenever the desk is on and the server's funnel is on (scenario/ask_funnel.json). /ask?funnel=off hides it in this
  // browser (kept), /ask?funnel=on shows it again. Pure, so every combination is tested.
  function funnelWanted(search, stored) {
    var q = (String(search || "").match(/[?&]funnel=(on|off)\b/) || [])[1];
    if (q === "off") return { show: false, store: "0" };
    if (q === "on") return { show: true, store: "1" };
    return { show: stored !== "0", store: null };
  }
  // ---- the betting funnel (second switch, display only). Reads /api/ask/funnel as it is: stages come from the answer, so a fourth "watch" stage just appears when the server sends it.
  var BOOKS = { fanatics: "Fanatics", draftkings: "DraftKings", fanduel: "FanDuel", betmgm: "BetMGM", other: "another book" };
  function bookName(b) { var k = String(b || "").toLowerCase(); return BOOKS[k] || (b ? String(b) : ""); }
  function bookLabel(b) { return !b ? "" : /^fanatics$/i.test(b) ? "Fanatics" : bookName(b) + " (not Fanatics)"; }
  // "ncaab|2026-12-31|new_haven@nebraska" -> "New Haven at Nebraska" (the scored list carries the game only in its key)
  function gameFromKey(k) {
    var m = /\|([^|@]+)@([^|]+)$/.exec(String(k || ""));
    if (!m) return "";
    var t = function (x) { return x.split(/[_-]+/).map(function (w) { return w ? w.charAt(0).toUpperCase() + w.slice(1) : w; }).join(" "); };
    return t(m[1]) + " at " + t(m[2]);
  }
  function funnelRow(b, nowS) {
    var price = b.price == null ? null : money(b.price);
    return { key: b.key, game_key: b.game_key || "", label: b.label || "", fanatics: /^fanatics$/i.test(b.book || ""),
      priceText: price == null ? "No price saved" : bookLabel(b.book) + " " + price,
      chanceText: b.p == null ? "" : "Market chance " + Math.round(b.p * 100) + "%",
      ageText: b.age_s == null ? "quote age not given" : "quote " + ago(b.age_s) + " old",
      reason: b.sport_reason ? String(b.sport_reason) : "No sport reason stored for this bet.", betText: (b.label || "") + (price == null ? ", no price saved" : ", " + price + " " + bookLabel(b.book)), gameText: gameFromKey(b.game_key), shortReason: b.sport_reason ? String(b.sport_reason) : "No sport reason stored for this bet.", recText: b.p == null ? "" : "Market chance " + Math.round(b.p * 100) + "% (from the books, no edge claimed).", whyLines: [], live: b.phase === "live", sport: b.sport || "", type: b.type || "" };
  }
  var SPORT_NAMES = { nba: "NBA", nhl: "NHL", nfl: "NFL", mlb: "MLB", wnba: "WNBA", soccer: "Soccer", ncaaf: "College football", ncaab: "Men's college", ncaamb: "Men's college", wncaab: "Women's college", ncaaw: "Women's college" };
  function sportName(k) { return SPORT_NAMES[String(k || "").toLowerCase()] || String(k || "").toUpperCase(); }
  // Rule rows from signal_score/rules.json (schema signal_score_rules_v1): one row per game and rule, counted by game.
  // "3:29 AM CT" from an ISO time (Central time, the page's own zone); "" when it cannot be read.
  function centralTime(iso) {
    var d = new Date(iso);
    if (!iso || isNaN(d.getTime())) return "";
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric", minute: "2-digit" }).format(d) + " CT"; } catch (e) { return ""; }
  }
  function qualifiedText(forS, firstIso) {
    var t = centralTime(firstIso);
    if (forS == null) return t ? "First seen " + t : "";
    if (forS < 60) return "Just qualified" + (t ? " (first seen " + t + ")" : "");
    return "Qualified for " + ago(forS) + (t ? " (first seen " + t + ")" : "");
  }
  function shortRecordLabel(l) { return String(l || "").replace(/\s*\([^)]*\)/g, ""); }
  function ruleRow(w, nowS) {
    var b = w.bet, rec = w.record, sr = w.sport_reason || {}, bits = [];
    if (sr.text) bits.push(sr.text);
    var facts = (sr.facts || []).map(function (f) {
      if (f && typeof f === "object") return String(f.fact || "").replace(/_/g, " ") + ": " + (Array.isArray(f.value) ? f.value.join(" and ") : f.value);
      return String(f);
    });
    if (facts.length) bits.push("Measured: " + facts.join("; ") + ".");
    (sr.missing || []).forEach(function (m) { bits.push("Missing: " + m + "."); });
    if (sr.general) bits.push(sr.general);
    var shortSent = (sr.text || "").split(/(?<=\.)\s+/).filter(function (x) { return /points a minute/.test(x); })[0] || (sr.text || "").split(/(?<=\.)\s+/)[0] || "";
    var WK = { unproven_record: "Record not above zero yet", getting_close: "Getting close to the rule", line_or_price_fails: "Line or price fails the rule", quote_age_missing: "Quote age unknown" };
    var line = b ? bookLabel(b.book) + " total " + b.line + ", under " + money(b.under) + (b.line_age_s != null ? " (quote " + ago(b.line_age_s) + " old)" : "")
      : "No quote on the line now";
    var sideWord = String(w.side || "under").replace(/^./, function (c) { return c.toUpperCase(); });
    var atBook = b ? (/^fanatics$/i.test(b.book || "") ? "at Fanatics" : bookName(b.book) + " (not Fanatics)") : "";
    var betText = b ? sideWord + " " + b.line + " total points, " + money(b.under) + ", " + atBook : "No quote on the total now";
    var recText = rec ? "Past record: " + (rec.return_pct > 0 ? "+" : "") + rec.return_pct + "% over " + rec.games + " games, this season (" + shortRecordLabel(rec.label || rec.group) + "; range " + rec.low_90 + "% to " + rec.high_90 + "%)." + (rec.note && rec.note.length < 160 ? " " + rec.note : "") : "No past record stored.";
    var known = b && b.quote_age_known !== false && b.line_age_s != null, qa = known ? b.line_age_s : null;
    var quoteText = !b ? "" : !known ? "quote age unknown: check your screen" : "quote " + ago(qa) + " old" + (b.seen_age_s != null ? ", checked " + ago(b.seen_age_s) + " ago" : "") + (qa > 60 ? ": old, check your screen" : "");
    var whyLines = [];
    if (rec && rec.label && shortRecordLabel(rec.label) !== rec.label) whyLines.push("About this record group: " + rec.label + ".");
    if (rec && rec.note && rec.note.length >= 160) whyLines.push("About this record: " + rec.note);
    if (facts.length) whyLines.push("Measured: " + facts.join("; ") + ".");
    (sr.missing || []).forEach(function (m) { whyLines.push("Missing: " + m + "."); });
    if (sr.general) whyLines.push(sr.general);
    var qualText = qualifiedText(w.qualified_for_s, w.first_qualified_at);
    return { qualText: qualText, movesNote: w.line_moves_note ? String(w.line_moves_note) : "", quoteText: quoteText, betText: betText, gameText: shortName(w.away) + " at " + shortName(w.home), shortReason: shortSent || "No sport reason stored for this bet.", recText: recText, whyLines: whyLines,
      firedKey: w.box_game_id == null ? "" : String(w.box_game_id),
      key: String(w.game_key) + "|" + String(w.rule_id), rule: true, sport: w.sport || w.league || "", type: "game", stage: w.stage, game_key: w.game_key, box_game_id: w.box_game_id == null ? "" : String(w.box_game_id),
      league: w.league, label: shortName(w.away) + " at " + shortName(w.home),
      scoreText: w.away_pts == null ? "" : (shortName(w.away) + " " + w.away_pts + ", " + shortName(w.home) + " " + w.home_pts),
      clock: w.clock || "", lead: w.lead, fanatics: !!b && /^fanatics$/i.test(b.book || ""), priceText: line, reason: bits.join(" ") || "No sport reason stored for this bet.",
      record: rec ? "Past record, " + (rec.label || rec.group) + ": " + rec.games + " games, " + (rec.return_pct > 0 ? "+" : "") + rec.return_pct + "% [" + rec.low_90 + ", " + rec.high_90 + "] at the " + (rec.basis || "price 45 seconds after the trigger") + "." + (rec.note ? " " + rec.note : "") : "No past record stored",
      tag: w.stage === "watch" ? "Watch: " + (WK[w.watch_kind] ? WK[w.watch_kind].replace(/^./, function (c) { return c.toLowerCase(); }) : "live rule") : w.stage === "place" ? "Live rule: Place" : "Live rule: Opportunity (past record, forward test running)",
      band: rec ? (rec.label || rec.group || "") : "",
      notYet: w.stage !== "place" ? (w.why_not_place || "") : "", chanceText: "", ageText: "" };
  }
  function rulesView(doc, nowS) {
    if (!doc || doc.schema !== "signal_score_rules_v1") return null;
    var age = nowS != null && doc.updated_at ? nowS - Date.parse(doc.updated_at) / 1000 : null;
    var stale = age == null || age > (doc.stale_after_s || 90), seen = {}, by = { watch: [], opportunity: [], place: [] };
    // One row per BET: game, market, segment, side and (props) player. Today's rows carry no market/segment/player, so they are full-game totals, under.
    var groups = {}, order = [];
    (doc.rows || []).forEach(function (w) {
      if (!by[w.stage]) return;
      var base = [w.game_key, w.market || "total", w.segment || "game", w.player || ""].join("|"), side = String(w.side || "under").toLowerCase();
      var g = groups[base] || (groups[base] = { sides: {}, order: [], first: w }); if (!groups[base].seenOrder) { groups[base].seenOrder = 1; order.push(base); }
      var sg = g.sides[side] || (g.sides[side] = { rows: [] }); if (!sg.rows.length) g.order.push(side);
      sg.rows.push(w);
    });
    order.forEach(function (base) {
      var g = groups[base], conflict = g.order.length > 1, rows = [];
      g.order.forEach(function (sd) { g.sides[sd].rows.forEach(function (w) { rows.push({ w: w, side: sd }); }); });
      var r0 = ruleRow(rows[0].w, nowS);
      r0.ruleLines = rows.map(function (x) { var q = ruleRow(x.w, nowS); return { rule_id: x.w.rule_id, tag: q.tag, reason: q.reason, record: q.record, side: x.side }; });
      r0.key = base; r0.side = rows[0].side; r0.market = rows[0].w.market || "total"; r0.segment = rows[0].w.segment || "game"; r0.player = rows[0].w.player || "";
      if (!r0.fanatics) rows.forEach(function (x) { var q = ruleRow(x.w, nowS); if (q.fanatics && !r0.fanatics) { r0.fanatics = true; r0.priceText = q.priceText; } });
      var stage = rows[0].w.stage;
      if (conflict) { stage = "watch"; r0.conflict = true; r0.tag = "Conflict: rules point both ways. Held at Watch"; r0.priceText = "No bet: the rules disagree"; r0.fanatics = false; }
      r0.stage = stage; by[stage].push(r0);
    });
    var n = {}; Object.keys(by).forEach(function (k) { var g = {}; by[k].forEach(function (r) { g[r.game_key] = 1; }); n[k] = Object.keys(g).length; });
    return { stale: stale, ageS: age, rows: by, n: n, placeWhy: (doc.place_empty_because || {}).text || "", games: (doc.counts || {}).games_checked };
  }
  // An alert whose game is already a rule row is the same item: drop it from the alert strip so a game never shows twice.
  function alertsNotInRules(alerts, rv) {
    if (!rv || rv.stale) return alerts;
    var ids = {}; ["watch", "opportunity", "place"].forEach(function (k) { rv.rows[k].forEach(function (r) { if (r.box_game_id) ids[r.box_game_id] = 1; }); });
    return alerts.filter(function (a) { return !ids[String(a.id)]; });
  }
  // Filters and paging, so a stage with hundreds of rows stays usable. Pure; the page shows PAGE rows and a "show more" button.
  var PAGE = 12;
  function funnelFilter(rows, sport, typ, limit) {
    var keep = rows.filter(function (x) { return (!sport || x.sport === sport) && (!typ || x.type === typ); });
    return { rows: keep.slice(0, limit || PAGE), total: keep.length, more: Math.max(0, keep.length - (limit || PAGE)) };
  }
  function funnelSports(rows) {
    var seen = {}, out = [];
    rows.forEach(function (x) { if (x.sport && !seen[x.sport]) { seen[x.sport] = 1; out.push(x.sport); } });
    return out.sort();
  }
  function funnelView(r, phase, rv) {
    if (!r || r.ok === false || !r.enabled || !r.available) return null;
    var fs = (r.funnel || []).slice();
    if (!fs.some(function (f) { return f.stage === "watch"; })) {   // the server's list may not carry a watch stage yet: the rule rows still need one
      var at = fs.length && fs[0].stage === "all" ? 1 : 0;
      fs.splice(at, 0, { stage: "watch", label: "Watch", n: 0 });
    }
    var stages = fs.map(function (f) {
      var rows = ((r.lists || {})[f.stage] || []).filter(function (b) { return !phase || phase === "all" || (phase === "live") === (b.phase === "live"); }).map(funnelRow);
      var rr = rv && !rv.stale && rv.rows[f.stage] ? rv.rows[f.stage].filter(function (x) { return !phase || phase === "all" || phase === "live"; }) : [];
      var g = rv && !rv.stale && rv.n[f.stage] ? rv.n[f.stage] : 0, n = f.n;   // lines (counts.json) and games (rules.json) are different units: never added
      var why = n + g === 0 ? (f.stage === "place" && rv && rv.placeWhy ? rv.placeWhy : (rv && !rv.stale && f.stage === "opportunity" ? "No game meets an Opportunity rule right now." : rv && !rv.stale && f.stage === "watch" ? "No game is one gate short of a rule right now." : ((r.why_empty || {})[f.stage] || "Nothing in this stage yet."))) : "";
      return { stage: f.stage, label: f.label, n: n, games: g, why: why, rows: rr.concat(rows) };
    });
    if (rv && rv.stale) stages.forEach(function (st) { if (st.stage !== "all") st.note = "The rule list is not current, so live-rule games are left out."; });
    // Fanatics-quoted bets first inside a stage; the rest keep the server's order.
    stages.forEach(function (st) { st.rows = st.rows.filter(function (x) { return x.fanatics; }).concat(st.rows.filter(function (x) { return !x.fanatics; })); });
    return { stages: stages, stale: !!r.stale, unproven: !!r.unproven, sample: !!r.sample };
  }

  var api = { funnelWanted: funnelWanted, qualifiedText: qualifiedText, shortRecordLabel: shortRecordLabel, gameFromKey: gameFromKey, sportName: sportName, pagedLinesNote: pagedLinesNote, funnelFilter: funnelFilter, funnelSports: funnelSports, rulesView: rulesView, alertsNotInRules: alertsNotInRules, funnelView: funnelView, funnelRow: funnelRow, alertCurrent: alertCurrent, alertLines: alertLines, alertRows: alertRows, parseBet: parseBet, openBets: openBets, matchBet: matchBet, betLines: betLines, betsVisible: betsVisible, shortName: shortName, splitClock: splitClock, LEAGUES: LEAGUES, deskRow: deskRow, deskRows: deskRows, notStarted: notStarted };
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

  var S = { alerts: [], alertBox: null, bets: [], betRes: {}, betBox: null, rows: [], notStarted: [], sel: null, wrap: null, list: null, read: null, panel: null, loaded: false };

  function getJSON(url) { return fetch(url).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }

  function betKey(b) { return b.selection + "|" + b.odds + "|" + b.stake; }
  function loadAlerts() {
    return getJSON("/api/ask/alerts").then(function (a) { S.alerts = alertRows(a); paintAlerts(); paintFunnel(); });
  }
  function paintAlerts() {
    var box = S.alertBox;
    if (!box) return;
    if (S.read && S.read.parentNode === box && S.panel) S.panel.appendChild(S.read);   // keep the open read when the box repaints
    box.textContent = "";
    var alerts = alertsNotInRules(S.alerts, F.rv);
    if (!alerts.length) { box.hidden = true; return; }     // alerts off or none open: nothing at all
    box.hidden = false;
    var now = Date.now(), cur = [], old = [];
    alerts.forEach(function (a) {
      var row = null;
      S.rows.forEach(function (r) { if (r.league === a.league && r.id === a.id) row = r; });
      (alertCurrent(a, !!row, now) ? cur : old).push({ a: a, row: row });
    });
    box.appendChild(el("h2", "sy-desk__head", "Alerts now (" + cur.length + ")"));
    if (!cur.length) box.appendChild(el("div", "sy-desk__empty", "No alert is current."));
    cur.concat(old).forEach(function (x, i) {
      var a = x.a, row = x.row, stale = i >= cur.length;
      var c = el("div", "sy-desk__alert" + (stale ? " is-old" : ""));
      if (stale) c.appendChild(el("div", "sy-desk__oldtag", "Earlier, don't bet from this"));
      c.appendChild(el("div", "sy-desk__title", a.title));
      alertLines(a, now).forEach(function (t) { c.appendChild(el("div", "sy-desk__line", t)); });
      c.appendChild(el("div", "sy-desk__line", row ? "Now on the list: " + row.line : "That game is not on the live list now."));
      if (a.text) { var d = el("details", "sy-desk__more2"); d.appendChild(el("summary", null, "What the server says")); d.appendChild(el("div", "sy-desk__line", a.text)); c.appendChild(d); }
      var b = el("button", "sy-desk__go", "Open the read here"); b.type = "button";
      b.onclick = function () {
        var rowEl = null;
        [].forEach.call(S.list.querySelectorAll(".sy-desk__row"), function (y) { if (row && y.querySelector(".sy-desk__title") && y.querySelector(".sy-desk__title").textContent === row.shortTitle) rowEl = y; });
        openGame(row || { league: a.league, id: a.id, title: "", shortTitle: "" }, rowEl || c);
      };
      c.appendChild(b);
      box.appendChild(c);
    });
  }
  function loadBets() {
    return getJSON("/api/ask/college_bets").then(function (a) {
      S.bets = betsVisible(a) ? openBets(a.bets) : [];
      var jobs = [];
      S.bets.forEach(function (b) {
        var row = matchBet(b, S.rows);
        if (!row) return;
        var q = "/api/ask/card_bet?league=ncaamb&id=" + encodeURIComponent(row.id) + "&seg=" + b.seg + "&side=" + b.side + "&line=" + b.line + (b.odds != null ? "&price=" + b.odds : "") + (b.stake != null ? "&stake=" + b.stake : "");
        jobs.push(getJSON(q).then(function (r) { S.betRes[betKey(b)] = r && r.available ? r : null; }));
      });
      return Promise.all(jobs);
    }).then(paintBets);
  }
  function paintBets() {
    var box = S.betBox;
    if (!box) return;
    box.textContent = "";
    if (!S.bets.length) { box.hidden = true; return; }   // no open bet (or not the owner): nothing at all
    box.hidden = false;
    box.appendChild(el("h2", "sy-desk__head", "My live bets (" + S.bets.length + ")"));
    S.bets.forEach(function (b) {
      var row = matchBet(b, S.rows), c = el("div", "sy-desk__bet");
      c.appendChild(el("div", "sy-desk__title", b.selection));
      c.appendChild(el("div", "sy-desk__line", "$" + b.stake + " at " + money(b.odds) + (b.book ? " at " + bookName(b.book) : "") + ". Saved by you; not placed by the app."));
      if (!row) {
        c.appendChild(el("div", "sy-desk__line", "Not live in our feed right now: check your screen."));
      } else {
        c.appendChild(el("div", "sy-desk__score", row.scoreText));
        c.appendChild(el("div", "sy-desk__clock", row.timeText));
        if (row.ageText) c.appendChild(el("div", "sy-desk__age", row.ageText));
        var res = S.betRes[betKey(b)], ls = betLines(res);
        if (!ls.length) c.appendChild(el("div", "sy-desk__line", "No points or cash-out figure from our read right now."));
        ls.forEach(function (l) { var d = el("div", "sy-desk__line"); d.appendChild(el("strong", null, l.label + ": ")); d.appendChild(document.createTextNode(l.text)); c.appendChild(d); });
      }
      box.appendChild(c);
    });
  }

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
        return Promise.all([loadAlerts(), loadBets()]).then(function () { paint(); });
      });
    });
  }

  function narrow() { return !S.wrap || S.wrap.getBoundingClientRect().width < WIDE_PX; }

  // Open a game's read in ask.js's own card. Uses the hook when it exists, else the existing buttons.
  function openGame(row, rowEl) {
    S.sel = row.league + ":" + row.id;
    if (window.SyndicateAsk && window.SyndicateAsk.open && HOOK_LEAGUES.indexOf(row.league) >= 0) {
      window.SyndicateAsk.open(row.league, row.id);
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
    if (S.loaded && S.rows.length) {
      var anyAge = S.rows.some(function (r) { return r.ageKnown; });
      list.appendChild(el("div", "sy-desk__note", "Scores come from our feed, which can run behind the TV: check your screen before you bet." + (anyAge ? " A row shows the feed's age where the server gives one." : " The server gives no feed age for these games yet.")));
    }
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
      if (r.ageText) b.appendChild(el("span", "sy-desk__age", r.ageText));
      b.appendChild(el("span", "sy-desk__line", r.line));
      b.onclick = function () { openGame(r, b); };
      list.appendChild(b);
      if (on) selEl = b;
    });
    if (S.notStarted.length) list.appendChild(el("div", "sy-desk__more", "Not started today: " + S.notStarted.join(" \u00b7 ") + ". The tabs in the read panel list them."));
    if (S.sel) placeRead(narrow() ? (selEl || openedRow) : null);
  }

  // ---- funnel strip (shown by default on the desk; /ask?funnel=off hides it, remembered in "syFunnel")
  var F = { lines: {}, sport: "", typ: "", limit: 12, rv: null, box: null, st: "opportunity", phase: "all", sel: null, view: null, read: null };
  function funnelOn() {
    try {
      var w = funnelWanted(location.search || "", localStorage.getItem("syFunnel"));
      if (w.store === "1") localStorage.setItem("syFunnel", "1"); else if (w.store === "0") localStorage.setItem("syFunnel", "0");
      return w.show;
    } catch (e) { return true; }
  }
  function loadFunnel() {
    return Promise.all([getJSON("/api/ask/funnel" + (F.phase !== "all" ? "?phase=" + F.phase : "")), getJSON("/api/ask/funnel/rules")]).then(function (res) {
      var r = res[0], rv = rulesView(res[1], Date.now() / 1000);
      if ((!r || !r.available) && rv) r = { ok: true, enabled: true, available: true, unproven: true, lists: {}, why_empty: {}, funnel: [{ stage: "watch", label: "Watch", n: 0 }, { stage: "opportunity", label: "Opportunity for betting", n: 0 }, { stage: "place", label: "Place this bet", n: 0 }] };
      F.rv = rv; F.view = funnelView(r, F.phase, rv); paintAlerts(); paintFunnel();
    });
  }
  // Paging the scored lines (GET /api/ask/funnel/list, from PR 613). If the route is not there the five lines of the overview stay as they were.
  function linesKey(stage) { return [stage, F.sport, F.typ, F.phase].join("|"); }
  function loadMoreLines(stage) {
    var key = linesKey(stage), cur = F.lines[key] || { items: [], total: null, partial: false, na: false };
    var q = "/api/ask/funnel/list?stage=" + encodeURIComponent(stage) + "&offset=" + cur.items.length + "&limit=50" + (F.sport ? "&sport=" + encodeURIComponent(F.sport) : "") + (F.typ ? "&type=" + F.typ : "") + (F.phase !== "all" ? "&phase=" + F.phase : "");
    return getJSON(q).then(function (r) {
      if (!r || !r.items) { cur.na = true; }
      else { cur.items = cur.items.concat(r.items.map(function (b) { return funnelRow(b); })); cur.total = r.total; cur.stage_total = r.stage_total; cur.partial = !!r.partial; }
      F.lines[key] = cur; paintFunnel();
    });
  }
  function pagedLinesNote(st) {
    var f = function (n) { return Number(n).toLocaleString("en-US"); };
    var gone = st.stage_total != null && st.total != null ? st.stage_total - st.total : 0;
    return "Showing " + f(st.items.length) + " of " + f(st.total) + (st.partial ? " saved lines." : " lines.") + (gone > 0 ? " " + f(gone) + " other lines were scored but are not saved in full and cannot be opened." : "");
  }
  // A game that is both an alert and a rule row is one entry: the row carries the alert's time.
  function alertTimeFor(r) {
    if (!r.rule) return "";
    var hit = null;
    S.alerts.forEach(function (a) { if (String(a.id) === r.firedKey && a.league === r.league) hit = a; });
    if (!hit || hit.fired_at == null) return hit ? "This is also a live alert." : "";
    var m = Math.max(0, Math.round((Date.now() / 1000 - hit.fired_at) / 60));
    return "Alert fired " + (m < 1 ? "under a minute" : m + " min") + " ago.";
  }
  function paintFunnel() {
    var box = F.box; if (!box) return;
    box.textContent = "";
    if (!F.view) { box.hidden = true; return; }
    box.hidden = false;
    var v = F.view, bar = el("div", "sy-desk__fun");
    v.stages.forEach(function (st) {
      var b = el("button", "sy-desk__stage" + (st.stage === F.st ? " is-on" : "") + (st.n + (st.games || 0) ? "" : " is-zero"));
      b.type = "button";
      b.appendChild(el("b", null, st.games ? st.games + (st.games === 1 ? " game" : " games") : Number(st.n).toLocaleString("en-US")));
      b.appendChild(document.createTextNode(st.label));
      if (!st.games && (st.stage === "all" || st.n)) b.appendChild(el("span", "sy-desk__age", "lines"));
      else if (st.games && st.n) b.appendChild(el("span", "sy-desk__age", Number(st.n).toLocaleString("en-US") + " scored lines"));
      b.onclick = function () { F.st = st.stage; F.sel = null; paintFunnel(); };
      bar.appendChild(b);
    });
    box.appendChild(bar);
    var chips = el("div", "sy-desk__chips");
    [["all", "Pregame and live"], ["pregame", "Pregame"], ["live", "Live"]].forEach(function (x) {
      var c = el("button", "sy-desk__chip" + (F.phase === x[0] ? " is-on" : ""), x[1]); c.type = "button";
      c.onclick = function () { F.phase = x[0]; loadFunnel(); }; chips.appendChild(c);
    });
    var cur0 = v.stages.filter(function (x) { return x.stage === F.st; })[0] || { rows: [] };
    [["", "Games and props"], ["game", "Games"], ["prop", "Props"]].forEach(function (x) {
      var c = el("button", "sy-desk__chip" + (F.typ === x[0] ? " is-on" : ""), x[1]); c.type = "button";
      c.onclick = function () { F.typ = x[0]; F.limit = 12; paintFunnel(); }; chips.appendChild(c);
    });
    [""].concat(funnelSports(cur0.rows)).forEach(function (sp) {
      var c = el("button", "sy-desk__chip" + (F.sport === sp ? " is-on" : ""), sp ? sportName(sp) : "All sports"); c.type = "button";
      c.onclick = function () { F.sport = sp; F.limit = 12; paintFunnel(); }; chips.appendChild(c);
    });
    box.appendChild(chips);
    if (v.stale) box.appendChild(el("div", "sy-desk__note", "The scored list is not current: its last update is older than its limit."));
    if (F.rv) box.appendChild(el("div", "sy-desk__note" + (F.rv.stale ? " sy-desk__note--bad" : ""), F.rv.stale ? "The rule list is not updating: last update " + (F.rv.ageS == null ? "time unknown" : ago(F.rv.ageS) + " ago") + ". Live-rule games are left out until it updates." : "Rule list updated " + ago(F.rv.ageS) + " ago."));
    else box.appendChild(el("div", "sy-desk__note sy-desk__note--bad", "The rule list is not available, so live-rule games are not shown."));
    if (v.unproven) box.appendChild(el("div", "sy-desk__note", "Nothing has passed its forward test yet, so there is no Place this bet. Scored lines show only the market's own chance; no edge is claimed on them. Display only, not a bet call."));
    var cur = v.stages.filter(function (x) { return x.stage === F.st; })[0];
    if (!cur) return;
    var paged = F.lines[linesKey(cur.stage)];
    var shownRows = paged && paged.items.length ? cur.rows.filter(function (x) { return x.rule; }).concat(paged.items) : cur.rows;
    var fl = funnelFilter(shownRows, F.sport, F.typ, F.limit);
    if (!fl.rows.length) box.appendChild(el("div", "sy-desk__empty", cur.label + ": " + (cur.games ? cur.games + " games, " : "") + cur.n + " lines. " + (cur.why || "Nothing for that filter.")));
    if (cur.note) box.appendChild(el("div", "sy-desk__note", cur.note));
    var inner = el("div", "sy-desk__fbody"); box.appendChild(inner);
    fl.rows.forEach(function (r) {
      var c = el("div", "sy-desk__row" + (F.sel === r.key ? " is-on" : "")); c.setAttribute("role", "button"); c.setAttribute("tabindex", "0");
      if (r.tag) c.appendChild(el("span", "sy-desk__pill", r.tag));
      c.appendChild(el("span", "sy-desk__betline" + (r.fanatics ? " sy-desk__fan" : ""), (r.betText || r.priceText) + (r.quoteText ? " \u00b7 " + r.quoteText : "")));
      if (r.qualText) c.appendChild(el("span", "sy-desk__age", r.qualText));
      if (r.movesNote) c.appendChild(el("span", "sy-desk__line sy-desk__moves", r.movesNote));
      var gt = [r.scoreText || r.gameText || r.label].concat(r.clock ? [r.clock] : []).join(" \u00b7 ");
      c.appendChild(el("span", "sy-desk__title", gt));
      c.appendChild(el("span", "sy-desk__line", r.shortReason || r.reason));
      if (r.recText) c.appendChild(el("span", "sy-desk__line", r.recText));
      var al = alertTimeFor(r); if (al) c.appendChild(el("span", "sy-desk__line sy-desk__alerted", al));
      if (r.ageText) c.appendChild(el("span", "sy-desk__age", r.ageText));
      var more = (r.whyLines || []).slice();
      if (r.ruleLines && r.ruleLines.length > 1) r.ruleLines.forEach(function (x) { more.unshift("Rule " + x.rule_id + (x.side ? " (" + x.side + ")" : "") + ": " + x.record); });
      if (more.length) {
        var d = el("details", "sy-desk__more2"); d.appendChild(el("summary", null, "Why, and what's missing"));
        more.forEach(function (t) { d.appendChild(el("div", "sy-desk__line", t)); });
        d.onclick = function (ev) { if (ev && ev.stopPropagation) ev.stopPropagation(); };
        c.appendChild(d);
      }
      c.onclick = function () { if (r.rule && r.box_game_id && r.league) openGame({ league: r.league, id: r.box_game_id, title: "", shortTitle: "" }, c); else if (!r.rule && !r.noOpen) openFunnelBet(r, c); };
      inner.appendChild(c);
      if (F.sel === r.key && F.read) inner.appendChild(F.read);
    });
    if (paged && paged.items.length && paged.total != null) box.appendChild(el("div", "sy-desk__note", pagedLinesNote(paged)));
    var canFetch = cur.n > 0 && !(paged && paged.na) && (!paged || !paged.items.length || paged.items.length < paged.total);
    if (fl.more || canFetch) {
      var m = el("button", "sy-desk__chip", "Show more"); m.type = "button";
      m.onclick = function () { if (fl.more) { F.limit += 12; paintFunnel(); } else loadMoreLines(cur.stage).then(function () { F.limit += 12; paintFunnel(); }); };
      box.appendChild(m);
    }
    if (paged && paged.na) box.appendChild(el("div", "sy-desk__note", "More lines are not available from the server yet; showing the top lines only."));
  }
  function openFunnelBet(r, rowEl) {
    F.sel = F.sel === r.key ? null : r.key; F.read = null;
    if (!F.sel) { paintFunnel(); return; }
    F.read = el("div", "sy-desk__bet"); F.read.appendChild(el("div", "sy-desk__line", "Loading the read."));
    paintFunnel();
    getJSON("/api/ask/funnel/bet?key=" + encodeURIComponent(r.key) + "&game_key=" + encodeURIComponent(r.game_key)).then(function (a) {
      var box = el("div", "sy-desk__bet");
      var bl = a && a.blocks || [];
      if (!bl.length) box.appendChild(el("div", "sy-desk__line", "The read is not available now."));
      bl.forEach(function (x) { if (x.type === "text") box.appendChild(el("div", "sy-desk__line", x.text)); });
      F.read = box; paintFunnel();
    });
  }

  function mount() {
    var box = document.getElementById("aqCollege");
    if (document.getElementById("syDesk")) return true;
    if (!box) return false;
    var wrap = el("section", "sy-desk"); wrap.id = "syDesk";
    wrap.appendChild(el("div", "sy-desk__kicker", "Live desk"));
    wrap.className += " sy-desk--funnel";   // the desk is on, so Ask's older funnel strip is hidden whether or not the new one shows
    if (funnelOn()) { var fb = el("section", "sy-desk__funnel"); fb.hidden = true; F.box = fb; wrap.appendChild(fb); loadFunnel(); setInterval(function () { if (!document.hidden) loadFunnel(); }, 15000); }
    var al = el("section", "sy-desk__bets"); al.hidden = true; S.alertBox = al; wrap.appendChild(al);
    var bets = el("section", "sy-desk__bets"); bets.hidden = true; S.betBox = bets; wrap.appendChild(bets);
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
