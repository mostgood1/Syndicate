#!/bin/bash
cd ~/Syndicate || exit 2
nice -n 19 env PYTHONPATH=$HOME/Syndicate SYNDICATE_REFRESH_STATE_BACKEND=keyvalue \
  SYNDICATE_REFRESH_STATE_URL=redis://127.0.0.1:6379/0 \
  SYNDICATE_REPORTS_ROOT=/home/amyn/syndicate-prod/data/reports \
  SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data \
  /home/amyn/.venvs/syndicate/bin/python "$(dirname "$(readlink -f "$0")")/$1" "${@:2}"
