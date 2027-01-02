# Pre-registration: men's college late 16-19 lead under, forward paper test (registered 2026-12-31 ~22:00Z)

Paper only. No alert, no rule change, no betting change.

## Found looking back (NOT proof)
Found by reading lead bands x time windows x two sexes x with/without our number x named books (well over 100 cuts), on 2026-11-09..12-31 men's college readings. Seen: men's, 6:00 or less left, lead 16-19, our live total 3+ under the middle book, under at +45 s, quote seen after the reading, first reading per game: **+38.4% [+13.5, +62.1] on 40 games** at the middle book; Fanatics +13.3% [-18.3, +43.9] on 31 games. Pieces: 16-17 +32% (28 g), 18-19 +59% (14 g). Whole-game men's 16-19 any gap: about -2%.
**Plan-on figure after shrinking: about +10% (plausible -5 to +20%).** Basis: the women's 300-rule search kept ~45% of the best in-sample figure on left-out games, and this cut was picked among many more.

## Rule (frozen)
Men's college basketball, live, full game, 2nd half. First reading per game with 360 s or less left in the game, lead 16 to 19, and our re-sim total >= 3 under the middle book's main line (>=3 US books, quotes <=300 s, excluding Kalshi/Polymarket/Pinnacle). Take the UNDER at the book's own line and price using a quote captured after the reading and >=45 s after it. Readings with a lagging-header score or as_of lag >90 s dropped. Games after this commit only. Flat 1 unit, push void, ESPN final incl. overtime.
Records: middle book (verdict); Fanatics (own line, games/return/interval); DraftKings, FanDuel, BetMGM, BetRivers shown.
Read once at 60 games (min 60 on the middle book) or 2027-04-15, not before. Pass: middle book >= +10% with 95% game-clustered bootstrap lower bound > 0 and positive with the biggest 5% of wins removed. Fanatics needs 40 games for a verdict. Stop: below -20% over the first 25 games.

## Watch-only band (no pass bar, no verdict)
Women's full game, lead 18-19, any gap, under at the middle book, first reading per game, quote seen after the reading (+45 s), same quote rules. Seen: +12.8% [-5.7, +31.1] on 90 games (20-24 was +22.7% on 119). Logged to see whether 18-19 behaves like 20-24; read with the women's big-lead under test (60 games / 2027-04-15, not before 2027-01-05). Leads 15-17 also recorded for the slope.
