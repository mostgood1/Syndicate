#!/usr/bin/env bash
# One-paste install of the 3-night NCAAB per-book probe (nights 2026-12-29, 12-30, 2027-01-02). Run as the laptop user `mostgood`.
# Spends NO credits itself (the dry run uses an --until in the past). Never prints the odds key. Touches nothing under ~/Syndicate, ~/inplay_runner, ~/inplay.
# Output: $OUT_ROOT/<night>/ (world-readable, so the read-only login and the owners can read it). Key and runner stay private in ~/ncaab_probe.
# Undo: bash ~/ncaab_probe/undo.sh  (removes timers, runner and key; KEEPS the recorded data)
set -eu
SHA="${SHA:?set SHA to the merged commit that contains --max-credits / --bookmakers}"
HOME_DIR="$HOME/ncaab_probe"          # runner, key, scripts: PRIVATE, no data
OUT_ROOT="${OUT_ROOT:-$HOME/syndicate-prod/data/reports/intelligence/ncaab_perbook_probe}"   # recorded data, readable by the read-only login
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"          # UNCONFIRMED path (fleet ops' handoff names ~/inplay/.env)
mkdir -p "$HOME_DIR/runner/scripts"; umask 022; mkdir -p "$OUT_ROOT"; chmod 755 "$OUT_ROOT"; umask 077

# 1. the recorder: one stdlib-only file, fetched at the merged commit into its OWN directory
curl -fsSL "https://raw.githubusercontent.com/mostgood1/Syndicate/$SHA/scripts/inplay_recorder.py" -o "$HOME_DIR/runner/scripts/inplay_recorder.py"
grep -q -- '--max-credits' "$HOME_DIR/runner/scripts/inplay_recorder.py" || { echo "FETCHED FILE LACKS --max-credits: wrong SHA"; exit 1; }
sha256sum "$HOME_DIR/runner/scripts/inplay_recorder.py"

# 2. the key: ONLY the ODDS_API_KEY line, carriage return stripped, into a private copy (the source file is not changed, nothing printed)
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
grep '^ODDS_API_KEY=' "$SRC_ENV" | tr -d '\r' > "$HOME_DIR/odds.env"
chmod 600 "$HOME_DIR/odds.env"
[ -s "$HOME_DIR/odds.env" ] || { echo "no ODDS_API_KEY line in $SRC_ENV"; exit 1; }

# 3. the run script (one night): live games only, 8 books, 20 s, hard cap 6,000 credits, ends at --until
cat > "$HOME_DIR/run_night.sh" <<'RUN'
#!/usr/bin/env bash
set -eu
NIGHT="$1"; UNTIL="$2"; D="$HOME/ncaab_probe"; OUT="__OUT_ROOT__/$NIGHT"
umask 022; mkdir -p "$OUT"
trap 'chmod -R a+rX "$OUT" 2>/dev/null || true' EXIT
python3 "$D/runner/scripts/inplay_recorder.py" --date "$NIGHT" --sports ncaab --out "$OUT" --env "$D/odds.env" \
  --books-seconds 20 --bookmakers draftkings,fanatics,fanduel,betmgm,williamhill_us,betrivers,bovada,espnbet \
  --max-credits 6000 --no-discover --kalshi-seconds 86400 --fleet-seconds 86400 --until "$UNTIL"
RUN
sed -i "s#__OUT_ROOT__#$OUT_ROOT#" "$HOME_DIR/run_night.sh"
chmod +x "$HOME_DIR/run_night.sh"

# 4. dry run, ZERO credits: --until in the past, so the recorder starts, reads the key, writes empty files and exits
bash "$HOME_DIR/run_night.sh" dryrun 2020-01-01T00:00:00+00:00 && echo "DRY RUN rc=0 (files in $OUT_ROOT/dryrun: $(ls "$OUT_ROOT/dryrun" | tr '\n' ' '))"

# 5. undo script
cat > "$HOME_DIR/undo.sh" <<'UNDO'
#!/usr/bin/env bash
systemctl --user stop 'ncaab-probe-*.timer' 'ncaab-probe-*.service' 2>/dev/null || true
systemctl --user reset-failed 2>/dev/null || true
rm -rf "$HOME/ncaab_probe" && echo "removed timers, runner and key; recorded data kept under reports/intelligence/ncaab_perbook_probe"
UNDO
chmod +x "$HOME_DIR/undo.sh"

# 5b. refuse to schedule if this user manager cannot apply the limits (tested on nothing but the real thing, so check here)
systemd-run --user --collect --wait -q -p MemoryMax=300M -p CPUQuota=25% -p Nice=15 -p RuntimeMaxSec=60 /bin/true || { echo 'systemd --user cannot apply the limits: NOT scheduling'; exit 1; }

# 6. schedule the three nights: transient user timers, 16:00Z start, auto stop at --until and at 15 h (RuntimeMaxSec), 300 MB / 25% CPU / nice 15
for spec in "2026-12-29 2026-12-30T07:00:00+00:00" "2026-12-30 2026-12-31T07:00:00+00:00" "2027-01-02 2027-01-03T07:00:00+00:00"; do
  set -- $spec; N="$1"; U="$2"; T="$(echo "$N" | tr -d -)"
  systemd-run --user --unit="ncaab-probe-$T" --on-calendar="$N 16:00:00 UTC" \
    -p MemoryMax=300M -p CPUQuota=25% -p Nice=15 -p RuntimeMaxSec=54000 \
    "$HOME_DIR/run_night.sh" "$N" "$U"
done
systemctl --user list-timers 'ncaab-probe-*' --no-pager
echo "INSTALLED. Check linger (reboot safety): loginctl show-user $USER -p Linger"
