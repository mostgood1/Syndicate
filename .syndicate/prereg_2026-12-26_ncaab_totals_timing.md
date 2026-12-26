PRE-REGISTERED 2026-12-26 (~12:15 PM CST), before any outcome of these spots was read. Basketball owner. Read only, betting change no.
A PASS changes nothing by itself and nothing here is called a bet. Amyn's two spots (cmsg 12-26 18:09Z): ~10:00 left in the first half, ~5:00 left in the game.

DATA (named, so the result says what it rests on). Men's NCAAB `live_gameline_ledger_<date>.jsonl` on the live box (read-only): rows with
market=totals, segment h1 (spot A) or full (spots B, C), state_period / state_clock_seconds / live_state_as_of / quote_updated_at / line / books_key.
The ledger holds the CONSENSUS line about once a minute. It does NOT hold DraftKings's or Fanatics's own price. So phase 1 grades against the
consensus line at a standard -110 both ways (a proxy, labelled as such); phase 2 re-runs on the per-book probe nights (12-29, 12-30, 01-02) at the
next real DraftKings/Fanatics line 15-45 s after the spot. Finals: ESPN corpus / scoreboard linescores (h1 = first-half points, full incl. OT).
Dates: DEV 12-08..12-14 (choose nothing but the window inside each spot), CONFIRM 12-15..12-21, FORWARD 12-27 onward (graded once, on or after 01-12).
The 12-22 21Z..12-26 flags belong to other registered reads and are not opened here.

SPOTS (one decision per game per spot: the FIRST ledger row at or after the spot with quote age <= 60 s and state age <= 120 s, else the game has no spot).
  A  first-half total, first row with clock <= 10:00 left in period 1 (window tried: 12:00..8:00; the primary is 10:00; the other cut points are sensitivity only)
  B  full-game total, first row with clock <= 5:00 left in period 2 (window tried 7:00..3:00; primary 5:00)
  C  full-game total at the A moment (the "does a full-game bet at 10:00 left in the first half look different" question)
Games reaching overtime are kept in B and C (the line settles on the final incl. OT) and ALSO reported alone.

WHAT IS REPORTED PER SPOT (every number with a game-clustered 95% interval, 2,000 bootstrap draws, seed 20270112, and the number of GAMES):
  1. over / under hit rate against the line at the spot, pushes dropped; units won at -110 (+0.909 win, -1 loss). 
  2. same split into the pre-listed SPLITS below.
  3. WAIT test: for each game, the line at the spot vs the line at the first later row with clock <= 8:00 (A) / <= 3:00 (B) with the same freshness
     rule. For the side a bettor would have taken, did waiting improve the number (a higher number for an over bettor is worse; lower number for under is worse)? Reported
     as mean change in points and the share of games where waiting was better, by split. (Consensus line; real-book version in phase 2.)
  4. FRESHNESS at B: the same hit rate split by state age at the spot (<=30, 30-60, 60-120 s) and by quote age (<=15, 15-60 s), to say how fresh our data must be.

SPLITS (the ONLY ones tested; these are the multiplicity the correction counts)
  A: pace-vs-shooting (points so far per possession bucket: terciles of (points/poss) minus the team-pair season mean, 3 cells), team fouls at the spot (either team >=5 vs none),
     who is within 2 fouls of the bonus (yes/no), lead size (<=5 / >5 at the spot), line band (<=130 / >130), venue (home / neutral).   = 12 cells
  B: margin (<=4, 5-10, >10), either team in the bonus (yes/no), trailing team already fouling (>=3 team fouls in last 3 minutes: yes/no), overtime reached (outcome, reported not split on), line band (<=140 / >140). = 10 cells
  C: same cells as A.   Total tested cells: 34, plus the 3 pooled spots = 37 hypotheses.
Multiplicity: Benjamini-Hochberg at q = 0.10 across the 37, run on DEV only to choose which cells go to CONFIRM; a cell counts as "held" only if its CONFIRM interval excludes 0 in the SAME direction.
Nothing from DEV alone is reported as a finding. The hit-rate "edge" for a cell is (over-rate - 0.5) or its negation, in percentage points, and ROI at -110.

