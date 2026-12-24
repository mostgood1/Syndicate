# WNCAAB live totals: the quarter offset is too small in Q3 and missing in Q4 (2026-12-24, ncaab-games owner; read-only, betting change no)

Data: 12-08..12-21 only (the model WITHOUT the offset, which loaded 12-22 09:39Z; no forward outcome read). Population: first live row per game x quarter with
the book's no-vig fair in 0.45..0.55, regulation games only (5 OT games dropped), 222 WNCAAB games with an ESPN final, 190-210 per quarter.
Script `scripts/wncaab_total_quarter_bias_read.py`. Points; se over games.

| quarter | model - line | model - final | line - final | 12-08..14 | 12-15..21 | offset now |
|---|---|---|---|---|---|---|
| Q1 | -0.58 (se 0.30) | -1.07 (1.05) | -0.49 (1.05) | -0.23 | -0.83 | none |
| Q2 | -1.74 (0.27) | -1.32 (0.93) | +0.42 (0.91) | -1.62 | -1.82 | 1.9 |
| Q3 | **-3.22 (0.23)** | -2.39 (0.73) | +0.83 (0.73) | -2.79 | -3.50 | 2.2 |
| Q4 | **-0.96 (0.17)** | -1.00 (0.49) | -0.04 (0.49) | -0.74 | -1.10 | none |

- **Q3 needs about 3.2, not 2.2.** The 12-11 fit (11-20..12-09) read -2.18; the next two weeks read -3.2, both weeks beyond 2.2 (-2.8, -3.5). This is the "recent Q3 bias
  about -3.45" in the brief. Residual with 2.2 in place: about -1.0.
- **Q4 has a bias now:** -0.96 against the line (+0.08 in the 11-20..12-09 fit), both weeks negative, and the book is unbiased against the finals (-0.04), so the
  model, not the book, is low. Q2 is stable at about -1.75 (the offset of 1.9 is right). Q1 -0.58 is 2 se and not acted on.
- Caveats: a per-quarter constant (as the code applies it) is crude; bias by remaining time rises from -1.1 (30+ min left) to -2.2 (20 min left) and falls to -0.6..-0.9 in
  the last 5 minutes. Rows at all ladder lines would mislead (a first read with them showed Q1 -1.3, Q4 -1.1): only the near-even first sighting is the book-relative read.
- **Proposed (a config, not code: the env helper already accepts quarters 1-4):** `SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET=2:1.9,3:3.2,4:1.0`. It changes served live totals
  probabilities, so it is a BETTING CHANGE for a window with Amyn's LOAD YES (next 2027-01-05 08:00Z..13:00Z), and it would change the gap B1F is graded on, so the
  B1F grade on 01-05 must be read first on the config it ran under (12-22 09:39Z: `2:1.9,3:2.2`).
- **Pre-registered check on 01-05 (before any B1F outcome is read for this):** run the script on flags first seen 12-22 09:39Z..01-04. PASS for keeping 2.2 / adding nothing:
  Q3 residual model-line within +-1.0. Expected from the table if nothing changed: about -1.0 in Q3, about -1.0 in Q4, about -1.7 + 1.9 = +0.2 in Q2. If so, load the refit.
