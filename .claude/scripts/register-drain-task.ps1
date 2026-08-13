# Register (or remove) the Windows scheduled task that drains _raw on a timer.
# Default cadence is 10 minutes: the queue is drained one file per tick, so the
# interval is the throughput ceiling, and an hour per file does not keep up with
# a working inbox. Ticks cost nothing when there is nothing to do - the drain
# exits on an empty queue before it takes the lock or starts a session - and
# ticks that land on a busy drain are dropped outright, see MultipleInstances
# below. A full ingest runs 8-12 minutes, so an interval much below that buys
# throughput only on the queue's first file; the rest wait on the run ahead.
#
# ASCII only, deliberately. Windows PowerShell 5.1 reads a .ps1 without a BOM as
# ANSI, so a UTF-8 em dash arrives as three cp1252 characters ending in a double
# quote - which opens an unterminated string and is reported as an unbalanced
# brace dozens of lines away. Keep punctuation plain in this file.
#
#   powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1
#   powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1 -Status
#   powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1 -Unregister
#   powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1 -IntervalMinutes 30
#
# No elevation required - this registers a per-user task, not a system one.
# The task runs only while you are logged on (LogonType Interactive), which is a
# deliberate choice: Claude's stored credentials are protected by DPAPI and tied
# to your logged-on session, so a "run whether logged on or not" task would
# authenticate unreliably. The cost is that draining pauses while you are logged
# out, and StartWhenAvailable catches up on the next logon.

param(
  [switch]$Unregister,
  [switch]$Status,
  [int]$IntervalMinutes = 10
)

$ErrorActionPreference = 'Stop'
$TaskName = 'CAG-Ingest-Drain'
$Vault    = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$Script   = Join-Path $Vault '.claude\scripts\ingest-drain.sh'

function Find-Bash {
  $b = (Get-Command bash.exe -ErrorAction SilentlyContinue).Source
  if ($b) { return $b }
  foreach ($c in @('C:\Program Files\Git\bin\bash.exe', 'C:\Program Files (x86)\Git\bin\bash.exe')) {
    if (Test-Path $c) { return $c }
  }
  return $null
}

if ($Status) {
  $t = $null
  try { $t = Get-ScheduledTask -TaskName $TaskName -ErrorAction Stop } catch {}
  if ($null -eq $t) { Write-Host "Not registered." ; exit 0 }
  $info = Get-ScheduledTaskInfo -TaskName $TaskName
  Write-Host "Task:        $TaskName ($($t.State))"
  Write-Host "Last run:    $($info.LastRunTime)  result=$($info.LastTaskResult)"
  Write-Host "Next run:    $($info.NextRunTime)"
  Write-Host ""
  Write-Host "Queue and recent drains:"
  # The path is built outside the string on purpose: single quotes nested inside
  # a $() subexpression inside a double-quoted string is a PowerShell 5.1 parser
  # trap, and it reports the failure as an unbalanced brace lines away from the
  # real cause.
  $b = Find-Bash
  if ($b) {
    $posix = $Script -replace '\\', '/'
    & $b -lc "bash '$posix' --status"
  } else {
    Write-Host "  (bash.exe not found - cannot read the queue)"
  }
  exit 0
}

if ($Unregister) {
  try {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop
    $iv = Join-Path $Vault '.claude\.ingest-drain.interval'
    if (Test-Path $iv) { Remove-Item $iv -Force }
    Write-Host "Removed $TaskName. _raw will only be announced interactively from now on."
  } catch {
    Write-Host "Not registered - nothing to remove."
  }
  exit 0
}

# --- preconditions -----------------------------------------------------------
if (-not (Test-Path $Script)) { throw "Drain script not found: $Script" }

$Launcher = Join-Path $Vault '.claude\scripts\run-drain.ps1'
if (-not (Test-Path $Launcher)) { throw "Launcher not found: $Launcher" }

