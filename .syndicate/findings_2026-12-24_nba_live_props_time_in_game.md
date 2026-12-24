# NBA live props: does the re-sim beat the books at some point in the game? -- area `nba-props`. Betting change: no (read-only).

User question (Amyn 12-24): is there a time in the game where our live model's accuracy vs the market number is better, so that "12 minutes left"
has a higher win rate, not just a better edge? Data: the 11-18..12-20 window (214 games, 139,400 first-sighting rows, `rows_full.csv` from
`scripts/grade_nba_live_props_window.py --dump-rows`), game-clustered 95% CIs. Script: `scripts/nba_live_props_time_cut.py`.
`clock` = share of regulation elapsed at the quote. dB = Brier(model) - Brier(books) (+ = model worse). "real" = realised edge in points on the side the
model prefers over the books, on rows where |model - books| >= 5 pp.

## 1. The model gets relatively less bad late, but never better, on any fresh quote
dB by clock, quotes <= 120 s: 0-25% +0.0435 [+0.038, +0.050]; 25-50% +0.0414; 50-75% +0.0346; 75-95% +0.0172 [+0.007, +0.028] (all ages: +0.0109;
95-100% -0.013 [-0.038, +0.015] on 595 rows, all older quotes). Same shape in every market group (e.g. rebounds first half +0.0445, second half +0.0198;
threes +0.0157 / +0.0104). Late in a game both prices rest on the same stats-so-far, so the gap narrows; that is not an edge.

## 2. The late "realised edge" is mostly stale quotes (dose-response in quote age)
Late game (75-100%), |gap| >= 5 pp, real by quote age: <=30 s +1.3 [-6.3, +9.0] (290 rows, 70 games); 30-120 s +4.5 [+1.5, +7.5] (3,186);
2-5 min +10.6 [+7.3, +14.0] (2,445); 5-15 min +20.1 [+10.4, +29.1] (162). Early game shows the same slope (+-0.5 at <=30 s to +3.3 at 5-15 min).
All-ages late "real +6.6 [+4.1, +9.1]" (95-100%: +13.8) is therefore the books lagging, which no bettor can take and the fresh quote does not show.
With a fresh quote there is no time cell where the model beats the book: 0-25% +0.2 [-2.1, +2.8], 25-50% -1.9, 50-75% -3.3, 75-95% +2.0 [-6.5, +10.3].
Stability: the late 30-120 s cell fell from +5.9 pp (11-18..12-03) to +2.2 pp (12-04..12-20).

## Not controlled
Model-state lag (the sim's score/stat state older than the quote, `scoreSource: pbp_lagging_header`) is not in the dumped rows; it would hurt the
model, not inflate its edge, so it cannot explain the stale-quote slope. The quote-age cut is the control used.

## Written test for NEW games (pre-registered 2026-12-24, before any game after 12-20 is read)
Cell: NBA live player props, first sighting per (game, player, market, line), 75-95% of regulation elapsed, quote age <= 45 s, model-vs-book gap >= 5 pp.
Statistic: realised edge on the model-preferred side, 95% bootstrap over games. Sample: games on and after 12-24, read at >= 40 games and >= 300 rows.
PASS = lower bound > 0 AND point >= +3 pp. FAIL = upper bound < +3 pp. Otherwise INCONCLUSIVE, re-read at 80 games, then stop. Nothing is shown as
a signal until PASS, and a PASS only proposes a default-off change for a betting-change window (see PR 384's label).
