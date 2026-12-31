# Fanatics live NBA props vs the other books (12-30 recorded quotes)

Descriptive only. Source: fleet `nba_source/tracking/book_quotes/2026-12-30.jsonl`, player markets, 6 games (12-30 US date), live = captured after commence time. The log records changes, so a "quote" is a change.

- 3,248 Fanatics live over quotes; 2,827 comparable with at least one of FanDuel / DraftKings / Bovada / ESPN Bet / BetMGM / bet365 updated within the previous 120 s.
- Quote age (captured minus book_updated_at): median 36 s, p90 65 s, p99 147 s.
- Line vs median of the others: same 70.3%, Fanatics higher 11.0%, lower 18.7%; median abs gap 0, p90 1.0 point. Points props are 85% of quotes (775 of 2,412 differ).
- Same-line over price: n 2,391; Fanatics' implied probability is lower than the others' by 0.35 points on average (median 0.54); cheaper 50.8%, dearer 27.5%. Under side and results not examined.
- Coverage: of 778 live prop lines the others offered, Fanatics also offered 250 (32%).
- Credits: The Odds API counts each group of up to 10 bookmakers as one region; the live NBA list has 4 (pregame NBA props list already has 10 including Fanatics), so a fifth book costs nothing extra (docs read; not measured on the live endpoint).
- The live tick's default `LIVE_PLAYER_PROP_BOOKMAKERS` is fanduel, draftkings, betmgm, bet365 (nba and wnba `live_tick/tick.py`); the fleet env may override it (not readable from the dev box).
- Not proven: nothing here says Fanatics' prices beat the market after fees, or what happens at settlement.
