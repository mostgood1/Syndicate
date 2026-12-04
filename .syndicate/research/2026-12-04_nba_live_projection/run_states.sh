export PYTHONPATH=/home/amyn/Syndicate SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data
cd /mnt/c/tmp/oversight_nba_live && nice -n 19 /home/amyn/.venvs/syndicate/bin/python states.py 2026-11-17 2026-12-02 > states.log 2>&1; echo rc=$? >> states.log
