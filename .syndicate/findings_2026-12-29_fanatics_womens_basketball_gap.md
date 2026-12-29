# Fanatics lines missing for women's college basketball (2026-12-29)

**Symptom.** Amyn's Fanatics app shows live women's totals (Norfolk State at Virginia, 129.5); our data has none.

**Our side is not the cause (read from code and logs).**
- Women's and men's use the same fetcher (`scripts/refresh_ncaab_odds_history.py`, `--league wncaab` or not): region `us`, no bookmaker filter, and `_append_ncaab_book_quotes` writes every book the provider returns. The fleet's call builders (`refresh_odds_sources._build_ncaab_steps` / `_build_wncaab_steps`) differ only in the league flag.
- Women's quote log (`wncaab_source/tracking/book_quotes`), every file on the fleet, 11-02 to 12-28: 529,346 rows over 54 days; **Fanatics 0 rows on 54 of 54 days**; DraftKings rows on all 54 (79,355). No raw saved response is kept, but the raw outputs under `wncaab_source` contain no Fanatics either.
- Same code, same region, same days: men's college log has Fanatics 1,787 rows (12-28, 12-29), NBA 848k game rows, NFL 84k, NHL, soccer, NCAAF all carry it.
- For Norfolk State at Virginia (12-28): BetMGM, BetRivers, Bovada, Kalshi, Polymarket quoted the same 129.5 pregame total; no Fanatics, and no DraftKings for that game either.

**Provider side (public docs, read 12-29).** The Odds API lists Fanatics as a `us` bookmaker, "only available on paid subscriptions" (we are on a paid plan). Its WNCAAB page says featured markets are covered "for several bookmakers" without naming them, and the bookmaker page says "some bookmakers may not list for less popular sports". Nothing says Fanatics is or is not carried for women's college basketball. So the free evidence says the provider does not return it, but it is not proven; a 3-credit test settles it (`~/scout/fanatics_wncaab_probe.sh`, sha256 5d40403334f599d7b4adc0b38fd36ddb52cc3a18fe973472cbbdf1546e4e9c47, read-only, key never printed).

**Other sports (fleet quote logs, current files only; the fleet keeps 1 to 8 days for most sports, 54 for women's).** Both Fanatics and DraftKings present: NBA, NFL, NHL, NCAAF, NCAAB, soccer. Not checkable now (no files, off season): MLB, WNBA. Props are thinner at Fanatics in the NBA ledger (152k Fanatics vs 1.51M DraftKings prop rows). The only sport with a one-sided gap is women's college basketball (Fanatics absent).

**Stand-in (men's college, 2 days, and NBA, 31 days; full-game lines, same minute):** no book tracks Fanatics closely enough to replace its live total. Mean absolute difference from Fanatics' totals line: NCAAB DraftKings 0.56, Bovada 0.53, FanDuel 0.78 (same line only 27 to 45% of minutes); NBA 0.86 to 1.12 points for every book. About a point is the size of the edges we trade, so a stand-in is not safe. Spreads track better (0.4 to 0.8, same line 32 to 54%).
