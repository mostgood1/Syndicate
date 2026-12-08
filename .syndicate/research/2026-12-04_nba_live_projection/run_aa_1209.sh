# AA re-read, read-only (lane nba-live-projection). Run from any checkout at origin/main, inside WSL:
#   MSYS_NO_PATHCONV=1 wsl -- bash /mnt/c/<checkout>/.syndicate/research/2026-12-04_nba_live_projection/run_aa_1209.sh [END_DATE]
# Writes states_aa.jsonl (large; untracked), states_aa_1209.log and aa_grade_1209.txt next to this script.
D="$(cd "$(dirname "$0")" && pwd)"; ROOT="$(cd "$D/../../.." && pwd)"; END="${1:-2026-12-09}"
export PYTHONPATH="$ROOT" SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data
mkdir -p "$D/espn"
cd "$D" && nice -n 19 /home/amyn/.venvs/syndicate/bin/python states_aa.py 2026-12-04 "$END" > states_aa_1209.log 2>&1; echo rc=$? >> states_aa_1209.log
nice -n 19 /home/amyn/.venvs/syndicate/bin/python aa_grade.py "$END" > aa_grade_1209.txt 2>&1; echo rc=$? >> aa_grade_1209.txt
tail -3 states_aa_1209.log; cat aa_grade_1209.txt
