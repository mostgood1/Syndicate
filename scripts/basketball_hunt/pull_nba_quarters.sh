B=/home/mostgood/syndicate-prod/data/nba_source
for d in $(ssh -n syndicate-ro "ls $B/data/live_gameline_ledger" | sed 's/live_gameline_ledger_//; s/.jsonl//'); do
  case $d in 2026-10-2*|2026-10-3*|2026-11-*|2026-12-0*|2026-12-1*|2026-12-2[0-5]) ;; *) continue;; esac
  nice -n 19 ssh -n syndicate-ro "grep totals $B/data/live_gameline_ledger/live_gameline_ledger_$d.jsonl | grep full" | grep -e '"state_period":4' -e '"state_period":2' > led_$d.jsonl
  f=$(ssh -n syndicate-ro "ls $B/tracking/book_quotes" | grep "^$d.jsonl" | head -1)
  nice -n 19 ssh -n syndicate-ro "zcat -f $B/tracking/book_quotes/$f | grep draftkings | grep totals | grep -e q4 -e q2" > q_$d.jsonl
done; echo done
