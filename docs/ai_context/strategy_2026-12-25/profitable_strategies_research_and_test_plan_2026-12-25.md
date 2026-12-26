# Profitable pregame and live strategies: evidence check and test plan (v2, 2026-12-25)

Scope: web research (about 20 sources opened) plus the repo's own findings. Nothing run on the laptop; no bets, exchange calls or purchases.
Reading limits: where only an abstract or a secondary summary was available, the table says so. The Kalshi paper's two summaries disagreed on makers' average return (-11.99% vs -9.64%); both are negative.

## 1. Bottom line on "other AI tools are profitable"

I found NO audited, time-stamped record of any tool or model beating closing lines at scale after fees and limits. What the popular tools sell is mostly price comparison, not prediction:

| Tool | What it does (source) | Published verified record? |
|---|---|---|
| OddsJam | Compares many books; arbs, +EV vs a sharp book or consensus, middles, promo conversion. Its EV tool uses "proprietary models". (RotoWire review, an affiliate page) | None. The review's profit claims are unsourced or hypothetical. It admits books limit winners. Its founder told Bloomberg-via-Yahoo accounts were "curtailed or closed at dozens of sportsbooks"; 100k+ users get daily suggested bets |
| Unabated, OddsShopper | Price and line tools, CLV tracking, props | Not checked on their own sites |
| Action Network, BettingPros | Expert picks, consensus of experts | Editorial, no record |
| Pikkit | Bet tracker and social | Tracker, not an edge |
| betstamp | Pick tracking with immutable history | Only one named as having it |
Caveat: my list of tools comes from a competitor's marketing blog (NuroPicks), so treat the descriptions as a pointer, not proof. I did not read each tool's own site.

Academic and open-source evidence, sorted:

| Source | What it shows | Weight |
|---|---|---|
| Kaunitz 2017 (arXiv 1710.02824) | Bet when one book beats the consensus by 5%: 3.5% ROI on 56k historical bets, 8.5% real money on 265 bets, p=0.089. Several books capped stakes to $1-$11 within months and the authors stopped. About 30% of displayed odds had already moved | Best-known real test. Real-money result not significant; limits ended it |
| arXiv 1910.08858 (spread win-rate, 4-17% ROI) | Thresholds tuned on the same data | None, no out-of-sample |
| Kalshi, Makers and Takers (CESifo 12122; 46,282 contracts, 2021-Apr 2025, pre-sports boom) | All contracts about -20% before fees, -22% after. Takers -31.5%, makers about -10 to -12%. Contracts at 10 cents or less lose over 60%. Makers buying at 50 cents or more earned +2.6% before fees, +1.9% after (sd 33%). Longshot bias weaker in 2025 | Peer-style working paper. Sports not broken out. Says makers are NOT profitable on average; only selected favourite-side makers are |
| Becker analysis of 72.1M Kalshi trades (secondary summary on a news site, to verify) | Sports is 72% of volume and has a 2.23 pp price gap. At 50 cents takers -2.65%, makers +2.66%; takers lose at 80 of 99 price levels | Single analyst, secondary write-up. Directionally agrees: taking loses, making wins |
| Angelini, De Angelis, Singleton (Betfair, 1,004 EPL matches, 10-s prices) | Reverse favourite-longshot bias pre-match; after a first goal prices often mispriced for up to 5 min. Betting underpriced longshots: about +40-56% ROI in sample, +52% on a 175-bet holdout, BEFORE exchange commission | Interesting, but ex post selection, small holdout, one league, EPL only. Opposite sign to Kalshi's longshot bias. Do not rely on it |
| Winkelmann and Deutscher 2025 (Bundesliga, 1 Hz odds) | Odds do not anticipate the first goal | No profit result; no post-goal lag measured |
| Otting et al. (Bundesliga) | Bettors pile 51% onto the equalising team (momentum belief), books do not price it. Backing the equaliser lost 17-21% (margin 7.9%) | The bettor bias is real; no profitable trade found |
| Chanchani, NFL props (12,624 closing prop bets) | Pinnacle is the sharpest and most accurate book; gaps tiny, significance unclear | No profit result. Supports using a sharp book as the fair price |
| Levitt 2004 | Books shade NFL lines for bettor biases; edge for a bettor marginal | One season of bet data, old |
| Correlated parlay (J. Prediction Markets, college football 2005-15) | Favourite covering raises the chance of the over; authors say books are too conservative refusing SGPs | Abstract only, paper behind a paywall; says nothing about how books price SGPs now |
| LSTM NBA paper (arXiv 2512.08591) | 72% accuracy | Not compared to the closing line; nothing on profit. An example of what NOT to trust |
| Open-source "beat the book" repos | I found none with a dated, out-of-sample record against closing prices | |

## 2. The [background] rows, verified or dropped

| Row | Result |
|---|---|
| Soft-book lag | Supported by our own data (DK keeps about half its claimed edge to the close) and by Kaunitz. Limit risk confirmed by Kaunitz and OddsJam's founder |
| Exchange making | Partly supported: makers beat takers by about 20 points, but average makers still lose. Only favourite-side (>=50 cents) maker buys show a positive return. Narrowed in the plan |
| Arbitrage, middles, promos | Confirmed as what the tools sell and that limits follow. NO evidence found on size or how long gaps last. Stays unverified until test 2 |
| Favourite-longshot on exchanges | Confirmed for Kalshi (sign: longshots lose). Opposite sign on Betfair EPL. Test on our own data only |
| News and injury speed | No checkable study found. Dropped from the plan |
| Live timing around breaks | No evidence found; the closest paper finds books do not anticipate goals but says nothing about lag. Dropped |
| Same-game parlays | See section 4 |

