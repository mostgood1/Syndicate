<#
Register the Windows task `Syndicate feed freshness` (fleet-ops-owner, gap list #14). Read-only; no Claude.
  powershell -NoProfile -ExecutionPolicy Bypass -File <checkout>\scripts\feed_freshness_register_task.ps1
Runs scripts/feed_freshness.py --email hourly at Idle priority. Emails when the stale set changes, else every 6 h.
Verify: C:\SyndicateProd\ops_status\feed_freshness.log gains a line per run.
Remove: Unregister-ScheduledTask -TaskName 'Syndicate feed freshness' -Confirm:$false
#>
param(
    [string]$Checkout = 'C:\SyndicateProd\surface_consistency\checkout',
    [string]$TaskName = 'Syndicate feed freshness'
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $Checkout 'scripts\feed_freshness.py'
if (-not (Test-Path $script)) { throw "$script not found: move the checkout to origin/main first" }
$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$log = 'C:\SyndicateProd\ops_status\feed_freshness.log'
$cmd = "/c `"`"$python`" `"$script`" --email >> `"$log`" 2>&1`""
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $cmd -WorkingDirectory $Checkout
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours 1)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -Priority 9
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force `
    -Description 'Per-sport feed age alarm (scripts/feed_freshness.py). Read-only; no Claude.' | Select-Object TaskName, State
