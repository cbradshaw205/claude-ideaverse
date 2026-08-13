#!/usr/bin/env bash
# Drain _raw unattended: process ONE file per run via a headless Claude session.
# Registered as a Windows scheduled task firing every few minutes — see
# .claude/scripts/register-drain-task.ps1, which owns the interval and records it
# in .claude/.ingest-drain.interval for the hooks to read.
#
#   ingest-drain.sh            process one file if any are waiting
#   ingest-drain.sh --dry-run  report what it would pick, invoke nothing
#   ingest-drain.sh --status   show queue, deferrals, and recent runs
#
# One file per run is deliberate: it is the wiki-ingest skill's own cadence, not
# a limit imposed here. The skill processes one file, reports, and stops for
# confirmation — with no human to confirm, the session simply ends, which is
# exactly the right unattended behaviour. The next tick takes the next file.
# Draining happens through repetition rather than batching, so every file gets a
# full-context resolve phase and no run risks compaction. Throughput therefore
# comes from a short interval, not from processing more per run.
#
# State (all gitignored):
#   .claude/.ingest-deferred   files a run could not process — skipped hereafter
#   .claude/.ingest-drain.log  one line per run, surfaced by raw-watch.sh
#   .claude/.ingest-drain.lock lock dir, held through the run — see ingest-lock.sh
#
# The lock is shared with interactive ingests: the wiki-ingest skill claims the
# same mutex before it selects a file, so a human asking for an ingest and a
# scheduled tick can no longer land on the same file, or on each other's MOC and
# tags.md edits. Whichever gets there first runs; the other stands off.

set -uo pipefail

VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RAW="$VAULT/_raw"
DEFERRED="$VAULT/.claude/.ingest-deferred"
LOG="$VAULT/.claude/.ingest-drain.log"
# Touched on every scheduled tick, and by nothing else. raw-watch.sh reads its
# mtime to decide whether a drainer actually exists. It is deliberately not the
# log: --status and --dry-run touch the log, so a human glancing at the queue
# would otherwise forge proof of a drainer that was never registered, and the
# session would politely stand off files nothing is coming for.
HEARTBEAT="$VAULT/.claude/.ingest-drain.heartbeat"
SETTINGS="$VAULT/.claude/ingest-drain-settings.json"
LOCKSH="$VAULT/.claude/scripts/ingest-lock.sh"

# A run that has not finished in 20 minutes is wedged, not slow: a normal ingest
# is minutes. The lock's own staleness window sits above this, so the timeout
# fires first and a crashed run cannot block the queue for longer than that.
RUN_TIMEOUT=1200

MODE=run
case "${1:-}" in
  --dry-run) MODE=dry ;;
  --status)  MODE=status ;;
  -h|--help) sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
  "") ;;
  *) printf 'unknown argument: %s\n' "$1" >&2; exit 1 ;;
esac

[ -d "$RAW" ] || exit 0
touch "$DEFERRED" "$LOG" 2>/dev/null

# Before the queue check, so an empty _raw still proves the scheduler is firing.
[ "$MODE" = run ] && touch "$HEARTBEAT" 2>/dev/null

# ---------- queue ----------
# Filenames contain spaces — -print0 throughout, never an unquoted $(find ...).
# grep -Fxq matches the whole line literally so a deferred "AI Notes.md" cannot
# be confused with "AI Notes.md.bak" or a name containing regex metacharacters.
queue=()
deferred_now=()
build_queue() {
  queue=()
  deferred_now=()
  while IFS= read -r -d '' f; do
    base="$(basename "$f")"
    case "$base" in .* | README.md) continue ;; esac
    if grep -Fxq "$base" "$DEFERRED" 2>/dev/null; then
      deferred_now+=("$base")
    else
      queue+=("$base")
    fi
  done < <(find "$RAW" -maxdepth 1 -type f -print0 2>/dev/null | sort -z)
}

if [ "$MODE" = status ]; then
  build_queue
  printf '\n=== _raw queue ===\n'
  [ "${#queue[@]}" -eq 0 ] && printf '  (empty)\n'
  for b in ${queue[@]+"${queue[@]}"}; do printf '  - %s\n' "$b"; done
  printf '\n=== deferred (needs a human) ===\n'
  [ "${#deferred_now[@]}" -eq 0 ] && printf '  (none)\n'
  for b in ${deferred_now[@]+"${deferred_now[@]}"}; do printf '  - %s\n' "$b"; done
  printf '\n=== ingest lock ===\n'
  bash "$LOCKSH" status 2>&1 | sed 's/^/  /'
  printf '\n=== recent runs ===\n'
  tail -n 10 "$LOG" 2>/dev/null | sed 's/^/  /'
  printf '\n'
  exit 0
fi

if [ "$MODE" = dry ]; then
  build_queue
  [ "${#queue[@]}" -gt 0 ] || { printf 'nothing queued\n'; exit 0; }
  printf 'would ingest: %s\n' "${queue[0]}"
  printf 'queued: %s   deferred: %s\n' "${#queue[@]}" "${#deferred_now[@]}"
  bash "$LOCKSH" status >/dev/null 2>&1 || printf 'but the ingest lock is held — this tick would stand off\n'
  exit 0
fi

