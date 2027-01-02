# Nightly grader design (2027-01-02) — proposal only; nothing scheduled (any scheduled job needs Amyn's yes)

Goal: every morning, with no AI credits, grade yesterday's games for every sport with the SAME shared grader (`scripts/evaluation_feeds/pregame_gap_grader.py`) and add them to a running record file (new file name per version, never overwritten).

## Inputs per sport (as-published only: the number's own stamp is before kickoff; never a file time)
| sport | source of the stamped number | status |
|---|---|---|
| college football, NFL | weekly projection files, last version before kickoff (age under 7 days = record; older or Monday files = "rebuilt") | works |
| NBA, men's college, NHL | daily cheat-sheet builds (`game_lines[].projected`, `generated_at`) and stamped h2h rows (`check.p_model`) | works; last sheet before kickoff |
| women's college | `pregame_sim` files (mean / calibrated / raw) | works; few lines |
| soccer | `recommendations_prekickoff_*` (soccer_prekickoff_freeze_v1: frozen per match, `frozen_at`) | works; totals quoted by one book only |
| MLB, WNBA | sims exist (MLB 68 days from 05-28, WNBA from May) but the recorder's game lines start 09-30; no stored lines for the regular season | cannot grade the season |

## Steps (all read-only on fleet data via the read-only link; heavy work at low priority, 1-7 AM CT kept light)
1. Fetch yesterday's stamped numbers, quotes and ESPN finals (one day each).
2. Build frames; run `guard()` (drops any number written at or after the start; flags a number that beats the line by an implausible margin on 100+ games).
3. Grade: spread/total/moneyline cells by gap band, accuracy vs line, info slope, Brier for win probability; Fanatics first, then DraftKings.
4. Tag table (rest, favorite size, month, lead, home/road) and a weekly candidate finder that counts EVERY split looked at.
5. Write `season_record_cards_vN.json` (new name), a plain two-sentence summary per sport, and a flags file.
6. Model-fix loop: a fix goes off by default, is tested on held-out games, and follows the registered drop rule (Amendment 5 style: pass mark and sample size written first).

## Rules it must keep
- Rebuilt numbers (ratings rebuilt after the game, Monday files) are labelled "rebuilt after the game" all the way to the card; ratings need a date cutoff before that game.
- Split at loads that changed the number (batch list in deploys.md); lead with the part after.
- Held-back slates stay closed until their date.
- A bet that loses more than the vig is not an edge; small cells are not findings.

## What it needs from others
- Collector: save, before kickoff, per game: event id, game id, home/away, kickoff, our margin/total/win prob raw and served, `generated_at`, anchor weight/version; keep one frozen file per game for every sport (soccer already does this).
- Recorder: soccer totals at Fanatics, DraftKings, FanDuel; MLB/WNBA regular-season game lines.
- Amyn: yes to schedule (one cron on the laptop, low priority, about 15 minutes a night); yes to buy MLB/WNBA regular-season line history (cost not yet priced).
