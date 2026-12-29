# Fanatics coverage map from saved quotes (2026-12-29)

Source: the fleet's `<sport>_source/tracking/book_quotes` (December files; NBA and NFL from the laptop ledgers, Oct to Dec). Share = events with at least one saved Fanatics quote of that kind, over events with any quote of that kind; DK = the same for DraftKings. Age = median seconds between the book's own update time and our capture.

**Women's college basketball: the PROVIDER is the gap, settled.** 0 Fanatics rows on 54 of 54 days; the historical snapshot of 2026-12-28 23:45Z (3 women's games in play, Amyn had a Fanatics under 129.5 up) lists live totals from BetMGM, BetRivers, Bovada, DraftKings and no Fanatics. 02-01 snapshot (last season) did carry Fanatics live (3 of 3 games).

| sport | game lines pregame / live (full game ML, spread, total) | halves / quarters | props | owner of the gap |
|---|---|---|---|---|
| men's college (25 days) | 99% / 99% (DK 91-100%), age 24 to 32 s | halves 0% (DK 98-100%) | none carried | halves: provider (no Fanatics half lines returned) |
| women's college | 0% / 0% (DK 71% pre, 23-44% live) | 0% | none | provider |
| NBA (31 days) | 100% / 100%, age 0 s | halves ML 100%, half and quarter spread and total 0%; quarter ML 100% | pregame points, rebounds, assists, threes, PRA, double-double 100%; points+assists, points+rebounds, rebounds+assists, steals 0%; live assists 36% | provider (not returned) |
| NFL (26 days) | pregame 71% (DK 100%), live 97-99% | halves and quarters 24-25% (quarter ML 59% live) | anytime TD 100%, yards/receptions/attempts 100% pregame; interceptions 0%; live passing attempts 2% | partly provider (game-by-game); pregame 71% to check per week |
| NHL (26 days) | 100% / 100% | period lines: Fanatics 0% (DK 100% on spreads/totals) | SOG 96% pregame, 46% live; goals, assists, points, saves 0% | provider |
| college football (15 days) | pregame 95% (DK 98%), live 100% | quarter lines 97-100%, half totals 26-28%, half ML 0% | anytime TD 100% pregame, 16% live; no yards props at either book | provider |
| soccer (29 days) | 3-way ML pregame 11% (DK 12%), live 90%; spreads and totals none at either book | none | anytime scorer 24% (DK 88%) | provider for the gap vs DK |

Saved but lost before the picks? Checked the PREGAME book grid (what the bet slip reads) for 12-29: men's college main lines carry a Fanatics cell on 64% of DraftKings' fresh cells (13% absent, 24% stale: Fanatics no longer quotes that exact number), NHL 100%, NBA 67%. The grid is not dropping Fanatics; it requires the SAME line (`book_quote`), and a pick made at DraftKings' number often has no Fanatics number there. Live picks use the in-play path; I could not measure it from files (the in-play grid files are 350 to 470 bytes except for NBA 12-28), so the live half of the 19% remains a lead, not a finding.