# ---------- lock ----------
# Claimed BEFORE the queue is read, and that ordering is the whole point. Picking
# a target first and locking second leaves a window where an interactive session
# takes the same file — the tick would then hand a headless run a filename that no
# longer exists, and the "did it leave _raw?" outcome check would score someone
# else's ingest as this run's success.
#
# A tick that finds the lock held exits quietly rather than queueing behind it;
# the next tick is only minutes away, and whoever holds it is doing this run's job.
#
# The pre-check is an optimisation, not the decision: most ticks find _raw empty,
# and there is no reason for those to take a mutex a session might be waiting on.
# The read that counts is the one after the lock.
build_queue
[ "${#queue[@]}" -gt 0 ] || exit 0

if ! lock_out="$(bash "$LOCKSH" acquire --holder drain --file '(selecting)' 2>&1)"; then
  # One line, not the full holder report. At a five-minute cadence a standoff is
  # an ordinary event rather than an incident, and a five-line block per tick
  # would push the ingest results this log exists for out of `--status`'s tail.
  # The live detail is one `ingest-lock.sh status` away when it is actually wanted.
  printf '%s  skipped, lock held by %s on: %s\n' "$(date +%FT%T)" \
    "$(printf '%s\n' "$lock_out" | sed -n 's/^held by: //p')" \
    "$(printf '%s\n' "$lock_out" | sed -n 's/^file: *//p')" >>"$LOG"
  exit 0
fi
TOKEN="$(printf '%s\n' "$lock_out" | sed -n 's/^token=//p')"
trap 'bash "$LOCKSH" release "$TOKEN" >/dev/null 2>&1' EXIT INT TERM

# Now that nothing else can be mid-ingest, the queue is a stable read.
build_queue
[ "${#queue[@]}" -gt 0 ] || exit 0
target="${queue[0]}"
bash "$LOCKSH" retarget "$TOKEN" "$target" >/dev/null 2>&1

# ---------- invoke ----------
CLAUDE="$(command -v claude || echo "$HOME/.local/bin/claude")"
if [ ! -x "$CLAUDE" ]; then
  printf '%s  ERROR claude CLI not found\n' "$(date +%FT%T)" >>"$LOG"
  exit 1
fi

# The unattended-specific instructions live here rather than in the skill: the
# skill's behaviour is correct as written, and this run is the only context where
# "there is nobody to ask" is true. Keeping it in the prompt means the interactive
# workflow stays exactly what it has always been.
prompt="Invoke the wiki-ingest skill and process exactly one file from _raw: \"$target\"

This is an unattended scheduled run. There is no human present and no reply will
ever come, so a question asked here is a question never answered.

If the skill's triage says to stop and ask — client names, contract terms or
credentials, structured records, a format you cannot read, anything ambiguous
enough that you would want confirmation — then defer instead of guessing: create
no notes, make no commit, leave the file in _raw exactly as you found it, and end
the run stating what you would have asked. Deferring is a clean outcome, not a
failure; the file will be raised with the user in their next interactive session.
Guessing is the failure, because nobody will be watching to catch it.

Otherwise run the full workflow through Phase 8, committing the notes as usual.
Do not push. Do not process a second file."

cd "$VAULT" || exit 1
started=$(date +%FT%T)

# Suppress the queue hooks inside our own child session. Without this, the drain
# session starts by being told "the drain is running, do not ingest unprompted"
# — its own announcement, arriving as an instruction that contradicts the task it
# was just given. The hooks read this variable and stay silent for drain runs.
export CAG_DRAIN_RUN=1

# claude.exe is a native Windows binary, so a POSIX path reaches it only through
# MSYS2's heuristic argument conversion — which is exactly the kind of silent
# mangling that would leave the run executing with default permissions instead
# of this vault's restricted envelope. Convert explicitly and fail loudly if the
# file is not there, rather than letting a bad path degrade into a permissive run.
settings_arg="$SETTINGS"
command -v cygpath >/dev/null 2>&1 && settings_arg="$(cygpath -w "$SETTINGS")"
if [ ! -f "$SETTINGS" ]; then
  printf '%s  ERROR permission envelope missing: %s\n' "$(date +%FT%T)" "$SETTINGS" >>"$LOG"
  exit 1
fi

runner=(); command -v timeout >/dev/null 2>&1 && runner=(timeout "$RUN_TIMEOUT")
"${runner[@]}" "$CLAUDE" -p "$prompt" \
  --settings "$settings_arg" \
  --permission-mode acceptEdits \
  >>"$LOG.out" 2>&1
rc=$?

# ---------- outcome ----------
# The archive move is the completion marker — the skill's Phase 6 moves the file
# out of _raw only on success. So "is it still there?" is a more honest signal
# than the exit code, which is 0 whenever the model finished talking regardless
# of what it decided. A deferral and a clean ingest both exit 0; only the
# filesystem distinguishes them.
if [ -e "$RAW/$target" ]; then
  printf '%s\n' "$target" >>"$DEFERRED"
  if [ "$rc" -eq 124 ]; then
    printf '%s  TIMEOUT after %ss, deferred: %s\n' "$started" "$RUN_TIMEOUT" "$target" >>"$LOG"
  else
    printf '%s  DEFERRED (rc=%s): %s\n' "$started" "$rc" "$target" >>"$LOG"
  fi
else
  printf '%s  ingested: %s\n' "$started" "$target" >>"$LOG"
fi

exit 0
