/* One compact row per market for a board game (NBA, NHL, college football, NFL, soccer), from the server's own per-market summary
 * (/api/ask/board_card -> game.lines.<ml|spread|total>.summary). Display only: nothing here is computed, ranked or graded; every number is the server's.
 * Fanatics is named first; the best other price is shown at Fanatics' own line, and a better number at a different line is shown as a different line. */
(function (root) {
  "use strict";
  var OLD_S = 600;
  function price(p) { return p == null ? "-" : (p > 0 ? "+" + Math.round(p) : String(Math.round(p))); }
  function sgn(x) { return x == null ? "" : (x > 0 ? "+" + x : String(x)); }
  function mins(s) { s = Math.round(s); return s < 90 ? s + " s" : s < 5400 ? Math.round(s / 60) + " min" : Math.round(s / 360) / 10 + " h"; }
  function bk(o) { return o ? (o.book || "") : ""; }

  function ageNote(lines) {
    var worst = null;
    ["ml", "spread", "total"].forEach(function (k) {
      var s = lines && lines[k] && lines[k].summary;
      if (s && s.newest_age_s != null && (worst == null || s.newest_age_s > worst)) worst = s.newest_age_s;
    });
    if (worst == null) return null;
    return { text: "Prices are " + mins(worst) + " old" + (worst > OLD_S ? ": check your screen" : ""), old: worst > OLD_S };
  }

  // Returns {label, fanatics, others:[text], note} for one market, or null when the server sent no summary.
  function marketRow(g, k, s) {
    if (!s) return null;
    var f = s.fanatics, a = g.away, h = g.home, out = { label: { ml: "Moneyline", spread: "Spread", total: "Total" }[k], fanatics: "", others: [], note: s.fanatics_note || "" };
    if (!f) out.fanatics = "Fanatics: not in our feed, check your screen";
    else if (k === "ml") out.fanatics = "Fanatics: " + a + " " + price(f.away) + ", " + h + " " + price(f.home) + (f.draw != null ? ", draw " + price(f.draw) : "");
    else if (k === "spread") out.fanatics = "Fanatics: " + h + " " + sgn(f.home_line) + " (" + price(f.home_price) + "), " + a + " " + sgn(f.home_line == null ? null : -f.home_line) + " (" + price(f.away_price) + ")";
    else out.fanatics = "Fanatics: total " + f.line + " (over " + price(f.over) + ", under " + price(f.under) + ")";

    var same = s.same_line_as_fanatics;
    if (k === "ml") {
      var bh = s.best_other_home, ba = s.best_other_away;
      if (bh || ba) out.others.push("Best other price: " + (ba ? a + " " + price(ba.price) + " (" + bk(ba) + ")" : "") + (ba && bh ? ", " : "") + (bh ? h + " " + price(bh.price) + " (" + bk(bh) + ")" : ""));
    } else if (k === "total") {
      if (same && (same.best_over || same.best_under)) out.others.push("Best other at " + same.line + ": " + (same.best_over ? "over " + price(same.best_over.price) + " (" + bk(same.best_over) + ")" : "") + (same.best_over && same.best_under ? ", " : "") + (same.best_under ? "under " + price(same.best_under.price) + " (" + bk(same.best_under) + ")" : ""));
      [["over", s.best_other_over], ["under", s.best_other_under]].forEach(function (x) {
        var b = x[1];
        if (b && (!same || b.line !== same.line)) out.others.push("Other line: " + x[0] + " " + b.line + " " + price(b.price) + " (" + bk(b) + ")");
      });
    } else {
      if (same && (same.best_home || same.best_away)) out.others.push("Best other at " + h + " " + sgn(same.home_line) + ": " + (same.best_home ? h + " " + price(same.best_home.price) + " (" + bk(same.best_home) + ")" : "") + (same.best_home && same.best_away ? ", " : "") + (same.best_away ? a + " " + price(same.best_away.price) + " (" + bk(same.best_away) + ")" : ""));
      var bh2 = s.best_other_home, ba2 = s.best_other_away;
      if (bh2 && (!same || bh2.home_line !== same.home_line)) out.others.push("Other line: " + h + " " + sgn(bh2.home_line) + " " + price(bh2.price) + " (" + bk(bh2) + ")");
      if (ba2 && (!same || ba2.away_line !== (same.home_line == null ? null : -same.home_line))) out.others.push("Other line: " + a + " " + sgn(ba2.away_line) + " " + price(ba2.price) + " (" + bk(ba2) + ")");
    }
    if (!out.others.length && f) out.others.push("No other book to compare right now.");
    return out;
  }

  // Before a game has enough to read, the server sends the same "too early" in five lines (and the fouls twice, shot rows of zero). Say it once, then keep only lines
  // with something in them. `seen` is shared between the lists of one card so a line already shown in the first list is not repeated in the second.
  var EARLY = /too early|too few|under \d+ minutes|outside it|no season norms|not shown/i;
  function tidyRead(lines, seen) {
    seen = seen || { early: false, fouls: false };
    var early = false, out = [];
    (lines || []).forEach(function (x) {
      x = String(x);
      if (EARLY.test(x)) { early = true; return; }
      if (/\b0 of 0\b|\bn\/a\b/i.test(x)) return;
      if (/^Team fouls this/i.test(x)) { if (seen.fouls) return; seen.fouls = true; }
      out.push(x);
    });
    if (early && !seen.early) { seen.early = true; out.unshift("Too early to read. We'll have a pace read after about 6 minutes."); }
    return out;
  }

  // Split one paragraph of our read into parts so the page can bold the key numbers and set ranges, sample sizes and calibration notes in smaller muted text. Pure; text only (the page builds
  // text nodes from the parts, never HTML). Anything that cannot be split safely (unbalanced brackets) comes back as one plain part.
  var BOLD = /(number[^:]*: |about |total near |ours |middle |between them is )(\d+(?:\.\d+)?(?: to \d+(?:\.\d+)?)?)/g;
  var MUTED_CLAUSE = /,? with the middle \d+% of those games from about \d+(?:\.\d+)? to \d+(?:\.\d+)?/g;
  function readParts(text) {
    var t = String(text == null ? "" : text), depth = 0, i, out = [], buf = "", mut = false;
    for (i = 0; i < t.length; i++) { if (t[i] === "(") depth++; else if (t[i] === ")") { depth--; if (depth < 0) return [{ t: t, b: false, m: false }]; } }
    if (depth !== 0) return [{ t: t, b: false, m: false }];
    function flush() { if (buf) out.push({ t: buf, b: false, m: mut }); buf = ""; }
    depth = 0;
    for (i = 0; i < t.length; i++) {
      var ch = t[i];
      if (ch === "(") { if (depth === 0) { flush(); mut = true; } depth++; buf += ch; }
      else if (ch === ")") { buf += ch; depth--; if (depth === 0) { flush(); mut = false; } }
      else buf += ch;
    }
    flush();
    var res = [];
    out.forEach(function (seg) {
      if (seg.m) { res.push(seg); return; }
      var rest = seg.t, pieces = [], last = 0, m;
      MUTED_CLAUSE.lastIndex = 0;
      while ((m = MUTED_CLAUSE.exec(rest))) { pieces.push({ t: rest.slice(last, m.index), m: false }); pieces.push({ t: m[0], m: true }); last = m.index + m[0].length; }
      pieces.push({ t: rest.slice(last), m: false });
      pieces.forEach(function (pc) {
        if (!pc.t) return;
        if (pc.m) { res.push({ t: pc.t, b: false, m: true }); return; }
        var at = 0, mm;
        BOLD.lastIndex = 0;
        while ((mm = BOLD.exec(pc.t))) {
          var start = mm.index + mm[1].length;
          if (start > at) res.push({ t: pc.t.slice(at, start), b: false, m: false });
          res.push({ t: mm[2], b: true, m: false });
          at = start + mm[2].length;
        }
        if (at < pc.t.length) res.push({ t: pc.t.slice(at), b: false, m: false });
      });
    });
    return res;
  }

  var api = { marketRow: marketRow, ageNote: ageNote, price: price, tidyRead: tidyRead, readParts: readParts };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.SyBoardCard = api;
})(typeof window !== "undefined" ? window : this);
