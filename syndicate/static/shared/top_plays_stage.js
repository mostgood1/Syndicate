/* Top plays by stage (display only; off unless the page passes a config, SYNDICATE_TOP_PLAYS_STAGE).
 * Pure selection, no DOM and no network, so node can test it. Rules, in order, for every tab (Top by sport, Moving now, Model + market agree):
 *   1. a pick our own sim disagrees with or contradicts never appears in the row;
 *   2. a pick the cheat sheet calls "Not a bet" never appears;
 *   3. a card is shown at its stage: Opportunity or Place this bet as they are; Watch only with a stored sport reason (item.sport_reason), at most cfg.max_watch;
 *   4. the board's own rule has no sport reason, so a plain board pick is Watch with no reason and stays in the board below, not in this row.
 * The stage words come from the registry through cfg (top_plays_stage.py). An empty row says why. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.TopPlaysStage = factory();
})(typeof self !== "undefined" ? self : this, function () {
  var AGREE_NOTE = "Agreeing with our own projection showed no edge in December, so this tab is not a stronger signal than the others.";

  function simView(item) { return String((item && item.sim_view) || "").replace(/^live_/, ""); }
  function reasonText(item) {
    var r = item && item.sport_reason;
    if (!r) return "";
    if (typeof r === "string") return r.trim();
    return String(r.text || r.summary || "").trim();
  }
  function stageOf(item, cfg) {
    var s = item && item.signal_stage && item.signal_stage.stage;
    return String(s || (cfg && cfg.rule && cfg.rule.stage) || "watch");
  }
  /* Fanatics' own line and price comes from ONE kept field, `item.fanatics_line` ({line, price}, or {has:false} when the board checked and
   * Fanatics has no quote). It must NOT be read from a per-book price map on the quote: the served strip drops those fields (`_UNCONSUMED_QUOTE_FIELDS` in blueprints/intelligence.py).
   * A row with no `fanatics_line` says nothing. The current-line helper (audit step "current line") is the producer. */
  function fanaticsLine(item) {
    var f = item && item.fanatics_line;
    if (f === undefined || f === null || f === "") return null;
    if (typeof f === "object" && f.has === false) return { has: false };
    if (typeof f === "object") return { has: true, price: { line: f.line, price: f.price } };
    return { has: true, price: f };
  }
  function select(ordered, cfg, tab, limit) {
    var cards = [], watch = [], drop = { sim: 0, not_a_bet: 0, no_reason: 0 };
    (ordered || []).forEach(function (item) {
      var v = simView(item);
      if (v === "contradicts" || v === "disagrees") { drop.sim++; return; }
      if (item && item.sheet_verdict && item.sheet_verdict.kind === "not_a_bet") { drop.not_a_bet++; return; }
      var st = stageOf(item, cfg);
      if (st === "opportunity" || st === "place") { cards.push({ item: item, stage: st, reason: reasonText(item), fanatics: fanaticsLine(item) }); return; }
      var why = reasonText(item);
      if (!why) { drop.no_reason++; return; }
      watch.push({ item: item, stage: "watch", reason: why, fanatics: fanaticsLine(item) });
    });
    var maxWatch = (cfg && cfg.max_watch) || 6;
    var out = cards.concat(watch.slice(0, maxWatch)).slice(0, limit || 10);
    var res = { cards: out, dropped: drop, empty: null, note: tab === "agree" ? AGREE_NOTE : null };
    if (!out.length) {
      var parts = ["No bet is at Opportunity right now."];
      var bp = cfg && cfg.words && cfg.words.better_price;   /* the one rule's word for a flagged play with no reason of ours (signal_rules.BETTER_PRICE) */
      if (drop.no_reason) parts.push(drop.no_reason + " board pick" + (drop.no_reason === 1 ? " is" : "s are") + (bp ? " " + bp + " only (a price test passes, no sport reason of ours yet), so " : " Watch with no sport reason (price only), so ") + (drop.no_reason === 1 ? "it stays" : "they stay") + " in the board below.");
      if (drop.sim) parts.push(drop.sim + " held out because our own sim disagrees or contradicts.");
      if (drop.not_a_bet) parts.push(drop.not_a_bet + " held out because the cheat sheet says Not a bet.");
      res.empty = parts.join(" ");
    }
    return res;
  }
  function badgeText(card, cfg) {
    var w = (cfg && cfg.words) || {};
    return w[card.stage] || card.stage;   /* the short tag only; the reason goes on its own line (reasonLine) */
  }
  function reasonLine(card) { return card.reason || ""; }
  /* Fanatics' own line and price: a bare number is a price; an object may carry line/point and price/odds. */
  function fanaticsText(f) {
    if (!f) return "";
    if (!f.has) return "No Fanatics line";
    var v = f.price, line = null, price = v;
    if (v && typeof v === "object") { line = v.line != null ? v.line : v.point; price = v.price != null ? v.price : v.odds; }
    return "Fanatics" + (line != null && line !== "" ? " " + line : "") + (price != null && price !== "" ? " " + price : "");
  }
  return { select: select, badgeText: badgeText, reasonLine: reasonLine, fanaticsText: fanaticsText, simView: simView, AGREE_NOTE: AGREE_NOTE };
});
