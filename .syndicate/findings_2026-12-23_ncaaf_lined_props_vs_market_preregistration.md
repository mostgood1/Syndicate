# NCAAF lined player props (5 priced markets) vs the de-vigged book: PRE-REGISTRATION (written 2026-12-23 before any lined-prop outcome is read)

Lane ncaaf-props-owner. Read-only, one result per market. Same data and method family as the Anytime TD study (`findings_2026-12-23_ncaaf_atd_vs_market*.md`).

## Markets
Receiving Yards, Rushing Yards, Passing Yards, Receptions, Passing TDs (the five the shipped artifact projects). Passing Attempts (unmodelled) and Anytime TD (done) are out.

## Data
- Quotes: this PC's frozen old fleet `ncaaf_source/tracking/book_quotes/2026-*.jsonl.gz` (329,193 lined-prop lines for these markets), pregame only (captured_at < commence_time), each book's LAST capture per (player, market, line, side).
- Model: the production artifact `ncaaf_prop_projections_2026_wkN.json` for the game's own week (the file the board join read), `prob_over(entry, line)` exactly as shipped; players joined by normalised name, a name appearing twice in one artifact is skipped (counted). A unit whose artifact `generated_at` is after kickoff is dropped (counted).
- Outcome: stats snapshot rows of the game (ESPN event id = snapshot game_id, matched as in the ATD study); stat > line = over, < line = under, == line = push (dropped); a player with no snapshot row = VOID (DNP rule).

## Fair price (two-sided, so a real de-vig)
Per book: devig(over, under) at the SAME line (proportional); fair_over = mean across books of per-book fair over prob (probabilities, never medians of prices). Unit line = the modal line across books; books at other lines are ignored for that unit. A unit needs >= 1 two-sided book at the modal line.

## Split and test
FIT = games in weeks <= 8; TEST = weeks 9-15, touched once after the fit choice is frozen. Weeks 14-15 are thin in the snapshot; counts reported. Per market, on TEST: paired Brier of model p_over vs fair_over on over outcomes, game-clustered bootstrap 95% CI (2,000 reps). Also candidate B per market: blend w*model + (1-w)*fair, w in {0,.1,...,1} chosen on FIT Brier.

## Bar (fixed)
A market "holds up" only if, on TEST with >= 30 games, the shipped model's paired Brier difference vs fair has CI upper < 0 (model beats the market), or B's has CI upper < 0 with w >= 0.5. Otherwise no market claim; no market is dropped, and per-line cells are leads only. A model that is worse than the market on average but has a better cell (e.g. a role or price band) is reported as a lead, not a result. Passing TDs / Passing Yards with < 30 TEST games report "no verdict".
