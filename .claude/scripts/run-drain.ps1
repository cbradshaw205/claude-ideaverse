# Launcher: the scheduled task's entry point. Locates Git Bash and runs ingest-drain.sh.
#
# ASCII only - see the note in register-drain-task.ps1. PowerShell 5.1 reads a
# BOM-less .ps1 as ANSI and a UTF-8 dash becomes an unterminated string.
#
# This exists so the Task Scheduler action can be a plain `powershell.exe -File
# <path>` with no nested quoting. Passing the bash invocation inline as -Command
# means three levels of quotes (scheduler -> powershell -> bash -lc); getting it
# wrong does not throw, it registers a task that fails every ten minutes forever.
#
# powershell.exe is launched -WindowStyle Hidden by the task and bash inherits
# that hidden console, so the drain never puts a window on the desktop - which
# matters more the shorter the interval gets.

$ErrorActionPreference = 'Stop'

$vault  = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$script = Join-Path $vault '.claude\scripts\ingest-drain.sh'
$log    = Join-Path $vault '.claude\.ingest-drain.log'

function Write-Log($msg) {
  $stamp = (Get-Date).ToString('yyyy-MM-ddTHH:mm:ss')
  Add-Content -Path $log -Value "$stamp  LAUNCHER $msg" -Encoding utf8
}

# Git Bash first, PATH last. On a default Windows install PATH also contains
# C:\Windows\System32\bash.exe, which is the WSL launcher: it runs a different
# operating system with a different filesystem view, where this vault is at
# /mnt/d and not /d. Resolving to it does not error in any obvious way, it just
# fails to find the script - so the known-good interpreter is chosen explicitly
# and anything under System32 is refused outright.
function Find-GitBash {
  foreach ($c in @(
    'C:\Program Files\Git\bin\bash.exe',
    'C:\Program Files\Git\usr\bin\bash.exe',
    'C:\Program Files (x86)\Git\bin\bash.exe',
    "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe"
  )) {
    if (Test-Path $c) { return $c }
  }
  $onPath = (Get-Command bash.exe -ErrorAction SilentlyContinue).Source
  if ($onPath -and $onPath -notlike "$env:SystemRoot\System32\*") { return $onPath }
  return $null
}

$bash = Find-GitBash
if (-not $bash) {
  Write-Log "git bash not found; drain skipped"
  exit 1
}

# bash needs a POSIX path; -l loads the login profile so `claude` is on PATH.
$posix = ($script -replace '\\', '/')
& $bash -lc "bash '$posix'"
$rc = $LASTEXITCODE
if ($rc -ne 0) { Write-Log "ingest-drain.sh exited $rc" }
exit $rc