if (-not (Find-Bash)) { throw "bash.exe not found. Install Git for Windows, or add it to PATH." }

# The action is deliberately a plain -File call into run-drain.ps1. Passing the
# bash invocation inline would nest three levels of quoting (scheduler ->
# powershell -> bash -lc); getting that wrong does not throw, it registers a task
# that fails silently on every tick. -WindowStyle Hidden keeps the drain off the
# desktop; its output goes to .ingest-drain.log either way.
$action = New-ScheduledTaskAction `
  -Execute 'powershell.exe' `
  -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Launcher`"" `
  -WorkingDirectory $Vault

# Ten years rather than [TimeSpan]::MaxValue: MaxValue serialises to
# P99999999DT23H59M59S, which the scheduler rejects outright as out of range.
# The repetition survives reboots, so a finite-but-long duration is indefinite
# in every sense that matters here.
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
  -RepetitionInterval (New-TimeSpan -Minutes $IntervalMinutes) `
  -RepetitionDuration (New-TimeSpan -Days 3650)

# -User is required, not decorative: a bare -AtLogOn trigger means "any user
# logs on", which is a machine-wide change and is refused without elevation. The
# failure surfaces as a bare "Access is denied" on Register-ScheduledTask with no
# hint that the trigger is the cause.
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"

# MultipleInstances IgnoreNew is what makes a short interval safe, and at 5
# minutes it stops being belt-and-braces and becomes the primary mechanism. The
# whole chain is synchronous - task -> powershell -> bash -> claude - so the task
# instance stays alive for the entire ingest, and every tick that lands during
# one is dropped by the scheduler without spawning anything. The lock underneath
# it then only has to handle the case the scheduler cannot see: an interactive
# session ingesting at the same time.
$settings = New-ScheduledTaskSettingsSet `
  -AllowStartIfOnBatteries `
  -DontStopIfGoingOnBatteries `
  -StartWhenAvailable `
  -MultipleInstances IgnoreNew `
  -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

try { Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction Stop } catch {}

# No -Principal object. Passing an explicit principal - even one naming the
# current user - asks the scheduler to set a security descriptor, which needs
# elevation; letting Register-ScheduledTask default to the invoking user gets the
# same Interactive, non-elevated task that a standard user is allowed to create.
# Interactive is the deliberate part: Claude's credentials are DPAPI-protected
# and tied to the logged-on session, so a run-when-logged-out task would
# authenticate unreliably.
$desc = "Drains the CAG Ideaverse _raw queue: one file per run via headless wiki-ingest, every $IntervalMinutes minutes."
try {
  Register-ScheduledTask -TaskName $TaskName `
    -Action $action -Trigger @($trigger, $logon) `
    -Settings $settings -Description $desc -ErrorAction Stop | Out-Null
} catch {
  Write-Host "Registration failed: $($_.Exception.Message)"
  Write-Host ""
  Write-Host "If this says access is denied, your policy restricts task creation."
  Write-Host "Re-run this script from an elevated PowerShell prompt."
  exit 1
}

# Record the interval where the hooks can read it. raw-watch.sh decides whether a
# drainer is alive from the heartbeat's age, and "too old" only means anything
# relative to how often a tick is expected -- at a 60 minute interval a 30 minute
# staleness window reads a perfectly healthy drain as dead, and the session then
# races it for the same file. Writing the number here means changing the interval
# fixes the hook rather than silently desynchronising it.
$IntervalMinutes | Out-File -FilePath (Join-Path $Vault '.claude\.ingest-drain.interval') -Encoding ascii

Write-Host "Registered $TaskName - every $IntervalMinutes minutes, one file per run."
Write-Host ""
Write-Host "  Watch it:    powershell -File .claude\scripts\register-drain-task.ps1 -Status"
Write-Host "  Dry run:     bash .claude/scripts/ingest-drain.sh --dry-run"
Write-Host "  Remove it:   powershell -File .claude\scripts\register-drain-task.ps1 -Unregister"
