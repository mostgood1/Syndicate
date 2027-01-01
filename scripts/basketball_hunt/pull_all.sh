B=/home/mostgood/syndicate-prod/data
M=$B/ncaab_source
for d in $(python3 -c "
import datetime as dt
d=dt.date(2026,11,4)
while d<=dt.date(2026,12,22):
    print(d); d+=dt.timedelta(days=1)"); do
  nice -n 19 ssh -n syndicate-ro "cat $M/data/scoreboard/scoreboard_$d.json" > sb_$d.json 2>/dev/null
  f=$(ssh -n syndicate-ro "ls $M/tracking/book_quotes" | grep "^$d.jsonl" | head -1)
  [ -n "$f" ] && nice -n 19 ssh -n syndicate-ro "zcat -f $M/tracking/book_quotes/$f | grep totals | grep h2" | gzip > mq_$d.jsonl.gz
done
N=$B/nba_source
for d in $(python3 -c "
import datetime as dt
d=dt.date(2026,10,20)
while d<=dt.date(2026,12,26):
    print(d); d+=dt.timedelta(days=1)"); do
  f=$(ssh -n syndicate-ro "ls $N/tracking/book_quotes" | grep "^$d.jsonl" | head -1)
  [ -n "$f" ] && nice -n 19 ssh -n syndicate-ro "zcat -f $N/tracking/book_quotes/$f | grep totals | grep -e q4 -e q2" | gzip > nq_$d.jsonl.gz
done
echo done
