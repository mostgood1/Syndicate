/* "I placed a bet": ONE small reusable form (the Ask cards, the desk's My live bets, and the My bets page all use this file).
   Record only: it posts to /api/ask/placed (and /api/ask/placed/result) and shows the server's own answer. Nothing here places, sizes or grades a bet.
   Text nodes only (never HTML). Pure parts (payload, reply view, sentence test) are exported for node tests; the DOM parts need a browser. */
(function (root) {
  "use strict";
  var LEAGUE = { ncaamb: "ncaab", ncaab: "ncaab", ncaaw: "wncaab", wncaab: "wncaab", nba: "nba", nbalive: "nba", nhl: "nhl", nhllive: "nhl", ncaaf: "ncaaf", ncaaflive: "ncaaf", nfl: "nfl", nfllive: "nfl" };
  var BOOKS = ["Fanatics", "DraftKings", "FanDuel", "BetMGM", "Caesars", "BetRivers", "ESPN BET", "Hard Rock", "Bovada"];

  function leagueFor(key) { return LEAGUE[String(key || "").toLowerCase()] || ""; }
  function num(v) { var n = parseFloat(String(v == null ? "" : v).replace(/[$,+\s]/g, "")); return isNaN(n) ? null : n; }
  function price(v) { var s = String(v == null ? "" : v).trim(); var m = /^([+-]?)(\d{2,5})$/.exec(s.replace(/\s/g, "")); if (!m) return null; return Number((m[1] === "-" ? "-" : "") + m[2]); }

  // Fields from the form -> the JSON the route takes, or {why} when something needed is missing. ctx = {league, gameId, away, home} for a card; {} for the page-level form.
  function payload(f, ctx) {
    ctx = ctx || {};
    var out = {}, miss = [];
    var stake = num(f.stake), pr = price(f.price);
    if (f.other) {
      var desc = String(f.text || "").trim();
      if (!desc) return { why: "Type the bet in your own words." };
      out = { kind: "other", text: desc };
      if (pr == null) miss.push("price (like -110 or +450)");
      if (!stake) miss.push("stake in dollars");
      if (miss.length) return { why: "I still need: " + miss.join(", ") + "." };
      out.price = pr; out.stake = stake;
    } else if (!ctx.gameId && !ctx.league) {          // the page-level form: one sentence names everything
      var s = String(f.text || "").trim();
      if (!s) return { why: "Say it in one sentence, like: I placed under 146.5 at -110 for $250 on Fanatics, Louisville Boston College." };
      out = { text: /^\s*i\s+(placed|bet|took)\b/i.test(s) ? s : "I placed " + s };
    } else {
      var line = num(f.line);
      if (f.side !== "over" && f.side !== "under") miss.push("over or under");
      if (line == null) miss.push("line");
      if (pr == null) miss.push("price (like -110)");
      if (!stake) miss.push("stake in dollars");
      if (miss.length) return { why: "I still need: " + miss.join(", ") + "." };
      out = { league: leagueFor(ctx.league) || ctx.league || "", game_id: ctx.gameId ? String(ctx.gameId) : "", seg: f.seg === "h1" ? "h1" : "g", side: f.side, line: line, price: pr, stake: stake };
      if (ctx.away && ctx.home) { out.away = ctx.away; out.home = ctx.home; }
    }
    out.book = String(f.book || "").trim() || "Fanatics";
    out.boosted = !!f.boosted;
    if (String(f.placed_at || "").trim()) out.placed_at = String(f.placed_at).trim();
    if (f.confirm_duplicate) out.confirm_duplicate = true;
    return { body: out };
  }

  // What to show for the server's answer. kind: saved | which_game | duplicate | more | error.
  function replyView(r) {
    if (!r || typeof r !== "object") return { kind: "error", text: "Not saved: no answer from the app. Try again." };
    if (r.saved) return { kind: "saved", text: "Saved: " + (r.selection || r.text || "your bet") + (r.grading ? ". " + r.grading : "") + (r.note ? " " + r.note : ""), id: r.id || null, row: r };
    if (r.ask === "which_game") return { kind: "which_game", text: r.why || "More than one game fits. Which one?", choices: (r.choices || []).map(function (c) { return { league: c.league, game_id: c.game_id, label: String(c.label || "") }; }) };
    if (r.ask === "duplicate") return { kind: "duplicate", text: r.why || "You already saved this exact bet. Save another copy?", existing: r.existing || null };
    return { kind: r.why && /^I still need/i.test(r.why) ? "more" : "error", text: "Not saved: " + (r.why || "try again") };
  }

  // A sentence typed in the Ask box that starts "I placed", "I bet" or "I took" and carries an over/under number, or a spread, prop or parlay with a price and a stake, goes to the route.
  function looksLikePlaced(text) {
    var s = String(text || "").trim();
    if (!/^i\s+(placed|bet|took)\b/i.test(s)) return false;
    if (/\b(over|under|o|u)\s*\d/i.test(s)) return true;                                               // a total
    var money = /(^|[^\d])[+-]\s?\d{3,4}\b/.test(s) && /\$\s?\d/.test(s);                               // a price and a stake
    return money && /\b(spread|moneyline|money line|ml|parlay|prop|props|pts|points|yards|rebounds|assists|strikeouts|[+-]\d+\.5)\b|[+-]\d+\.5/i.test(s);   // a spread, prop or parlay: saved as written
  }

  var api = { leagueFor: leagueFor, payload: payload, replyView: replyView, looksLikePlaced: looksLikePlaced, BOOKS: BOOKS };
  if (typeof document === "undefined") { if (typeof module !== "undefined" && module.exports) module.exports = api; else root.SyPlaced = api; return; }

  // ---------------- DOM part ----------------
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function post(url, body) {
    return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then(function (r) { return r.json(); });
  }
  function field(label, input, cls) { var w = el("label", "sy-pl__f" + (cls ? " " + cls : "")); w.appendChild(el("span", "sy-pl__l", label)); w.appendChild(input); return w; }
  function inp(type, ph, mode) { var i = el("input"); i.type = type; if (ph) i.placeholder = ph; if (mode) i.inputMode = mode; i.autocomplete = "off"; return i; }
  function fire(detail) { try { document.dispatchEvent(new CustomEvent("sy-bet-saved", { detail: detail })); } catch (e) { /* old browser */ } }

  // One form. opts: {league, gameId, away, home, seg, onSaved, open}. Returns the element.
  function build(opts) {
    opts = opts || {};
    var ctx = { league: leagueFor(opts.league), gameId: opts.gameId, away: opts.away, home: opts.home };
    var root_ = el("div", "sy-pl"), msg = el("div", "sy-pl__msg"), body = el("div", "sy-pl__body");
    var toggle = el("button", "sy-pl__open", "I placed a bet"); toggle.type = "button";
    var other = false, F = {};
    function make() {
      body.textContent = ""; F = {};
      if (!ctx.gameId && !ctx.league && !other) {
        F.text = el("textarea"); F.text.rows = 2; F.text.placeholder = "I placed under 146.5 at -110 for $250 on Fanatics, Louisville Boston College";
        body.appendChild(field("Say it in one sentence", F.text, "sy-pl__wide"));
      } else if (other) {
        F.text = el("textarea"); F.text.rows = 2; F.text.placeholder = "Louisville -3.5, or a parlay: Boston +4 and over 61.5";
        body.appendChild(field("Your bet, in your own words", F.text, "sy-pl__wide"));
        F.price = inp("text", "-110 or +450", "numeric"); F.stake = inp("text", "250", "decimal");
        body.appendChild(field("Price", F.price)); body.appendChild(field("Stake $", F.stake));
      } else {
        F.side = el("select"); [["", "Over or under"], ["under", "Under"], ["over", "Over"]].forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; F.side.appendChild(op); });
        F.seg = el("select"); [["g", "Full game"], ["h1", "First half"]].forEach(function (o) { var op = el("option", null, o[1]); op.value = o[0]; F.seg.appendChild(op); });
        if (opts.seg === "h1") F.seg.value = "h1";
        F.line = inp("text", "146.5", "decimal"); F.price = inp("text", "-110", "numeric"); F.stake = inp("text", "250", "decimal");
        body.appendChild(field("Side", F.side)); body.appendChild(field("Part", F.seg)); body.appendChild(field("Line", F.line)); body.appendChild(field("Price", F.price)); body.appendChild(field("Stake $", F.stake));
      }
      F.book = el("select"); BOOKS.concat(["Other book"]).forEach(function (b) { var op = el("option", null, b); op.value = b === "Other book" ? "" : b; F.book.appendChild(op); });
      F.bookOther = inp("text", "book name"); F.bookOther.hidden = true;
      F.book.onchange = function () { F.bookOther.hidden = F.book.value !== ""; };
      body.appendChild(field("Book", F.book)); body.appendChild(F.bookOther);
      F.boosted = inp("checkbox"); var bl = el("label", "sy-pl__chk"); bl.appendChild(F.boosted); bl.appendChild(document.createTextNode(" Boosted price")); body.appendChild(bl);
      F.placed_at = inp("text", "optional, like 11:39 AM"); body.appendChild(field("Placed at", F.placed_at));
      var save = el("button", "sy-pl__save", "Save it"); save.type = "button";
      var swap = el("button", "sy-pl__swap", other ? "Back to the usual form" : "Something else: type your bet"); swap.type = "button";
      swap.onclick = function () { other = !other; make(); };
      save.onclick = function () { send({}); };
      var row = el("div", "sy-pl__row"); row.appendChild(save); row.appendChild(swap); body.appendChild(row);
    }
    function values() {
      return { other: other, text: F.text ? F.text.value : "", side: F.side ? F.side.value : "", seg: F.seg ? F.seg.value : "g", line: F.line ? F.line.value : "", price: F.price ? F.price.value : "", stake: F.stake ? F.stake.value : "",
        book: F.book ? (F.book.value || (F.bookOther && F.bookOther.value) || "") : "", boosted: F.boosted ? F.boosted.checked : false, placed_at: F.placed_at ? F.placed_at.value : "" };
    }
    function showReply(view, repeat) {
      msg.textContent = ""; msg.className = "sy-pl__msg sy-pl__msg--" + view.kind;
      msg.appendChild(el("div", null, view.text));
      if (view.kind === "which_game") {
        view.choices.forEach(function (c) {
          var b = el("button", "sy-pl__choice", c.label); b.type = "button";
          b.onclick = function () { repeat({ league: c.league, game_id: c.game_id }); };
          msg.appendChild(b);
        });
      } else if (view.kind === "duplicate") {
        var b = el("button", "sy-pl__choice", "Yes, save another copy"); b.type = "button"; b.onclick = function () { repeat({ confirm_duplicate: true }); }; msg.appendChild(b);
      }
    }
    function send(extra) {
      var p = payload(values(), ctx);
      if (p.why) { showReply({ kind: "more", text: p.why }); return; }
      var out = Object.assign(p.body, extra);
      msg.textContent = "Saving...";
      post("/api/ask/placed", out).then(function (r) {
        var v = replyView(r);
        showReply(v, function (more) { send(Object.assign({}, extra, more)); });
        if (v.kind === "saved") { fire(v.row); if (opts.onSaved) opts.onSaved(v.row); make(); }
      }).catch(function () { showReply({ kind: "error", text: "Not saved: could not reach the app." }); });
    }
    toggle.onclick = function () { body.hidden = !body.hidden; toggle.setAttribute("aria-expanded", body.hidden ? "false" : "true"); if (!body.hidden && !body.childNodes.length) make(); };
    body.hidden = !opts.open; toggle.setAttribute("aria-expanded", opts.open ? "true" : "false");
    root_.appendChild(toggle); root_.appendChild(body); root_.appendChild(msg);
    if (opts.open) make();
    return root_;
  }

  // The same form kept alive across the page's repaints (a card is rebuilt every few seconds): one element per key, moved into the new box.
  var KEPT = {};
  function mount(box, key, opts) {
    if (!KEPT[key]) KEPT[key] = build(opts);
    box.appendChild(KEPT[key]);
    return KEPT[key];
  }

  // Won / Lost / Push / Void for a bet we could not grade, and an undo for one the person marked. row = {id, final_source}.
  function resultButtons(row, onDone) {
    var w = el("div", "sy-pl__marks");
    function mark(res) {
      post("/api/ask/placed/result", { id: row.id, result: res }).then(function (r) {
        if (r && !r.why) { fire(r); if (onDone) onDone(r); } else w.appendChild(el("div", "sy-pl__msg sy-pl__msg--error", "Not marked: " + ((r && r.why) || "try again")));
      }).catch(function () { w.appendChild(el("div", "sy-pl__msg sy-pl__msg--error", "Not marked: could not reach the app.")); });
    }
    if (/marked by you/i.test(String(row.final_source || ""))) { var u = el("button", "sy-pl__mark", "Undo (back to open)"); u.type = "button"; u.onclick = function () { mark("open"); }; w.appendChild(u); return w; }
    [["won", "Won"], ["lost", "Lost"], ["push", "Push"], ["void", "Void"]].forEach(function (o) { var b = el("button", "sy-pl__mark", o[1]); b.type = "button"; b.onclick = function () { mark(o[0]); }; w.appendChild(b); });
    return w;
  }

  api.build = build; api.mount = mount; api.resultButtons = resultButtons;
  root.SyPlaced = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : this);
