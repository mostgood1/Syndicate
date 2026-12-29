# Basketball live leads: what we hold, and what past-season odds would cost (2026-12-28, evaluation owner)
Request: Amyn 12-28 ("Why can't we test on older games ... waiting wastes real life time of bets"). Research only; nothing bought.

## 1. What our quote logs hold (since 2026-11-01; in-play = captured_at >= commence_time, <= 5 h after)
Counts: `.syndicate/data_2026-12-28_live_quote_counts.json`, script `scripts/evaluation_feeds/basketball_history/count_live_quotes.py` (read-only, streamed).
Caveat: the log is change-only and records no removals, so "has an in-play row" overstates "had a usable line"; row counts, not game counts, are the better size guide. No freshness filter applied here.
| sport | games with any in-play full-game total | of those with DraftKings | with NO DraftKings | notes |
|---|---|---|---|---|
| women's college | 859 (spreads 755) | 323 | **536** | BetRivers 586, BetMGM 599, FanDuel 309, Bovada 283, Caesars 108 games (totals); Kalshi 662, Polymarket 530 |
| men's college | 2,234 | 2,232 | 2 | 10+ books each; halves (h1/h2) too: 2,228 games |
| NBA | 390 (53 days from 10-03, incl. preseason) | 390 | 0 | 10 books incl. Pinnacle; quarters q1-q4 and halves for every game |
W1-DK used only the 323 women's games with DraftKings. 536 women's games with another book's live total were never used. They are not untouched data for the W1 rule (it was built on 11-08..12-21 slates), but they are a new price source.
Whether Amyn can bet those books by hand is a separate question (BetRivers/BetMGM yes only if he holds accounts).

## 2. Past-season in-play odds (The Odds API, public docs read 2026-12-28)
- Historical odds need a paid plan. Featured markets since 2020-06-06, additional markets (halves, quarters, props) since 2023-05-03. Snapshot spacing 5 min since 2022-09 (10 min before).
- Earliest history per sport key: basketball_nba 2020-06-27, basketball_ncaab 2020-11-16, **basketball_wncaab 2024-11-12** (so women's has the 2024-25 season and this season only).
- Cost: 10 credits per market per region per call. `/historical/sports/{sport}/odds` returns every event listed at one snapshot, so one call covers every game live at that moment. Per-event endpoint (needed for quarter/half markets): 10 per market per region per event.
- The docs do not say whether snapshots carry in-play lines. Our own 2026-10-09 probe (`findings_2026-10-09_nba_live_situation_targets.md`) found they DO for NBA (a live 261.5 total at 01:55Z, 30 credits for three markets in one call).
- Not confirmed from the docs: half and quarter market keys other than `h2h_q1`; full bookmaker list; whether the sport-wide call returns in-play events for women's college (needs a one-call probe).
- Credits left this month: not readable from here (the key is outside my access). Last readings in the repo are old (4,127,431 on 2026-10-07).

## 3. What a full 2025-26 women's season could settle (coordinator 12-29 question; estimate, nothing bought)
Inputs, all from the fleet's 11-08..12-28 women's slates (count only; `power_count` run): 505 ledger games on 39 game days; games with >= 1 W1-qualifying bet (fresh or named, |x| >= 0.5): DraftKings 190 (4.9 a game-day), BetRivers 291, BetMGM 275, FanDuel 174, Bovada 139, Caesars 48; any `us` book 433 (11.1 a game-day). Bets a game about 2.3.
Spread of the result: other-books read, 99% half-width ~20 points at ~115 games => per-game unit ~85 points, SE(N games) ~ 85/sqrt(N).
Assuming ~125 game days in the season (an assumption): DraftKings ~610 games; any-us best-of ~1,390.
| rule | games | 95% half-width | P(lower 95% > 0) if true edge 0% / 5% / 11% |
|---|---|---|---|
| DraftKings, as W1 | 610 | +-6.7 | 2% / 31% / 89% |
| DraftKings, 5-min "persisted" version (x0.85) | 520 | +-7.3 | 2% / 27% / 84% |
| best of `us` books | 1,390 | +-4.5 | 2% / 59% / 100% |
A season separates 11% from 0% for DraftKings (84-89%) but misses a true 5% most of the time (27-31%). W1's +11% was found on this same data, so a true value nearer 5% is likely; the likeliest outcome at 5% is OPEN.

## 4. Correction from the coordinator, 12-29: the 5-minute rule may use only what is known at the snapshot
The "same line still there at the next snapshot" idea looked forward, so it is dropped. The history version of W1 (W1-H) will count a book's price only by the book's own `last_update` against the snapshot time, with the model state lined up to that update time (the later of the two, never the future). Results are reported at several age limits (30, 60, 120, 300 s); ONE limit is named as the verdict before any pull, chosen after step 1's raw file shows how old the update times usually are. Before any pull: a 20-game replay proof from 2025-26 with measured compute, run once tonight's games are off the laptop; if it fails, no purchase.