PASS RULE (for calling a cell worth a phase-2 check, NOT a bet): CONFIRM interval lower bound > 0 at -110 ROI AND >= 60 games AND the same sign in DEV. FAIL: upper bound < 0 or sign flips. THIN: < 60 games. OPEN otherwise.
A cell that PASSes goes to phase 2 on the probe-night book prices; only a pass THERE plus FORWARD is a candidate for any "Bet" word in Ask. Until then Ask says "Not proven yet".

FRESHNESS PRIOR (written before looking): the existing exploratory read says the men's spread edge sits at state age < 120 s (+21.9 pp) vs older (+7.6 pp). For totals the time-block read showed
no stable pattern except the last 4 minutes of the game (+16.8 pp, 122 flags, 81 games, discovery-only). I expect B to show the only sign; I expect A to show nothing.

AMENDMENT 1 (2026-12-26 ~12:20 PM CST, before any outcome was read): Amyn's two 5:00-left reads, registered word for word as rules B1 and B2 (first two rules for spot B).
  B1  "5 mins left in the game, in blowouts, tend to be best unders plays."
  B2  "5 mins left in the game, close games, tend to be best overs plays - esp with teams in the bonus."
  CUT-OFFS fixed now, from the FLOOR only (never from bet results):
   * Close = margin <= 5 at the spot (fixed, not fitted). 
   * Blowout margin M = the smallest margin in {12, 15, 18, 20} at which points scored in the next 5:00 per game minute is at least 15% below the all-margin average,
     measured on the 2025-26 ESPN play-by-play corpus (final 5:00 of regulation, all games with a margin at the 5:00 mark). If none qualifies, B1 is REPORTED AS NOT SUPPORTED on the floor and goes no further.
   * Bonus: a team is in the bonus at 7+ team fouls in the half, double bonus at 10+ (ESPN men's rule); B2 is reported with both teams out, one team in, both teams in.
   * B2 also reports both teams' free-throw % (season to date, split at the median), and the trailing team's fouls in the last 3:00 before the spot (split 0-1 / 2+).
  TWO QUESTIONS, ANSWERED SEPARATELY for each of B1 and B2:
   Q1 ON THE FLOOR (needs only play-by-play, answered first, on the 2025-26 corpus): do those games score less (B1) / more (B2) in the remaining 5:00 than the clock alone says, by how many points,
      over how many games? "The clock alone" = the game's own points per minute from tip to the spot, times the minutes left, adjusted for nothing else. Interval by game.
   Q2 IN THE PRICE: over/under results against the real next DraftKings (full-game totals) price from `tracking/book_quotes` (this is real per-book data: DraftKings full, first-half and second-half totals, Fanatics full only, 12-08..12-21),
      after the vig of the price actually quoted; and the same at 7:00, 6:00, 4:00 and 3:00 left and at larger margins, to see whether an earlier minute or bigger margin gets ahead of the line.
      Quote cadence is coarse (median gap 92 s full, 225 s first half, p90 5-6 min), so "next real price" can be minutes after the spot; it is reported with its gap, and the 15-45 s version waits for the probe nights.
  The 37 hypotheses become 39 (B1, B2 added to the count); Benjamini-Hochberg q = 0.10 is run over 39.

AMENDMENT 2 (2026-12-26 ~12:25 PM CST, coordinator request, before any price outcome was read): two more spots tried, both EXPLORATORY.
  B3  margin 6-14 AT THE 5:00 SPOT, over side (the floor read scored it highest: +4.7 to +5.0 over the clock alone).
  B4  margin 20+ AT THE 5:00 SPOT, under side (about 2.5 points below the average game on the floor; it missed the 15% bar of B1, so it is exploratory, not B1).
  "Margin" everywhere in these rules and in the floor read is the margin AT THE SPOT, never the final margin (the final is unknown when betting).
  Hypothesis count: 39 + 2 = 41 for the Benjamini-Hochberg run. B3 and B4 can never reach a "Bet" word on this read alone; they only earn a phase-2 check.

AMENDMENT 3 (2026-12-26 ~12:30 PM CST, coordinator request, before any first-half price outcome was read): spot A at REAL DraftKings first-half total prices.
  Spot: first ledger tick in period 1 with clock <= 10:00 left, state age <= 120 s, quote age <= 60 s. Price: first DraftKings h1 over/under pair (same line) captured after that tick. Settles on the first-half score (home + away period-1 points).
  DEV 12-08..12-14, CONFIRM 12-15..12-21; bootstrap by game, 2,000 draws, seed 20270112; ROI at the actual American prices.
  Rules (fixed now; "hot/cold" = points so far at the spot minus the h1 line x (seconds elapsed / 1200); hot if >= +4, cold if <= -4, else neutral):
    A1 first-half over, all games.      A2 first-half under, all games.
    A3 hot over.   A4 hot under.   A5 cold over.   A6 cold under.
  Hypothesis count 41 + 6 = 47. PASS rule as before (CONFIRM lower bound > 0, >= 60 games, same sign in DEV); no cell reaches a "Bet" word on this read alone.
  NOT testable on disk: shooting luck (field-goal % vs pace) and bonus/foul splits, because the ledger holds neither and the 2025-26 corpus ends in April. Fouls for 12-08..12-21 would need ESPN
  play-by-play for about 600 games (scripts/build_ncaab_pbp_corpus.py, ~4 minutes at 3 requests/s, idle priority): NOT run until the laptop is quiet and the coordinator agrees.
  NBA late-game spots: not registered here (needs NBA ledger/quote and play-by-play inventory first).

AMENDMENT 4 (2026-12-26 ~12:35 PM CST, coordinator go-ahead, before any fouls for 12-08..12-21 were read): the bonus split at the 5:00 spot.
  Source: ESPN play-by-play for 12-08..12-21 men's games from the existing collector (scripts/build_ncaab_pbp_corpus.py --season 2027 --start 2026-12-08 --end 2026-12-21 --rate 2), written to the owner's scratch folder, not the live data root.
  Bonus at the spot = team fouls IN THE SECOND HALF up to the ledger tick (type 519 plays by that team before the tick): bonus at 7+, double at 10+ (same as the floor read).
  New cells, price test at the 5:00 spot, DEV/CONFIRM as before:  B2a close over, neither team in bonus;  B2b close over, one team in bonus;  B2c close over, both teams in bonus;
  B3a margin 6-14 over, both in bonus;  B3b margin 6-14 over, not both.   +5 cells: hypothesis count 47 + 5 = 52. Same pass rule. The join is by (date, home name, away name) between ledger/quotes and the ESPN game; unjoined games are dropped and counted.

AMENDMENT 5 (2026-12-26 ~12:45 PM CST, Amyn: "conference games vs non conf matter", via coordinator; before any conference split was read, floor or price).
  Split key: ESPN `conference_game` flag and `phase` from the game record: CONF = regular-season conference game (conference_game true, phase regular); NONCONF = conference_game false, phase regular;
  CONFT = phase conf_tournament (reported separately, never pooled into CONF); postseason (ncaa_tournament, other_postseason) is excluded from the split and counted.
  1. FLOOR (2025-26 corpus): for each of CONF, NONCONF, CONFT: close (margin <= 5 at the 5:00 spot), close with both teams in the bonus, close not both, margin 6-14, margin 20+: points over the clock alone, games, game-clustered interval. Descriptive; 15 cells; no pass rule, because the floor is not a bet.
  2. PRICE test: B2, B3, B4 and A1, A2 each split CONF / NONCONF (10 new hypotheses on top of 52 = 62 in the Benjamini-Hochberg run). A split is only read where a cell has >= 60 games; fewer is "too thin" and not interpreted.
  3. Counts of conference games in the priced 12-08..12-21 set are reported by spot BEFORE any price result is read by conference; if a cell has fewer than 30 games its result is not looked at.
  4. Forward: the probe nights (12-29, 12-30, 01-02) and the forward window (12-27 on) carry the same CONF/NONCONF key, written into every row at grading time. The forward read (01-12) reads a conference cell only if it has >= 60 games; else it waits for the next registered date.
