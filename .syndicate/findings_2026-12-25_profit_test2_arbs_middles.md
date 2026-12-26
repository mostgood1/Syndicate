# Profit test 2: arbitrage and middles (2026-12-25)

Rules: `.syndicate/prereg_2026-12-25_profit_tests_1_3_2.md`. Scripts: `scripts/evaluation_feeds/profit_tests/arb_*.py`.
Data: change-only quote log, 73 days (10.4 weeks), six sports, pregame and live split by kickoff. Lock is net of exchange fees.
"Persisted" = both legs fresh (book clock within 300 s), still present at the next capture, lasted 60 s or more.

| | Pregame | Live |
|---|---|---|
| Persisted records / distinct sets | 639 / 510 | 21,654 / 14,845 |
| Lock median | 1.07% (>=2%: 129 records) | 4.17% |
| Quote-age gap between legs, median / p90 | 45 s / 184 s | 82 s / 221 s |
| Sets needing only DraftKings + Fanatics | 5 | 470 |
| Sets with at least one DK/FD leg | 79 | 6,618 |
| Sets with an exchange-style leg (kalshi, polymarket, prophetx, novig, betopenly...) | 376 | 7,459 |

Pregame validation against the other books' consensus (leg within 6 pts of median, >=3 other books): 478 valid, 125 unverifiable, 36 invalid
= 374 sets, 35.9 per week, median lock 0.96%, max 3.72%; 365 of 478 are college football.

Verdict: the count rule (>=20 a week) is met on paper, but the locks are about 1%, nearly all sit on exchange-style books Amyn does not bet,
and a change-only log cannot prove a price was takeable. Only 5 pregame sets use DK+FD alone. Live arbs are stale quotes around score changes
(e.g. a 14.6% "lock" with quotes 231 s apart), not profit. Middles are not locked profit and are not reported as a pass.

## Change-only log caveat (added 2026-12-25 after the strategy-hunt thread's finding)
The quote log records price changes, not removals, so a market a book has closed still looks open until its next change. This only inflates results. Effect on these tables:
live arbs (14,845 sets, median lock 4.17%) are the clearest case and were already read as stale or suspended quotes; test 1 live (+11.0% at the flagged price, -5.5% at the next recorded quote) is likewise biased upward;
pregame arbs could be a closed pregame market near kickoff, which is why they are called "not proven takeable". None of the verdicts is "edge", so none can flip. No re-run is needed.
A fresh-quote check (re-recorded within 20 s, or named in `books_key`) would be required before any live number here is used as evidence of an edge.
