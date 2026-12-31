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
  // The NBA's pregame board: read only for "Not started today" and its price age. Live NBA games stay on the live card (nbalive), so they never show twice.
  var PREGAME_ONLY = [{ key: "nba", label: "NBA", kind: "board", tab: "NBA" }];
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

  var PRICE_OLD_S = 600;
  function leagueIndex(key) {
    for (var i = 0; i < LEAGUES.length; i++) if (LEAGUES[i].key === key) return i;
    return LEAGUES.length;
  }

  // Team names for the row: the feed's own short name when it sends one, else the full name minus a trailing mascot.
  var MASCOTS = ["Royals", "Chargers", "Trail Blazers", "Black Knights", "Blue Devils", "Fighting Irish", "Golden Eagles", "Red Raiders", "Crimson Tide", "Mean Green", "Blue Jays", "Demon Deacons", "Horned Frogs", "Yellow Jackets", "Golden Gophers", "Scarlet Knights", "Red Storm", "Fighting Illini", "Mountain Hawks", "Big Green", "Red Foxes", "Great Danes", "Sun Devils",
    "Mocs", "Catamounts", "Crusaders", "Knights", "Wildcats", "Bulldogs", "Eagles", "Tigers", "Bears", "Hawks", "Lions", "Panthers", "Huskies", "Cougars", "Cardinals", "Spartans", "Trojans", "Terriers", "Greyhounds", "Hoyas", "Bruins", "Aggies", "Rams", "Owls", "Pirates", "Raiders", "Warriors", "Falcons", "Jayhawks", "Buckeyes", "Wolverines", "Hurricanes", "Seminoles", "Gators", "Mustangs", "Bobcats", "Bison", "Dukes", "Flyers", "Explorers", "Hornets", "Vikings", "Lancers", "Highlanders", "Zips", "Bulls", "Colonials", "Patriots", "Phoenix", "Racers", "Skyhawks", "Minutemen", "Billikens", "Musketeers", "Friars", "Orange", "Rebels", "Gaels", "Dons", "Pilots", "Toreros", "Waves", "Broncos", "Peacocks", "Governors", "Commodores", "Volunteers", "Razorbacks", "Gamecocks", "Boilermakers", "Hoosiers", "Hawkeyes", "Cornhuskers", "Sooners", "Cowboys", "Longhorns", "Utes", "Buffaloes", "Beavers", "Ducks", "Cavaliers", "Hokies", "Tar Heels", "Wolfpack", "Orangemen", "Nittany Lions", "Terrapins", "Badgers", "Gophers", "Golden Bears", "Bearcats", "Mavericks", "Anteaters", "Gauchos", "Matadors", "49ers", "Miners", "Roadrunners", "Thunderbirds", "Lumberjacks", "Antelopes", "Griffins", "Titans", "Penguins", "Redhawks", "Rockets", "Chippewas", "Broncs", "Zips", "Mountaineers", "Jackrabbits", "Coyotes", "Jaguars", "Leopards", "Quakers", "Tribe", "Pride", "Blazers", "Monarchs", "Spiders", "Keydets", "Paladins", "Bengals", "Redbirds", "Salukis", "Sycamores", "Braves", "Vandals", "Thunderwolves",
    "Celtics", "Nets", "Hornets", "Bulls", "Cavaliers", "Mavericks", "Nuggets", "Pistons", "Rockets", "Pacers", "Grizzlies", "Heat", "Bucks", "Timberwolves", "Pelicans", "Knicks", "Thunder", "Magic", "76ers", "Suns", "Spurs", "Raptors", "Jazz", "Wizards", "Maple Leafs", "Bruins", "Sabres", "Red Wings", "Lightning", "Canadiens", "Senators", "Blue Jackets", "Devils", "Islanders", "Rangers", "Flyers", "Penguins", "Capitals", "Blackhawks", "Avalanche", "Stars", "Wild", "Predators", "Blues", "Jets", "Flames", "Oilers", "Canucks", "Ducks", "Kraken", "Golden Knights", "Sharks"];
  MASCOTS.sort(function (a, b) { return b.length - a.length; });
  function shortName(full, given) {
    if (given) return String(given);
    var n = String(full || "").trim().replace(/\b(\w+) \1\b/g, "$1");     // a feed that repeats a word ("Regent Regent Royals")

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

  // Games heading for a blowout spot that the server has not flagged yet: a lead of 20+ late in the game, before or inside the 6:00 mark. Men's spot is the 2nd half, 3:00 to 6:00 left;
  // women's is the 4th quarter, 2:00 to 6:00 left (the server's own rule decides what is a bet; this only orders the list and says when the window opens). Never guessed: no clock, no tag.
  function blowoutWatch(g, leagueKey) {
    var men = leagueKey === "ncaamb", wom = leagueKey === "ncaaw";
    if (!men && !wom) return null;
    if (g.away_pts == null || g.home_pts == null) return null;
    var lead = Math.abs(Number(g.home_pts) - Number(g.away_pts));
    var txt = String(g.clock || g.detail || "");
    if (!(lead >= 20)) return null;
    if (men ? !/2nd half|\b2H\b/i.test(txt) : !/4th|\bQ4\b/i.test(txt)) return null;
    var m = /(\d+):(\d{2})/.exec(txt);
    if (!m) return null;
    var left = Number(m[1]) * 60 + Number(m[2]), until = left - 360, end = wom ? 120 : 180;
    if (left < end) return null;    // the window has closed
    return { lead: lead, left: left, until: until, tag: until > 0 ? lead + " up, window opens at 6:00" : lead + " up, in the window now (" + m[1] + ":" + m[2] + " left)" };
  }

  // One row per live game. `g` is a row from /api/ask/slate or /api/ask/board.
  function deskRow(league, g) {
    var q = g.quote || null, line = "";
    if (league.kind === "slate") {
      if (!q) line = league.key === "ncaaw" ? "No line in our feed" : "No sportsbook total in our feed right now: check your screen";
      else if (q.gone) line = "Total not offered in our latest check";
      else if (q.stale || (q.age_s != null && q.age_s > PRICE_OLD_S)) line = "Total is old (" + ago(q.age_s) + "): not shown";   // one rule for every sport: a live total past the age limit is never shown, so nobody bets it
      else line = (q.fanatics ? "Fanatics total " : bookName(q.book || "another book") + " total ") + q.line +
        " (over " + money(q.over) + ", under " + money(q.under) + ")" + (q.age_s != null ? ", " + ago(q.age_s) + " old" : "") + (q.fanatics || league.key === "ncaaw" ? "" : " (no Fanatics line)");
    } else {
      line = g.has_lines ? "Lines saved: open the read for the Fanatics numbers" : "No lines saved for this game yet";
    }
    var flag = g.flag && g.flag.state ? g.flag : null;
    var watch = blowoutWatch(g, league.key);
    var ck = splitClock(g.clock || g.detail || ""), age = scoreAge(g);
    var awayS = shortTeam(g.away, g.away_short), homeS = shortTeam(g.home, g.home_short);
    var hasScore = g.away_pts != null && g.home_pts != null;
    return {
      awayShort: awayS, homeShort: homeS, hasScore: hasScore, awayPts: g.away_pts, homePts: g.home_pts, awayLogo: g.away_logo || "", homeLogo: g.home_logo || "",
      shortTitle: awayS + " @ " + homeS,
      scoreText: hasScore ? awayS + " " + g.away_pts + ", " + homeS + " " + g.home_pts : "score not in our feed",
      timeText: ck.time || "clock not in our feed: check your screen",
      run: ck.run,
      ageText: age == null ? "" : "feed " + ago(age) + " behind",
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
      watchTag: watch && !flag ? watch.tag : "", wuntil: watch ? watch.until : 1e9,
      rank: flag && FLAG_RANK[flag.state] != null ? FLAG_RANK[flag.state] - (flag.alt ? 0.5 : 0) : (watch ? 4 : 9)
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
      if (a.rank === 4 && a.wuntil !== b.wuntil) return a.wuntil - b.wuntil;
      var la = leagueIndex(a.league), lb = leagueIndex(b.league);
      if (la !== lb) return la - lb;
      return a.title < b.title ? -1 : a.title > b.title ? 1 : 0;
    });
    return rows;
  }

  // A game's start as epoch ms: the board's `start` or the slate's `tip` (ISO text, or epoch seconds). null when the feed gives none.
  function startMs(g) {
    var v = g && (g.start != null ? g.start : g.tip != null ? g.tip : g.tip_ts != null ? g.tip_ts : g.commence);   // the league's schedule time (ESPN) first; the books' own time only when there is none
    if (v == null || v === "") return null;
    var t = typeof v === "number" ? (v < 1e12 ? v * 1000 : v) : Date.parse(v);
    return isNaN(t) ? null : t;
  }
  // "Today" is the bettor's Central calendar day, so a game tomorrow or last night never counts in today's numbers. A game with no start time is counted.
  function isToday(g, nowMs) {
    if (g && g.day != null) return g.day === "today";     // the server's own day label (with the line fix) wins over the clock
    if (nowMs == null) return true;
    var t = startMs(g);
    return t == null ? true : ctDay(t) === ctDay(nowMs);
  }
  // "Not started today: Men's college 36, NBA 6 ..." so nothing is hidden, only one tap away in the read panel's tabs. Today's games only.
  // game id -> "live" | "final" | "pre" over every game the schedules list, any day (what splitBets needs to tell a later game from a lost one)
  function knownGames(results) {
    var out = {}, any = false;
    LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      any = true;
      r.games.forEach(function (g) { if (g && g.id != null) out[String(g.id)] = g.status === "live" ? "live" : g.status === "final" ? "final" : "pre"; });
    });
    return any ? out : null;
  }
  function notStarted(results, nowMs) {
    var out = [];
    LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      var n = r.games.filter(function (g) { return g.status !== "live" && g.status !== "final" && isToday(g, nowMs); }).length;
      if (n) out.push(lg.label + " " + n);
    });
    return out;
  }
  // The line the next-to-start rows show: Fanatics' own total (slate quote or board line), else its spread or moneyline, else a plain "not in our feed".
  function fanaticsText(g, leagueKey) {
    var q = g.quote;
    if (leagueKey === "ncaaw") return q && !q.stale && !q.gone && q.line != null ? bookName(q.book || "another book") + " total " + q.line + " (over " + money(q.over) + ", under " + money(q.under) + ")" : "No line in our feed";
    if (q && q.fanatics && q.line != null) return "Fanatics total " + q.line + " (over " + money(q.over) + ", under " + money(q.under) + ")";
    var L = g.lines || {}, t = L.total && L.total.fanatics, sp = L.spread && L.spread.fanatics, ml = L.ml && L.ml.fanatics;
    if (t && t.line != null) return "Fanatics total " + t.line + " (over " + money(t.over) + ", under " + money(t.under) + ")";
    if (sp && sp.home_line != null) return "Fanatics spread " + shortName(g.home) + " " + (sp.home_line > 0 ? "+" : "") + sp.home_line + " (" + money(sp.home_price) + ")";
    if (ml && (ml.home != null || ml.away != null)) return "Fanatics moneyline " + shortName(g.away) + " " + money(ml.away) + ", " + shortName(g.home) + " " + money(ml.home);
    return "No Fanatics line";
  }
  // The next games to start today, soonest first. `read` is our short read when the server sends one (`read` or `pregame_read`); it shows nothing until it exists.
  function nextRows(results, nowMs, limit) {
    var rows = [];
    LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      r.games.forEach(function (g) {
        if (g.status === "live" || g.status === "final" || !isToday(g, nowMs)) return;
        var t = startMs(g);
        if (t != null && t < nowMs - 3600000) return;     // an hour past its start and still "pregame": the live list or the tabs carry it, not this one
        var read = g.pregame_read || g.read || "";
        rows.push({ league: lg.key, id: String(g.id), title: g.away + " @ " + g.home, shortTitle: shortName(g.away) + " @ " + shortName(g.home), sport: lg.label, t: t,
          awayShort: shortTeam(g.away, g.away_short), homeShort: shortTeam(g.home, g.home_short), timeText: t == null ? "time not listed" : startTime(t), awayLogo: g.away_logo || "", homeLogo: g.home_logo || "", fanatics: fanaticsText(g, lg.key), hasFan: fanaticsText(g, lg.key) !== "No Fanatics line" && fanaticsText(g, lg.key) !== "No line in our feed" && lg.key !== "ncaaw", read: typeof read === "string" ? read : "", lgKind: lg.kind });
      });
    });
    // soonest first; among games starting together the ones with a Fanatics line come first, and sports take turns so one sport does not fill the list
    var by = {};
    rows.forEach(function (r) { var k = r.t == null ? "z" : String(r.t); (by[k] = by[k] || []).push(r); });
    var out = [];
    Object.keys(by).sort(function (a, b) { return (a === "z" ? 1e15 : +a) - (b === "z" ? 1e15 : +b); }).forEach(function (k) {
      var grp = by[k].slice().sort(function (a, b) { return (a.hasFan ? 0 : 1) - (b.hasFan ? 0 : 1); });
      [true, false].forEach(function (fan) {
        var q = grp.filter(function (r) { return r.hasFan === fan; }), per = {}, order = [];
        q.forEach(function (r) { if (!per[r.sport]) { per[r.sport] = []; order.push(r.sport); } per[r.sport].push(r); });
        while (order.some(function (sp) { return per[sp].length; })) order.forEach(function (sp) { if (per[sp].length) out.push(per[sp].shift()); });
      });
    });
    return limit ? out.slice(0, limit) : out;
  }
  function startTime(ms) {
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric", minute: "2-digit" }).format(new Date(ms)) + " CT"; } catch (e) { return ""; }
  }

  // How old each board sport's prices are: the board file's own `updated` (ISO text or epoch seconds). Only sports with games not started are named.
  function boardAges(results, nowMs) {
    var out = [];
    LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) {
      var r = results[lg.key];
      if (!r || !r.games) return;
      var stamp = r.checked != null ? r.checked : r.updated;   // "checked" = when the prices were last looked at; "updated" is only when one last moved
      if (stamp == null) return;
      var t = typeof stamp === "number" ? stamp * 1000 : Date.parse(stamp);
      if (isNaN(t)) return;
      var a = priceAgeText(Math.max(0, (nowMs - t) / 1000));
      var s = Math.max(0, (nowMs - t) / 1000), have = null;
      out.forEach(function (x) { if (x.label === lg.label) have = x; });
      if (have) { if (s > have.s) { have.s = s; have.text = a.text; have.old = a.old; } return; }   // a sport listed twice keeps its oldest age
      out.push({ label: lg.label, text: a.text, old: a.old, s: s });
    });
    return out;
  }

  // ---- My live bets (pure parts) ----
  // A saved Ask bet reads "Under 141.5 Away @ Home (Full game)". Only open ones count; nothing is graded or recomputed here.
  var BET_RE = /^(Over|Under) (\d+(?:\.\d+)?) (.+) @ (.+) \((Full game|1st half)\)$/;
  // Bets the page cannot read as a college total: a spread, moneyline, prop or parlay "as written", or a bet on a sport we do not grade. They stay under My live bets
  // until the person marks them (Won / Lost / Push / Void), and the server's own wording says they are not graded.
  var KEEP_LEAGUES = { nba: 1, nhl: 1, ncaaf: 1, nfl: 1 };
  function keepBet(b) { return !!(b && b.selection && (b.manual || b.kind === "other" || KEEP_LEAGUES[String(b.league || b.sport || "").toLowerCase()])); }
  function parseBet(b) {
    var m = BET_RE.exec(String((b && b.selection) || ""));
    if (!m || (b && (b.manual || b.kind === "other" || KEEP_LEAGUES[String(b.league || b.sport || "").toLowerCase()]))) {
      if (!keepBet(b)) return null;
      var r0 = String(b.result || "open").toLowerCase();
      return { keep: true, id: b.id || "", side: "", line: null, away: "", home: "", seg: "g", odds: b.odds != null ? b.odds : b.price, stake: b.stake, book: b.book || "", selection: b.selection,
        savedAt: b.saved_at || null, result: (r0 === "won" || r0 === "lost" || r0 === "push" || r0 === "void") ? r0 : "open", finalScore: null, profit: b.profit != null ? b.profit : null,
        eventId: b.event_id != null ? String(b.event_id) : "", gameDate: b.game_date || "", gradedTotal: null, finalSource: b.final_source || "", grading: b.grading || "not graded yet", manual: !!b.manual, boosted: !!b.boosted };
    }
    return { id: b.id || "", side: m[1].toLowerCase(), line: parseFloat(m[2]), away: m[3], home: m[4], seg: m[5] === "1st half" ? "h1" : "g",
      odds: b.odds, stake: b.stake, book: b.book || "", selection: b.selection, savedAt: b.saved_at || null, result: b.result || "open",
      finalScore: b.final_score != null ? b.final_score : null, profit: b.profit != null ? b.profit : null,
      eventId: b.event_id != null ? String(b.event_id) : "", gameDate: b.game_date || "", gradedTotal: b.graded_total != null ? b.graded_total : null, finalSource: b.final_source || "" };
  }
  // The Central calendar day (YYYY-MM-DD) of an instant, so "today's bets" means the bettor's day, not UTC's.
  function ctDay(ms) {
    try { return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Chicago", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(ms)); } catch (e) { return ""; }
  }
  // Today's unfinished bets belong in "My live bets". Everything else (graded, or saved on an earlier day and never graded) goes to a small Settled list,
  // newest first. A bet is called won/lost/push only when the server says so; otherwise it says "not graded yet". Nothing is graded here.
  // `known` maps a game id to its status ("live", "final", or not started) from the league schedules we read, for every day they cover. An open bet stays when its game is
  // live or has not started (any day). A game we know is final goes to Settled. A game we cannot find at all is kept visible with p.check = true ("Check this bet"): it is
  // never settled silently, unless it was saved today (the lists can lag a new save) in which case it simply stays.
  function splitBets(list, nowMs, liveRows, known) {
    var today = ctDay(nowMs), live = [], settled = [];
    (list || []).forEach(function (b) {
      if (!b) return;
      var p = parseBet(b);
      if (!p) return;
      var day = p.gameDate || (p.savedAt ? ctDay(Date.parse(p.savedAt)) : "");   // the game's own Central date, not the save date
      var savedDay = p.savedAt ? ctDay(Date.parse(p.savedAt)) : "";
      var onLive = (liveRows || []).some(function (r) { return r.title === p.away + " @ " + p.home; });
      var g = known && p.eventId ? known[p.eventId] : null;
      if (p.result !== "open") { settled.push(p); return; }
      if (p.keep) { live.push(p); return; }
      if (onLive || (g && g !== "final")) { live.push(p); return; }
      if (g === "final") { settled.push(p); return; }
      if (known) {   // the page knows the schedules: an open bet whose game is on none of them
        if (savedDay >= today) live.push(p);
        else { p.check = true; live.push(p); }
        return;
      }
      if (day >= today) live.push(p); else settled.push(p);   // no schedule information: the older rule
    });
    settled.sort(function (a, b) { var x = a.gameDate || "", y = b.gameDate || ""; return x < y ? 1 : x > y ? -1 : (a.savedAt || "") < (b.savedAt || "") ? 1 : -1; });
    return { live: live, settled: settled.slice(0, 10) };
  }
  function settledText(b) {
    var r = b.result, graded = r === "won" || r === "lost" || r === "push";
    var out = r === "void" ? "Void: marked by you" : graded ? (r === "won" ? "Won" : r === "lost" ? "Lost" : "Push") : r === "not confirmed" ? "Not confirmed: check your screen" : "Not graded yet";
    if (graded && b.seg === "h1" && b.gradedTotal != null) out += ", first-half total " + b.gradedTotal;
    else if (b.finalScore != null) out += ", final " + b.finalScore;
    if (graded && b.profit != null) out += ", " + (b.profit >= 0 ? "profit $" : "loss $") + Math.abs(b.profit);
    return out;
  }
  // Net of the graded bets only, in the heading: ": net profit $238" / ": net loss $500". Nothing when none is graded.
  function netText(list) {
    var n = 0, any = false;
    (list || []).forEach(function (b) { if ((b.result === "won" || b.result === "lost" || b.result === "push") && b.profit != null) { n += b.profit; any = true; } });
    return any ? ": net " + (n >= 0 ? "profit $" : "loss $") + Math.abs(n) : "";
  }
  // One line naming only the sports whose prices are old, instead of one line per sport.
  function staleLine(olds) {
    return "Prices are old for " + olds.map(function (x) { return x.label + " (" + String(x.text).replace(/^Prices are /, "").replace(/ old.*$/, "") + ")"; }).join(", ") + ": check your screen.";
  }
  function priceAgeText(ageS) {
    if (ageS == null || isNaN(ageS)) return { text: "", old: false };
    var old = ageS > PRICE_OLD_S;
    return { text: "Prices are " + ago(ageS) + " old" + (old ? ": check your screen" : ""), old: old };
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
  // The owner's saved-bets answer says saving is on: the "I placed a bet" button shows even with no bet yet. A guest or signed-out visitor never sees it.
  function formVisible(answer) { return !!(answer && answer.ok === true && answer.saving === true); }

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
  // Phone: "Needs 8.6 points a minute for the over; the game is running 3.1." built from the engine's own numbers in its sport reason, nothing recomputed.
  function phoneReason(text) {
    var m = /scored (\d+(?:\.\d+)?) points a minute; the line needs (\d+(?:\.\d+)?) a minute from here/.exec(String(text || ""));
    return m ? "Needs " + m[2] + " points a minute for the over; the game is running " + m[1] + "." : "";
  }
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
    return { qualText: qualText, movesNote: w.line_moves_note ? String(w.line_moves_note) : "", quoteText: quoteText, betText: betText, gameText: shortName(w.away) + " at " + shortName(w.home), shortReason: shortSent || "No sport reason stored for this bet.", phoneReason: phoneReason(sr.text || "", w.side) || shortSent || "", recText: recText, whyLines: whyLines,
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

  var api = { phoneReason: phoneReason, startMs: startMs, isToday: isToday, fanaticsText: fanaticsText, nextRows: nextRows, netText: netText, boardAges: boardAges, splitBets: splitBets, settledText: settledText, priceAgeText: priceAgeText, staleLine: staleLine, ctDay: ctDay, funnelWanted: funnelWanted, qualifiedText: qualifiedText, shortRecordLabel: shortRecordLabel, gameFromKey: gameFromKey, sportName: sportName, pagedLinesNote: pagedLinesNote, funnelFilter: funnelFilter, funnelSports: funnelSports, rulesView: rulesView, alertsNotInRules: alertsNotInRules, funnelView: funnelView, funnelRow: funnelRow, alertCurrent: alertCurrent, alertLines: alertLines, alertRows: alertRows, parseBet: parseBet, openBets: openBets, matchBet: matchBet, betLines: betLines, betsVisible: betsVisible, formVisible: formVisible, keepBet: keepBet, shortName: shortName, splitClock: splitClock, LEAGUES: LEAGUES, deskRow: deskRow, deskRows: deskRows, notStarted: notStarted, blowoutWatch: blowoutWatch, knownGames: knownGames };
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
      var sp = betsVisible(a) ? splitBets(a.bets, Date.now(), S.rows, S.known) : { live: [], settled: [] };
      S.bets = sp.live; S.settledBets = sp.settled; S.canLog = formVisible(a);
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
    var sbox = S.settledBox; if (sbox) { sbox.textContent = ""; sbox.hidden = !(S.settledBets || []).length; }
    if (!S.bets.length && !S.canLog) box.hidden = true;
    if (!S.bets.length && !S.canLog && !(S.settledBets || []).length) return;   // no bet (or not the owner): nothing at all
    if (S.bets.length || S.canLog) box.hidden = false;
    if (S.bets.length || S.canLog) box.appendChild(el("h2", "sy-desk__head", "My live bets (" + S.bets.length + ")"));
    if (S.canLog && window.SyPlaced) window.SyPlaced.mount(box, "desk", { open: false });   // always there for the owner, even with no bet yet
    S.bets.forEach(function (b) {
      var row = b.keep ? null : matchBet(b, S.rows), c = el("div", "sy-desk__bet");
      c.appendChild(el("div", "sy-desk__title", b.selection));
      c.appendChild(el("div", "sy-desk__line", "$" + b.stake + " at " + money(b.odds) + (b.book ? " at " + bookName(b.book) : "") + ". Saved by you; not placed by the app."));
      if (b.keep) {
        c.appendChild(el("div", "sy-desk__line", b.grading));
        if (window.SyPlaced && b.id) c.appendChild(window.SyPlaced.resultButtons({ id: b.id, final_source: b.finalSource }, loadBets));
      } else if (!row) {
        c.appendChild(el("div", "sy-desk__line" + (b.check ? " sy-desk__note--bad" : ""), b.check ? "Check this bet: we cannot find this game's start time in our schedules. Check your screen." : "Not live in our feed right now: check your screen."));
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
    if ((S.settledBets || []).length && sbox) {
      var d = el("details", "sy-desk__more2"); d.appendChild(el("summary", null, "Settled bets (" + S.settledBets.length + ")" + netText(S.settledBets)));
      S.settledBets.forEach(function (b) {
        var c = el("div", "sy-desk__bet");
        c.appendChild(el("div", "sy-desk__title", b.selection));
        c.appendChild(el("div", "sy-desk__line", "$" + b.stake + " at " + money(b.odds) + (b.book ? " at " + bookName(b.book) : "") + "."));
        var st = el("div", "sy-desk__line"), wl = b.result === "won" ? "won" : b.result === "lost" ? "lost" : "";
        var txt = settledText(b), cut = wl ? txt.indexOf(",") : -1;
        if (wl) { st.appendChild(el("strong", "sy-desk__res sy-desk__res--" + wl, cut < 0 ? txt : txt.slice(0, cut))); if (cut >= 0) st.appendChild(document.createTextNode(txt.slice(cut))); }
        else st.appendChild(document.createTextNode(txt));
        c.appendChild(st);
        if (b.keep && window.SyPlaced && b.id) c.appendChild(window.SyPlaced.resultButtons({ id: b.id, final_source: b.finalSource }, loadBets));   // undo a mark
        d.appendChild(c);
      });
      sbox.appendChild(d);
    }
  }

  if (document.addEventListener) document.addEventListener("sy-bet-saved", function () { if (S.betBox) loadBets(); });   // a bet was just saved or marked anywhere on the page: it shows at once
  function load() {
    return getJSON("/api/ask/board_tabs").then(function (t) {
      var tabs = (t && t.tabs) || {}, jobs = [], keys = [];
      LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) {
        if (lg.kind === "board" && !(tabs[lg.key] && tabs[lg.key].have_file)) return;
        keys.push(lg.key);
        jobs.push(getJSON(lg.kind === "slate" ? "/api/ask/slate?league=" + lg.key : "/api/ask/board?league=" + lg.key));
      });
      return Promise.all(jobs).then(function (rs) {
        var results = {};
        keys.forEach(function (k, i) { results[k] = rs[i]; });
        S.rows = deskRows(results);
        S.known = knownGames(results);
        S.notStarted = notStarted(results, Date.now());
        S.next = nextRows(results, Date.now(), 8);
        S.boardAges = boardAges(results, Date.now());
        S.loaded = true;
        paint();
        return Promise.all([loadAlerts(), loadBets()]).then(function () {
          paint();
          // Computer: the read panel opens on something useful once, the first live game, else the next game to start. The person's own pick is never replaced.
          if (!S.autoOpened && !S.sel && !narrow()) {
            var first = S.rows[0] || (S.next || [])[0];
            if (first) { S.autoOpened = true; openGame(first, null); }
          }
        });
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
      LEAGUES.concat(PREGAME_ONLY).forEach(function (lg) { if (lg.key === row.league) want = lg.tab; });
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
    setTimeout(paintFallback, 900); setTimeout(paintFallback, 3000);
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
      else if (r.watchTag) top.appendChild(el("span", "sy-desk__flag sy-desk__flag--watch", r.watchTag));
      b.appendChild(top);
      if (r.hasScore) b.appendChild(teamsLine(r, true));
      else { b.appendChild(teamsLine(r, false)); b.appendChild(el("span", "sy-desk__score", r.scoreText)); }
      b.appendChild(el("span", "sy-desk__clock", r.timeText + (r.run ? " \u00b7 " + r.run : "") + (r.ageText ? " \u00b7 " + r.ageText : "")));
      b.appendChild(el("span", "sy-desk__line", r.line));
      b.onclick = function () { openGame(r, b); };
      list.appendChild(b);
      if (on) selEl = b;
    });
    if (S.loaded && (S.rows.some(function (r) { return r.league === "ncaaw"; }) || (S.next || []).some(function (r) { return r.league === "ncaaw"; })))
      list.appendChild(el("div", "sy-desk__note", "Women's college: our feed has no Fanatics lines, so the line shown is another book's."));
    var nx = S.next || [];
    if (S.loaded && nx.length) {
      list.appendChild(el("h2", "sy-desk__head", "Next to start today"));
      nx.forEach(function (r) {
        var key = r.league + ":" + r.id, on = S.sel === key;
        var b = el("button", "sy-desk__row sy-desk__row--next" + (on ? " is-on" : "")); b.type = "button"; b.setAttribute("aria-pressed", on ? "true" : "false");
        var top = el("span", "sy-desk__top"); top.appendChild(el("span", "sy-desk__sport", r.sport)); top.appendChild(el("span", "sy-desk__flag", r.timeText)); b.appendChild(top);
        b.appendChild(teamsLine(r, false));
        b.appendChild(el("span", "sy-desk__line", r.fanatics));
        if (r.read) b.appendChild(el("span", "sy-desk__line", r.read));
        b.onclick = function () { openGame(r, b); };
        list.appendChild(b);
        if (on) selEl = b;
      });
    }
    if (S.notStarted.length) list.appendChild(el("div", "sy-desk__more", "All of today's games not started: " + S.notStarted.join(" \u00b7 ") + ". Every game is under the sport tabs."));
    var oldAges = (S.boardAges || []).filter(function (x) { return x.old; });
    if (oldAges.length) list.appendChild(el("div", "sy-desk__more sy-desk__note--bad", staleLine(oldAges)));
    if (S.sel) placeRead(narrow() ? (selEl || openedRow) : null);
    paintFallback();
  }
  // The read panel is never blank: if Ask's own card is missing, hidden or slow, show the game's score, its line and "read not ready" in its place.
  // Team logos from the same source as the rail's cards: shown only when the server sends `away_logo` / `home_logo`; a broken image removes itself.
  function logoImg(u) {
    var im = el("img", "sy-desk__logo"); im.src = u; im.alt = ""; im.width = 18; im.height = 18; im.loading = "lazy";
    if (im.setAttribute) im.setAttribute("referrerpolicy", "no-referrer");
    im.onerror = function () { if (im.parentNode) im.parentNode.removeChild(im); };
    return im;
  }
  // "[logo] NOLA 0  [logo] ETAM 3": each logo sits beside its own team; with no logo the space stays so the names line up.
  function teamsLine(r, withScore) {
    var d = el("span", "sy-desk__teams sy-desk__title");
    [[r.awayLogo, r.awayShort, r.awayPts], [r.homeLogo, r.homeShort, r.homePts]].forEach(function (t, i) {
      var sp = el("span", "sy-desk__team");
      sp.appendChild(t[0] ? logoImg(t[0]) : el("span", "sy-desk__logo sy-desk__logo--none"));
      sp.appendChild(document.createTextNode(" " + (t[1] || "") + (withScore && t[2] != null ? " " + t[2] : "")));
      if (i && !withScore) d.appendChild(el("span", "sy-desk__at", "@"));      // "[logo] USM @ [logo] GAST": the @ sits between the two teams
      d.appendChild(sp);
    });
    return d;
  }
  function logosInto(parent, r) {
    [r.awayLogo, r.homeLogo].forEach(function (u) {
      if (!u) return;
      var im = el("img", "sy-desk__logo"); im.src = u; im.alt = ""; im.width = 18; im.height = 18; im.loading = "lazy";
      if (im.setAttribute) im.setAttribute("referrerpolicy", "no-referrer");
      im.onerror = function () { if (im.parentNode) im.parentNode.removeChild(im); };
      parent.appendChild(im);
    });
  }
  function paintFallback() {
    var fb = S.fb;
    if (!fb) return;
    fb.textContent = "";
    var blank = !S.read || S.read.hidden || !String(S.read.textContent || "").replace(/\s+/g, "").length;
    var row = null;
    if (S.sel) [S.rows, S.next || []].forEach(function (L) { L.forEach(function (r) { if (!row && r.league + ":" + r.id === S.sel) row = r; }); });
    if (!S.sel || !blank || !row) { fb.hidden = true; return; }
    fb.hidden = false;
    fb.appendChild(el("div", "sy-desk__title", row.title));
    fb.appendChild(el("div", "sy-desk__line", row.scoreText || ("Not started: " + row.timeText)));
    if (row.timeText && row.scoreText) fb.appendChild(el("div", "sy-desk__line", row.timeText));
    fb.appendChild(el("div", "sy-desk__line", row.line || row.fanatics || ""));
    fb.appendChild(el("div", "sy-desk__note", "Read not ready: check your screen. This updates when the full card loads."));
    if (S.read && S.read.parentNode && fb.parentNode !== S.read.parentNode) S.read.parentNode.insertBefore(fb, S.read);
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
    var abt = [];
    if (v.stale) abt.push("The scored list is not current: its last update is older than its limit.");
    var ruleStale = !!(F.rv && F.rv.stale);
    if (F.rv && !ruleStale) abt.push("Rule list updated " + (F.rv.ageS == null ? "(time unknown)" : ago(F.rv.ageS) + " ago") + ". Live-rule games and scored lines are counted separately: games are not added to lines.");
    if (!F.rv) box.appendChild(el("div", "sy-desk__note sy-desk__note--bad", "The rule list is not available, so live-rule games are not shown."));
    if (ruleStale) box.appendChild(el("div", "sy-desk__note sy-desk__note--bad", "The rule list is not updating: last update " + (F.rv.ageS == null ? "time unknown" : ago(F.rv.ageS) + " ago") + ". Live-rule games are not shown."));
    if (v.unproven) abt.push("Nothing has passed its forward test yet, so there is no Place this bet. Scored lines show only the market's own chance; no edge is claimed on them. Display only, not a bet call.");
    var cur = v.stages.filter(function (x) { return x.stage === F.st; })[0];
    if (!cur) return;
    var paged = F.lines[linesKey(cur.stage)];
    var shownRows = paged && paged.items.length ? cur.rows.filter(function (x) { return x.rule; }).concat(paged.items) : cur.rows;
    var fl = funnelFilter(shownRows, F.sport, F.typ, F.limit);
    if (cur.note) abt.push(cur.note);
    if (!fl.rows.length && !ruleStale) {
      var wst = v.stages.filter(function (x) { return x.stage === "watch"; })[0], wn = wst ? (wst.games || wst.n || 0) : 0;
      var one = cur.stage === "opportunity" ? "No opportunities right now." + (wn ? " " + wn + " on Watch." : "")
        : cur.stage === "watch" ? "Nothing on Watch right now."
        : cur.stage === "place" ? "No bets to place right now." : cur.label + ": " + cur.n + " lines. " + (cur.why || "Nothing for that filter.");
      box.appendChild(el("div", "sy-desk__empty", one));
      if (cur.why) abt.push(cur.why);
    }
    if (abt.length) { var ad = el("details", "sy-desk__more2"); ad.appendChild(el("summary", null, "About these")); abt.forEach(function (t) { ad.appendChild(el("div", "sy-desk__note", t)); }); box.appendChild(ad); }
    var inner = el("div", "sy-desk__fbody"); box.appendChild(inner);
    fl.rows.forEach(function (r) {
      var c = el("div", "sy-desk__row" + (F.sel === r.key ? " is-on" : "")); c.setAttribute("role", "button"); c.setAttribute("tabindex", "0");
      // two lines: the bet with its book and price, then the score, clock and the one-line reason. The rest sits behind "Why".
      c.appendChild(el("span", "sy-desk__betline" + (r.fanatics ? " sy-desk__fan" : ""), r.betText || r.priceText));
      var l2 = el("span", "sy-desk__l2");
      l2.appendChild(el("span", "sy-desk__title", [r.scoreText || r.gameText || r.label].concat(r.clock ? [r.clock] : []).join(" \u00b7 ")));
      l2.appendChild(el("span", "sy-desk__reason", " \u00b7 " + (r.shortReason || r.reason)));
      if (r.phoneReason) l2.appendChild(el("span", "sy-desk__reason sy-desk__reason--ph", " \u00b7 " + r.phoneReason));
      c.appendChild(l2);
      var more = [];
      if (r.tag) more.push(r.tag);
      if (r.quoteText) more.push(r.quoteText);
      if (r.qualText) more.push(r.qualText);
      if (r.movesNote) more.push(r.movesNote);
      if (r.recText) more.push(r.recText);
      var al = alertTimeFor(r); if (al) more.push(al);
      if (r.ageText) more.push(r.ageText);
      more = more.concat(r.whyLines || []);
      if (r.ruleLines && r.ruleLines.length > 1) r.ruleLines.forEach(function (x) { more.push("Rule " + x.rule_id + (x.side ? " (" + x.side + ")" : "") + ": " + x.record); });
      if (more.length) {
        var d = el("details", "sy-desk__more2"); d.appendChild(el("summary", null, "Why, the record, what's missing"));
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
    wrap.className += " sy-desk--funnel";   // the desk is on, so Ask's older funnel strip is hidden whether or not the new one shows
    if (funnelOn()) { var fb = el("section", "sy-desk__funnel"); fb.hidden = true; F.box = fb; wrap.appendChild(fb); loadFunnel(); setInterval(function () { if (!document.hidden) loadFunnel(); }, 15000); }
    // Computer: the left column holds alerts, unfinished bets, live games and the next games; the read panel is at the top right from the start.
    var tk = el("button", "sy-desk__ticket", "Build a ticket"); tk.type = "button";
    tk.onclick = function () { var b = document.querySelector ? document.querySelector("#aqForm button.alt") : null; if (b) b.click(); };
    wrap.appendChild(tk);
    var left = el("div", "sy-desk__left");
    var al = el("section", "sy-desk__bets"); al.hidden = true; S.alertBox = al; left.appendChild(al);
    var bets = el("section", "sy-desk__bets"); bets.hidden = true; S.betBox = bets; left.appendChild(bets);
    var grid = el("div", "sy-desk__grid");
    var list = el("div", "sy-desk__list"), panel = el("div", "sy-desk__panel");
    var fbk = el("div", "sy-desk__fallback sy-desk__bet"); fbk.hidden = true; S.fb = fbk; panel.appendChild(fbk);
    left.appendChild(list);
    var sb = el("section", "sy-desk__bets"); sb.hidden = true; S.settledBox = sb; left.appendChild(sb);     // settled bets come last, folded
    grid.appendChild(left); grid.appendChild(panel); wrap.appendChild(grid);
    box.parentNode.insertBefore(wrap, box);
    panel.appendChild(box);
    // The older "Games" block (scenario board) stays, folded under the desk: the same nodes, so scenario.js keeps working.
    var main = wrap.closest ? wrap.closest("main") : null;
    if (main) {
      var old = el("details", "sy-desk__oldgames"); old.appendChild(el("summary", null, "Older games list"));
      ["scHome", "scTitle", "scAge", "scBanner", "scAsk", "scView"].forEach(function (id) { var n = document.getElementById(id); if (n && n.closest && n.closest("main")) { var top = n.closest(".top"); var node = top || n; if (node.parentNode && node.parentNode !== old) old.appendChild(node); } });
      if (old.children.length > 1) main.appendChild(old);
    }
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
