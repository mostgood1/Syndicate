<#
Register the Windows task `Syndicate refused reads` (lane cheat-sheets). Read-only; no Claude.
  powershell -NoProfile -ExecutionPolicy Bypass -File <checkout>\scripts\refused_reads_check_register_task.ps1
Runs scripts/refused_reads_check.py every 15 minutes at Idle priority; it emails once when a scheduled read of web is refused (401/403).
Verify: C:\SyndicateProd\ops_status\refused_reads.log gains a REFUSED_READS line per run.
Remove: Unregister-ScheduledTask -TaskName 'Syndicate refused reads' -Confirm:$false
#>
param(
    [string]$Checkout = 'C:\SyndicateProd\surface_consistency\checkout',
    [string]$TaskName = 'Syndicate refused reads'
)
$ErrorActionPreference = 'Stop'
$script = Join-Path $Checkout 'scripts\refused_reads_check.py'
if (-not (Test-Path $script)) { throw "$script not found: move the checkout to origin/main first" }
$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$log = 'C:\SyndicateProd\ops_status\refused_reads.log'
$cmd = "/c `"`"$python`" `"$script`" >> `"$log`" 2>&1`""
$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument $cmd -WorkingDirectory $Checkout
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 15)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -Priority 9
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Force `
    -Description 'Alerts when a scheduled read of web is refused (scripts/refused_reads_check.py). Read-only; no Claude.' | Select-Object TaskName, State
