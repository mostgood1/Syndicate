<#
Daily surface-consistency reading (todo #861, area `surfaces`, owner lane `surface-consistency-oversight`).
READ-ONLY on the fleet: GETs and the two Ask questions against http://127.0.0.1:10000, plus the fleet-side readers
the check already uses (nice 19). Nothing is written outside -Root, nothing is committed, no fleet event.

Run by the Claude scheduled task `surface-consistency-daily`:
  powershell -NoProfile -ExecutionPolicy Bypass -File C:\SyndicateProd\surface_consistency\checkout\scripts\surface_consistency_daily.ps1

- Its OWN checkout (-Root\checkout): a detached worktree at origin/main with data/ left out (sparse), so the reading
  always runs main's check and touches no session's index. The primary tree lags main (11-29: it lacked that day's
  check fix), which is why it is not used. Created on first run; moved to origin/main on every run. PowerShell
  parses this whole file before running it, so updating the checkout mid-run is safe; a change here applies next run.
- The check runs at Idle priority (learnings: research/test jobs at Idle) from python.exe itself, so the exit code
  is the check's own: 0 every check within its limit / 1 any OVER / 2 incomplete (a fetch failed).
- Writes -Root\latest.txt (the printed reading), latest.json (full, with examples), appends history.jsonl (one line
  per run). Prints HEAD, the date, the reading and `RC=<n>` last.
#>
param(
    [string]$Root = 'C:\SyndicateProd\surface_consistency',
    [string]$Primary = 'C:\Users\tempadmin\Coding\Syndicate',
    [int]$TimeoutSeconds = 600
)
$ErrorActionPreference = 'Continue'
$co = Join-Path $Root 'checkout'
New-Item -ItemType Directory -Force -Path $Root | Out-Null

if (-not (Test-Path (Join-Path $co '.git'))) {
    git -C $Primary fetch -q origin
    git -C $Primary worktree add -q --detach --no-checkout $co origin/main
    git -C $co sparse-checkout init --no-cone
    git -C $co sparse-checkout set '/*' '!/data/'
}
git -C $co fetch -q origin
git -C $co checkout -q --detach origin/main
$head = (git -C $co rev-parse --short=9 HEAD)
$main = (git -C $co rev-parse --short=9 origin/main)
$central = [System.TimeZoneInfo]::ConvertTimeBySystemTimeZoneId([DateTime]::UtcNow, 'Central Standard Time')
$day = $central.ToString('yyyy-MM-dd')
Write-Output ("checkout HEAD={0} origin/main={1} date={2} started {3} CT" -f $head, $main, $day, $central.ToString('h:mm tt'))
if ($head -ne $main) { Write-Output 'WARNING: the checkout is NOT at origin/main; this reading ran older code.' }

$python = (& py -3 -c "import sys; print(sys.executable)").Trim()
$txt = Join-Path $Root 'latest.txt'
$err = Join-Path $Root 'latest.err'
$checkArgs = @('scripts\surface_consistency_check.py', '--date', $day,
               '--write', (Join-Path $Root 'latest.json'), '--history', (Join-Path $Root 'history.jsonl'))
$p = Start-Process -FilePath $python -ArgumentList $checkArgs -WorkingDirectory $co -NoNewWindow -PassThru `
    -RedirectStandardOutput $txt -RedirectStandardError $err
$null = $p.Handle  # touch it before exit, or ExitCode comes back empty
try { $p.PriorityClass = 'Idle' } catch { Write-Output "could not set Idle: $($_.Exception.Message)" }
if (-not $p.WaitForExit($TimeoutSeconds * 1000)) {
    try { $p.Kill() } catch {}
    Write-Output "TIMEOUT after $TimeoutSeconds s: no reading"
    Write-Output 'RC=TIMEOUT'
    exit 3
}
$p.WaitForExit()
Get-Content -Path $txt -ErrorAction SilentlyContinue | Where-Object { $_ -notmatch 'HTTP_COMPRESSION' }
$errLines = Get-Content -Path $err -ErrorAction SilentlyContinue | Where-Object { $_ -notmatch 'HTTP_COMPRESSION' -and $_.Trim() }
if ($errLines) { Write-Output '--- stderr (tail) ---'; $errLines | Select-Object -Last 8 }
Write-Output ("RC={0}" -f $p.ExitCode)
exit $p.ExitCode
