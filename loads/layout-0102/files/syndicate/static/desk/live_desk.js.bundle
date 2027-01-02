/* The Syndicate live desk (display only, OFF unless switched on).
 *
 * One list of every game that is live right now across every sport Ask already reads, ordered by what needs a decision,
 * with the existing game card (our read, books read, "my screen shows") opening beside it on a computer and in place
 * under the tapped row on a phone. It adds no server code and no new numbers: it reads the endpoints ask.js already
 * reads (/api/ask/board_tabs, /api/ask/slate, /api/ask/board) and moves ask.js's own card container (#aqCollege).
 *
 * Switch: /ask?desk=on turns it on in this browser (localStorage "syDesk" = "1"), /ask?desk=off turns it off ("0"). With neither said, it is ON at every screen width (it used to be 700 px
 * wide or more and OFF on a phone), so a new browser or a new sign-in gets the desk without anyone typing a link.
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
  var WIDE_PX = 600;

  function money(p) { return p == null ? "price not saved" : (p > 0 ? "+" + p : String(p)); }
  function ago(s) {
    if (s == null || isNaN(s)) return "";
    s = Math.round(s);
    return s < 90 ? s + " s" : Math.round(s / 60) + " min";
  }

  // ---- pure parts (run from node in tests/test_live_desk_js.py) ----

  var PRICE_OLD_S = 600;
  var SCORE_GONE_S = 900;     // a score more than 15 minutes behind is not a live game: it is listed as "score is old", with no number
  var FEED_OLD_S = 120;     // a score feed more than 2 minutes behind is worth saying; less is normal
  var SUSPECT_GAP = 15, SUSPECT_FRAC = 0.09;     // a live total off by 15 points or 9% is more likely a wrong score, clock or line than an edge
  function leagueIndex(key) {
    for (var i = 0; i < LEAGUES.length; i++) if (LEAGUES[i].key === key) return i;
    return LEAGUES.length;
  }

  // Team names for the row: the feed's own short name when it sends one, else the full name minus a trailing mascot.
  var MASCOTS = ["Commanders", "Jaguars", "Giants", "Jets", "Texans", "Steelers", "Chargers", "Chiefs", "Colts", "Dolphins", "Bills", "Ravens", "Bengals", "Browns", "Packers", "Saints", "Mammoth", "Kings", "Lakers", "Cyclones", "Royals", "Chargers", "Trail Blazers", "Black Knights", "Blue Devils", "Fighting Irish", "Golden Eagles", "Red Raiders", "Crimson Tide", "Mean Green", "Blue Jays", "Demon Deacons", "Horned Frogs", "Yellow Jackets", "Golden Gophers", "Scarlet Knights", "Red Storm", "Fighting Illini", "Mountain Hawks", "Big Green", "Red Foxes", "Great Danes", "Sun Devils",
    "Mocs", "Catamounts", "Crusaders", "Knights", "Wildcats", "Bulldogs", "Eagles", "Tigers", "Bears", "Hawks", "Lions", "Panthers", "Huskies", "Cougars", "Cardinals", "Spartans", "Trojans", "Terriers", "Greyhounds", "Hoyas", "Bruins", "Aggies", "Rams", "Owls", "Pirates", "Raiders", "Warriors", "Falcons", "Jayhawks", "Buckeyes", "Wolverines", "Hurricanes", "Seminoles", "Gators", "Mustangs", "Bobcats", "Bison", "Dukes", "Flyers", "Explorers", "Hornets", "Vikings", "Lancers", "Highlanders", "Zips", "Bulls", "Colonials", "Patriots", "Phoenix", "Racers", "Skyhawks", "Minutemen", "Billikens", "Musketeers", "Friars", "Orange", "Rebels", "Gaels", "Dons", "Pilots", "Toreros", "Waves", "Broncos", "Peacocks", "Governors", "Commodores", "Volunteers", "Razorbacks", "Gamecocks", "Boilermakers", "Hoosiers", "Hawkeyes", "Cornhuskers", "Sooners", "Cowboys", "Longhorns", "Utes", "Buffaloes", "Beavers", "Ducks", "Cavaliers", "Hokies", "Tar Heels", "Wolfpack", "Orangemen", "Nittany Lions", "Terrapins", "Badgers", "Gophers", "Golden Bears", "Bearcats", "Mavericks", "Anteaters", "Gauchos", "Matadors", "49ers", "Miners", "Roadrunners", "Thunderbirds", "Lumberjacks", "Antelopes", "Griffins", "Titans", "Penguins", "Redhawks", "Rockets", "Chippewas", "Broncs", "Zips", "Mountaineers", "Jackrabbits", "Coyotes", "Jaguars", "Leopards", "Quakers", "Tribe", "Pride", "Blazers", "Monarchs", "Spiders", "Keydets", "Paladins", "Bengals", "Redbirds", "Salukis", "Sycamores", "Braves", "Vandals", "Thunderwolves",
    "Celtics", "Nets", "Hornets", "Bulls", "Cavaliers", "Mavericks", "Nuggets", "Pistons", "Rockets", "Pacers", "Grizzlies", "Heat", "Bucks", "Timberwolves", "Pelicans", "Knicks", "Thunder", "Magic", "76ers", "Suns", "Spurs", "Raptors", "Jazz", "Wizards", "Maple Leafs", "Bruins", "Sabres", "Red Wings", "Lightning", "Canadiens", "Senators", "Blue Jackets", "Devils", "Islanders", "Rangers", "Flyers", "Penguins", "Capitals", "Blackhawks", "Avalanche", "Stars", "Wild", "Predators", "Blues", "Jets", "Flames", "Oilers", "Canucks", "Ducks", "Kraken", "Golden Knights", "Sharks"];
  MASCOTS = MASCOTS.concat(["Buccaneers", "Bison", "Clippers", "Lancers", "Braves", "Colonels", "Flyers", "Explorers", "Gaels", "Billikens", "Musketeers", "Friars", "Seahawks", "Stags", "Bobcats", "Broncos", "Mustangs", "Anteaters", "Gauchos", "Toreros", "Dons", "Lumberjacks", "Miners", "Roadrunners", "Rebels", "Gators", "Seminoles", "Hurricanes", "Volunteers", "Razorbacks", "Commodores", "Gamecocks", "Longhorns", "Sooners", "Cowboys", "Jackrabbits", "Coyotes", "Vikings", "Chippewas", "Zips", "Redhawks", "RedHawks", "Penguins", "Flashes", "Hokies", "Mountaineers", "Badgers", "Hoosiers", "Boilermakers", "Hawkeyes", "Cornhuskers", "Wolverines", "Terrapins", "Ducks", "Beavers", "Utes", "Buffaloes", "Lobos", "Aztecs", "Rainbow Warriors", "Skyhawks", "Phoenix", "Mastodons", "Leathernecks", "Salukis", "Sycamores", "Redbirds", "Purple Aces", "Dolphins", "Ospreys", "Bearcats", "Keydets", "Paladins", "Governors", "Retrievers", "Blue Hens", "Camels", "Flames", "Lumberjacks", "Jaguars", "Sharks", "Gators", "Privateers", "Islanders", "Tritons", "Matadors", "Titans", "Mavericks", "Vandals", "Thunderbirds", "Antelopes", "Hilltoppers", "Monarchs", "Warhawks", "Wolfpack", "Shockers", "Jackets", "Bengals", "Orange"]);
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
    return n.replace(/ University /, " ").replace(/^(\S.*?) University$/, "$1 U");     // "Park University Gilbert" -> "Park Gilbert", "Queens University" -> "Queens U"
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
  // ---- the opened read as labelled blocks (pure parts). Built from the SAME card JSON Ask draws its long text from (/api/ask/card): the call, a numbers table, why (3 short bullets),
  // who is out, your bet, then open blocks for pace, this game so far, the two teams side by side, and trends. A block with nothing in it is left out, and nothing is guessed: a figure
  // we do not hold is a dash. Every sentence the card has still exists, under "More: the full read".
  function num(x) { var n = Number(x); return x == null || x === "" || isNaN(n) ? null : n; }
  function oneDec(x) { return Math.round(x * 10) / 10; }
  // "Murray State Racers (15 games): 75 possessions a game, scores 119 and allows 90 per 100 possessions, shoots 56% effective (opponents 49%), 47% of shots are threes (36% made), turns it over on 17% of possessions; its games average 158 combined points; ..."
  function parseTeamLine(t) {
    var m = /^(.+?) \((\d+) games?\): (\d+) possessions a game, scores (\d+) and allows (\d+) per 100 possessions, shoots (\d+)% effective \(opponents (\d+)%\), (\d+)% of shots are threes \((\d+)% made\), turns it over on (\d+)% of possessions; its games average (\d+) combined points/.exec(String(t || ""));
    return m ? { name: m[1], n: +m[2], poss: +m[3], off: +m[4], def: +m[5], efg: +m[6], oefg: +m[7], threeShare: +m[8], threePct: +m[9], tov: +m[10], comb: +m[11] } : null;
  }
  // "Murray State Racers so far: 34 of 62 shots (55%), 10 of 28 threes, 10 of 14 free throws, 6 turnovers, 9 offensive rebounds; effective shooting 63% against its season 56%."
  function parseSoFarLine(t) {
    var m = /^(.+?) so far: (\d+) of (\d+) shots \((\d+)%\), (\d+) of (\d+) threes, (\d+) of (\d+) free throws, (\d+) turnovers, (\d+) offensive rebounds(?:; effective shooting (\d+)% against its season (\d+)%)?/.exec(String(t || ""));
    return m ? { name: m[1], fgm: +m[2], fga: +m[3], fgp: +m[4], tpm: +m[5], tpa: +m[6], ftm: +m[7], fta: +m[8], tov: +m[9], orb: +m[10], efg: m[11] != null ? +m[11] : null, seasonEfg: m[12] != null ? +m[12] : null } : null;
  }
  function recordFromLines(lines) {      // "Our record at Fanatics: 86 of 145 won, +11.5%, not proven."
    var out = null;
    (lines || []).forEach(function (t) {
      if (out) return;
      var rm = /the (?:under|over) won (\d+) of (\d+) games, ([+-]?[\d.]+)% return/.exec(t);
      if (!rm) return;
      var st = /Status: ([^.:]+)/.exec(t), bk = /^At ([^,]+),/.exec(t);
      out = { book: bk ? bk[1] : "", won: +rm[1], games: +rm[2], ret: rm[3], status: st ? st[1].toLowerCase() : "" };
    });
    return out;
  }
  function hside0(hl) { return hl.side || ""; }     // a side only when the card names one: a gap too big for the table is "no side called"
  function gapWords(hl, short) { var n = oneDec(Math.abs(num(hl.gap) != null ? num(hl.gap) : hl.ours - hl.market)); return hside0(hl) ? hside0(hl) + " by " + n : n + " apart" + (short ? "" : ", no side called"); }
  function headName(n) { return shortTeam(n).replace(/\bState\b/g, "St"); }     // table headings: "Murray St", "Drake", "Iowa St". Only a known mascot is dropped; a name is never cut, so it cannot turn into another school ("Northern" for Northern Colorado)
  function orderAwayHome(list, card) {      // Ask's text lists home first; the page reads away first, like the header
    if (!list || list.length !== 2 || !card.away) return list;
    var a = String(card.away), f = function (t) { return a.indexOf(t.name) === 0 || t.name.indexOf(a) === 0 || shortTeam(a) === shortTeam(t.name); };
    return f(list[1]) && !f(list[0]) ? [list[1], list[0]] : list;
  }
  // "Team fouls this half: Murray State Racers 0, Drake Bulldogs 0; neither team is in the bonus yet."
  function parseFouls(lines) {
    var out = null;
    (lines || []).forEach(function (t) {
      var m = out ? null : /^Team fouls this (half|period|quarter): (.+?) (\d+), (.+?) (\d+);\s*(.*?)\.?$/.exec(String(t || ""));
      if (m) out = { per: m[1], a: { name: m[2], n: +m[3] }, b: { name: m[4], n: +m[5] }, bonus: m[6] };
    });
    return out;
  }
  function parseRange(lines, points) {      // "... so a final game total near 176, with the middle 80% of those games from about 168 to 183."
    var out = null;
    (lines || []).forEach(function (t) {
      var m = out ? null : /final game total near (\d+), with the middle (\d+)% of those games from about (\d+) to (\d+)/.exec(String(t || ""));
      if (m) out = { near: +m[1], pct: +m[2], low: +m[3], high: +m[4] };
    });
    if (out) return out;
    (lines || []).forEach(function (t) {      // "Games shaped like this (...): 169 games, an average of 33 more points (the middle 80% from 24 to 42), so a final total near 254."
      var m = out || points == null ? null : /an average of [\d.]+ more points \(the middle (\d+)% from (\d+) to (\d+)\), so a final total near (\d+)/.exec(String(t || ""));
      if (m) out = { near: +m[4], pct: +m[1], low: num(points) + +m[2], high: num(points) + +m[3] };
    });
    return out;
  }
  function sgn(v) { v = String(v); return /^[+\-\u2212]/.test(v) || !(Number(v) > 0) ? v : "+" + v; }
  function recordText(r) { return r ? "Our record at " + (r.book || "this book") + ": " + r.won + " of " + r.games + " won, " + sgn(r.ret) + "%" + (r.status ? ", " + r.status : "") + "." : ""; }
  function clockLeft(clock) { var m = /(\d{1,2}:\d{2})\s*$/.exec(String(clock || "")); return m ? m[1] : ""; }
  // card: /api/ask/card JSON. ctx: { bet: worthCard result or null, yourBets: [{text, money, status, needs:[{label,text}]}] }. Returns the blocks, in order, each only when it has content.
  function readBlocks(card, ctx) {
    ctx = ctx || {};
    var out = { header: null, call: null, numbers: null, why: [], injuries: [], yourBets: ctx.yourBets || [], pace: null, soFar: null, matchup: null, trends: null, gaps: [], best: null, range: "", notes: [] };
    if (!card || !card.available) return out;
    var segs = card.segments || {}, seg = segs.g || segs[Object.keys(segs)[0]] || {}, hl = seg.headline || null, fan = seg.fanatics && !seg.fanatics.gone ? seg.fanatics : null, br = seg.books_read || null, flag = card.flag || null;
    var ap = num(card.away_pts), hp = num(card.home_pts), lead = ap != null && hp != null ? Math.abs(ap - hp) : null;
    out.header = { away: card.away, home: card.home, awayPts: ap, homePts: hp, clock: card.clock || "", final: !!card.final };
    // the call: a bet (green) only when the desk already lists this game as worth betting; a flag that is not proven, or one that fails Fanatics' line, is said in plain words and coloured for what it is
    var rec = recordFromLines(flag && flag.lines);
    if (ctx.bet) {
      out.call = { kind: "bet", text: ctx.bet.bet, facts: [["Lowest line to take", (ctx.bet.take || "").replace(/^Take it at /, "")], ["Our record", ctx.bet.record || (rec ? rec.won + " of " + rec.games + " won, " + sgn(rec.ret) + "%" + (rec.status ? ", " + rec.status : "") : "")]].filter(function (f) { return f[1]; }).map(function (f) { return [f[0], String(f[1]).replace(/:\s.*$/, "")]; }) };
    } else if (flag && (flag.state === "weaker" || flag.state === "qualifies")) {
      out.call = { kind: "wait", text: "On paper, not a bet yet" + (rec && rec.status ? ": " + rec.status.replace(/:.*$/, "") : ""), facts: (flag.book && flag.line != null ? [["Book and line", flag.book + " total " + flag.line + (flag.under != null ? ", under " + money(num(flag.under)) : "")]] : []).concat([["Spot", flag.title.replace(/^Blowout-under spot:?,? ?/i, "").replace(/^qualifies at Fanatics$/i, "qualifies at Fanatics")], ["Our record", rec ? rec.won + " of " + rec.games + " won, " + sgn(rec.ret) + "%" : ""]].filter(function (f) { return f[1]; })) };
    } else if (flag && flag.state === "fails_fanatics" && flag.alt && flag.alt.book) {      // another book fits: its name, line and price, and the server's own words about how far apart the lines are, stay in the call (never behind a tap)
      var ax = flag.alt, alines = ax.lines || [], vs = alines.filter(function (t) { return /Fanatics \d|no live total|far apart|Check both/i.test(String(t)); }).join(" ");
      out.call = { kind: "wait", text: "In the spot, but not at Fanatics: a line at " + ax.book + " fits (on paper, not a bet)", facts: [["Book and line", ax.book + " under " + ax.line + (ax.under != null ? " at " + money(num(ax.under)) : "")], ["Against Fanatics", vs || "Check both lines on your screen."], ["Why not Fanatics", String((flag.lines || [])[1] || "")]].filter(function (f) { return f[1]; }) };
    } else if (flag && flag.state === "fails_fanatics") {
      out.call = { kind: "nobet", text: "No bet: in the spot, but not on Fanatics' line or price", facts: [["Why", String((flag.lines || [])[1] || "")]].filter(function (f) { return f[1]; }) };
    } else if (flag && flag.state === "no_book") {
      out.call = { kind: "nobet", text: "In the blowout-under spot, but no book fits", facts: [["Why", String((flag.lines || [])[1] || "")], ["Also", String((flag.lines || [])[2] || "")]].filter(function (f) { return f[1]; }) };
    } else if (flag && flag.state === "close") {
      out.call = { kind: "wait", text: "Getting close to the blowout-under spot: wait", facts: [] };
    } else if (card.refusal) {
      out.call = { kind: "nobet", text: "No number from us right now", facts: [["Why", String(card.refusal).replace(/_/g, " ").replace("key player out", "a starter is off the floor")]] };
    } else {
      out.call = { kind: "nobet", text: "No bet on this game right now", facts: hl && hl.ours != null && hl.market != null ? [["On paper", "ours " + hl.ours + ", books " + hl.market + ", " + gapWords(hl)]] : [] };
    }
    // numbers: one row per market; a dash where we hold nothing
    var rows = [], gapTxt = hl && hl.ours != null && hl.market != null ? String(oneDec(Math.abs(num(hl.gap) != null ? num(hl.gap) : hl.ours - hl.market))) : "";
    if (fan || (hl && hl.ours != null)) rows.push({ market: "Total", fanatics: fan ? String(fan.line) : "", sub: fan ? "over " + money(fan.over) + ", under " + money(fan.under) : "", ours: hl && hl.ours != null ? String(hl.ours) : "", gap: gapTxt });
    var sp = card.spreads && card.spreads.g && card.spreads.g.fanatics && !card.spreads.g.fanatics.gone ? card.spreads.g.fanatics : null;
    if (sp && sp.line != null) rows.push({ market: "Spread", fanatics: String(sp.line), sub: sp.price != null ? money(sp.price) : "", ours: "", gap: "" });     // a market we hold nothing for is left out, not shown as dashes
    out.numbers = rows.length ? rows : null;
    var rng = parseRange(seg.ours, card.points);
    out.range = rng ? "Our range for the final total: " + rng.low + " to " + rng.high + " (the middle " + rng.pct + "% of similar past games, centred on " + rng.near + ")" : "";
    // best lines: Fanatics first, then the best under and best over at the other books
    if (seg.books && seg.books.length) {
      var bl = [], lo = bestTotal(seg.books.filter(function (b) { return !b.gone; }), "over"), hi = bestTotal(seg.books.filter(function (b) { return !b.gone; }), "under");
      if (hi) bl.push(["Best under", bookName(hi.book) + " " + hi.line, money(hi.price)]);
      if (lo) bl.push(["Best over", bookName(lo.book) + " " + lo.line, money(lo.price)]);
      if (bl.length) out.best = bl;
    }
    // why: reasons that are not shown anywhere else on the page, each from a fact in the card
    var soFar0 = orderAwayHome((seg.ours || []).map(parseSoFarLine).filter(Boolean), card);
    soFar0.forEach(function (t) {
      if (t.efg != null && t.efg - t.seasonEfg >= 5) out.why.push(headName(t.name) + " is shooting " + t.efg + "% effective against its season " + t.seasonEfg + "%");
    });
    soFar0.forEach(function (t) { if (t.tov >= 15) out.why.push(headName(t.name) + " has " + t.tov + " turnovers"); });
    (seg.ours || []).forEach(function (t) { var m = /Only (\d+) shots have been taken: a small sample/.exec(t); if (m) out.why.push("Only " + m[1] + " shots so far: a small sample, rates can move a lot"); });
    var fouls = parseFouls(seg.ours), clockMin = (function () { var m = /(\d{1,2}):\d{2}\s*$/.exec(String(card.clock || "")); return m ? +m[1] : null; })();
    if (fouls && fouls.a.n === 0 && fouls.b.n === 0 && clockMin != null && clockMin <= 10) fouls = null;      // 0 and 0 late in a half is a feed gap, not a fact
    if (fouls && !/neither/i.test(fouls.bonus)) out.why.push(fouls.bonus.charAt(0).toUpperCase() + fouls.bonus.slice(1));
    out.why = out.why.slice(0, 3);
    if (card.injuries && card.injuries.length) card.injuries.forEach(function (i) { if (i && i.name) out.injuries.push({ name: i.name, status: i.status || "", source: i.source || "" }); });
    // pace: so far, needed from here, usual
    var teams = orderAwayHome((seg.ours || []).map(parseTeamLine).filter(Boolean), card), soFar = soFar0;
    if (br && br.needs_per_min != null && br.pace_so_far != null) {
      var bars = [["So far", num(br.pace_so_far)], ["The line needs", num(br.needs_per_min)]];
      if (teams.length === 2) bars.push(["Usual for these teams", oneDec((teams[0].comb + teams[1].comb) / 2 / 40)]);
      out.pace = { bars: bars.filter(function (b) { return b[1] != null; }), points: card.points, note: "points a minute", title: "Pace, points a minute", sentence: "" };
      var rem = br.needs_pts != null && num(br.needs_per_min) ? num(br.needs_pts) / num(br.needs_per_min) : null, ln = fan ? num(fan.line) : num(br.middle);
      if (rem != null && card.points != null && ln != null) {
        var proj = Math.round(num(card.points) + num(br.pace_so_far) * rem), d = proj - ln;
        out.pace.sentence = "On pace for about " + proj + ". " + (Math.abs(d) < 1 ? "That is right on the " + ln + " line." : d > 0 ? "The over is on pace; the under needs it to slow down." : "The under is on pace; the over needs it to speed up.");
      }
    }
    if (soFar.length === 2) {
      var sa = soFar[0], sz = soFar[1], rws = [["Shots", sa.fgm + " of " + sa.fga + " (" + sa.fgp + "%)", sz.fgm + " of " + sz.fga + " (" + sz.fgp + "%)"], ["Threes", sa.tpm + " of " + sa.tpa, sz.tpm + " of " + sz.tpa], ["Free throws", sa.ftm + " of " + sa.fta, sz.ftm + " of " + sz.fta], ["Turnovers", sa.tov, sz.tov], ["Offensive rebounds", sa.orb, sz.orb]];
      if (sa.efg != null && sz.efg != null) rws.push(["Effective shooting", sa.efg + "% (season " + sa.seasonEfg + "%)", sz.efg + "% (season " + sz.seasonEfg + "%)"]);
      if (fouls) rws.push(["Team fouls this " + fouls.per, fouls.a.n, fouls.b.n]);
      out.soFar = { names: [headName(sa.name), headName(sz.name)], rows: rws, fouls: fouls, note: fouls ? fouls.bonus.charAt(0).toUpperCase() + fouls.bonus.slice(1) + "." : "" };
    }
    // hockey and football: the same two blocks from those sports' own lines
    var sides = function (label, re, f) { var hit = null; (seg.ours || []).forEach(function (t) { var m = hit ? null : re.exec(String(t || "")); if (m) hit = m; }); return hit ? f(hit) : null; };
    var pairRow = function (label, n1, v1, n2, v2) { var aw = String(card.away || ""), first = aw.indexOf(n1) === 0 || n1.indexOf(aw) === 0 || shortTeam(aw) === shortTeam(n1); return first ? [label, v1, v2] : [label, v2, v1]; };
    var hrows = [], hnames = [headName(card.away), headName(card.home)];
    [sides("Shots", /^Shots on goal: (.+?) (\d+), (.+?) (\d+)\.?$/, function (m) { return pairRow("Shots on goal", m[1], m[2], m[3], m[4]); }),
     sides("PP", /^Power plays so far: (.+?) (\d+), (.+?) (\d+); penalty minutes (.+?) (\d+), (.+?) (\d+)\./, function (m) { return [pairRow("Power plays", m[1], m[2], m[3], m[4]), pairRow("Penalty minutes", m[5], m[6], m[7], m[8])]; }),
     sides("Yards", /^Total yards: (.+?) (\d+), (.+?) (\d+)\. Turnovers: (.+?) (\d+), (.+?) (\d+)\. Time of possession: (.+?) (\d+:\d+), (.+?) (\d+:\d+)\./, function (m) { return [pairRow("Total yards", m[1], m[2], m[3], m[4]), pairRow("Turnovers", m[5], m[6], m[7], m[8]), pairRow("Time of possession", m[9], m[10], m[11], m[12])]; })
    ].forEach(function (r) { if (!r) return; if (Array.isArray(r[0])) r.forEach(function (x) { hrows.push(x); }); else hrows.push(r); });
    if (hrows.length && !out.soFar) out.soFar = { names: hnames, rows: hrows, fouls: null, note: "" };
    if (!out.pace) {
      var nh = { so: null, need: null, more: null, left: null };
      (seg.ours || []).forEach(function (t) {
        var m = /a pace of ([\d.]+) goals per 60 minutes/.exec(String(t || "")); if (m) nh.so = +m[1];
        m = /needs about ([\d.]+) more goals in the (\d+) minutes of regulation left: ([\d.]+) per 60 minutes, against ([\d.]+) so far/.exec(String(t || "")); if (m) { nh.more = +m[1]; nh.left = +m[2]; nh.need = +m[3]; }
      });
      var fq = sides("FQ", /: (\d+) points in (\d+) minutes of the game, ([\d.]+) a quarter if it held/, function (m) { return { pts: +m[1], min: +m[2], perQ: +m[3] }; });
      var reached = null; (seg.ours || []).forEach(function (t) { if (/is already reached on points\.?$/.test(String(t || ""))) reached = String(t).trim(); });
      if (nh.so != null) out.pace = { bars: [["So far", nh.so]].concat(nh.need != null ? [["The line needs", nh.need]] : []), points: card.points, note: "goals per 60 minutes", title: "Pace, goals per 60 minutes", sentence: nh.more != null ? "The game needs about " + nh.more + " more goals in the " + nh.left + " minutes of regulation left." : "" };
      else if (fq) out.pace = { bars: [["So far", fq.perQ]], points: card.points, note: "points a quarter", title: "Pace, points a quarter", sentence: reached || (fq.pts + " points in " + fq.min + " minutes.") };
    }
    if (teams.length === 2) {
      out.matchup = { teams: teams };
      out.trends = { teams: teams };
      out.gaps.push("over/under record", "record against the spread", "last five results", "head to head", "home and away");
    }
    out.trend = trendBlocks(card.trends, { away: card.away, home: card.home });
    if (out.trend && !out.trend.off) out.gaps = [];
    // lines no block above has taken are shown as plain text, never dropped (a card whose wording changes, or a sport whose lines we do not parse, still reads)
    var used = /^(This game so far:|Team fouls this|.+ so far: \d+ of|.+ \(\d+ games?\):|League average|Put together|What explains|This game: \d+ possessions|Our past-game table|Both numbers:|The books' middle is|Based on:|What to watch:|No past-game table|No football past-game|The books' total includes overtime|On that same basis|The books' middle game total|Of those \d+ games|This table is only checked|No season norms|Shooting splits|Games shaped like this|Shots on goal:|Power plays so far:|Total yards:|.+ \d+, .+ \d+: \d+ (?:goals?|points) in \d+ minutes)/, haveBlocks = !!(out.pace || out.soFar || out.matchup);
    (seg.ours || []).concat(seg.read || []).forEach(function (t) {
      t = String(t || "").trim();
      if (!t || out.notes.indexOf(t) >= 0) return;
      if (haveBlocks && (used.test(t) || /^\d+ points so far in|^The [\d.]+ line, from here/.test(t))) return;
      if (!haveBlocks && /^What to watch:/.test(t)) return;       // boilerplate, present under More
      out.notes.push(t);
    });
    out.notes = out.notes.slice(0, 6);
    return out;
  }



  // ---- trends, from data/scenario/team_trends/team_trends_<sport>.json through card.trends = { built_ok, built_at, home: teams[id], away: teams[id], today: the game's entry }.
  // Hidden (with one short line) when built_ok is false or the file is older than 36 hours. A record always carries its sample size; a closing line that is not Fanatics' is named in small print.
  var TRENDS_MAX_AGE_H = 36;
  var FIT_ORDER = { now: 0, soon: 1, later: 2 };
  function rec3(r) { return r && r.n ? r.w != null ? r.w + "-" + r.l + (r.p ? "-" + r.p : "") : r.o + "-" + r.u + (r.p ? "-" + r.p : "") : ""; }
  // the closing line behind a record: real files give n_by_source {fanatics_close: n, ...}; a single line_source string is also read. Returns the names that are not Fanatics.
  function otherSources(r) {
    var o = [];
    if (!r) return o;
    if (r.n_by_source && typeof r.n_by_source === "object") Object.keys(r.n_by_source).forEach(function (k) { if (r.n_by_source[k] && !/^fanatics_close$/i.test(k)) o.push(k); });
    else if (r.line_source && !/^fanatics(_close)?$/i.test(r.line_source)) o.push(r.line_source);
    return o;
  }
  function srcName(x) {      // plain words for a closing-line source; a name we do not know is "another source", never the raw code
    x = String(x);
    if (/draftkings/i.test(x)) return "DraftKings' closing line (from ESPN)";
    if (/outlier/i.test(x)) return "the middle line across books, where Fanatics' line was an outlier";
    if (/middle/i.test(x)) return "the middle line across books";
    return "another source";
  }
  function t0pace(sides) { var u = ""; sides.forEach(function (t) { if (t && t.pace && t.pace.unit) u = u || String(t.pace.unit); }); return /play/i.test(u) ? "Plays a game" : "Possessions a game"; }
  function trendWords(sp) {      // what the file's "spread" and scores are called in this sport
    sp = String(sp || "");
    return { spread: sp === "nhl" ? "puck line" : "spread", pts: /^(nhl|soccer)$/.test(sp) ? "Goals" : "Points" };
  }
  function trendBlocks(tr, names, nowMs) {
    if (!tr) return null;
    var built = Date.parse(tr.built_at), ageH = isNaN(built) ? null : ((nowMs == null ? Date.now() : nowMs) - built) / 3600000;
    if (tr.built_ok === false || ageH == null || ageH > TRENDS_MAX_AGE_H) return { off: "Trends are off: our team-trends file is not current." };
    var H = tr.home || null, A = tr.away || null, T = tr.today || null, out = { off: "", spreadWord: trendWords(tr.sport).spread === "spread" ? "Spread" : "Puck line", table: null, last5: null, h2h: null, rest: null, moves: null, fine: [] };
    var W = trendWords(tr.sport), nm = [headName(names.away || (A && A.name) || "Away"), headName(names.home || (H && H.name) || "Home")], sides = [A, H];
    if (A && H) {
      var rows = [], src = {};
      function add(label, f) { var v = sides.map(function (t) { return t ? f(t) || "" : ""; }); if (v[0] || v[1]) rows.push([label, v[0], v[1]]); }
      var noLine = sides.map(function (t) { return !!t && !(t.ats && t.ats.n) && !(t.ou && t.ou.n); });      // no game with a closing line yet: the record rows are left out for that team and it is said once
      add("Against the " + W.spread, function (t) { var r = rec3(t.ats); if (r) otherSources(t.ats).forEach(function (k) { (src[srcName(k)] = src[srcName(k)] || {}).spread = 1; }); return r; });
      add("Over/under", function (t) { var r = rec3(t.ou); if (r) otherSources(t.ou).forEach(function (k) { (src[srcName(k)] = src[srcName(k)] || {}).total = 1; }); return r; });
      add(W.pts + " for / against", function (t) { return t.avg && t.avg.n ? oneDec(t.avg.scored) + " / " + oneDec(t.avg.allowed) : ""; });
      var hv = [H && H.avg && H.avg.home && H.avg.home.n ? H.avg.home : null, A && A.avg && A.avg.away && A.avg.away.n ? A.avg.away : null];
      if (hv[1]) rows.push(["On the road", oneDec(hv[1].scored) + " / " + oneDec(hv[1].allowed), ""]);
      if (hv[0]) rows.push(["At home", "", oneDec(hv[0].scored) + " / " + oneDec(hv[0].allowed)]);
      add(t0pace(sides), function (t) { return t.pace && t.pace.value != null ? String(oneDec(t.pace.value)) : ""; });
      if (rows.length) out.table = { head: [""].concat(nm), rows: rows };
      Object.keys(src).forEach(function (k) { out.fine.push("Closing line used for some games: " + k + " (" + Object.keys(src[k]).join(" and ") + ")."); });
      var ns0 = sides.map(function (t) { return t && t.n_games ? { a: t.ats ? (t.ats.n != null ? t.ats.n : t.n_games) : 0, o: t.ou ? (t.ou.n != null ? t.ou.n : t.n_games) : 0, g: t.n_games } : null; });
      var allFull0 = ns0.every(function (x) { return !x || (x.a === x.g && x.o === x.g); });
      var ns = ns0.map(function (x, i) { return x ? nm[i] + " " + (allFull0 ? x.g : x.a === 0 && x.o === 0 ? "0 of " + x.g : x.a === x.o ? x.a + " of " + x.g : x.a + " of " + x.g + " for the spread, " + x.o + " of " + x.g + " for over/under") : ""; }).filter(Boolean);
      var nol = nm.filter(function (n, i) { return noLine[i]; });
      if (nol.length) out.fine.push("No closing lines yet for " + nol.join(" or ") + ", so there is no record against the " + W.spread + " or over/under for " + (nol.length === 1 ? "that team" : "either team") + ".");
      if (ns.length) out.fine.push((allFull0 ? "Games behind the records: " : "Games with a closing line behind the records: ") + ns.join("; ") + ".");
      var rest = [];
      sides.forEach(function (t, i) { if (t && t.rest && t.rest.days_rest != null) rest.push([nm[i], (t.rest.days_rest === 0 ? "back to back, played yesterday" : t.rest.days_rest + " day" + (t.rest.days_rest === 1 ? "" : "s") + " off") + (t.rest.games_last7 != null ? ", " + t.rest.games_last7 + (t.rest.games_last7 === 1 ? " game" : " games") + " in 7 days" : "")]); });
      if (rest.length) out.rest = rest;
      var l5 = [];
      sides.forEach(function (t, i) {
        if (!t || !t.last5 || !t.last5.length) return;
        l5.push({ name: nm[i], noLine: !t.last5.slice(0, 5).some(function (g) { return g.team_line != null || g.total != null; }), games: t.last5.slice(0, 5).map(function (g) {
          var res = g.pf != null && g.pa != null ? (g.pf > g.pa ? "W " : g.pf < g.pa ? "L " : "T ") + g.pf + "-" + g.pa : "";
          var sp = g.team_line != null ? (g.ats ? g.ats + " " : "") + signed(g.team_line) : "", ou = g.total != null ? (g.ou ? g.ou + " " : "") + g.total : "";
          return { opp: (g.home ? "vs " : "at ") + shortTeam(g.opp || ""), score: res, spread: sp, total: ou, src: g.line_source && !/fanatics/i.test(g.line_source) ? srcName(g.line_source) : "" };
        }) });
      });
      if (l5.length) out.last5 = l5;
    }
    var h2h = T && T.h2h;      // each season is a list of past meetings {home_id, away_id, pf_home, pf_away, winner_id (absent on a tie)}; the ids of today's teams come from today
    if (h2h && (h2h.this_season || h2h.last_season) && T.home_id != null && T.away_id != null) {
      var hr = [], nmOf = {}; nmOf[T.away_id] = nm[0]; nmOf[T.home_id] = nm[1];
      [["this_season", "This season"], ["last_season", "Last season"]].forEach(function (pair) {
        var v = h2h[pair[0]]; if (!Array.isArray(v)) return;
        if (!v.length) { hr.push({ label: pair[1], text: "not met", games: [] }); return; }
        var w = {}, ties = 0; w[T.away_id] = 0; w[T.home_id] = 0;
        var games = v.map(function (g) { if (g.winner_id == null) ties++; else if (w[g.winner_id] != null) w[g.winner_id]++; return (nmOf[g.away_id] || "Away") + " " + g.pf_away + ", " + (nmOf[g.home_id] || "Home") + " " + g.pf_home + (g.date ? " (" + g.date + ")" : ""); });
        hr.push({ label: pair[1], text: nm[0] + " won " + w[T.away_id] + ", " + nm[1] + " won " + w[T.home_id] + (ties ? ", " + ties + " tied" : ""), games: games });
      });
      if (hr.length) out.h2h = hr;
    }
    var ln = T && T.lines && (T.lines.fanatics || T.lines.middle_book), who = T && T.lines && T.lines.fanatics ? "Fanatics" : "the middle book";
    if (ln) {
      var mv = [], hn = nm[1];      // the file's spread is the HOME line (negative = home favoured), so it is always written with the home team's name
      ["spread", "total"].forEach(function (k) {
        var x = ln[k]; if (!x || x.open == null || x.now == null) return;
        var f = function (v) { return k === "spread" ? hn + " " + signed(num(v)) : String(v); };
        mv.push([k === "spread" ? (W.spread === "spread" ? "Spread" : "Puck line") : "Total", f(x.open), f(x.now), x.move != null ? signed(oneDec(num(x.move))) : ""]);
      });
      var cl = names.homeLine != null ? num(names.homeLine) : null, sn = ln.spread && ln.spread.now != null ? num(ln.spread.now) : null;
      if (cl != null && sn != null && cl !== 0 && sn !== 0 && (cl > 0) !== (sn > 0)) {      // the card's own spread and the file's name opposite favourites: show no spread movement, and say so in the log
        if (typeof console !== "undefined" && console.warn) console.warn("desk: line movement hidden, the card's spread (home " + cl + ") and the trends file (home " + sn + ") disagree on the favourite");
        mv = mv.filter(function (r) { return r[0] !== "Spread"; });
      }
      if (mv.length) { out.moves = { who: who, rows: mv }; }
    }
    return out;
  }


  // ---- a college pregame read: /api/ask/pregame_card = { away, home, tip, our_number: { sections: [{h, lines}] }, season_record, quote }. Our number first, the book's total, the gap.
  function pregameBlocks(card) {
    var out = { kind: "pregame", header: null, call: null, numbers: null, best: null, why: [], injuries: [], yourBets: [], pace: null, soFar: null, matchup: null, trends: null, gaps: [], range: "", notes: [], our: [], record: "", recordRows: null, recordNote: "" };
    if (!card || !card.available || !card.our_number) return out;
    var secs = {}; (card.our_number.sections || []).forEach(function (x) { secs[x.h] = x.lines || []; });
    var ours = secs["Our number"] || [], m = null, tot = null, win = null, spread = null;
    ours.forEach(function (t) {
      var a = /^Our projected score: (.+?) ([\d.]+), (.+?) ([\d.]+)\. (.+?) by ([\d.]+), total ([\d.]+)\./.exec(t);
      if (a) m = { home: a[1], hs: +a[2], away: a[3], as: +a[4], fav: a[5], by: +a[6], total: +a[7] };
      var w = /^Win chance: (.+?) won (\d+) of (\d+) simulated games \(([\d.]+)%\)/.exec(t); if (w) win = { team: w[1].replace(/^about even, /, ""), pct: +w[4], n: +w[3] };
      var sd = /^Spread of results: across our (\d+) simulated games the margin typically moved about ([\d.]+) points either way and the total about ([\d.]+)\./.exec(t); if (sd) spread = { n: +sd[1], margin: +sd[2], total: +sd[3] };
    });
    var q = card.quote && !card.quote.gone && !card.quote.stale && card.quote.line != null ? card.quote : null;
    out.header = { away: card.away, home: card.home, awayPts: null, homePts: null, clock: ctTime(card.tip, ""), final: false };
    var gap = "";
    if (m && q) { var d = oneDec(m.total - num(q.line)); gap = Math.abs(d) < 0.05 ? "the same as the book" : Math.abs(d) + " " + (d > 0 ? "higher" : "lower") + " than the book"; }
    out.call = { kind: "nobet", text: "No bet here", facts: m ? [["Our total", m.total + (q ? (q.fanatics ? ", Fanatics " : ", " + bookName(q.book) + " (not Fanatics) ") + q.line + ", " + gap : ", no book line yet")]] : [["Our number", "not on this card yet"]] };
    var rows = [];
    if (m || q) rows.push({ market: "Total", fanatics: q && q.fanatics ? String(q.line) : q ? q.line + " (" + bookName(q.book) + ")" : "", sub: q && q.over != null ? "over " + money(q.over) + ", under " + money(q.under) : "", ours: m ? String(m.total) : "", gap: m && q ? (Math.abs(oneDec(m.total - num(q.line))) < 0.05 ? "same" : String(Math.abs(oneDec(m.total - num(q.line))))) : "" });
    if (m) rows.push({ market: "Spread", fanatics: "", sub: "", ours: headName(m.fav) + " by " + m.by, gap: "" });
    if (win) rows.push({ market: "Winner", fanatics: "", sub: "", ours: headName(win.team) + " " + win.pct + "%", gap: "" });
    out.numbers = rows.length ? rows : null;
    out.ourRows = [];
    if (m) out.ourRows.push(["Projected score", headName(m.away) + " " + m.as + ", " + headName(m.home) + " " + m.hs]);
    if (spread) out.ourRows.push(["Usual miss on the total", "about " + spread.total + " points"]);
    var rr = /within (\d+) points of the result (\d+)% of the time over (\d+) games; the line's own number, (\d+)%/.exec(card.season_record && card.season_record.lines && card.season_record.lines[0] || "");
    if (rr) out.ourRows.push(["Our record against the line's", "Ours " + rr[2] + "%, the line's " + rr[4] + "% within " + rr[1] + " points (" + rr[3] + " games)"]);
    (secs["Our number"] || []).forEach(function (t) { var mm = /^Made (.+?)\.?$/.exec(t); if (mm) out.ourRows.push(["Made", mm[1]]); });
    if (m) out.our.push("Projected score: " + headName(m.away) + " " + m.as + ", " + headName(m.home) + " " + m.hs);
    if (spread) out.our.push("Our " + spread.n + " simulated games moved about " + spread.margin + " points either way on the margin and " + spread.total + " on the total.");
    (secs["Our number"] || []).forEach(function (t) { if (/^Played at a neutral site|^Made /.test(t)) out.our.push(t); });
    var rl = card.season_record && card.season_record.lines && card.season_record.lines[0] ? String(card.season_record.lines[0]) : "";
    out.record = rl;
    out.gaps.push("pace and matchup ratings", "over/under record", "record against the spread", "last five results", "head to head", "rest", "who is out");
    out.trend = trendBlocks(card.trends, { away: card.away, home: card.home });
    if (out.trend && !out.trend.off) out.gaps = ["pace and matchup ratings"];
    return out;
  }

  // ---- a board read (pregame NBA / NHL / football / soccer): /api/ask/board_card. No pace or trends exist for these yet, so the blocks are: the game, our call (or that we have no tested rule),
  // the numbers at Fanatics against the best other book, the lines across books, our number and record when the card holds them, and a list of what we do not hold yet.
  // only books Amyn can bet at are named as "best elsewhere"
  var USABLE = { draftkings: 1, fanduel: 1, betmgm: 1, betrivers: 1, williamhill_us: 1, caesars: 1, hardrockbet: 1, "hard rock bet": 1, "hard rock": 1, espnbet: 1, "espn bet": 1, bet365: 1 };
  function usable(b) { return !!USABLE[String(b || "").toLowerCase()]; }
  function ctTime(iso, fallback) {      // "Sat 12:00 PM CT" from an ISO start; the feed's own text (Eastern) is never shown as is
    var t = Date.parse(iso);
    if (isNaN(t)) return String(fallback || "").replace(/^\d+\/\d+ - /, "");
    try {
      var d = new Date(t), dayOpt = { timeZone: "America/Chicago", weekday: "short" }, tmOpt = { timeZone: "America/Chicago", hour: "numeric", minute: "2-digit", hour12: true };
      return d.toLocaleDateString("en-US", dayOpt) + " " + d.toLocaleTimeString("en-US", tmOpt) + " CT";
    } catch (e) { return String(fallback || ""); }
  }
  function bestTotal(all, side) {     // lowest line for the over, highest for the under; then the best price
    var best = null;
    (all || []).forEach(function (r) {
      if (!usable(r.book) || num(r.line) == null || num(r[side]) == null) return;
      var k = side === "over" ? -num(r.line) : num(r.line);
      if (!best || k > best.k || (k === best.k && num(r[side]) > best.price)) best = { k: k, line: num(r.line), price: num(r[side]), book: r.book_name || r.book };
    });
    return best;
  }
  function bestSpread(all, side) {     // the most points for the side, then the best price
    var best = null;
    (all || []).forEach(function (r) {
      var hl = num(r.home_line), pr = num(side === "home" ? r.home_price : r.away_price);
      if (!usable(r.book) || hl == null || pr == null) return;
      var line = side === "home" ? hl : -hl, k = line;
      if (!best || k > best.k || (k === best.k && pr > best.price)) best = { k: k, line: line, price: pr, book: r.book_name || r.book };
    });
    return best;
  }
  function bestMl(all, side) {
    var best = null;
    (all || []).forEach(function (r) { var pr = num(r[side]); if (!usable(r.book) || pr == null) return; if (!best || pr > best.price) best = { price: pr, book: r.book_name || r.book }; });
    return best;
  }
  function signed(n) { n = Number(n); return (n > 0 ? "+" : "") + n; }
  function t0(m) { return m && m.fanatics && m.fanatics.line != null ? num(m.fanatics.line) : null; }
  function bRange(all, f) { var v = (all || []).map(f).filter(function (x) { return x != null && !isNaN(x); }); return v.length ? [Math.min.apply(null, v), Math.max.apply(null, v)] : null; }
  function boardBlocks(card) {
    var out = { kind: "board", header: null, call: null, numbers: null, best: null, why: [], injuries: [], yourBets: [], pace: null, soFar: null, matchup: null, trends: null, gaps: [], range: "", our: [], record: "", recordRows: null, recordNote: "" };
    var g = card && card.available ? card.game : null;
    if (!g) return out;
    var L = g.lines || {}, hn = headName(g.home), an = headName(g.away);
    out.header = { away: g.away, home: g.home, awayPts: num(g.away_pts), homePts: num(g.home_pts), clock: g.status === "pre" || !g.status ? ctTime(g.start, g.detail) : (g.detail || ""), final: g.status === "post" };
    var on = card.our_number && card.our_number.available ? card.our_number : null;
    if (on) (on.sections || []).forEach(function (sec) { (sec.lines || []).forEach(function (t) { out.our.push(String(t)); }); });
    var rec = card.season_record && card.season_record.lines && card.season_record.lines[0] ? String(card.season_record.lines[0]) : "";
    out.record = rec && !/^We do not have/.test(rec) ? rec : "";
    var rm = /(?:Since our ([^,]+?) update )?our [A-Za-z]+ spread side went (\d+-\d+)[^()]*\(([^)]+)\) and our total side (\d+-\d+)[^()]*\(([^)]+)\)/.exec(rec);
    if (rm) { out.recordRows = [["Spread", rm[2] + ", " + rm[3].replace("-", "\u2212")], ["Total", rm[4] + ", " + rm[5]]]; out.recordNote = (/too few games/i.test(rec) ? "Too few games to trust. " : "") + (rm[1] ? "Since " + rm[1] + "." : ""); }
    var pav = card.page && card.page.avail && card.page.avail.teams ? card.page.avail.teams : null;
    if (pav) pav.forEach(function (tm) { (tm.players || []).forEach(function (pl) { out.injuries.push({ name: (tm.team ? headName(tm.team) + ": " : "") + pl.name, status: [pl.status, pl.detail].filter(Boolean).join(", "), source: pl.confirmation || "" }); }); });
    else (card.availability && card.availability.lines ? card.availability.lines : []).forEach(function (t) { out.injuries.push({ name: String(t), status: "", source: "" }); });
    var po = card.page && card.page.ours && card.page.ours.available ? card.page.ours : null;     // the game page's own number for this game, attached by the card builder
    var gapFacts = [];
    if (po) {
      var ft = t0(L.total), fs = L.spread && L.spread.fanatics;
      if (po.total && ft != null) { var dv = oneDec(num(po.total.value) - ft); gapFacts.push(["Total", "ours " + po.total.text + ", Fanatics " + ft + (dv ? ", " + (dv > 0 ? "over" : "under") + " by " + Math.abs(dv) : ", the same")]); }
      if (po.spread && fs && fs.home_line != null) gapFacts.push(["Spread", "ours " + po.spread.text + ", Fanatics " + hn + " " + signed(num(fs.home_line))]);
    }
    var onl = on && on.sections && on.sections[0] && on.sections[0].lines && on.sections[0].lines[0] ? String(on.sections[0].lines[0]) : "";      // the card's own number, when it carries one, is never reported as missing
    out.call = { kind: "nobet", text: "No bet here", facts: po ? gapFacts : on ? [["Our number", onl || "on this card, printed below"]] : [["Our number", "not on this card yet"]] };
    if (po) {
      if (po.spread) out.our.push("Spread: " + po.spread.text);
      if (po.ml) out.our.push("Winner: " + po.ml.text);
      if (po.total) out.our.push("Total: " + po.total.text);
      if (po.final) out.our.push("Projected score: " + po.final.away_name + " " + po.final.away + ", " + po.final.home_name + " " + po.final.home);
      if (card.page.gap_note) out.our.push(String(card.page.gap_note));
    }
    var rows = [], t = L.total, sp = L.spread, ml = L.ml, ts = t && t.summary;
    if (t && t.fanatics) {
      var bo = bestTotal(t.all, "over"), bu = bestTotal(t.all, "under");
      rows.push({ market: "Total", fanatics: String(t.fanatics.line), sub: "over " + money(t.fanatics.over) + ", under " + money(t.fanatics.under), other: [bo ? "Over " + bo.line + " " + money(bo.price) + " " + bookName(bo.book) : "", bu ? "Under " + bu.line + " " + money(bu.price) + " " + bookName(bu.book) : ""].filter(Boolean).join("; ") });
    }
    if (sp && sp.fanatics) {
      var bh = bestSpread(sp.all, "home"), ba = bestSpread(sp.all, "away"), hl = num(sp.fanatics.home_line);
      rows.push({ market: "Spread", fanatics: hl == null ? "" : hn + " " + signed(hl), sub: an + " " + signed(-hl) + (sp.fanatics.home_price != null ? ", " + money(sp.fanatics.home_price) + " / " + money(sp.fanatics.away_price) : ""), other: [bh ? hn + " " + signed(bh.line) + " " + money(bh.price) + " " + bookName(bh.book) : "", ba ? an + " " + signed(ba.line) + " " + money(ba.price) + " " + bookName(ba.book) : ""].filter(Boolean).join("; ") });
    }
    if (ml && ml.fanatics) {
      var mh = bestMl(ml.all, "home"), ma = bestMl(ml.all, "away");
      rows.push({ market: "Winner", fanatics: an + " " + money(ml.fanatics.away), sub: hn + " " + money(ml.fanatics.home), other: [ma ? an + " " + money(ma.price) + " " + bookName(ma.book) : "", mh ? hn + " " + money(mh.price) + " " + bookName(mh.book) : ""].filter(Boolean).join("; ") });
    }
    if (rows.length) out.numbers = rows;
    // the range across books, one line
    var rg = [], tr = t && bRange(t.all, function (r) { return num(r.line); }), sr = sp && bRange(sp.all, function (r) { return num(r.home_line); });
    if (tr) rg.push("Total " + (tr[0] === tr[1] ? tr[0] : tr[0] + " to " + tr[1]));
    if (sr) rg.push("Spread " + hn + " " + (sr[0] === sr[1] ? signed(sr[0]) : signed(sr[0]) + " to " + signed(sr[1])));
    var nb = Math.max((t && t.all ? t.all.length : 0), (sp && sp.all ? sp.all.length : 0), (ml && ml.all ? ml.all.length : 0));
    if (rg.length) out.range = "Across " + nb + " books: " + rg.join("; ") + ".";
    var tl = ts && ts.same_line_as_fanatics;
    if (false && tl && tl.best_over && tl.best_under && t && t.fanatics) { out.best = [["Total " + t.fanatics.line + ", best over", bookName(tl.best_over.book), money(tl.best_over.price)], ["Total " + t.fanatics.line + ", best under", bookName(tl.best_under.book), money(tl.best_under.price)]]; }
    out.trend = trendBlocks(card.trends, { away: g.away, home: g.home, homeLine: L.spread && L.spread.fanatics && L.spread.fanatics.home_line != null ? L.spread.fanatics.home_line : null });
    out.gaps.push("pace and matchup ratings");
    if (!out.trend || out.trend.off) out.gaps.push("over/under record", "record against the spread", "last five results", "head to head", "rest and travel", "line movement since the open");
    else if (!out.trend.h2h) out.gaps.push("head to head");      // some sports carry no past meetings in the trends file
    return out;
  }

  // ---- a live game is two lines: teams and score with the clock, then OUR CALL in a few words. Everything else (prices, quote age, "our number is paused", lines saved) is one tap away in the read.
  // kind: bet (green card, never listed below it) > close (too low / flagged / in the window) > lead (a lead is happening) > nothing (folded) ; old = the score feed is too far behind to call the game live.
  var KIND_RANK = { close: 0, lead: 1, nothing: 2, old: 3 };
  function rowCall(r, ctx) {
    ctx = ctx || {};
    if (r.ageS != null && r.ageS > SCORE_GONE_S) return { kind: "old", call: "score is old" };
    var low = ctx.tooLow, m;
    if (low && (m = /needs ([\d.]+) or (higher|lower)/.exec(low))) return { kind: "close", call: "Line too " + (m[2] === "higher" ? "low" : "high") + ": wait for " + m[1] };
    if (low) return { kind: "close", call: "Line has moved: check your screen" };
    if (r.flagTitle && !ctx.inWorth) return { kind: "close", call: r.flagTitle };
    if (r.watchTag) return { kind: "close", call: r.watchTag };
    if (ctx.lead) return { kind: "lead", call: ctx.lead };
    return { kind: "nothing", call: "" };
  }
  // "1:00 PM PIT @ OTT, total 6.5" (or "no line")
  function nextLine(r) {
    var m = /total ([\d.]+)/.exec(r.fanatics || "");
    return String(r.timeText || "").replace(/ CT$/, "") + " " + ((r.awayShort || "") + " @ " + (r.homeShort || "")) + ", " + (m ? "total " + m[1] : "no line yet");
  }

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
      ageText: age == null || age <= FEED_OLD_S ? "" : "feed " + ago(age) + " behind",      // only a score that is really behind gets said
      ageKnown: age != null,
      ageOld: age != null && age > FEED_OLD_S,
      ageS: age,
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
      lineBad: !q || !!q.gone || !!q.stale || (q.age_s != null && q.age_s > PRICE_OLD_S),     // no usable total right now: do not open the read on this game by itself
      scoreStale: age != null && age > 300,
      quote: q, flagLines: flag && flag.lines ? flag.lines : [],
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
        fired_at: a.fired_at, fanatics: a.fanatics || null, alt: a.alt || null, stake: a.stake != null ? a.stake : (a.size != null ? a.size : null),
        rule: a.rule || "", direction: a.direction || "", line: a.line != null ? a.line : null, primary: a.primary || "", ours: a.ours != null ? a.ours : null, threshold: a.threshold != null ? a.threshold : null,
        record: a.record || "", detail: a.detail || "", paused: a.paused || "", seg: a.seg || "" });
    });
    return out;
  }

  // The numbers an alert carries, with their price and age, in words. Nothing is rounded or recomputed.
  // The bet an alert is about, in one sentence, from the alert's own fields: "Under 147.5 at Fanatics -110". The price is read from the server's own detail line when no field carries it;
  // nothing is guessed: a missing side, line or price is said plainly. `take` is the lowest line still worth taking for an under (highest for an over): our number plus (minus) the rule's gap.
  function alertBet(a) {
    var fan = a.fanatics && a.fanatics.line != null ? a.fanatics : null;
    var dir = String(a.direction || (/under/i.test(a.rule || "") ? "under" : /over/i.test(a.rule || "") ? "over" : "")).toLowerCase();
    var line = fan ? fan.line : a.line;
    var book = fan ? "Fanatics" : (a.primary || (a.alt && a.alt.book) || "");
    var price = fan ? (dir === "over" ? fan.over : fan.under) : null;
    if (price == null && a.detail) { var m = new RegExp("\\b" + (dir || "(?:over|under)") + " ([+-]\\d{2,4})\\b", "i").exec(a.detail); if (m) price = Number(m[1]); }
    var text = "";
    if (dir && line != null) text = dir.charAt(0).toUpperCase() + dir.slice(1) + " " + line + (book ? " at " + book : "") + (price != null ? " " + (price > 0 ? "+" + price : price) : ", price not given: check your screen");
    var take = null;
    if (dir && a.ours != null && a.threshold != null && !isNaN(Number(a.ours)) && !isNaN(Number(a.threshold))) take = dir === "under" ? Math.round((Number(a.ours) + Number(a.threshold)) * 10) / 10 : Math.round((Number(a.ours) - Number(a.threshold)) * 10) / 10;
    return { dir: dir, takeNum: take, lineNum: line == null ? null : Number(line), text: text, takeText: take == null ? "" : "Lowest line to take: " + (dir === "under" ? take + " or higher" : take + " or lower") + " (our number " + a.ours + ", the rule wants " + a.threshold + " points)", record: a.record ? String(a.record) : "",
      paused: a.paused ? String(a.paused) : "", sizeText: a.stake != null ? "Suggested size: $" + a.stake : "No size is set for this rule: size it yourself." };
  }
  function alertLines(a, nowMs) {
    var out = [];
    if (a.fanatics && a.fanatics.line != null) out.push("Fanatics total " + a.fanatics.line + ", under " + money(a.fanatics.under) + (a.fanatics.age_s != null ? " (quote " + ago(a.fanatics.age_s) + " old when it fired)" : ""));
    if (a.alt && a.alt.line != null) {
      var fr = a.fanatics_ref && a.fanatics_ref.line != null ? Number(a.fanatics_ref.line) : null, dd = fr == null ? 0 : Number(a.alt.line) - fr;
      out.push(a.alt.book + " (not Fanatics) total " + a.alt.line + ", under " + money(a.alt.under) + (a.alt.outlier ? " (3+ points above the other books: may move soon)" : "")
        + (fr == null ? "" : Math.abs(dd) > 5
          ? " vs Fanatics " + fr + ": these lines are far apart, check both on your screen (" + a.alt.book + "'s " + (a.alt.age_s != null ? ago(a.alt.age_s) + " old" : "age unknown") + ", Fanatics' " + (a.fanatics_ref.age_s != null ? ago(a.fanatics_ref.age_s) + " old" : "age unknown") + ")"
          : " vs Fanatics " + fr + (dd > 0.04 ? ": " + a.alt.book + "'s line is " + (Math.round(dd * 10) / 10) + " higher" : "")));
    }
    if (a.fired_at != null && nowMs != null) { var m = Math.max(0, Math.round((nowMs / 1000 - a.fired_at) / 60)); out.push("Fired " + (m < 1 ? "under a minute" : m + " min") + " ago"); }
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
  // Is the desk on? /ask?desk=on or ?desk=off decides and is remembered; else what this browser remembered; else the screen's width (700 px and up = on).
  function deskWanted(search, stored, width) {
    var q = (String(search || "").match(/[?&]desk=(on|off)\b/) || [])[1];
    if (q === "on") return { on: true, store: "1" };
    if (q === "off") return { on: false, store: "0" };
    if (stored === "1") return { on: true, store: null };
    if (stored === "0") return { on: false, store: null };
    return { on: true, store: null };      // on at every width (a phone too, 2027-01-02: Amyn, "yes on phone too"); ?desk=off is the way out
  }
  // ---- the tablet first screen (pure parts) ----
  // Our number, the books' number and the gap for one live game, straight from the game card's own headline (ours, market, gap, side). Nothing is recomputed except the size of the gap
  // when the server leaves it out. No headline, no numbers.
  function rowNumbers(card) {
    var segs = card && card.segments;
    if (!segs) return null;
    var order = ["g"].concat(Object.keys(segs).filter(function (k) { return k !== "g"; }));
    for (var i = 0; i < order.length; i++) {
      var sg = segs[order[i]], h = sg && sg.headline;
      if (!h || h.ours == null || h.market == null) continue;
      var o = Number(h.ours), m = Number(h.market);
      if (isNaN(o) || isNaN(m)) continue;
      var gap = h.gap != null && !isNaN(Number(h.gap)) ? Math.abs(Number(h.gap)) : Math.abs(o - m);
      var side = h.side ? String(h.side).toLowerCase() : (o < m ? "under" : o > m ? "over" : "");
      var fan = sg.fanatics && !sg.fanatics.gone && sg.fanatics.line != null ? sg.fanatics.line : null;
      var suspect = !!(h.suspect || h.bad_data || h.doubt) || Math.round(gap * 10) / 10 >= SUSPECT_GAP || (m > 0 && gap / m >= SUSPECT_FRAC);     // a flag the card sends, or a gap too big to be real: by size, never by its wording
      return { seg: order[i], label: sg.label || "", ours: h.ours, market: h.market, gap: Math.round(gap * 10) / 10, side: side, fanatics: fan, suspect: suspect, note: h.note ? String(h.note) : "" };
    }
    return null;
  }
  // A live game whose card has no number of ours: never a blank row. The server's reason, when the card carries one (`refusal`, or `our_paused` with `reason`), in plain words; else the plain
  // "paused for this game". With the last number we showed and its age when this page has seen one. `last` is {ours, at} (ms), `reason` the server's code or words.
  var PAUSE_WORDS = { key_player_out: "a starter is off the floor", on_floor_incomplete: "the feed shows fewer than five players on the floor" };
  function pausedText(reason, last, nowMs, ageS) {
    var why = reason ? (PAUSE_WORDS[String(reason)] || String(reason).replace(/_/g, " ")) : "";
    var t = "Our number is paused" + (why ? ": " + why : " for this game");
    if (last && last.ours != null && nowMs != null) t += ". Last number " + last.ours + ", " + ago(Math.max(0, Math.round((nowMs - last.at) / 1000))) + " old";
    else if (ageS != null) t += ". Last reading " + ago(ageS) + " old";
    return t + ".";
  }
  function numbersText(n) {
    return "Ours " + n.ours + ", books " + n.market + (n.side ? ", " + n.side + " by " + n.gap : ", gap " + n.gap) + (n.suspect ? " (too big: check your screen)" : "");
  }
  // What is worth betting now, in the server's own words: current alerts first, then live-rule bets at "Place", then games the server flags as qualifying for Fanatics.
  // Each item names the game to open. Nothing here is a number of ours: it only collects what the server already called a bet.
  function worthItems(curAlerts, rv, rows, ctx) {
    var out = [], seen = {}, low = [];
    function rowOf(l, id) { var hit = null; (rows || []).forEach(function (r) { if (r.league === l && r.id === String(id)) hit = r; }); return hit; }
    function add(it) {
      it.row = it.row || rowOf(it.league, it.id);
      if (it.kind === "flag" && ctx && ctx.flags) it.flagInfo = ctx.flags[it.league + ":" + it.id] || null;
      var wc = worthCard(it, ctx && ctx.nums);
      if (wc.tooLow) { low.push({ league: it.league, id: it.id, need: wc.need }); return; }      // the line moved below the lowest line to take: not worth betting now
      out.push(it);
    }
    (curAlerts || []).forEach(function (a) { var k = a.league + ":" + a.id; if (seen[k]) return; seen[k] = 1; add({ kind: "alert", league: a.league, id: String(a.id), title: a.title, alert: a }); });
    if (rv && !rv.stale && rv.rows && rv.rows.place) rv.rows.place.forEach(function (r) {
      var k = r.league + ":" + r.box_game_id; if (!r.box_game_id || seen[k]) return; seen[k] = 1;
      add({ kind: "place", league: r.league, id: String(r.box_game_id), title: r.betText || r.label, reason: r.shortReason || r.reason, price: r.priceText, record: r.recText || "" });
    });
    (rows || []).forEach(function (r) {
      var k = r.league + ":" + r.id; if (r.flagState !== "qualifies" || seen[k]) return; seen[k] = 1;
      add({ kind: "flag", league: r.league, id: r.id, title: r.shortTitle, reason: r.flagTitle || "Qualifies for Fanatics", row: r });
    });
    out.tooLow = low;
    return out;
  }
  // The order the read panel tries to open on when nobody has picked: a bet worth making, then the live game with the biggest gap between our number and the books, then any other
  // live game in the list's order, then the next game to start. `nums` maps "league:id" to rowNumbers().
  function openCandidates(worth, rows, nums, next) {
    var out = [], seen = {};
    function add(x, why) { var k = x.league + ":" + x.id; if (seen[k]) return; seen[k] = 1; out.push({ league: x.league, id: String(x.id), title: x.title || "", shortTitle: x.shortTitle || "", why: why }); }
    function good(r) { var n = nums && nums[r.league + ":" + r.id]; return !r.lineBad && !r.scoreStale && !(n && n.suspect); }   // a stale line, a stale score or a gap the card itself doubts never picks the game
    (worth || []).forEach(function (w) { add(w, "worth"); });
    (rows || []).map(function (r, i) { return { r: r, i: i, g: (nums && nums[r.league + ":" + r.id]) ? nums[r.league + ":" + r.id].gap : -1 }; })
      .filter(function (x) { return x.g >= 0 && good(x.r); }).sort(function (a, b) { return b.g - a.g || a.i - b.i; }).forEach(function (x) { add(x.r, "gap"); });
    (rows || []).forEach(function (r) { if (good(r)) add(r, "live"); });
    (next || []).forEach(function (r) { add(r, "next"); });      // no live game is fit to open: the next one to start, before any doubtful live game
    (rows || []).forEach(function (r) { add(r, "live"); });
    return out;
  }
  // The flagged game's bet, read from the card's own `flag.lines` (the server writes the side, price, record, plan size and status there, from blowout_records.json): "Under 141.5 at Fanatics -115",
  // the lowest line to take (the score now plus the points a minute the rule needs, for the time left), the record line, the plan-size line. Nothing is invented: a missing line stays missing.
  function flagBet(fl, points) {
    var L = (fl && fl.lines) || [], out = { bet: "", dir: "under", lineNum: null, takeNum: null, take: "", record: "", recShort: "", size: "", paused: "" };
    L.forEach(function (t) {
      t = String(t);
      var m = /^(.+?) total ([\d.]+), under ([+-]\d+)/.exec(t);
      if (m && !out.bet) {
        out.bet = "Under " + m[2] + " at " + m[1] + " " + m[3]; out.lineNum = Number(m[2]);
        var need = /rule needs ([\d.]+)/.exec(t), head = /with (\d+):(\d+) left/.exec(String(L[0] || ""));
        if (need && head && points != null && !isNaN(Number(points))) {
          out.takeNum = Math.ceil((Number(points) + Number(need[1]) * (Number(head[1]) + Number(head[2]) / 60)) * 2) / 2;
          out.take = "Take it at " + out.takeNum + " or higher";
        }
      } else if (/season/.test(t) && /return|Status/.test(t) && !out.record) out.record = t;
      else if (/forward test|not proven/.test(t) && /^That record|^On this season/.test(t) && !out.record) out.record = t;
      else if (/^(No plan size|Plan size)/.test(t) && !out.size) out.size = t;
    });
    // "90-55, +6.2% return, holds up": the wins and losses, the return and the server's own status word, from the record line's numbers
    var w = /won (\d+) of (\d+) games/.exec(out.record), rt = /([+-]\d+(?:\.\d+)?)% return/.exec(out.record), st = /Status: ([^.]+)\./.exec(out.record);
    var bits = [];
    if (w) bits.push(w[1] + "-" + (Number(w[2]) - Number(w[1])));
    if (rt) bits.push(rt[1] + "% return");
    if (st) bits.push(st[1]); else if (/not proven/.test(out.record)) bits.push("not proven yet");
    out.recShort = bits.join(", ");
    // paused: the server's own word "paused" in a line, or the women's rule (the server sends its title as "Women's blowout-under spot"): only that rule is paused, a men's 20 to 29 lead is just unsized
    var all = L.join(" ");
    if (/\bpaused\b/i.test(all)) out.paused = "the server says this rule is paused";
    else if (/^Women's/.test(String((fl && fl.title) || ""))) out.paused = "the women's rule is in its forward test: no result yet";
    return out;
  }
  // Is the book's line still good enough for the bet? An under needs the line AT or above the lowest line to take, an over AT or below it. An unknown line or lowest line is not a reason to hide the bet.
  function lineOk(dir, line, take) {
    if (line == null || take == null || isNaN(Number(line)) || isNaN(Number(take))) return true;
    return dir === "over" ? Number(line) <= Number(take) : Number(line) >= Number(take);
  }
  // One green card for every kind of "worth betting" item (an alert, a live-rule bet at Place, a game flagged as qualifying): the bet, the lowest line to take, our record, a paused rule, the size.
  function worthCard(it, nums) {
    var r = it.row || {}, q = r.quote || null, fresh = q && !q.gone && q.line != null ? Number(q.line) : null;     // the line NOW, from the live row, beats the line when the alert fired
    var c;
    // "Park 50 @ OMA 74, 2nd half 9:30": short names, the score and the clock; the rule's name is a small tag beside it, never part of the title
    function head(fallback) { return r.awayShort && r.homeShort && r.hasScore ? r.awayShort + " " + r.awayPts + " @ " + r.homeShort + " " + r.homePts + (r.timeText ? ", " + r.timeText : "") : (r.shortTitle || fallback); }
    if (it.kind === "alert") {
      var ab = alertBet(it.alert), lineNow = fresh != null ? fresh : ab.lineNum;
      c = { title: head(it.title), tag: it.alert.rule || "", bet: ab.text, dir: ab.dir, take: ab.takeNum == null ? "" : "Take it at " + ab.takeNum + (ab.dir === "over" ? " or lower" : " or higher"), takeNum: ab.takeNum, lineNow: lineNow, record: ab.record ? ab.record : "", paused: ab.paused,
            more: [ab.takeText, ab.sizeText].filter(Boolean) };
      if (fresh != null && ab.dir && ab.text) c.bet = ab.text.replace(/^(\w+) [\d.]+/, "$1 " + fresh);
    } else if (it.kind === "place") {
      c = { title: head(it.title.replace(/ total points.*$/, "")), tag: "live rule", bet: it.title + (it.price ? ": " + it.price : ""), dir: "", take: "", takeNum: null, lineNow: null, record: it.record || "", paused: "", more: [it.reason].filter(Boolean) };
    } else {
      var n = nums && nums[it.league + ":" + it.id] || null, fb = it.flagInfo ? flagBet(it.flagInfo.flag, it.flagInfo.points) : null;
      var dir = (fb && fb.bet ? "under" : (/\b(under|over)\b/i.exec((r.flagTitle || "") + " " + (r.flagLines || []).join(" ")) || [])[1]) || "under";
      var fan = q && !q.gone && q.line != null ? { line: q.line, over: q.over, under: q.under } : null;
      var b = alertBet({ direction: dir, fanatics: q && q.fanatics ? fan : null, line: fan ? fan.line : null, primary: q && !q.fanatics ? bookName(q.book) : "", ours: n ? n.ours : null });
      var bet = fb && fb.bet ? fb.bet : b.text;
      if (fb && fb.bet && fresh != null) bet = bet.replace(/^(\w+) [\d.]+/, "$1 " + fresh);        // the live row's line, if it has moved since the card's lines were written
      if (!(fb && fb.bet) && fan && !(q && q.fanatics) && bet && /price not given/.test(bet)) { var pr = dir === "over" ? fan.over : fan.under; if (pr != null) bet = bet.replace(/, price not given.*$/, " " + (pr > 0 ? "+" + pr : pr)); }
      var rec = fb && fb.recShort ? fb.recShort : "";
      if (fb && fb.size && /^No plan size/.test(fb.size)) rec += (rec ? " \u00b7 " : "") + "no plan size";
      c = { title: head(it.title), tag: r.flagTitle ? r.flagTitle.replace(/^Qualifies: ?/i, "") : "", bet: bet || "Flagged as qualifying: the card is loading.", dir: dir, take: fb ? fb.take : "", takeNum: fb ? fb.takeNum : null, lineNow: fresh != null ? fresh : (fb ? fb.lineNum : null),
            record: rec, paused: fb ? fb.paused : "", more: fb ? [fb.record, fb.size].filter(Boolean) : [] };
    }
    c.tooLow = !lineOk(c.dir, c.lineNow, c.takeNum);
    c.need = c.tooLow ? "Line too low now: needs " + c.takeNum + (c.dir === "over" ? " or lower" : " or higher") : "";
    return c;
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

  var LEAD_STAGES = { place: "A bet", opportunity: "Worth a look", watch: "On paper, not a bet", dropped: "Dropped" };
  var LEAD_SHORT = { place: "a bet", opportunity: "worth a look", watch: "on paper", dropped: "dropped" };
  var LEAD_ORDER = { place: 0, opportunity: 1, watch: 2, dropped: 3 };
  var api = { headName: headName, pregameBlocks: pregameBlocks, trendBlocks: trendBlocks, boardBlocks: boardBlocks, orgRead: orgRead, readBlocks: readBlocks, parseTeamLine: parseTeamLine, parseSoFarLine: parseSoFarLine, recordFromLines: recordFromLines, tidyRead: tidyRead, rowCall: rowCall, nextLine: nextLine, pausedText: pausedText, lineOk: lineOk, flagBet: flagBet, worthCard: worthCard, alertBet: alertBet, rowNumbers: rowNumbers, numbersText: numbersText, worthItems: worthItems, openCandidates: openCandidates, deskWanted: deskWanted, phoneReason: phoneReason, startMs: startMs, isToday: isToday, fanaticsText: fanaticsText, nextRows: nextRows, netText: netText, boardAges: boardAges, splitBets: splitBets, settledText: settledText, priceAgeText: priceAgeText, staleLine: staleLine, ctDay: ctDay, funnelWanted: funnelWanted, qualifiedText: qualifiedText, shortRecordLabel: shortRecordLabel, gameFromKey: gameFromKey, sportName: sportName, pagedLinesNote: pagedLinesNote, funnelFilter: funnelFilter, funnelSports: funnelSports, rulesView: rulesView, leadStage: leadStage, leadRecord: leadRecord, leadLine: leadLine, leadTried: leadTried, leadNotes: leadNotes, leadsList: leadsList, leadFits: leadFits, leadWatch: leadWatch, leadLearned: leadLearned, alertsNotInRules: alertsNotInRules, funnelView: funnelView, funnelRow: funnelRow, alertCurrent: alertCurrent, alertLines: alertLines, alertRows: alertRows, parseBet: parseBet, openBets: openBets, matchBet: matchBet, betLines: betLines, betsVisible: betsVisible, formVisible: formVisible, keepBet: keepBet, shortName: shortName, splitClock: splitClock, LEAGUES: LEAGUES, deskRow: deskRow, deskRows: deskRows, notStarted: notStarted, blowoutWatch: blowoutWatch, knownGames: knownGames };
  if (typeof module !== "undefined" && module.exports) { module.exports = api; return; }
  window.SyndicateDesk = api;

  // ---- browser part ----
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }

  function enabled() {
    try {
      var w = deskWanted(location.search, localStorage.getItem("syDesk"), window.innerWidth);
      if (w.store === "1") localStorage.setItem("syDesk", "1");
      else if (w.store === "0") localStorage.setItem("syDesk", "0");
      return w.on;
    } catch (e) { return false; }
  }
  if (!enabled()) return;

  var S = { orgCard: {}, orgOn: true, leads: null, leadBox: null, nums: {}, flags: {}, last: {}, off: {}, cardAt: {}, bad: {}, userPicked: false, alertsOn: false, alerts: [], alertBox: null, bets: [], betRes: {}, betBox: null, rows: [], notStarted: [], sel: null, wrap: null, list: null, read: null, panel: null, loaded: false };

  function getJSON(url) { return fetch(url).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; }); }

  function betKey(b) { return b.selection + "|" + b.odds + "|" + b.stake; }
  function loadAlerts() {
    return getJSON("/api/ask/alerts").then(function (a) { S.alertsOn = !!(a && a.on === true); S.alerts = alertRows(a); paintAlerts(); paintFunnel(); });
  }
  function paintAlerts() {
    var box = S.alertBox;
    if (!box) return;
    if (S.read && S.read.parentNode === box && S.panel) S.panel.appendChild(S.read);   // keep the open read when the box repaints
    box.textContent = "";
    var alerts = alertsNotInRules(S.alerts, F.rv);
    var now = Date.now(), cur = [], old = [];
    alerts.forEach(function (a) {
      var row = null;
      S.rows.forEach(function (r) { if (r.league === a.league && r.id === a.id) row = r; });
      (alertCurrent(a, !!row, now) ? cur : old).push({ a: a, row: row });
    });
    var items = worthItems(cur.map(function (x) { return x.a; }), F.rv, S.rows, { nums: S.nums, flags: S.flags });
    S.worth = items; S.tooLow = {};
    (items.tooLow || []).forEach(function (x) { S.tooLow[x.league + ":" + x.id] = x.need; });
    if (!S.alertsOn && !items.length) { box.hidden = true; return; }     // alerts off and nothing flagged: nothing at all (a guest, or the feature off)
    box.hidden = false;
    box.appendChild(el("h2", "sy-desk__head", "Worth betting now" + (items.length ? " (" + items.length + ")" : "")));
    if (!items.length) {
      box.appendChild(el("div", "sy-desk__empty", "Nothing worth betting right now."));
      box.appendChild(el("div", "sy-desk__note", S.loaded ? "Checked " + S.rows.length + " live " + (S.rows.length === 1 ? "game" : "games") + ": no current alert, no live-rule bet to place and no game flagged as qualifying." : "Loading."));
    }
    var holder = box, extra = null;
    items.forEach(function (it, i) {
      if (i === 3) { extra = el("details", "sy-desk__more2"); extra.appendChild(el("summary", null, "See all " + items.length)); box.appendChild(extra); holder = extra; }
      var c = el("div", "sy-desk__alert"), wc = worthCard(it, S.nums), a = it.alert || null, row = it.row || null;
      var tl = el("div", "sy-desk__title", wc.title); if (wc.tag) tl.appendChild(el("span", "sy-desk__tag", wc.tag)); c.appendChild(tl);
      if (wc.bet) c.appendChild(el("div", "sy-desk__betsay", wc.bet));
      if (wc.take) c.appendChild(el("div", "sy-desk__line", wc.take));
      if (wc.record) c.appendChild(el("div", "sy-desk__line", "Our record: " + wc.record + (wc.paused ? " \u00b7 rule paused" : "")));
      var more = wc.more.slice();
      if (wc.paused) more.unshift("Paused: " + wc.paused + ".");
      if (a) { alertLines(a, now).forEach(function (t) { more.push(t); }); more.push(row ? "Now on the list: " + row.line : "That game is not on the live list now."); if (a.text) more.push("The server says: " + a.text); }
      if (more.length) { var d = el("details", "sy-desk__more2"); d.appendChild(el("summary", null, "Record, size and details")); more.forEach(function (t) { d.appendChild(el("div", "sy-desk__line", t)); }); c.appendChild(d); }
      var b = el("button", "sy-desk__go", "Open the read here"); b.type = "button";
      b.onclick = function () { var row2 = null; S.rows.forEach(function (r) { if (r.league === it.league && r.id === it.id) row2 = r; }); openGame(row2 || { league: it.league, id: it.id, title: "", shortTitle: "" }, null); };
      c.appendChild(b);
      holder.appendChild(c);
    });
    if (old.length) {
      var od = el("details", "sy-desk__more2"); od.appendChild(el("summary", null, "Earlier alerts, don't bet from these (" + old.length + ")"));
      old.forEach(function (x) { var c2 = el("div", "sy-desk__alert is-old"); c2.appendChild(el("div", "sy-desk__title", x.a.title)); alertLines(x.a, now).forEach(function (t) { c2.appendChild(el("div", "sy-desk__line", t)); }); od.appendChild(c2); });
      box.appendChild(od);
    }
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
    var hd = null;
    if (S.bets.length || S.canLog) { hd = el("div", "sy-desk__headrow"); hd.appendChild(el("h2", "sy-desk__head", "My live bets (" + S.bets.length + ")")); box.appendChild(hd); }
    if (S.canLog && window.SyPlaced) window.SyPlaced.mount(hd || box, "desk", { open: false });   // the "I placed a bet" button sits on the header line
    var holder = box;
    S.bets.forEach(function (b, i) {
      if (i === 3) { var more = el("details", "sy-desk__more2"); more.appendChild(el("summary", null, "See all " + S.bets.length + " bets")); box.appendChild(more); holder = more; }
      var row = b.keep ? null : matchBet(b, S.rows), c = el("div", "sy-desk__bet sy-desk__bet--slim");
      var top1 = el("div", "sy-desk__betrow");
      top1.appendChild(el("div", "sy-desk__betline", b.selection));      // line 1 is the bet; line 2 the money; the button sits under them
      c.appendChild(top1);
      c.appendChild(el("div", "sy-desk__line sy-desk__betmoney", "$" + b.stake + " at " + money(b.odds) + (b.book ? " \u00b7 " + bookName(b.book) : "")));
      var det = el("details", "sy-desk__more2");
      if (b.keep) {
        c.appendChild(el("div", "sy-desk__line", b.grading));
        det.appendChild(el("summary", null, "Mark it won or lost"));
        if (window.SyPlaced && b.id) det.appendChild(window.SyPlaced.resultButtons({ id: b.id, final_source: b.finalSource }, loadBets));
        c.appendChild(det);
      } else if (!row) {
        c.appendChild(el("div", "sy-desk__line" + (b.check ? " sy-desk__note--bad" : ""), b.check ? "Check this bet: we cannot find this game's start time in our schedules. Check your screen." : "Not live in our feed right now: check your screen."));
      } else {
        c.appendChild(el("div", "sy-desk__line", row.scoreText + " \u00b7 " + row.timeText + (row.ageText ? " \u00b7 " + row.ageText : "")));
        var res = S.betRes[betKey(b)], ls = betLines(res);
        det.appendChild(el("summary", null, "What it needs"));
        if (!ls.length) det.appendChild(el("div", "sy-desk__line", "No points or cash-out figure from our read right now."));
        ls.forEach(function (l) { var d = el("div", "sy-desk__line"); d.appendChild(el("strong", null, l.label + ": ")); d.appendChild(document.createTextNode(l.text)); det.appendChild(d); });
        c.appendChild(det);
      }
      holder.appendChild(c);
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
        return Promise.all([loadAlerts(), loadBets(), loadNumbers()]).then(function () {
          paintAlerts();      // the green cards use our numbers, which have just arrived
          paint();
          autoOpen();
        });
      });
    });
  }
  // Our number, the books' number and the gap for each live game that has a card (men's, women's, NBA), from the same /api/ask/card the read panel uses. At most 10 games, each
  // refreshed at most every 40 seconds. A game whose card has no headline simply shows no numbers.
  var NUM_LEAGUES = ["ncaamb", "ncaaw", "nbalive"];
  function loadNumbers() {
    var todo = [], now = Date.now();
    S.rows.forEach(function (r) {
      var key = r.league + ":" + r.id;
      if (NUM_LEAGUES.indexOf(r.league) < 0) return;
      if (S.cardAt[key] && now - S.cardAt[key] < 40000) return;
      S.cardAt[key] = now;
      todo.push(r);
    });
    // every live game gets its number, in batches of 6 so a busy night does not open dozens of requests at once
    var chain = Promise.resolve();
    for (var i = 0; i < todo.length; i += 6) (function (batch) {
      chain = chain.then(function () {
        return Promise.all(batch.map(function (r) {
          var key = r.league + ":" + r.id;
          return getJSON("/api/ask/card?league=" + r.league + "&id=" + encodeURIComponent(r.id)).then(function (c) {
            var nm = c && c.available ? rowNumbers(c) : null;
            if (nm) { S.nums[key] = nm; S.last[key] = { ours: nm.ours, at: Date.now() }; delete S.off[key]; }
            else { delete S.nums[key]; if (c && c.available) { var sg = c.segments && (c.segments.g || c.segments[Object.keys(c.segments)[0]]) || {}; S.off[key] = { reason: c.refusal || sg.refusal || (c.our_paused && c.our_paused.reason) || "", ageS: c.our_age_s != null ? c.our_age_s : null }; } }
            if (c && c.available && c.flag && c.flag.lines) S.flags[key] = { flag: c.flag, points: c.points }; else delete S.flags[key];
          });
        }));
      });
    })(todo.slice(i, i + 6));
    return chain;
  }
  // The read panel opens by itself on something real until the person picks a game: a bet worth making, else the live game with the biggest gap, else any live game, else the next to
  // start. It keeps what it opened while that game is still listed and works; if the game ends, is not found, or its card stays empty, it moves to the next one.
  function listed(key) {
    var hit = false;
    [S.rows, S.next || []].forEach(function (L) { L.forEach(function (r) { if (r.league + ":" + r.id === key) hit = true; }); });
    return hit;
  }
  function unfit(key) {
    var bad = false, n = S.nums[key];
    S.rows.forEach(function (r) { if (r.league + ":" + r.id === key && (r.lineBad || r.scoreStale)) bad = true; });
    return bad || !!(n && n.suspect);
  }
  function autoOpen() {
    if (S.userPicked || narrow()) return;
    var cands = openCandidates(S.worth || [], S.rows, S.nums, S.next || []).filter(function (x) { return !S.bad[x.league + ":" + x.id]; });
    if (!cands.length) return;
    var top = cands[0], cur = S.sel && listed(S.sel) && !S.bad[S.sel] && !(top.why !== "worth" && !S.userPicked && unfit(S.sel));     // an open game that turned out doubtful gives way
    if (cur && !(top.why === "worth" && top.league + ":" + top.id !== S.sel && S.autoWhy !== "worth")) return;     // keep what is open, unless a bet worth making just appeared
    S.autoWhy = top.why;
    openGame(top, null, true);
    [2500, 6000].forEach(function (ms) {
      setTimeout(function () {
        if (S.userPicked || S.sel !== top.league + ":" + top.id) return;
        var blank = !String(S.read.textContent || "").replace(/\s+/g, "").length;
        if (blank || S.read.querySelector(".cp-empty")) { S.bad[S.sel] = 1; S.sel = null; autoOpen(); }
      }, ms);
    });
  }

  function narrow() { return !S.wrap || S.wrap.getBoundingClientRect().width < WIDE_PX; }

  // Open a game's read in ask.js's own card. Uses the hook when it exists, else the existing buttons.
  function openGame(row, rowEl, auto) {
    if (!auto) S.userPicked = true;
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

  // The opened read says the same thing in three paragraphs. For a game that is a bet, lead with the bet, the lowest line to take and the record; in every flag box keep the first line and the
  // record line, and fold the rest under "Details". Ask's own card stays as it is: this only regroups what it drew, and does it again whenever the card repaints.
  function tidyRead() {
    if (!S.read || !S.read.querySelectorAll) return;
    [].forEach.call(S.read.querySelectorAll(".cp-flag"), function (f) {
      if (f.getAttribute("data-tidy")) return;
      f.setAttribute("data-tidy", "1");
      var ps = [].slice.call(f.querySelectorAll("p"));
      if (ps.length < 3) return;
      var keep = [ps[0]], rec = null;
      ps.forEach(function (p) { if (!rec && /\b(won|hit) \d+ of \d+/.test(p.textContent)) rec = p; });
      if (rec && keep.indexOf(rec) < 0) keep.push(rec);
      var rest = ps.filter(function (p) { return keep.indexOf(p) < 0; });
      if (rec) {      // "Our record at Fanatics: 86 of 145 won, +11.5%, not proven." The method words stay, under Details
        var rm = /the (?:under|over) won (\d+) of (\d+) games, ([+-]?[\d.]+)% return/.exec(rec.textContent), sm2 = /Status: ([^.]+)\./.exec(rec.textContent), bk = /^At ([^,]+),/.exec(rec.textContent);
        if (rm) {
          var np = el("p", null, "Our record at " + (bk ? bk[1] : "this book") + ": " + rm[1] + " of " + rm[2] + " won, " + (Number(rm[3]) > 0 ? "+" : "") + rm[3] + "%" + (sm2 ? ", " + sm2[1].toLowerCase() + "." : "."));
          f.insertBefore(np, rec); keep.splice(keep.indexOf(rec), 1, np); rest.push(rec);
        }
      }
      var it = null; (S.worth || []).forEach(function (w) { if (S.sel === w.league + ":" + w.id) it = w; });
      if (it && f.firstChild) {
        var wc = worthCard(it, S.nums), sm = el("div", "sy-desk__betsum");
        sm.appendChild(el("b", null, wc.bet));
        if (wc.take) sm.appendChild(el("div", null, wc.take));
        f.insertBefore(sm, f.firstChild.nextSibling);
      }
      var det = el("details", "sy-desk__fold2"); det.appendChild(el("summary", null, "Details"));
      rest.forEach(function (p) { det.appendChild(p); });
      f.appendChild(det);
    });
  }

  // ---- the opened read, painted (display only). Ask's own card keeps drawing itself; this adds the blocks above it, leaves Ask's bet form, Total/Spread switch and game tabs in place under them,
  // and folds every other element Ask drew into "More: the full read", so no sentence is lost.
  function tb(rows, head, cls) {
    var t = el("table", "sy-desk__tbl" + (cls ? " " + cls : "")), th = el("thead"), tr = el("tr");
    head.forEach(function (h) { tr.appendChild(el("th", null, h)); }); th.appendChild(tr); t.appendChild(th);
    var bd = el("tbody");
    rows.forEach(function (r) { var x = el("tr"); r.forEach(function (c, i) { x.appendChild(el(i ? "td" : "th", null, c == null || c === "" ? "\u2013" : String(c))); }); bd.appendChild(x); });
    t.appendChild(bd); return t;
  }
  function block(title, cls) { var d = el("section", "sy-desk__blk" + (cls ? " " + cls : "")); if (title) d.appendChild(el("h3", "sy-desk__blkh", title)); return d; }
  function paintBlocks(B) {
    var o = el("div", "sy-desk__orgtop"), body = el("div", "sy-desk__org");
    var h = B.header;
    if (h) {
      var hd = el("div", "sy-desk__oh"), t1 = el("div", "sy-desk__oteams");
      t1.appendChild(el("span", null, h.away + (h.awayPts != null ? " " + h.awayPts : ""))); t1.appendChild(el("span", "sy-desk__oat", "@")); t1.appendChild(el("span", null, h.home + (h.homePts != null ? " " + h.homePts : "")));
      hd.appendChild(t1); hd.appendChild(el("div", "sy-desk__oclock", h.clock + (h.final ? " \u00b7 final" : ""))); o.appendChild(hd);
    }
    o.appendChild(el("div", "sy-desk__oglink"));      // left empty on purpose: the game page thread fills it with a "Full game page" link; it takes no space while empty
    if (B.header && B.header.clock && !B.header.final) o.appendChild(el("div", "sy-desk__fine sy-desk__tvnote", "Our feed can run behind the TV: check your screen before you bet."));
    if (B.call) {
      var c = el("div", "sy-desk__ocall sy-desk__ocall--" + B.call.kind); c.appendChild(el("div", "sy-desk__ocalltxt", B.call.text));
      if (B.call.facts.length) { var dl = el("dl", "sy-desk__facts"); B.call.facts.forEach(function (f) { dl.appendChild(el("dt", null, f[0])); dl.appendChild(el("dd", null, f[1])); }); c.appendChild(dl); }
      o.appendChild(c);
    }
    var top = o; o = body;
    if (B.numbers) {
      var brd = B.kind === "board", nb = block("Numbers"), noOurs = !brd && !B.numbers.some(function (r) { return r.ours; });
      if (brd) {      // stacked, so nothing runs off a phone: the market, Fanatics on one line, the best at other books on the next
        B.numbers.forEach(function (r) {
          var m = el("div", "sy-desk__mkt"); m.appendChild(el("div", "sy-desk__mktn", r.market));
          var f = el("div", "sy-desk__mktl"); f.appendChild(el("span", "sy-desk__mktk", "Fanatics")); f.appendChild(el("b", null, r.fanatics)); m.appendChild(f); if (r.sub) m.appendChild(el("div", "sy-desk__mktsub", r.sub));
          if (r.other) { var e2 = el("div", "sy-desk__mktl"); e2.appendChild(el("span", "sy-desk__mktk", "Elsewhere")); e2.appendChild(el("span", null, r.other)); m.appendChild(e2); }
          nb.appendChild(m);
        });
        if (B.range) nb.appendChild(el("div", "sy-desk__fine", B.range));
        o.appendChild(nb);
      }
      var hasOurs = B.numbers.some(function (r) { return r.ours; }), nt = brd ? el("div") : hasOurs ? tb(B.numbers.map(function (r) { return [r.market, r.fanatics, r.ours, r.gap]; }), ["", "Fanatics", "Ours", "Gap"], "sy-desk__tbl--nw") : tb(B.numbers.map(function (r) { return [r.market, r.fanatics]; }), ["", "Fanatics"]);
      if (!brd) {
        [].forEach.call(nt.querySelectorAll("tbody tr"), function (tr, i) { var sub = B.numbers[i].sub; if (sub) { var cell = tr.children[1]; cell.appendChild(el("div", "sy-desk__sub", sub)); } });
        nb.appendChild(nt);
        if (noOurs) nb.appendChild(el("div", "sy-desk__fine", "No live number on this card."));
        if (B.range) nb.appendChild(el("div", "sy-desk__fine", B.range));
        o.appendChild(nb);
      }
    }
    if ((B.kind === "board" || B.kind === "pregame") && (B.our.length || B.record)) {
      var ob = block("Our number and record");
      if (B.ourRows && B.ourRows.length) { var od = el("dl", "sy-desk__facts"); B.ourRows.forEach(function (f) { od.appendChild(el("dt", null, f[0])); od.appendChild(el("dd", null, f[1])); }); ob.appendChild(od); if (!/^\s*$/.test(B.record) && !B.ourRows.some(function (f) { return /Our record/.test(f[0]); })) ob.appendChild(el("div", "sy-desk__fine", B.record)); }
      else { B.our.forEach(function (t) { ob.appendChild(el("div", null, t)); });
      if (B.recordRows) { ob.appendChild(tb(B.recordRows, ["Our record at Fanatics", ""])); if (B.recordNote) ob.appendChild(el("div", "sy-desk__fine", B.recordNote)); }
      else if (B.record) ob.appendChild(el("div", "sy-desk__fine", B.record)); }
      o.appendChild(ob);
    }
    if (B.best) { var bb = block("Best lines"); bb.appendChild(tb(B.best, B.kind === "board" ? ["", "Book", "Price"] : ["", "Line", "Price"])); o.appendChild(bb); }
    if (B.why.length) { var wb = block("Why"), ul = el("ul", "sy-desk__why"); B.why.forEach(function (w) { ul.appendChild(el("li", null, w)); }); wb.appendChild(ul); o.appendChild(wb); }
    if (B.yourBets.length) {
      var yb = block("Your bet on this game");
      B.yourBets.forEach(function (y) { var d = el("div", "sy-desk__ybet"); d.appendChild(el("b", null, y.text)); d.appendChild(el("div", null, y.money)); if (y.status) d.appendChild(el("div", null, y.status)); (y.needs || []).forEach(function (n) { var q = el("div", "sy-desk__fine"); q.appendChild(el("strong", null, n.label + ": ")); q.appendChild(document.createTextNode(n.text)); d.appendChild(q); }); yb.appendChild(d); });
      o.appendChild(yb);
    }
    var grid = el("div", "sy-desk__oblks");
    if (B.pace) {
      var pb = block(B.pace.title || "Pace, points a minute"), mx = Math.max.apply(null, B.pace.bars.map(function (b) { return b[1]; })) || 1;
      B.pace.bars.forEach(function (b) { var r = el("div", "sy-desk__bar"); r.appendChild(el("span", "sy-desk__barl", b[0])); var tr = el("span", "sy-desk__bart"), f = el("span", "sy-desk__barf"); f.style.width = Math.max(4, Math.round(b[1] / mx * 100)) + "%"; tr.appendChild(f); r.appendChild(tr); r.appendChild(el("span", "sy-desk__barv", String(b[1]))); pb.appendChild(r); });
      if (B.pace.sentence) pb.appendChild(el("div", "sy-desk__pacesay", B.pace.sentence));
      grid.appendChild(pb);
    }
    var gridB = el("div", "sy-desk__oblks");
    if (B.soFar) {
      var sb = block("This game so far");
      sb.appendChild(tb(B.soFar.rows, [""].concat(B.soFar.names)));
      if (B.soFar.note) sb.appendChild(el("div", "sy-desk__fine", B.soFar.note));
      grid.appendChild(sb);      // what is happening now comes right under the pace
    }
    if (B.matchup) {
      var mb = block("The two teams, season"), x = B.matchup.teams[0], y2 = B.matchup.teams[1];
      mb.appendChild(tb([["Games", x.n, y2.n], ["Possessions a game", x.poss, y2.poss], ["Scores per 100", x.off, y2.off], ["Allows per 100", x.def, y2.def], ["Effective shooting", x.efg + "% (opp " + x.oefg + "%)", y2.efg + "% (opp " + y2.oefg + "%)"], ["Threes: share, made", x.threeShare + "%, " + x.threePct + "%", y2.threeShare + "%, " + y2.threePct + "%"], ["Turnover rate", x.tov + "%", y2.tov + "%"]], ["", headName(x.name), headName(y2.name)]));
      gridB.appendChild(mb);
    }
    var tr = B.trend && !B.trend.off ? B.trend : null;
    if (B.trend && B.trend.off) { var ofb = block("Trends"); ofb.appendChild(el("div", "sy-desk__fine", B.trend.off)); grid.appendChild(ofb); }
    if (tr) {
      if (tr.table) { var tb1 = block("Trends"); tb1.appendChild(tb(tr.table.rows, tr.table.head)); tr.fine.forEach(function (t) { tb1.appendChild(el("div", "sy-desk__fine", t)); }); grid.appendChild(tb1); }
      if (tr.last5) {
        var l5 = block("Last five");
        tr.last5.forEach(function (t) {
          l5.appendChild(el("div", "sy-desk__l5h", t.name));
          if (t.noLine) l5.appendChild(tb(t.games.map(function (g) { return [g.opp, g.score]; }), ["", "Score"], "sy-desk__tbl--l5"));      // no closing line in these games: no Spread and Total columns of dashes
          else l5.appendChild(tb(t.games.map(function (g) { return [g.opp, g.score, g.spread, g.total]; }), ["", "Score", tr.spreadWord || "Spread", "Total"], "sy-desk__tbl--l5"));
          var sr = t.games.filter(function (g) { return g.src; })[0]; if (sr) l5.appendChild(el("div", "sy-desk__fine", "Lines from " + sr.src + "."));
        });
        grid.appendChild(l5);
      }
      if (tr.h2h) { var hb = block("Head to head"); tr.h2h.forEach(function (r) { var d = el("div"); d.appendChild(el("b", null, r.label + ": ")); d.appendChild(document.createTextNode(r.text)); hb.appendChild(d); r.games.forEach(function (g) { hb.appendChild(el("div", "sy-desk__fine", g)); }); }); grid.appendChild(hb); }
      if (tr.rest) { var rb2 = block("Rest"); tr.rest.forEach(function (r) { var d = el("div"); d.appendChild(el("b", null, r[0] + ": ")); d.appendChild(document.createTextNode(r[1])); rb2.appendChild(d); }); grid.appendChild(rb2); }
      if (tr.moves) { var mb2 = block("Line movement"); mb2.appendChild(tb(tr.moves.rows, ["", "Opened", "Now", "Moved"], "sy-desk__tbl--nw")); mb2.appendChild(el("div", "sy-desk__fine", "From " + (tr.moves.who === "Fanatics" ? "Fanatics'" : tr.moves.who + "'s") + " line.")); grid.appendChild(mb2); }
    }
    if (B.trends && !tr) {
      var rb = block("Trends"), q = B.trends.teams;
      rb.appendChild(tb([["Their games average (combined)", q[0].comb, q[1].comb], ["Sample", q[0].n + " games", q[1].n + " games"]], ["", headName(q[0].name), headName(q[1].name)]));
      if (B.gaps.length) rb.appendChild(el("div", "sy-desk__fine", "Not in our data yet: " + B.gaps.join(", ") + "."));
      grid.appendChild(rb);
    }
    if (grid.children.length) o.appendChild(grid);
    if (B.injuries.length) { var ib = block("Who is out"), il = el("ul", "sy-desk__why"); B.injuries.forEach(function (i) { il.appendChild(el("li", null, i.name + (i.status ? ": " + i.status : "") + (i.source ? " (" + i.source + ")" : ""))); }); ib.appendChild(il); o.appendChild(ib); }
    if (gridB.children.length) o.appendChild(gridB);
    if (B.notes && B.notes.length) { var nt2 = block("Also in this read"); B.notes.forEach(function (t) { nt2.appendChild(el("div", "sy-desk__note", t)); }); o.appendChild(nt2); }
    if ((B.kind === "board" || B.kind === "pregame") && B.gaps.length) { var gb = block("Not in our data yet"); gb.appendChild(el("div", "sy-desk__fine", B.gaps.join("; ") + ".")); o.appendChild(gb); }
    return { top: top, body: o };
  }
  function cardDoc(key, row) {
    var e = S.orgCard[key], now = Date.now();
    if (e && e.doc && now - e.at < 20000) return e.doc;
    if (!e || !e.busy) {
      S.orgCard[key] = { at: e ? e.at : 0, doc: e ? e.doc : null, busy: true };
      getJSON("/api/ask/card?league=" + encodeURIComponent(row.league) + "&id=" + encodeURIComponent(row.id)).then(function (d) { S.orgCard[key] = { at: Date.now(), doc: d && d.available ? d : null, busy: false }; try { orgRead(); } catch (e) { if (window.console) console.error("desk read blocks", e); } }, function () { S.orgCard[key] = { at: Date.now(), doc: null, busy: false }; });
    }
    return e && e.doc;
  }
  function orgBoard() {      // pregame/board sports: Ask holds the card, and hands it over through SyndicateAsk.current()
    var cp = S.read, A = window.SyndicateAsk, cur = A && A.current ? A.current() : null;
    if (!cp || !cp.querySelector || !cur || !cur.card || !cur.card.available || cp.querySelector(".cp-fan") || !cur.id) return;
    var isPre = !cur.card.game && cur.card.our_number && cur.card.away;
    if (!isPre && (!cur.card.game || cur.card.game.status === "in")) return;
    var B = isPre ? pregameBlocks(cur.card) : boardBlocks(cur.card), sig = "b:" + JSON.stringify(B), org = cp.querySelector(".sy-desk__org"), orgTop = cp.querySelector(".sy-desk__orgtop");
    if (org && org.getAttribute("data-sig") === sig) return;
    var pt = paintBlocks(B), fresh = pt.body; fresh.setAttribute("data-sig", sig);
    if (org) { cp.replaceChild(fresh, org); if (orgTop) cp.replaceChild(pt.top, orgTop); return; }
    var keepCls = ["cp-tabs", "cp-back"], more = el("details", "sy-desk__moreall"), moving = [];
    more.appendChild(el("summary", null, "More: every book and the full read"));
    [].forEach.call(cp.children, function (ch) { var cl = " " + (ch.className || "") + " "; if (!keepCls.some(function (k) { return cl.indexOf(" " + k + " ") >= 0; })) moving.push(ch); });
    moving.forEach(function (ch) { more.appendChild(ch); });
    cp.classList.add("sy-desk__orged"); cp.insertBefore(pt.top, cp.firstChild); cp.appendChild(fresh); cp.appendChild(more);
  }
  function orgRead() {
    if (S.read && S.read.querySelector && !S.read.querySelector(".cp-fan")) { orgBoard(); return; }
    if (!S.read || !S.read.querySelector || !S.orgOn) return;
    var cp = /(^| )cp( |$)/.test(S.read.className || "") ? S.read : S.read.querySelector(".cp");
    if (!cp || !cp.querySelector(".cp-fan")) return;      // the Spread view and the no-card states stay as Ask draws them
    var A = window.SyndicateAsk, cur = A && A.current ? A.current() : null, LIVE = ["ncaamb", "ncaaw", "nbalive", "nhllive", "ncaaflive"], doc = null, key = S.sel;
    if (cur && cur.card && cur.card.available && cur.card.segments && LIVE.indexOf(cur.league) >= 0 && cur.id) { doc = cur.card; key = cur.league + ":" + cur.id; }      // the card Ask already drew: every live sport, and the two can never differ
    else {
      var row = null; [S.rows, S.next || []].forEach(function (L) { L.forEach(function (r) { if (!row && r.league + ":" + r.id === S.sel) row = r; }); });
      if (!row || HOOK_LEAGUES.indexOf(row.league) < 0) return;
      doc = cardDoc(S.sel, row); if (!doc) return;
    }
    var it = null; (S.worth || []).forEach(function (w) { if (key === w.league + ":" + w.id) it = w; });
    var yours = [];
    (S.bets || []).forEach(function (b) {
      var r = b.keep ? null : matchBet(b, S.rows); if (!r || r.league + ":" + r.id !== key) return;
      var res = S.betRes[betKey(b)];
      yours.push({ text: b.selection, money: "$" + b.stake + " at " + money(b.odds) + (b.book ? " \u00b7 " + bookName(b.book) : ""), status: r.scoreText + " \u00b7 " + r.timeText, needs: betLines(res) });
    });
    var B = readBlocks(doc, { bet: it ? worthCard(it, S.nums) : null, yourBets: yours }), sig = JSON.stringify(B);
    var org = cp.querySelector(".sy-desk__org"), orgTop = cp.querySelector(".sy-desk__orgtop");
    if (org && org.getAttribute("data-sig") === sig) return;
    var pt = paintBlocks(B), fresh = pt.body; fresh.setAttribute("data-sig", sig);
    if (org) { cp.replaceChild(fresh, org); if (orgTop) cp.replaceChild(pt.top, orgTop); return; }
    var keepCls = ["cp-placed", "cp-mkt", "cp-tabs", "cp-back"], more = el("details", "sy-desk__moreall"), moving = [];
    more.appendChild(el("summary", null, "More: the full read, books and bet form"));
    [].forEach.call(cp.children, function (ch) { var cl = " " + (ch.className || "") + " "; if (!keepCls.some(function (k) { return cl.indexOf(" " + k + " ") >= 0; })) moving.push(ch); });
    moving.forEach(function (ch) { more.appendChild(ch); });
    cp.classList.add("sy-desk__orged"); cp.insertBefore(pt.top, cp.firstChild);      // teams, score, clock and the call first; the bet form and the Total/Spread switch come right under them
    var anchor = null; [].forEach.call(cp.children, function (ch) { if (/(^| )(cp-placed|cp-mkt|cp-tabs)( |$)/.test(ch.className || "")) anchor = ch; });
    cp.insertBefore(fresh, anchor ? anchor.nextSibling : null); cp.appendChild(more);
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

  // Phone, nothing open: the page shows the desk only. Ask's own game list comes back when someone taps a sport tab or opens a read.
  function paintIdle() { if (S.wrap && S.wrap.classList && S.wrap.classList.toggle) S.wrap.classList.toggle("sy-desk--idle", narrow() && !S.sel && !S.tabTap); }
  function paint(openedRow) {
    var list = S.list;
    if (!list) return;
    paintIdle();
    // lift the read out of the list while it repaints, then put it back under the selected row
    var nlist = S.nextBox || list;
    if (S.read.parentNode === list) list.removeChild(S.read);
    if (nlist !== list && S.read.parentNode === nlist) nlist.removeChild(S.read);
    list.textContent = ""; if (nlist !== list) { nlist.textContent = ""; nlist.hidden = true; }
    list.appendChild(el("h2", "sy-desk__head", "Live now" + (S.loaded ? " (" + S.rows.length + ")" : "")));
    if (S.loaded && S.rows.length) {
    }
    if (S.loaded && !S.rows.length) list.appendChild(el("div", "sy-desk__empty", "No game is live right now in any sport we read."));
    var selEl = null;
    function isWorth(r) { return (S.worth || []).some(function (w) { return w.league === r.league && String(w.id) === String(r.id); }); }      // a game in the green card is not repeated below it
    function liveLine(r, withScore) {
      var r1 = el("span", "sy-desk__r1");
      if (withScore && r.hasScore) r1.appendChild(teamsLine(r, true)); else r1.appendChild(teamsLine(r, false));
      if (withScore) r1.appendChild(el("span", "sy-desk__clock", r.timeText + (r.run ? " \u00b7 " + r.run : "")));
      return r1;
    }
    var prom = [], fold = [], old = [];
    S.rows.forEach(function (r) {
      var key = r.league + ":" + r.id;
      if (isWorth(r)) return;
      var hasVerdict = !!(r.flagTitle || r.flagState), fit = leadFits(S.leads, r.league, r.id, hasVerdict)[0];
      var c = rowCall(r, { tooLow: S.tooLow && S.tooLow[key], inWorth: false, lead: fit ? leadLine(fit.lead) : "" });
      var item = { r: r, key: key, c: c, lead: fit ? fit.lead : null };
      (c.kind === "old" ? old : c.kind === "nothing" ? fold : prom).push(item);
    });
    prom.sort(function (a, b) { return KIND_RANK[a.c.kind] - KIND_RANK[b.c.kind] || leagueIndex(a.r.league) - leagueIndex(b.r.league); });
    function openRow(it, btn) { btn.onclick = function () { openGame(it.r, btn); }; if (S.sel === it.key) selEl = btn; }
    var lastLeague = null;
    prom.forEach(function (it) {
      if (it.r.league !== lastLeague) { list.appendChild(el("div", "sy-desk__grp", it.r.sport)); lastLeague = it.r.league; }
      var on = S.sel === it.key, b = el("button", "sy-desk__row sy-desk__row--live" + (on ? " is-on" : ""));
      b.type = "button"; b.setAttribute("aria-pressed", on ? "true" : "false");
      b.appendChild(liveLine(it.r, true));
      b.appendChild(el("span", "sy-desk__call sy-desk__call--" + (it.c.kind === "lead" ? "lead sy-desk__lead--" + leadStage(it.lead) : it.c.kind), it.c.call));
      openRow(it, b); list.appendChild(b);
    });
    function compact(items, summary, oldGroup) {
      if (!items.length) return;
      var det = el("details", "sy-desk__more2 sy-desk__fold"); det.appendChild(el("summary", null, summary));
      items.forEach(function (it) {
        var on = S.sel === it.key, b = el("button", "sy-desk__row sy-desk__row--mini" + (on ? " is-on" : "")); b.type = "button"; b.setAttribute("aria-pressed", on ? "true" : "false");
        b.appendChild(el("span", "sy-desk__sport--inline", it.r.sport));
        b.appendChild(liveLine(it.r, !oldGroup));
        if (oldGroup) b.appendChild(el("span", "sy-desk__call sy-desk__call--old", "score is old"));
        else { var nm = S.nums[it.key]; if (nm && !nm.suspect) b.appendChild(el("span", "sy-desk__call sy-desk__call--nothing", numbersText(nm))); }
        openRow(it, b); det.appendChild(b);
      });
      list.appendChild(det);
    }
    compact(fold, fold.length + " more live game" + (fold.length === 1 ? "" : "s") + ": nothing to act on", false);
    compact(old, old.length + " game" + (old.length === 1 ? "" : "s") + " with an old score (not counted as live)", true);
    if (S.loaded && S.rows.length && !S.rows.some(function (r) { return r.ageS == null || r.ageS <= SCORE_GONE_S; })) list.appendChild(el("div", "sy-desk__note", "No live score is fresh right now: check your screen."));
    if (S.loaded && (S.rows.some(function (r) { return r.league === "ncaaw"; }) || (S.next || []).some(function (r) { return r.league === "ncaaw"; })))
      list.appendChild(el("div", "sy-desk__note", "Women's college: our feed has no Fanatics lines, so the line shown is another book's."));
    if (S.loaded && S.rows.length) list.appendChild(el("div", "sy-desk__fine sy-desk__tvnote", "Our feed can run behind the TV: check your screen before you bet."));
    var nx = S.next || [];
    if (S.loaded && nx.length) {
      nlist.hidden = false;
      nlist.appendChild(el("h2", "sy-desk__head", "Next to start today"));
      var nholder = nlist;
      nx.forEach(function (r, i) {
        if (i === 4) { var nmore = el("details", "sy-desk__more2"); nmore.appendChild(el("summary", null, "See all " + nx.length + " next games")); nlist.appendChild(nmore); nholder = nmore; }
        var key = r.league + ":" + r.id, on = S.sel === key;
        var b = el("button", "sy-desk__row sy-desk__row--next sy-desk__row--one" + (on ? " is-on" : "")); b.type = "button"; b.setAttribute("aria-pressed", on ? "true" : "false");
        b.appendChild(el("span", "sy-desk__oneline", nextLine(r)));      // "1:00 PM PIT @ OTT, total 6.5": one line; the read has the rest
        fitChips(b, r);
        b.onclick = function () { openGame(r, b); };
        nholder.appendChild(b);
        if (on) selEl = b;
      });
    }
    if (S.notStarted.length) { nlist.hidden = false; nlist.appendChild(el("div", "sy-desk__more", "All of today's games not started: " + S.notStarted.join(" \u00b7 ") + ". Every game is under the sport tabs.")); }
    var oldAges = (S.boardAges || []).filter(function (x) { return x.old; });
    if (oldAges.length) {      // one short line; which sports, and how old, is a tap away
      var sd = el("details", "sy-desk__more sy-desk__note--bad");
      sd.appendChild(el("summary", null, "Prices are old right now: check your screen"));
      sd.appendChild(el("div", null, staleLine(oldAges)));
      list.appendChild(sd);
    }
    if (S.sel) placeRead(narrow() ? (selEl || openedRow) : null);
    paintLearning();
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
    if (!F.view) { box.hidden = true; if (F.wrapper) F.wrapper.hidden = true; return; }
    box.hidden = false; if (F.wrapper) F.wrapper.hidden = false;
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


  // ---- LEADS: what the sport threads are testing, read from ONE small file (`scenario/leads.json`, schema lead_cards_v1, served at /api/ask/leads). Display only.
  // A lead is a BET we are testing ("Trailing team +1.5, late one-goal game"); an idea with no bet (a model fix) is listed apart and never dressed as a play.
  // Stages come from the funnel's own set: place (a bet), opportunity (worth a look), watch (on paper), dropped. Only "place" ever looks like a bet; no record shows "not tested yet".
  // On a GAME a lead shows only while its situation is happening (`fits[].state === "now"`), as ONE short line, and never on a game that already carries a verdict (a flag or a bet).
  function leadStage(l) { var k = String((l && l.stage) || "").toLowerCase(); return LEAD_STAGES[k] ? k : "watch"; }   // anything the file says that we do not know is the quietest stage, never a bet
  function leadRecord(l, short) {
    var r = l && l.record;
    if (r && short && r.short) return String(r.short);      // the short form for a game line: "39 of 51 won"
    if (r && r.text) return String(r.text);      // the worker may say it in plain words (a rate, a difference); the page never rewrites it
    if (!r || r.games == null || r.hits == null || !(r.games > 0)) return "not tested yet";
    var t = r.hits + " of " + r.games + (short ? " won" : " so far");
    if (!short && r.return_pct != null) t += ", " + (r.return_pct > 0 ? "+" : "") + Number(r.return_pct).toFixed(1) + "% return";
    return t;
  }
  // "Trailing team +1.5: on paper, 39 of 51 won."
  function leadLine(l) {
    var st = leadStage(l);
    return (l.bet || l.title) + ": " + LEAD_SHORT[st] + ", " + leadRecord(l, true) + ".";
  }
  // How hard we looked and what the record stands on, when the file knows: "Found among about 520 ideas tried. Record uses 2021-24 bought prices."
  function leadTried(l) {
    var bits = [];
    if (l && l.tried) bits.push("Found among " + (l.tried_about ? "about " : "") + l.tried + " ideas tried");
    if (l && l.old_prices) bits.push(String(l.old_prices));
    return bits.length ? bits.join(". ") + "." : "";
  }
  function leadsList(doc) {      // bets only: a lead with no `bet` is a model note, listed by leadNotes
    var ls = doc && doc.schema === "lead_cards_v1" && Array.isArray(doc.leads) ? doc.leads.filter(function (l) { return l && l.id && l.title && l.bet; }) : [];
    return ls.slice().sort(function (a, b) { return LEAD_ORDER[leadStage(a)] - LEAD_ORDER[leadStage(b)]; });
  }
  function leadNotes(doc) {
    return doc && doc.schema === "lead_cards_v1" && Array.isArray(doc.leads) ? doc.leads.filter(function (l) { return l && l.id && l.title && !l.bet; }) : [];
  }
  // The leads that apply to THIS game right now: none when the game has a verdict of its own, none before the situation is happening, at most one line.
  function leadFits(doc, league, id, hasVerdict) {
    if (hasVerdict || !doc || doc.schema !== "lead_cards_v1") return [];
    var byId = {}; leadsList(doc).forEach(function (l) { byId[l.id] = l; });
    var out = [];
    (doc.fits || []).forEach(function (f) {
      if (f && f.league === league && String(f.game_id) === String(id) && f.state === "now" && byId[f.lead] && leadStage(byId[f.lead]) !== "dropped") out.push({ lead: byId[f.lead], why: f.why || "" });
    });
    return out.sort(function (a, b) { return LEAD_ORDER[leadStage(a.lead)] - LEAD_ORDER[leadStage(b.lead)]; });
  }
  // Today's games that could fit an idea we are testing, grouped under the idea, each game one row: the time in CT (it is in the fit's own words) and who plays. Games already started are left out. Never a bet.
  function fitClock(ms) { try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "numeric", minute: "2-digit" }).format(new Date(ms)); } catch (e) { return ""; } }
  function fitGame(f) {      // a fit's own fields first (favorite, other, line, start_utc); else the sentence; else the sentence as it is (a row is never dropped because it could not be read)
    var why = String(f && f.why || ""), ms = f && f.start_utc ? Date.parse(f.start_utc) : NaN;
    if (f && f.favorite && f.other && !isNaN(ms)) return { text: f.favorite + (f.line != null && f.line !== "" ? " " + (num(f.line) != null ? signed(num(f.line)) : f.line) : "") + " v " + f.other + (f.favorite_side === "away" ? " (away)" : ""), ms: ms, minutes: null, time: fitClock(ms) };
    var t = why, m = /^(.*?) \((home|away)\) is the favou?rite(?: at (-?[\d.]+))? over (.*?), (\d{1,2}):(\d\d) ([AP])M CT/.exec(t), g = "", h, mi, ap;
    if (m) { g = m[1] + (m[3] ? " " + m[3] : "") + " v " + m[4] + (m[2] === "away" ? " (away)" : ""); h = +m[5]; mi = +m[6]; ap = m[7]; }
    else if ((m = /^(.*?) favou?red by ([\d.]+) over (.*?), (\d{1,2}):(\d\d) ([AP])M CT/.exec(t))) { g = m[1] + " -" + m[2] + " v " + m[3]; h = +m[4]; mi = +m[5]; ap = m[6]; }
    else { m = /^(.*?), (\d{1,2}):(\d\d) ([AP])M CT/.exec(t); if (!m) return { text: why, ms: NaN, minutes: null, time: "" }; g = m[1]; h = +m[2]; mi = +m[3]; ap = m[4]; }
    h = h % 12 + (ap === "P" ? 12 : 0);
    return { text: g, ms: NaN, minutes: h * 60 + mi, time: (h % 12 || 12) + ":" + (mi < 10 ? "0" : "") + mi + " " + (ap === "P" ? "PM" : "AM") };
  }
  function ctMinutes(ms) {
    try { var p = new Intl.DateTimeFormat("en-US", { timeZone: "America/Chicago", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(ms)), h = 0, m = 0; p.forEach(function (x) { if (x.type === "hour") h = +x.value; if (x.type === "minute") m = +x.value; }); return h * 60 + m; } catch (e) { return 0; }
  }
  function leadWatch(doc, nowMs) {
    if (!doc || doc.schema !== "lead_cards_v1") return [];
    var byId = {}; leadsList(doc).forEach(function (l) { byId[l.id] = l; });
    var now = ctMinutes(nowMs == null ? Date.now() : nowMs), ideas = {}, order = [];
    (doc.fits || []).forEach(function (f) {
      var l = f && byId[f.idea || f.lead]; if (!l || leadStage(l) === "dropped" || !(f.why || f.favorite)) return;
      var g = fitGame(f); if (!isNaN(g.ms) ? g.ms <= (nowMs == null ? Date.now() : nowMs) : (g.minutes != null && g.minutes <= now)) return;      // started or over (only a row whose start we can read is ever dropped)
      var k = l.id, it = ideas[k];
      if (!it) { it = ideas[k] = { title: l.title || l.bet || "", reason: (/^[\s\S]*?[.!?](?=\s|$)/.exec(String(l.plain || "")) || [""])[0], games: [], seen: {}, first: 9999 }; order.push(k); }
      var key = f.league + ":" + f.game_id; if (it.seen[key]) return; it.seen[key] = 1; it.games.push(g); var gm = g.minutes != null ? g.minutes : !isNaN(g.ms) ? ctMinutes(g.ms) : 9999; g.sort = gm; if (gm < it.first) it.first = gm;
    });
    return order.map(function (k) { var it = ideas[k]; it.games.sort(function (a, b) { return a.sort - b.sort; }); return it; }).sort(function (a, b) { return a.first - b.first; });
  }
  function leadLearned(doc) {
    var ls = leadsList(doc), n = { place: 0, opportunity: 0, watch: 0, dropped: 0 }, dropped = [];
    ls.forEach(function (l) { if (leadStage(l) === "dropped") dropped.push(l); else n[leadStage(l)]++; });
    var total = doc && doc.dropped_count != null ? Number(doc.dropped_count) : dropped.length;
    return { list: ls.filter(function (l) { return leadStage(l) !== "dropped"; }), counts: n, dropped: dropped, droppedCount: total, notes: leadNotes(doc) };
  }

  function fitChips(b, r) {
    var hasVerdict = !!(r.flagTitle || r.flagState);
    leadFits(S.leads, r.league, r.id, hasVerdict).slice(0, 1).forEach(function (f) {
      var lc = el("span", "sy-desk__lead sy-desk__lead--" + leadStage(f.lead), leadLine(f.lead));
      b.appendChild(lc);
    });
  }
  function paintLearning() {
    var box = S.leadBox; if (!box) return;
    var lr = leadLearned(S.leads);
    box.textContent = "";
    if (!lr.list.length && !lr.droppedCount) { box.hidden = true; return; }
    box.hidden = false;
    var parts = [];
    if (lr.counts.place) parts.push(lr.counts.place + " to bet");
    if (lr.counts.opportunity) parts.push(lr.counts.opportunity + " worth a look");
    if (lr.counts.watch) parts.push(lr.counts.watch + " on paper");
    var det = el("details", "sy-desk__learn"); det.appendChild(el("summary", null, "What we're learning" + (parts.length ? ": " + parts.join(", ") : "")));
    det.appendChild(el("div", "sy-desk__note", "Only \"A bet\" is a bet. The rest are ideas we are testing."));
    function addLead(l, into) {
      var st = leadStage(l), it = el("details", "sy-desk__leadrow sy-desk__leadrow--" + st), hd = el("summary", "sy-desk__leadhead");
      hd.appendChild(el("b", null, (l.sport ? sportName(l.sport) + ": " : "") + l.bet)); hd.appendChild(el("span", "sy-desk__leadpill sy-desk__lead--" + st, LEAD_STAGES[st] + (l.caveat ? ", " + l.caveat : "")));
      if (l.plain && (st === "place" || st === "opportunity")) hd.appendChild(el("span", "sy-desk__leadwhy", (/^[\s\S]*?[.!?](?=\s|$)/.exec(String(l.plain)) || [String(l.plain)])[0]));      // the game reason first, then the record
      hd.appendChild(el("span", "sy-desk__leadrec", leadRecord(l, true) + (l.tried ? " \u00b7 found among " + (l.tried_about ? "about " : "") + l.tried + " ideas tried" : "")));
      it.appendChild(hd);
      if (l.record && l.record.text && l.record.short) it.appendChild(el("div", "sy-desk__leadtxt", "Record: " + l.record.text + "."));
      if (l.plain) it.appendChild(el("div", "sy-desk__leadtxt", l.plain));
      var t = leadTried(l); if (t) it.appendChild(el("div", "sy-desk__leadtried", t));
      if (l.updated) it.appendChild(el("div", "sy-desk__leadtried", "Updated " + l.updated));
      into.appendChild(it);
    }
    var rest = {}, restOrder = [];
    lr.list.forEach(function (l) {
      var st = leadStage(l);
      if (st === "place" || st === "opportunity") { addLead(l, det); return; }      // a bet, or worth a look: always open to read
      var k = l.sport ? sportName(l.sport) : "Other"; if (!rest[k]) { rest[k] = []; restOrder.push(k); } rest[k].push(l);
    });
    var watch = leadWatch(S.leads), nWatch = watch.reduce(function (n, w) { return n + w.games.length; }, 0);
    if (watch.length) {
      var wd = el("details", "sy-desk__leadgrp sy-desk__leadwatch"); wd.open = true;
      wd.appendChild(el("summary", null, "Watch for today: " + nWatch + (nWatch === 1 ? " game" : " games") + " that could fit an idea (not bets)"));
      watch.forEach(function (w) {
        wd.appendChild(el("div", "sy-desk__watchidea", w.title));
        if (w.reason) wd.appendChild(el("div", "sy-desk__leadtried", w.reason));
        var tbl = el("table", "sy-desk__tbl sy-desk__tbl--watch"), tbd = el("tbody");
        w.games.forEach(function (g) { var tr = el("tr"); tr.appendChild(el("td", null, g.time)); tr.appendChild(el("td", null, g.text)); tbd.appendChild(tr); });
        tbl.appendChild(tbd); wd.appendChild(tbl);
      });
      det.appendChild(wd);
    }
    restOrder.forEach(function (k) {      // the paper ideas fold by sport, so the box stays short
      var g = el("details", "sy-desk__leadgrp"); g.appendChild(el("summary", null, k + ": " + rest[k].length + " on paper, not bets"));
      rest[k].forEach(function (l) { addLead(l, g); }); det.appendChild(g);
    });
    if (lr.notes.length) det.appendChild(el("div", "sy-desk__note", "Model fixes, not bets: " + lr.notes.map(function (l) { return l.title; }).join(", ") + "."));
    if (lr.droppedCount) {
      var dd = el("details", "sy-desk__leaddrop"); dd.appendChild(el("summary", null, lr.droppedCount + " ideas tested and dropped" + (S.leads && S.leads.dropped_span ? " " + S.leads.dropped_span : "")));
      lr.dropped.forEach(function (l) { dd.appendChild(el("div", "sy-desk__leadtried", l.title + (l.dropped_why ? ": " + l.dropped_why : ""))); });
      det.appendChild(dd);
    }
    det.open = S.learnOpen != null ? S.learnOpen : !!(S.wrap && S.wrap.getBoundingClientRect().width >= 900);      // open on a computer, folded on a tablet or phone, and it stays as the reader left it
    det.addEventListener("toggle", function () { S.learnOpen = det.open; });
    box.appendChild(det);
  }
  function loadLearning() { return getJSON("/api/ask/leads").then(function (d) { S.leads = d && d.schema === "lead_cards_v1" ? d : null; paintLearning(); if (S.loaded) paint(); }); }

  function mount() {
    var box = document.getElementById("aqCollege");
    if (document.getElementById("syDesk")) return true;
    if (!box) return false;
    var wrap = el("section", "sy-desk"); wrap.id = "syDesk";
    wrap.className += " sy-desk--funnel";   // the desk is on, so Ask's older funnel strip is hidden whether or not the new one shows
    var fdet = null;
    if (funnelOn()) {
      // The scored-bets funnel is one tap away, folded under the list: the first screen is bets worth making, live games and the read.
      fdet = el("details", "sy-desk__funneld"); fdet.hidden = true; F.wrapper = fdet;
      fdet.appendChild(el("summary", null, "All scored bets (the funnel)"));
      var fb = el("section", "sy-desk__funnel"); fb.hidden = true; F.box = fb; fdet.appendChild(fb);
      loadFunnel(); setInterval(function () { if (!document.hidden) loadFunnel(); }, 15000);
    }
    // Computer: the left column holds alerts, unfinished bets, live games and the next games; the read panel is at the top right from the start.
    var tk = el("button", "sy-desk__ticket", "Build a ticket"); tk.type = "button";
    tk.onclick = function () { var b = document.querySelector ? document.querySelector("#aqForm button.alt") : null; if (b) b.click(); };
    wrap.appendChild(tk);
    var left = el("div", "sy-desk__left");
    var al = el("section", "sy-desk__bets"); al.hidden = true; S.alertBox = al; left.appendChild(al);
    var bets = el("section", "sy-desk__bets"); bets.hidden = true; S.betBox = bets;
    var grid = el("div", "sy-desk__grid");
    var list = el("div", "sy-desk__list"), panel = el("div", "sy-desk__panel");
    var fbk = el("div", "sy-desk__fallback sy-desk__bet"); fbk.hidden = true; S.fb = fbk; panel.appendChild(fbk);
    left.appendChild(list);
    left.appendChild(bets);                    // My bets sit right under Live now
    var nb = el("div", "sy-desk__list sy-desk__list--next"); nb.hidden = true; S.nextBox = nb; left.appendChild(nb);
    var lb = el("section", "sy-desk__bets"); lb.hidden = true; S.leadBox = lb; left.appendChild(lb);      // what we are learning, under the next games
    var sb = el("section", "sy-desk__bets"); sb.hidden = true; S.settledBox = sb; left.appendChild(sb);     // settled bets come last, folded
    if (fdet) left.appendChild(fdet);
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
    var out = el("a", "sy-desk__oldlink", "Use the old layout"); out.href = "?desk=off"; wrap.appendChild(out);      // the simple way out; the choice is remembered
    S.wrap = wrap; S.list = list; S.panel = panel; S.read = box;
    if (box.addEventListener) box.addEventListener("click", function (e) { var t = e && e.target; if (t && t.closest && t.closest(".cp-tabs") && !S.tabTap) { S.tabTap = true; paintIdle(); } });      // a sport tab is a tap that asks for the list
    if (typeof MutationObserver !== "undefined") new MutationObserver(function () { try { orgRead(); } catch (e) { if (window.console) console.error("desk read blocks", e); } tidyRead(); }).observe(box, { childList: true, subtree: true });
    paint();
    load();
    loadLearning(); setInterval(function () { if (!document.hidden) loadLearning(); }, 60000);
    setInterval(function () { if (!document.hidden) load(); }, POLL_MS);
    return true;
  }

  var tries = 0, boot = setInterval(function () {
    tries++;
    if (mount() || tries > 40) clearInterval(boot);
  }, 300);
})();
