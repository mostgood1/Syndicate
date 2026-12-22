# Laptop (`syndicate-box`) timers for the surfaces lane (12-22 port)

User units; fleet ops installs them (nothing here installs itself). Both read the fleet checkout `~/Syndicate`, so a code
change reaches them at the next fleet fast-forward.

| timer | runs | cadence |
|---|---|---|
| `syndicate-ops-status.timer` | `scripts/ops_status/collect.py` (Fleet Status page + `status.json`) | 2 min after boot, then every 5 min |
| `syndicate-surface-consistency.timer` | `scripts/surface_consistency_daily.sh` (check + email on any non-clean reading) | daily 17:15 America/Chicago, `Persistent=true` |

```bash
mkdir -p ~/.config/systemd/user
cp scripts/ops_status/systemd/syndicate-*.{service,timer} ~/.config/systemd/user/
loginctl enable-linger "$USER"          # user timers keep running with no login
systemctl --user daemon-reload
systemctl --user enable --now syndicate-ops-status.timer syndicate-surface-consistency.timer
systemctl --user list-timers 'syndicate-*'
```

Verify:
- Fleet Status: `~/ops_status/collect.log` gains `OK elapsed_s=... errors=[]`; `~/syndicate-prod/data/reports/ops_status/index.html` is newer than the run.
- Surface check: `systemctl --user start syndicate-surface-consistency.service`, then `~/surface_consistency/latest.txt` ends in a
  reading, `history.jsonl` gains one line, and (only when rc is not 0) `~/syndicate-prod/logs/alert_mailer.log` gains `EMAIL_SENT`.
- Seed `~/surface_consistency/history.jsonl` from the PC's `C:\SyndicateProd\surface_consistency\history.jsonl` first, so the
  Surfaces card and the "previous run" line in an alert carry on from 12-14.
- Fleet Status's task list shows these two as `syndicate-ops-status` / `syndicate-surface-consistency` (it reads `syndicate-*.timer`).
