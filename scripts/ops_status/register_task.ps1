<#
Register the Windows task `Syndicate ops status collect` (lane surface-consistency-oversight, 2026-12-14).
Fleet ops runs this and verifies the first run (their nine conditions are in scripts/ops_status/collect.py).

  powershell -NoProfile -ExecutionPolicy Bypass -File C:\SyndicateProd\surface_consistency\checkout\scripts\ops_status\register_task.ps1

- Runs collect.py from the surface check's own checkout (C:\SyndicateProd\surface_consistency\checkout, moved to
  origin/main by the daily surface task), with pythonw (no window).
- Every 5 minutes, Priority 9 (Idle class), IgnoreNew, a 4-minute limit, StartWhenAvailable.
- Verify: C:\SyndicateProd\ops_status\collect.log gains an "OK elapsed_s=... errors=[]" line, and
  <data root>\reports\ops_status\index.html is newer than the run.
- Remove: Unregister-ScheduledTask -TaskName 'Syndicate ops status collect' -Confirm:$false
#>
param(
    [string]$Checkout = 'C:\SyndicateProd\surface_consistency\checkout',
    [string]$TaskName = 'Syndicate ops status collect'
)
$ErrorActionPreference = 'Stop'
$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$pythonw = Join-Path (Split-Path $python) 'pythonw.exe'
if (-not (Test-Path $pythonw)) { throw "pythonw.exe not found next to $python" }
$script = Join-Path $Checkout 'scripts\ops_status\collect.py'
if (-not (Test-Path $script)) { throw "$script not found: move the checkout to origin/main first" }

$action = New-ScheduledTaskAction -Execute $pythonw -Argument "`"$script`"" -WorkingDirectory $Checkout
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -Priority 9
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force `
    -Description 'Fleet Status page for the in-app /ops console (scripts/ops_status/collect.py). Read-only; no Claude.' |
    Select-Object TaskName, State
