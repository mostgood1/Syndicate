<#
Register the Windows task `Syndicate board build watch` (fleet-ops-owner, gap list #14). Read-only; no Claude.
  powershell -NoProfile -ExecutionPolicy Bypass -File <checkout>\scripts\board_build_watch_register_task.ps1
Runs scripts/board_build_watch.py --email every 30 minutes at Idle priority. Emails once per new slow build (over 600 s).
Verify: C:\SyndicateProd\ops_status\board_build_watch.log gains a line per run.
Remove: Unregister-ScheduledTask -TaskName 'Syndicate board build watch' -Confirm:$false
#>
param(
    [string]$Checkout = 'C:\SyndicateProd\surface_consistency\checkout',
    [string]$TaskName = 'Syndicate board build watch'
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $Checkout 'scripts\board_build_watch.py'
if (-not (Test-Path $script)) { throw "$script not found: move the checkout to origin/main first" }
$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$log = 'C:\SyndicateProd\ops_status\board_build_watch.log'
$cmd = "/c `"`"$python`" `"$script`" --email >> `"$log`" 2>&1`""
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $cmd -WorkingDirectory $Checkout
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 30)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -Priority 9
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force `
    -Description 'Board build time alarm (scripts/board_build_watch.py). Read-only; no Claude.' | Select-Object TaskName, State
