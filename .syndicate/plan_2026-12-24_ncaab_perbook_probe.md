# Plan: 3-night per-book NCAAB probe (S2 tradability). NOT STARTED. Needs Amyn's yes and a person with the laptop `mostgood` login.

Question: for S2-qualifying flags, could a bettor have taken the flagged side at a single book's price a realistic 15-45 s after the flag, and was
that price better than the vig? The ledger cannot say (consensus only; 60 s snapshots). See findings_2026-12-24_college_s2_b1_forward_and_tradability.md.

## Nights (men's games per ESPN scoreboard, all D1, read 12-24)
| night | games | why |
|---|---|---|
| Tue 12-29 | 78 | big holiday-tournament slate |
| Wed 12-30 | 50 | mid-size; the college props price probe (max 240 credits) runs 20:00Z the same day, no clash |
| Sat 01-02 | 144 | largest slate before 01-05; games done by 01-03 UTC |
Skipped: 12-26 (0), 12-27 (4), 12-28 (36), 12-31 (47, New Year's Eve ends early), 01-01 (13), 01-03 (25), 01-04 (18).
Expected flags: about 270 games, of which maybe 85% have book quotes. The 12-08..12-21 ledger read gave 4.5 raw-gap (>= 10 pp, <= 30 s, first
sighting) flags per listed game, so about 1,000 raw-gap flags; the registered S2F rule (served gap) has produced about 1 per game so far, so about 230.
Either is enough to describe the price at +15/30/45 s; it is not a verdict, and S2's 01-05 grade does not depend on it.

## Cost and caps
- OddsAPI charges markets x regions per call; with `--bookmakers` (up to 10 books) the cost is 3 markets x 1 unit = 3 credits a call. Live games only
  (`--books-when in`, the default). At `--books-seconds 20`: 3 calls a minute = 180 credits an hour.
- **Hard cap: `--max-credits 6000` per night** (new flag in PR 390; counts the API's own `x-requests-last`; the recorder stops polling books and logs
  `max_credits_reached`). At most 18,000 credits for the three nights of the 1.6M on hand. The 12-30 props probe adds at most 240.
- Books: `--bookmakers draftkings,fanatics,fanduel,betmgm,williamhill_us,betrivers,bovada,espnbet` (8, under the 10-book unit). DraftKings and Fanatics are
  included if the API lists them for basketball_ncaab; unknown keys are ignored by the API, and `books.jsonl` shows which keys came back, so night 1's
  first 5 minutes confirm it. Nothing else is polled: `--sports ncaab`, no Kalshi (no NCAAB series, `--no-discover`).

## Memory and CPU on the laptop
Not measured (no NCAAB run exists). Expected 80-150 MB: one OddsAPI NCAAB response is about 1-3 MB of JSON, held for one cycle, only live events are
written (about 2 MB a night gzipped, from the NBA/NCAAF files). It is capped regardless: `-p MemoryMax=300M -p CPUQuota=25% -p Nice=15`, well under the
2-3 owners' share of the 4 GB slice and nowhere near the live app.

## Install (laptop, user `mostgood`, run once per night, ~15 min before the first tip; copy of the runner at ~/inplay_runner)
    NIGHT=2026-12-29; UNTIL=2026-12-30T07:00:00
    mkdir -p ~/inplay/ncaab_probe/$NIGHT
    systemd-run --user --unit=ncaab-probe-$NIGHT -p MemoryMax=300M -p CPUQuota=25% -p Nice=15 \
      ~/inplay_runner/venv/bin/python ~/inplay_runner/scripts/inplay_recorder.py \
      --date $NIGHT --sports ncaab --out ~/inplay/ncaab_probe/$NIGHT --env ~/inplay/.env \
      --books-seconds 20 --bookmakers draftkings,fanatics,fanduel,betmgm,williamhill_us,betrivers,bovada,espnbet \
      --max-credits 6000 --no-discover --kalshi-seconds 3600 --fleet-seconds 3600 --until $UNTIL
Needs `~/inplay_runner/scripts/inplay_recorder.py` at PR 390's merged version (copy that one file; the old copy lacks the flags). The key stays in
`~/inplay/.env`; nothing prints it. (Flag names are exactly those in the PR; paths are the handoff's, fleet ops to confirm.)

## Watch, stop, undo
- Watch: `journalctl --user -u ncaab-probe-$NIGHT -n 20` and `zcat`-free tail of `~/inplay/ncaab_probe/$NIGHT/log.jsonl` (events `max_credits_reached`, `books_error`).
- Stop: `systemctl --user stop ncaab-probe-$NIGHT` (the run is transient; nothing restarts it).
- Undo: stop it and `rm -r ~/inplay/ncaab_probe`. It touches no app file, key, Redis or service, and the NBA/NHL/NCAAF nightly recorder is a different process.
- Read after 01-03: copy `books.jsonl` to the owner's scratch (ssh read) and run the replay (to be written; pre-registered before reading any outcome).
