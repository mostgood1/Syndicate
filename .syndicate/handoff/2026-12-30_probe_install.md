# 12-30 college props probe: script and install steps (not installed; auto mode refused it twice)

Amyn approved ONE run, 2026-12-30 20:00Z, max 240 credits, max 20 events. To install, run on the laptop as user mostgood (review first; the key is read from secrets.env and masked in the log):

1. Save the script below as `~/syndicate-tasks/probe-1230.sh`, `chmod 700`.
2. Create `~/.config/systemd/user/syndicate-task-probe-1230.service` (Type=oneshot, Nice=19, Restart=no, ExecStart=%h/syndicate-tasks/probe-1230.sh, output appended to `%h/syndicate-prod/logs/probe_1230.log`) and `syndicate-task-probe-1230.timer` (`OnCalendar=2026-12-30 20:00:00 UTC`, `Persistent=false`, `AccuracySec=1s`, `[Install] WantedBy=timers.target`).
3. `systemctl --user daemon-reload && systemctl --user enable --now syndicate-task-probe-1230.timer`; check with `systemctl --user list-timers syndicate-task-probe-1230.timer`.
4. Undo: `systemctl --user disable --now syndicate-task-probe-1230.timer`; delete the three files.

It needs `~/saves_runner/scripts/ncaab_props_price_probe.py` (already there) and `~/venv/bin/python`. Output goes to `~/syndicate-prod/data/reports/intelligence/ncaab_props_probe_1230` (syndicate-ro can read it). A marker `~/syndicate-tasks/probe_1230.done` is written BEFORE the run, so it cannot repeat; it exits without spending if the date is not 2026-12-30 or no events are listed (the probe prints cost first and `--max-credits` stops it).

```bash
#!/bin/bash
# ONE-TIME college props price probe (Amyn approved: one run, 2026-12-30 only, at most 240 credits, at most 20 events).
# Cannot repeat: a marker file is written BEFORE the run, so a retry/restart exits at once. Never logs the key.
set -u
M=$HOME/syndicate-tasks/probe_1230.done
[ "$(date -u +%F)" = "2026-12-30" ] || { echo "not 2026-12-30 UTC: no run"; exit 0; }
[ ! -e "$M" ] || { echo "already ran: no run"; exit 0; }
echo "started $(date -u +%FT%TZ)" > "$M"
OUT=$HOME/syndicate-prod/data/reports/intelligence/ncaab_props_probe_1230
mkdir -p "$OUT"
cd "$HOME/saves_runner" || exit 1
set -a; . "$HOME/syndicate-prod/secrets.env"; set +a
nice -n 19 "$HOME/venv/bin/python" scripts/ncaab_props_price_probe.py --live --max-credits 240 --max-events 20 --date 2026-12-30 --out-dir "$OUT" 2>&1 | sed -u -E 's/(apiKey=)[A-Za-z0-9_-]+/\1<hidden>/g'
echo "finished $(date -u +%FT%TZ) rc=${PIPESTATUS[0]}" >> "$M"
```
