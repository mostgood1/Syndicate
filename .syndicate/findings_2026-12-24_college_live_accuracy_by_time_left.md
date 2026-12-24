# Does our live number beat the market more at some points of a college game? (12-08..12-21, ncaab-games owner; read-only, betting change no)

Script `scripts/live_time_accuracy.py` (any sport; pre-registration block in its docstring: fixed 4-minute blocks, gap bands 3-6/6-10/10+, fresh state <= 120 s and quote <= 30 s so stale scores cannot pose as a time effect, discovery = first half of dates, confirmation = second half, Benjamini-Hochberg q 0.10, cluster by game). Forward cells (12-22 on) are unread: the script refuses --end on or after 2026-12-22 for ncaab and wncaab. ROI is at the no-vig FAIR price (flags carry no shown price).

## Men's
# ncaab: live accuracy by minutes left (fresh state <= 120 s, quote <= 30 s)

Dates ['2026-12-08', '2026-12-21']; confirmation from 2026-12-15; 10 discovery cells tested (BH q=0.1); patterns confirmed: 1.

| market | min left | flags | games | hit-fair pp | se | Brier skill | ROI at fair |
|---|---|---|---|---|---|---|---|
| ml | 36.0-40.0 | 156 | 151 | +1.9 | 3.2 | -0.013 | -5.5% |
| spread | 36.0-40.0 | 175 | 118 | +15.5 | 4.4 | +0.058 | +30.8% |
| spread | 32.0-36.0 | 142 | 101 | +10.3 | 4.3 | +0.039 | +20.2% |
| spread | 28.0-32.0 | 107 | 78 | +1.6 | 5.8 | -0.012 | +2.6% |
| spread | 24.0-28.0 | 111 | 78 | -8.4 | 5.8 | -0.042 | -16.8% |
| spread | 20.0-24.0 | 119 | 87 | +13.5 | 5.1 | +0.049 | +28.5% |
| spread | 16.0-20.0 | 69 | 53 | -0.8 | 6.9 | -0.004 | -1.9% |
| spread | 12.0-16.0 | 107 | 79 | +15.2 | 4.9 | +0.058 | +30.3% |
| spread | 8.0-12.0 | 109 | 77 | +1.9 | 5.7 | -0.006 | +3.4% |
| spread | 4.0-8.0 | 134 | 96 | +19.0 | 4.1 | +0.087 | +37.6% |
| spread | 0.0-4.0 | 72 | 57 | +4.8 | 6.1 | +0.026 | +8.6% |
| total | 36.0-40.0 | 225 | 123 | -1.6 | 5.1 | -0.023 | -3.0% |
| total | 32.0-36.0 | 135 | 84 | -4.5 | 6.1 | -0.038 | -9.4% |
| total | 28.0-32.0 | 115 | 74 | -7.1 | 5.7 | -0.048 | -14.4% |
| total | 24.0-28.0 | 110 | 72 | -3.1 | 6.2 | -0.035 | -6.8% |
| total | 20.0-24.0 | 108 | 67 | +9.1 | 5.7 | +0.030 | +17.0% |
| total | 16.0-20.0 | 42 | 30 | +14.8 | 7.7 | +0.057 | +29.7% |
| total | 12.0-16.0 | 99 | 57 | +3.0 | 5.9 | +0.006 | +6.2% |
| total | 8.0-12.0 | 103 | 72 | -3.7 | 5.8 | -0.028 | -8.7% |
| total | 4.0-8.0 | 97 | 68 | +0.9 | 6.2 | -0.019 | -0.1% |
| total | 0.0-4.0 | 122 | 81 | +16.8 | 4.6 | +0.097 | +31.4% |

First half vs second half of regulation (pooled gaps; |z| < 2 = no time effect to speak of):

| market | first half hit-fair | n | second half | n | early - late | z |
|---|---|---|---|---|---|---|
| ml | +2.9 | 197 | -14.5 | 1 | +17.4 | +6.8 |
| spread | +7.7 | 654 | +9.5 | 491 | -1.8 | -0.5 |
| total | -1.7 | 693 | +5.8 | 463 | -7.4 | -1.7 |

Patterns (BH-passed in discovery, same sign and one-sided p < 0.10 in confirmation):
- spread [36.0, 40.0] min left, gap (3, 6): discovery +14.9 pp (n 80), confirmation +15.2 pp (n 55)

Stale stratum (state age > 120 s or quote age > 30 s), same blocks, recorded for contrast only:

| market | min left | flags | hit-fair pp | Brier skill |
|---|---|---|---|---|
| ml | 36.0-40.0 | 158 | +3.2 | -0.021 |
| ml | 32.0-36.0 | 45 | -2.6 | -0.059 |
| spread | 36.0-40.0 | 705 | +5.0 | +0.010 |
| spread | 32.0-36.0 | 685 | +2.3 | -0.004 |
| spread | 28.0-32.0 | 552 | +3.0 | +0.007 |
| spread | 24.0-28.0 | 505 | +3.3 | -0.002 |
| spread | 20.0-24.0 | 665 | +1.8 | -0.001 |
| spread | 16.0-20.0 | 410 | +6.4 | +0.014 |
| spread | 12.0-16.0 | 554 | +3.7 | +0.000 |
| spread | 8.0-12.0 | 463 | +0.1 | +0.001 |
| spread | 4.0-8.0 | 574 | +1.3 | -0.013 |
| spread | 0.0-4.0 | 148 | +13.5 | +0.067 |
| total | 36.0-40.0 | 918 | -3.5 | -0.030 |
| total | 32.0-36.0 | 636 | -3.5 | -0.022 |
| total | 28.0-32.0 | 629 | -4.8 | -0.036 |
| total | 24.0-28.0 | 548 | -2.5 | -0.015 |
| total | 20.0-24.0 | 601 | -3.5 | -0.018 |
| total | 16.0-20.0 | 364 | +0.5 | -0.021 |
| total | 12.0-16.0 | 515 | -0.9 | -0.021 |
| total | 8.0-12.0 | 427 | +1.0 | -0.015 |
| total | 4.0-8.0 | 521 | +6.0 | +0.017 |
| total | 0.0-4.0 | 492 | +12.2 | +0.057 |
## Women's
# wncaab: live accuracy by minutes left (fresh state <= 120 s, quote <= 30 s)

