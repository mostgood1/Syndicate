B=/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes
for d in $(ssh -n syndicate-ro "ls $B" | grep -v lock | grep -v state | grep jsonl | sed 's/.jsonl.*//'); do
  case $d in 2026-10-1[3-9]|2026-10-[23]*|2026-1[12]-*) ;; *) continue;; esac
  f=$(ssh -n syndicate-ro "ls $B" | grep "^$d.jsonl")
  nice -n 19 ssh -n syndicate-ro "zcat -f $B/$f | grep draftkings | grep -e player_points -e player_rebounds -e player_assists -e totals -e spreads -e h2h" | grep -v -e _alt -e threes -e steals -e blocks | gzip > q_$d.jsonl.gz
done
echo done
