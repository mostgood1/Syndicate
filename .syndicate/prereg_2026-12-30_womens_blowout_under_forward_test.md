# Pre-registration: forward test of the women's college blowout under — written 2026-12-30 ~05:56Z (11:56 PM CT 12-29), before any 12-30 women's game

**The rule was shaped on this season's games.** The 2-6 minute window came from a hunt over 11-02..12-29 (PR 560) and the 3.8 points-per-minute rate from my own earlier women's rule (19 points at 5:00), both chosen after seeing this season. In this season's own saved quotes it earned +32.8% on 193 games at a 45 s entry (30+ leads +46.5% on 118; 20-29 leads +11.4% [-5.8, +28.9] on 75; .syndicate/data_2026-12-30_rebuild_wncaab_blowout.txt). That is a development result, not proof. Only games from 12-30 on count here.

## 1. Rule (frozen)
Women's college, 4th quarter, ESPN play-by-play. At a recorder poll of a sportsbook, the game qualifies for that book when 2:00-6:00 are left, the lead is 20 or more, the book's main full-game total is at least 3.8 points per minute left above the combined score, the under is priced -125 or better, and the line is under 60 s old by the poll's `captured_at` minus the latest `book_updated_at`, with both sides at the same line, and the book is listed in that poll's heartbeat. Nothing in overtime. First qualifying poll per game. Sportsbooks only (DraftKings, FanDuel, BetMGM, Caesars, BetRivers, Bovada, ESPN BET, Hard Rock, Fanatics); no Kalshi, Polymarket or other exchanges.
Which book: of the qualifying books at that poll, the one with the HIGHEST total (ties: best under price, then name alphabetical). One row per game.
Counted games: ESPN US game date 2026-12-30 or later.

## 2. Two records
Lead at the trigger decides: **30+** and **20-29**. Graded separately.
Entry (the headline return): the book's first listed recorder poll at least 45 s after the trigger, at the line and under price then standing; the game's official final including overtime; push void. No quote within 5 min = MISS (reported, not a bet). The trigger-moment return is shown beside it. For every row also log the line and price at 30 s and 60 s and the share where the line was unchanged.

## 3. Pass mark, minimum games, read date, stop rule
- Read ONCE per record, at its minimum games or on 2027-03-15, whichever is first. Weekly looks are descriptive only.
- Minimum games: 30+ 40; 20-29 60.
- PASS: lower 95% game-clustered bound (bootstrap, 2,000 draws, seed 20261230) above 0 AND return >= +5% at the 45 s entry.
- Under the minimum on 2027-03-15 = underpowered, not a pass or fail.
- STOP: return <= -20% over a record's first 30 games, and that record is no longer recommended until Amyn decides.
- Fanatics: our quote log has no women's Fanatics lines this season, so Fanatics cannot be a verdict book here. If Fanatics lines appear, log them as an extra line.

## 4. Not claimed
A pass is not a promise. The edge so far comes from one season of the same games it was shaped on; it concentrates in 30+ leads and the 20-29 band is not proven positive.