## 3. Re-ranked test plan (rules fixed before results; clustered by game; edge vs closing no-vig price after fees at a quotable price; quotes older than 30 s excluded)

Changes vs v1 are marked CHANGED. The evaluation owner is running 1-3.

1. **Soft-book lag, pregame.** Unchanged. Rule: other-book consensus moved >=1.0 pp in 30 min and DK or Fanatics still at the old price. Pass: edge >= +1.5 pp, lower 95% bound > 0, n >= 300 flags over >= 150 games, same sign in train and test.
2. **Arb and middle count.** Unchanged. Pass: >= 20 per week with locked margin >= 0.5% after fees lasting >= 60 s.
3. **Exchange price bands. CHANGED.** The paper says only the favourite side is positive, so test the maker-buy of the >=0.70 side, not "sell longshots" in general. Rule: on paper-ledger rows, realized win rate minus book-consensus fair, by price band; pass = >=0.70-band realized minus price >= +1 pp after the maker fee, n >= 2,000 contracts over >= 300 games, same sign in both halves. Report <=0.25 separately (expected negative, which is only a filter).
4. **Maker fill quality. CHANGED.** First post only on the Kalshi series with 0 maker fee, and only the >=0.50 side. Pass: mean after fee >= +1.0 pp vs close fair, lower bound > 0, n >= 150 fills. Needs the pilot unblocked (order cap), Amyn's yes, window 01-05. Note makers on average still lose on Kalshi, so this must be side- and price-restricted or it will lose money.
5. **College live B1/S2.** Unchanged, plus the named-book price check. Grade 01-05.
6. **NEW: same-game combo pricing from public Kalshi combo prints (forward capture, pregame only).** Our #742 capture already stores Kalshi's public combo trades. Stage 2 read NO_EDGE_SHOWN but could not judge pregame because the registered price was an in-play print for at least 29% of soccer combos. Rule: only combos whose last print is before kickoff; price the legs with the measured copula (not the player sims, which failed independently for cross-player cells); edge = copula joint minus Kalshi price after the combo fee. Pass: >= +2 pp, lower bound > 0, n >= 300 combos over >= 60 games. Data held; no scraping, no book terms touched.

Fastest to prove or kill with data we hold: 1, then 3, 2, and 6's re-read (all retrospective).

## 4. Same-game parlays: can we test pricing without scraping?

Yes, partly:
- Our own SGP builders' p_joint has been calibrated on 3,014 settled tickets: NOT SHOWN as miscalibrated in every cell (pooled +1.4 pp, CI -1.3 to +4.1). So our joint is fine but proves no edge by itself.
- Compare our copula to Kalshi combo prices: public API and public trades, allowed, and already captured (test 6).
- DraftKings and Fanatics SGP prices are not held. Amyn sees them in the apps; getting them any other way means scraping against the books' terms, which I would not do. A manual log of a few dozen SGP quotes would be a pilot but runs against Amyn's no-manual-entry preference; do not unless Amyn wants it.

## 5. For Amyn: money and risk
- Tests 1, 2, 3, 5, 6: no cost, no bets.
- Test 4 puts new capital on Kalshi (the pilot cap needs the balance raised or a code change), needs Amyn's yes and the 01-05 window.
- Winning at DraftKings, Fanatics or other soft books gets accounts limited quickly; that is the main risk to the accounts Amyn bets from by hand.
- Do not buy data for test 6 or any other test now; nothing here needs it.

## v3 STATUS AND RE-RANK (12-25 07:30Z)
Reported results (the evaluation owner's tests 1-3 and the combo test are not reported to me yet, so they stay as written):
- Pregame soft-book lag (test 1): a large closing-price edge appears, mostly college football. Not trusted yet; the evaluation owner is trying to break it (quote age, consensus staleness, who is in the close).
- Scouting notes: NFL coaching FAILED; NFL teammate absent THIN; NBA minutes shift true but priced; NBA avoid flag and back-to-back dropped; NBA injury news to teammate prop lines thin but interesting (line holds 43% of the shift at the news, 59% after an hour; first-quote bet -0.2 pts, interval -7.5 to +6.9).
Re-ranked, what is left (fastest to prove or kill first):
1. Pregame soft-book lag: break it or confirm it. If it survives quote age <= 30 s, named-book price and the football-only caveat, it is the first real candidate; account-limit risk at DraftKings and Fanatics is the cost.
2. NBA injury news to prop lines, forward: need n of about 300 more lines measured against the close; the 30-minute and one-hour windows are where a price could lag.
3. NBA live notes (foul trouble, short rotation, early injury, blowout pull): rules fixed before today's tip; forward only; about a month for 150 triggers with prop quotes.
4. College live B1/S2, graded 01-05 with the named-book check.
5. Maker orders on the favourite side (50 cents or more) on Kalshi: needs the order cap fixed, Amyn's yes and the 01-05 window.
Ruled out or description only: NFL coaching claims, NBA avoid flag, back-to-back, news speed on game lines (Oct reads), same-game parlay pricing from our player sims (copula only, combo test pending).
