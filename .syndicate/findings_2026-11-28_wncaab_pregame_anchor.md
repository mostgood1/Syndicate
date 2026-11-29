# Findings 2026-11-28 — WNCAAB games with no pregame line, so no live lane (lane `wncaab-pregame-anchor-capture`)

User, 11-28 ~7:05 PM CST: "Yes, diagnose it", to "Diagnose the WNCAAB pregame line gap here?". The diagnosis is read-only.
All times are UTC unless marked CST. Readers are in `scripts/rail_monitor/wncaab_pregame/`; outputs are in
`C:\tmp\railmon\wncaab_pregame\`.

## Verdict (7:14 PM CST 11-28)

**The capture is not the cause. The books post no line for these games until the game is under way.** A WNCAAB game
with no market line before its first play gets no live lane, and that is the anchor rule working as designed
(user 2026-11-03, "Anchor them").

- **H1 (sweep cadence): FALSIFIED.**
  - On 11-28, WNCAAB sweeps ran every 5-10 min until 16Z, then about every 50 s (60-74 runs an hour).
  - The last sweep that carried pregame events came 0-11 min before each tip.
  - Two games had a book line updated 12-18 s before the listed time: Quinnipiac @ Wake Forest and Tennessee St @
    South Carolina. Each was captured 25-30 s after the listed time, which was still before the first play, and both
    got a live lane.
- **H2 (books post late): CONFIRMED.**
  - On 11-28, 9 of 20 WNCAAB games got no live lane. Every one of the 9 is a game no book posted a full-game spread for
    before tip.
  - Our capture's first spread came from one book, mostly BetRivers, 0.7-49 min after the listed tip. That book's own
    `book_updated_at` was also after the tip.
  - OddsAPI's historical snapshots in four regions (us, us2, eu, uk), taken 5-10 min before the tips, show no book
    anywhere carrying 8 of these 9. The ninth, Liberty @ Lehigh, tipped between snapshots.
- **H3 (filed under another date's shard): FALSIFIED.** 0 of 126 priced games had a pre-tip spread only in another
  date's file. The anchor reads only the live date's file. Some anchored games also had rows in the 11-29 file, from
  look-ahead runs, but each had its own date's rows too.
- **H4 (other regions; added during the test, written here before its read): FALSIFIED for the unanchored set.** Our
  capture asks for US books, plus Kalshi and Polymarket. At the snapshots, 0 of the 9 unanchored games carried a
  pregame spread in any region.
  - The one non-US pregame line was UK William Hill on Tennessee St @ South Carolina at 19:25:36Z. That game anchored
    anyway, on a US book.
  - Every other pregame event listed in any region also had a US book.

## The rate, 11-21..11-28 (Central tip days, classed by the listed tip)

Reader: `anchor_gap.py 2026-11-21 2026-11-28 2026-11-28`, output `anchor_gap_1128.txt`.

| tip day | games | pre-tip spread in own file | only in another file | a book updated before tip, captured after | book first after tip | never a spread |
|---|---|---|---|---|---|---|
| 11-21 | 6 | 6 | 0 | 0 | 0 | 0 |
| 11-22 | 14 | 13 | 0 | 0 | 1 | 0 |
| 11-23 | 18 | 12 | 0 | 3 | 0 | 3 |
| 11-24 | 20 | 12 | 0 | 1 | 6 | 1 |
| 11-25 | 14 | 8 | 0 | 2 | 4 | 0 |
| 11-26 | 12 | 8 | 0 | 1 | 3 | 0 |
| 11-27 | 26 | 18 | 0 | 0 | 8 | 0 |
| 11-28 | 20 | 9 | 0 | 2 | 9 | 0 |
| **all** | **130** | **86** | **0** | **9** | **31** | **4** |

- These are the games with a WNCAAB row in our quote log. Women's D-I has about 94 games a night, and books price
  about 14 of them (state_basketball, 2026-11-07). The other ~80 never reach this table.
- **Of the 126 priced games, 31 (25%) had no line before tip anywhere we capture.** Those are the games with no live
  lane.
- The 9 "updated before, captured after" games are classed by the LISTED time. The anchor's cutoff is the actual first
  play (`live_resim.closing_home_margin`), which comes later. On 11-28 both such games got a live lane (live gameline
  ledger, `ledger_games.py`, 11 games). So the table understates anchoring by up to 9 games over the 8 days. Only
  11-28 was checked per game.
- First spread book for the 40 games not anchored by the listed time: BetRivers 35, FanDuel 2, Bovada 2, BetMGM 1
  (`books.py`, `books_1128.txt`). BetRivers opens in-play lines on games no book priced pregame.

## 11-28 per game

| game | tip | live lane | why |
|---|---|---|---|
| North Dakota St @ McNeese | 17:00 | no | first spread 17:02:13, book +1.6 min after tip; no book in any region at 16:50:36 |
| George Mason @ Providence | 17:00 | no | first 17:05:19 (+5.3); none at 16:50:36 |
| Boise State @ Missouri | 18:15 | no | first 18:17:24 (+2.4); none at 18:10:36 |
| Indiana @ Georgia Tech | 18:30 | no | first 18:31:46 (+1.8); none at 18:10:36 |
| Boston College @ BYU | 19:29 | no | first 19:30:22 (+1.4); none at 19:25:36 |
| Liberty @ Lehigh | 21:00 | no | first 21:06:51 (+6.9); 4 pre-tip rows, none a spread |
| CSU Bakersfield @ Arizona St | 21:30 | no | first 21:35:43 (+5.7); 4 pre-tip rows, none a spread; listed with no spread at 21:25:36 |
| Columbia @ Hawai'i | 22:00 | no | first 22:49:25 (+49.4); none at 21:25:36 |
| Harvard @ Pittsburgh | 23:30 | no | first 23:42:16 (+12.3); none at 21:25:36 |
| Quinnipiac @ Wake Forest | 19:00 | **yes** | a book updated 18:59:48, captured 19:00:30, before the first play |
| Tennessee St @ South Carolina | 19:30 | **yes** | a book updated 19:29:42, captured 19:30:22; UK William Hill had it at 19:25:36 |
| the other 9 | | **yes** | a pregame spread in their own file, 3.6-630 min before tip |

## Correction to the rail monitor's 11-28 flag answer

The 11-28 rail findings said "7 of the 15 WNCAAB games tipping 11-28 have NO pregame full-game spread in any file".
Two of those seven, Wake Forest and South Carolina, did get a live lane: their lines arrived seconds before the
listed time and before the first play. That reader also read only the 11-27 and 11-28 files. Per game against the
live gameline ledger, the corrected count for the whole day is 9 of 20 with no live lane, all of them games with no
book line before tip.

## What could change it (not built; each is the user's call and a betting change)

1. **Nothing (the rule as designed).** No market close, no live price. The rail card says `no_margin_anchor` since the
   11-28 label fix (`a2c9d9afa`).
2. **Anchor on the first in-play line.** For a game with no pregame close, use the first full-game spread captured in
   the first few minutes, backed out to a pregame-equivalent with the score and time left at capture.
   - It needs a test first: on the 86 anchored games, compare the anchor that rule would give with the real close.
   - It would reach the 31 (25% of priced) games. BetRivers alone would set most of those anchors.
3. **Price unanchored (raw sim).** This reverses the 2026-11-03 "Anchor them" decision.

More regions or a faster sweep would not help these games: no region had them, and the sweep already runs about every
50 s.

## Cost of the probes

- OddsAPI: one current call, 4 credits, at 01:12:24Z 11-29. There were no upcoming WNCAAB lines in any region at
  7:12 PM CST.
- Four historical snapshots, 40 credits each (16:55, 18:12, 19:27 and 21:27Z asked). **164 credits in all.**
- The key was read from the fleet env layer inside the script and never printed.
