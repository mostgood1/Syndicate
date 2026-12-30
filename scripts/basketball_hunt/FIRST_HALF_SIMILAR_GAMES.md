# First-half similar games (men's), how it works

Input: ncaab_source/data/pbp_corpus/pbp_corpus_2026.jsonl.gz (ESPN play-by-play, 2025-26 regular season). Run on the laptop through the read-only ssh alias, for example:
  ssh -n syndicate-ro "zcat <data root>/ncaab_source/data/pbp_corpus/pbp_corpus_2026.jsonl.gz" | python first_half_similar_games_spots.py
(writes rows2.pkl in the current folder; spots at 7:15, 6:00 and 3:00 left in the first half.)

Match: a game is "similar" when its combined score at the first play with clock <= the spot (and within 30 s of it) is in the stated band, and its pregame total (lines.total_close from the corpus, ESPN BET core odds; falls back to total_open) is within 160-176 (or the band given). The first-half total is linescores[0] of home plus away (regulation only). Outputs per band: n games, average points left, 10/90th percentiles, average first-half total and how often the first half ended at or under a given number.

Results used 12-30 (Toledo at Michigan, pregame total about 168): 138 games at about 10:30 left with 22-30 points (first half 69.0 average; at or under 73: 71%); 157 games at 7:15 with 44-48 (74.4; at or under 73: 48%); 145 games at 6:00 with 47-51 (72.5; 60%); 64 games at 3:00 with 51-55 (64.0; 95%). The game finished 68.
Caveats: one season, pregame total is from the corpus not our own, no tempo or team adjustment, not a registered test.
