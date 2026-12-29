# Profit test 4 and 4b: our correlation model vs Kalshi combo prices (2026-12-25): CLOSED, count too thin

Rules: `prereg_2026-12-25_profit_test4_combos.md` (with A1), `prereg_2026-12-25_profit_test4b_nba_book_legs.md`. No outcome or price was scored.
Prior art: E4 Stage 2 and A5 (`findings_2026-11-24_e4_a5_pregame_prints.md`) already read the SIM joint on NBA same-player and soccer combos: no edge on YES.

Population: 17,309 settled two-leg same-game Kalshi combos 10-31..12-20 (3,130 NBA props, 14,179 soccer), from the fleet capture, timestamped trades.

Test 4 (Kalshi single-leg quotes as the legs): NBA 0 usable (every combo has points+rebounds+assists; the log holds no Kalshi rows for it); soccer 302 combos / 90 games
(result + total goals only; 8,797 games not found in the quote log, 1,255 with BTTS legs). Our measured copula has no soccer cells, so the model cannot be read there.

Test 4b (sportsbook no-vig legs for the NBA combos, exact line, >=2 books each leg within 30 min before the print): **12 combos / 10 games** (all same-player);
looser rule (any age, recorder alive): 69. Reason: 2,311 of 3,130 have a leg whose exact line no book quoted (Kalshi thresholds step in fives; books quote one main line).
Gate was 300 over 60 games: CLOSED.

What would make it readable: a Kalshi recorder for NBA/NFL props including points+rebounds+assists, or books' alternate-line ladders. Scripts: `scripts/evaluation_feeds/profit_tests/combo_*.py`.
