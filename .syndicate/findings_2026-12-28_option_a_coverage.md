# Ask option A: how often does it open a ticket, and which test blocks most legs?

Script: `scripts/ask_option_a_backtest.py` (run on the DraftKings over/under pairs of 2026 weeks 4-15, 175 games, 22,578 lines). Everything as of before kickoff
(his last-6 average, the defense's last-6 yards allowed ranked that week, the schedule line's total and margin, the book's de-vigged over chance).
Approximation: the live rule ranks defenses by yards per pass/carry; this ranks per-game yards allowed. The cutoffs (rank 23+, 15% cushion, total 41, 6.5-point underdog, book 45%)
are JUDGMENT CALLS, not fitted; the variants move one thing at a time and were not chosen by results.

| version | games opening a ticket | legs per opening game (1/2/3) | opening legs | hit vs book said |
|---|---|---|---|---|
| A as built (matchup must help) | 147 of 175 (84%) | 18 / 27 / 102 | 758 | 53.8% vs 53.8% |
| V1 matchup only needs to be not tough (rank 11+) | 167 (95%) | 10 / 19 / 138 | 1,231 | 53.8% vs 53.9% |
| V2 a tough matchup is a stated risk, not a block | 172 (98%) | 6 / 10 / 156 | 1,768 | 55.8% vs 54.1% |

First test to block a line (A, of 22,578 over lines): role (his average is under the line) 8,647; tough matchup 5,228; matchup does not help 3,989; low total 1,058; book under 45% 99; big underdog 67.
So the role test blocks most lines, which is football (a line sits near the middle of what a player does, about half have an average under it), and the matchup test blocks the next most.

Read: on past slates with a full DraftKings list, A opens a ticket on most games (84%), most with 3 legs. Tonight's NYG@DET opening none is not typical: the candidate file has only 9 player-prop lines
(Monday night, thin list) and the Lions' pass defense is 3rd best, which blocks the pass catchers. Hit rates sit on the book's chance (as the football-reasons test found): option A adds no edge, it only
changes how legs are picked and which number is shown.

Tonight, NYG@DET, softer matchup versions (`ticket_talk.MATCHUP_MODE`, default "helps"):
- helps (as built): no ticket.
- not_tough (rank 11+ is enough): Gibbs 21+ carries -115, book 50% (ours 35%); an average run defense, so no help either way, but he averages 21.5 carries (4 of 6 over 21).
- risk (tough matchup shown as a risk on the leg): Gibbs 21+ carries -115 (book 50%), Skattebo 2+ catches -103 (47%), Likely 5+ catches -149 (57%); the two pass-catchers carry "a tough defense, which works against the over"; all 3 together 13% by the book's chances.

Not tuned. If Amyn wants more tickets, `not_tough` is the football-smallest relaxation (an average defense is not a reason against).
