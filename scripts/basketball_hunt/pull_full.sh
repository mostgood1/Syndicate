M=/home/mostgood/syndicate-prod/data/ncaab_source/tracking/book_quotes
for d in $(python3 -c "
import datetime as dt
d=dt.date(2026,11,4)
while d<=dt.date(2026,12,21):
    print(d); d+=dt.timedelta(days=1)"); do
  f=$(ssh -n syndicate-ro "ls $M" | grep "^$d.jsonl" | head -1)
  [ -n "$f" ] && nice -n 19 ssh -n syndicate-ro "zcat -f $M/$f | grep totals | grep full" | grep -v -e _alt -e '\"h1\"' | gzip > mf_$d.jsonl.gz
done
echo done
