B=/home/mostgood/syndicate-prod/data/ncaab_source
for i in $(seq 8 21); do d=2026-12-$(printf %02d $i)
  f=$(ssh -n syndicate-ro "ls $B/tracking/book_quotes" | grep "^$d.jsonl" | head -1)
  nice -n 19 ssh -n syndicate-ro "zcat -f $B/tracking/book_quotes/$f | grep draftkings | grep h2 | grep totals" > h2_$d.jsonl
  nice -n 19 ssh -n syndicate-ro "grep totals $B/data/live_gameline_ledger/live_gameline_ledger_$d.jsonl | grep full" | grep '"state_period":2' > led_$d.jsonl
  nice -n 19 ssh -n syndicate-ro "cat $B/data/scoreboard/scoreboard_$d.json" > sb_$d.json
done
for d in 2026-12-07 2026-12-22; do nice ssh -n syndicate-ro "cat $B/data/scoreboard/scoreboard_$d.json" > sb_$d.json; done
echo done
