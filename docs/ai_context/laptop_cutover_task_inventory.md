# Windows scheduled tasks vs the laptop cutover (2026-12-21, fleet-ops-owner)

The fleet's supervisor jobs (`scheduled_jobs.json`) move with `up`. These are the 41 tasks registered on the Windows host that are
NOT in the supervisor. Most run `wsl.exe ... SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data`, i.e. against the fleet's disk, and
write artifacts back to it. After the cutover that disk is the laptop's, so each needs a laptop-side home or an explicit "stops".

Status of the laptop already: watchdog (systemd timer, 5 min, alert email on), web poll, nightly backup + OneDrive push.

## A. Write into the data root the fleet reads (need a laptop-side timer, or they go stale at cutover)
CheatSheets, CheatSheetsTomorrow, CheatSheetsReconcile, CheatSheetPicks, CheatSheetReviewAlert, PlayCards, BetSlipGrade,
AltLadders, NbaGamedayProps, NbaPreviewProps, NewsCollector, SuggestedSet, MakerPilotLines, InplayPreserve, "Syndicate inplay nightly",
LiveGamelineAccuracy, LiveEdgeDaily, RssWatch, NflPropArtifactCheck.
OPEN QUESTION per task, owed by its area owner: does a live order read its output? (MakerPilotLines, InplayPreserve, inplay nightly,
AltLadders, BetSlipGrade are the likeliest.) Those go first; the rest can lag a day without a bet changing.

## B. Read-only monitors / dashboards (reach the fleet over http://127.0.0.1:10000 or via wsl)
FeedFreshness, OpsStatusCollect, DashboardHub, DashboardSweep, EngineWatch, RailWatch, RailClose, PortfolioWatch, LanesWatch,
SurfaceConsistency daily, VenueCensus, cell tournament, paper weekly read, NbaStandinWatch, BootCheck, TaskRegistryCheck (disabled).
Option: an `ssh -L 10000:127.0.0.1:10000` tunnel service on this PC makes the HTTP readers work unchanged against the laptop. Readers that
open files under the WSL disk (paper weekly, cell tournament, venue census, standin watch) need their path pointed at an rsync pull or run on the laptop.

## C. Host housekeeping (stays on this PC or is dropped)
FleetWatchdog (Windows wrapper, replaced by the laptop's systemd timer), BackupOnlineOnly, TmpJanitor, DevBackup, LocalProduction
(the supervisor launcher; DISABLE at cutover or this PC starts a second fleet at its next logon), WSL compact task.

## Cutover rule
At cutover: disable `SyndicateLocalProduction` and the Windows `SyndicateFleetWatchdog` (it would alert "fleet down" every 5 min), leave
the rest registered. Nothing in B/C can place a bet. Group A is the work; scoping it needs the owners' answers above.
