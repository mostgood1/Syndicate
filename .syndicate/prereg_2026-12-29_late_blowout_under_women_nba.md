# Pre-registration: the late-blowout under in women's college and the NBA (NEW tries, registered before any outcome)
Written 2026-12-29 ~02:00Z. Evaluation owner, for Amyn via the coordinator. Research-only; betting change: no. Rule family = `prereg_2026-12-29_w6_confirmation_and_past_seasons.md` (men's W6), transplanted by pace, not tuned.
## Rule
Full-game total UNDER, one book at a time, at the first recorder poll >= 30 s after the trigger; price counts only if re-recorded <= 20 s before the poll or named in `books_key`; book's MAIN line (over/under prices closest together); price after vig; push void; ESPN final incl. overtime.
- **Women's college:** trigger = first play in the 4th quarter with <= 5:00 left and margin >= 20 (ESPN clock and wallclock). Bet only if line - score at the trigger >= **19** (men's 21 scaled by points per minute: women's totals ~134 vs men's ~146, 21 x 134/146 = 19.3).
- **NBA:** trigger = first 4th-quarter play with <= 5:00 left and margin >= 20. Bet only if line - score >= **27** (21 x (228/48) / (146/40) = 27.3).
- No other parameter is changed. The thresholds are fixed here, before any count of priced games is read.
## Windows, pass mark, tries
Women's 2026-11-05 .. 2026-12-21; NBA 2026-10-20 .. 2026-12-21; 12-22 to 12-28 stays unopened as the confirmation read (one read, direction only). Counts of triggers and priced games are printed first (no outcome); then ONE outcome read.
PASS (direction worth a past-season test): lower 95% bound (game-clustered bootstrap, 2,000 draws, seed 20261229) > 0 on >= 60 distinct games; 30-59 games THIN (not read for a verdict); under 30 not read. FAIL: >= 60 games and upper bound < +2%.
Tries: women's (1) and NBA (1); each pooled over books with DraftKings and FanDuel reported beside it (secondary).
Note for the NBA: another thread read "S3" (Q4 at 6:00, lead 20+) on 43 priced games, none reaching its 30-game minimum in the confirm window; this rule differs (5:00, price gap condition, my own code).