Dates ['2026-12-08', '2026-12-21']; confirmation from 2026-12-15; 1 discovery cells tested (BH q=0.1); patterns confirmed: 0.

| market | min left | flags | games | hit-fair pp | se | Brier skill | ROI at fair |
|---|---|---|---|---|---|---|---|
| total | 36.0-40.0 | 194 | 104 | +9.3 | 4.9 | +0.032 | +18.7% |
| total | 32.0-36.0 | 147 | 88 | +14.3 | 5.4 | +0.031 | +27.6% |
| total | 28.0-32.0 | 120 | 77 | +10.0 | 5.7 | +0.027 | +21.2% |
| total | 24.0-28.0 | 91 | 65 | -8.2 | 5.4 | -0.073 | -16.6% |
| total | 20.0-24.0 | 108 | 69 | +12.1 | 6.2 | +0.069 | +24.0% |
| total | 16.0-20.0 | 61 | 42 | -4.3 | 8.2 | -0.087 | -8.3% |
| total | 12.0-16.0 | 72 | 46 | +14.1 | 6.6 | +0.089 | +26.7% |
| total | 8.0-12.0 | 75 | 53 | +2.3 | 5.9 | -0.004 | +3.4% |
| total | 4.0-8.0 | 63 | 49 | +1.8 | 6.4 | +0.034 | +1.5% |

First half vs second half of regulation (pooled gaps; |z| < 2 = no time effect to speak of):

| market | first half hit-fair | n | second half | n | early - late | z |
|---|---|---|---|---|---|---|
| spread | +12.2 | 80 | -6.5 | 60 | +18.7 | +2.2 |
| total | +8.6 | 660 | +1.5 | 308 | +7.1 | +1.7 |

Patterns (BH-passed in discovery, same sign and one-sided p < 0.10 in confirmation):
- none: no time effect survives the multiplicity and confirmation rules.

Stale stratum (state age > 120 s or quote age > 30 s), same blocks, recorded for contrast only:

| market | min left | flags | hit-fair pp | Brier skill |
|---|---|---|---|---|
| spread | 36.0-40.0 | 67 | +14.5 | +0.056 |
| spread | 32.0-36.0 | 71 | +19.2 | +0.086 |
| spread | 28.0-32.0 | 52 | +14.1 | +0.018 |
| spread | 24.0-28.0 | 60 | +11.3 | +0.037 |
| spread | 20.0-24.0 | 97 | +13.3 | +0.063 |
| spread | 16.0-20.0 | 52 | -7.6 | -0.021 |
| spread | 12.0-16.0 | 63 | +1.2 | -0.011 |
| spread | 8.0-12.0 | 67 | -18.6 | -0.084 |
| spread | 4.0-8.0 | 83 | -3.3 | -0.023 |
| total | 36.0-40.0 | 707 | +3.5 | -0.009 |
| total | 32.0-36.0 | 500 | +3.5 | +0.004 |
| total | 28.0-32.0 | 436 | +7.7 | +0.051 |
| total | 24.0-28.0 | 371 | +3.9 | +0.025 |
| total | 20.0-24.0 | 403 | +9.1 | +0.043 |
| total | 16.0-20.0 | 281 | +6.5 | -0.011 |
| total | 12.0-16.0 | 312 | +6.2 | +0.001 |
| total | 8.0-12.0 | 265 | +10.3 | +0.058 |
| total | 4.0-8.0 | 260 | +2.4 | -0.008 |
| total | 0.0-4.0 | 139 | -6.4 | -0.184 |

## Reading
- Men's totals and women's totals/spreads: no time effect that survives multiplicity and confirmation (the plain first-half vs second-half test: men's totals -7.4 pp early minus late, z -1.7; women's totals +7.1, z +1.7; women's spreads +18.7 on 140 flags, z +2.2 and not a confirmed cell).
- Men's spreads are positive at almost every point of the game on fresh state (+8 to +9 pp pooled in both halves, early minus late -1.8, z -0.5): the edge is NOT a particular time, it is fresh state (see the state-age finding). One cell survives: men's spreads in the first 4 minutes, gap 3-6 pp, +14.9 discovery (80 flags) and +15.2 confirmation (55). It is one of 10 discovery cells and a small, early-game cell; it needs its own written rule on new games, not a load.
- Moneyline: only first-sighting flags before 32 minutes left exist; Brier skill is negative (model worse than the market) on 156 men's flags.
- The 0-4 minute men's totals block (+16.8 pp pooled, Brier skill +0.097, 122 flags) and the 4-8 minute spread block (+19.0) look strong but are NOT tested: no gap band in them reaches 40 flags in the discovery half, so no cell was scored and no multiplicity correction applies. The stale stratum shows the same late total effect (+12.2 at 0-4 minutes), so it is not a freshness artefact. It is the first thing to register as a written rule on new games (men's totals, last 4 minutes), with the endgame-freshness gate in mind.
- Brier skill is mostly tiny and negative on totals before 20 minutes left: the model has no advantage on live totals in the first half in men's.
