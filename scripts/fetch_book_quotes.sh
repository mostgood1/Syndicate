#!/bin/bash
# fetch book_quotes daily files for one sport (read-only over ssh), skipping ones already held; today's is refetched
S=$1; R=/home/mostgood/syndicate-prod/data/${S}_source/tracking/book_quotes; D=$HOME/bq/$S; mkdir -p $D
for f in $(ssh syndicate-ro "ls $R" | grep '^2026-[0-9-]*\.jsonl\.gz$'); do
  d=${f%.jsonl.gz}
  if [ ! -s $D/$f ] || [ "$d" \> "$(date -u -d '1 day ago' +%F)" ]; then
    ssh syndicate-ro "cat $R/$f" > $D/$f.tmp && [ -s $D/$f.tmp ] && mv $D/$f.tmp $D/$f || rm -f $D/$f.tmp
  fi
done
echo done > $D/.DONE
