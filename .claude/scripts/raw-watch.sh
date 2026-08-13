#!/usr/bin/env bash
# Announce unprocessed files in _raw so the session picks them up on its own.
# Invoked by the SessionStart and UserPromptSubmit hooks in .claude/settings.json.
#
#   raw-watch.sh session-start   re-announce everything (a new session has no memory)
#   raw-watch.sh user-prompt     announce only files not announced yet this session
#
# Seen filenames live in .claude/.raw-seen, so a file dropped mid-session is
# announced once rather than on every prompt.
#
# Two queues, and the distinction is the point. Ordinary files are drained
# unattended by ingest-drain.sh every few minutes, so telling a session to grab
# one races the scheduled run for the same file. Deferred files are the ones a
# headless run *refused* — sensitive content, an unreadable format, a judgment
# call it would not make alone — and those are exactly what a human session is
# for. So: mention the queue, escalate the deferrals.

set -uo pipefail

MODE="${1:-user-prompt}"
VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RAW="$VAULT/_raw"
SEEN="$VAULT/.claude/.raw-seen"
DEFERRED="$VAULT/.claude/.ingest-deferred"
HEARTBEAT="$VAULT/.claude/.ingest-drain.heartbeat"
INTERVAL_FILE="$VAULT/.claude/.ingest-drain.interval"

# Inside a drain run this hook would announce the queue to the very session sent
# to process it, telling it to stand off the file it was just assigned. Stay quiet.
[ -n "${CAG_DRAIN_RUN:-}" ] && exit 0

[ -d "$RAW" ] || exit 0

# Filenames contain spaces -- -print0 throughout, never an unquoted $(find ...).
current=""
while IFS= read -r -d '' f; do
  base="$(basename "$f")"
  case "$base" in .* | README.md) continue ;; esac
  current+="$base"$'\n'
done < <(find "$RAW" -maxdepth 1 -type f -print0 2>/dev/null | sort -z)

# _raw is empty: forget what was announced, so a re-added file announces again.
[ -n "$current" ] || { : >"$SEEN"; exit 0; }

touch "$SEEN"

if [ "$MODE" = "session-start" ]; then
  EVENT="SessionStart"
  new="$current"
else
  EVENT="UserPromptSubmit"
  new="$(comm -13 <(sort "$SEEN") <(printf '%s' "$current" | sort))"
fi

printf '%s' "$current" >"$SEEN"

# $current carries a trailing newline; comm's output does not. Normalise, or the
# session-start branch grows a phantom empty entry and miscounts.
new="$(printf '%s' "$new")"

[ -n "$new" ] || exit 0

# Split the announcement set against the deferral list. grep -Fxq matches whole
# lines literally, so a name containing regex metacharacters cannot mismatch.
queued=""; blocked=""
while IFS= read -r base; do
  [ -n "$base" ] || continue
  if grep -Fxq "$base" "$DEFERRED" 2>/dev/null; then
    blocked+="$base"$'\n'
  else
    queued+="$base"$'\n'
  fi
done <<<"$new"
queued="$(printf '%s' "$queued")"
blocked="$(printf '%s' "$blocked")"

count_of() { [ -n "$1" ] && printf '%s\n' "$1" | wc -l | tr -d ' ' || printf 0; }
list_of()  { printf '%s\n' "$1" | sed 's/^/  - /'; }

nq="$(count_of "$queued")"
nb="$(count_of "$blocked")"

# Is the unattended drain actually running? The heartbeat is touched only by a
# real scheduled tick, so a recent mtime is evidence rather than an assumption
# about whether the task was ever registered. Getting this wrong in either
# direction is bad: claiming a drain that is not running leaves files to rot,
# and denying one that is running makes the session race it for the same file.
#
# "Stale" is meaningless without knowing how often a tick is due, so the window
# is three intervals, read from the file the registration script writes. Three
# rather than one because a missed tick is normal — a laptop asleep, or a long
# ingest holding the lock — and one missed tick must not flip the answer.
interval=10
if [ -f "$INTERVAL_FILE" ]; then
  parsed="$(tr -dc '0-9' <"$INTERVAL_FILE" 2>/dev/null)"
  [ -n "$parsed" ] && interval="$parsed"
fi
window=$(( interval * 3 ))

drain_live=0
if [ -f "$HEARTBEAT" ] && find "$HEARTBEAT" -newermt "-$window minutes" 2>/dev/null | grep -q .; then
  drain_live=1
fi

# A drain holding the ingest lock is proof of life that outranks the heartbeat,
# and at short intervals it is the only correct answer. The heartbeat is touched
# when a tick *starts*; the scheduled task is set to IgnoreNew, so while an ingest
# runs no further tick starts and nothing touches it. At a five minute interval
# the window is fifteen, so a twenty minute ingest ages its own heartbeat past
# stale and the drain would be declared dead at the exact moment it is busiest.
#
# Capture and glob-match rather than pipe into grep: `status` exits 3 to *mean*
# "held", and under the `set -o pipefail` at the top of this file that 3 would
# propagate through the pipeline and read as a failed test — inverting the check
# precisely when the lock is held, which is the only case it exists for.
if [ "$drain_live" -eq 0 ]; then
  lock_state="$(bash "$VAULT/.claude/scripts/ingest-lock.sh" status 2>/dev/null || true)"
  case "$lock_state" in *"held by: drain"*) drain_live=1 ;; esac
fi

# How soon the queue actually clears, phrased honestly. At a ten minute interval
# "in a few minutes" is true; at sixty it is not, and a session told the wrong
# thing will either sit on work that is not coming or grab a file mid-drain.
if [ "$interval" -le 15 ]; then
  soon="within a few minutes"
else
  soon="on its next run, at most $interval minutes away"
fi

context=""
summary=""

if [ "$nq" -gt 0 ]; then
  noun="file"; [ "$nq" -eq 1 ] || noun="files"
  if [ "$drain_live" -eq 1 ]; then
    context+="$nq unprocessed $noun in \`_raw\`:
$(list_of "$queued")

The unattended drain is running and will take $([ "$nq" -eq 1 ] && echo "this" || echo "these") $soon,
one file per run. Do not ingest $([ "$nq" -eq 1 ] && echo "it" || echo "them") unprompted — a scheduled run may already
be mid-ingest on the same file. Mention the queue and offer; if the user wants it
done now, invoke \`wiki-ingest\`, whose Phase 0 claims the same lock the drain
holds. If a tick already has it, the skill will tell you which file it is on and
stop rather than racing it."
    summary="_raw: $nq $noun queued (auto-drain active)"
  else
    context+="$nq unprocessed $noun awaiting ingestion in \`_raw\`:
$(list_of "$queued")

The unattended drain looks idle, so nothing will process $([ "$nq" -eq 1 ] && echo "this" || echo "these") but you.
Invoke the \`wiki-ingest\` skill — its Phase 0 still claims the ingest lock, which
covers the case where the drain wakes up mid-ingest. Honour that skill's cadence:
one file, then report and stop for confirmation before the next."
    summary="_raw: $nq $noun queued for ingest"
  fi
fi

if [ "$nb" -gt 0 ]; then
  noun="file"; verb="was"; it="it"
  [ "$nb" -eq 1 ] || { noun="files"; verb="were"; it="them"; }
  [ -n "$context" ] && context+="

"
  context+="$nb $noun in \`_raw\` $verb DEFERRED by an unattended run — a headless
session declined to process $it and left $it untouched:
$(list_of "$blocked")

Deferral means the run hit something it would not decide alone: sensitive
material, an unreadable format, or a genuinely ambiguous call. That judgment is
now owed to the user, and nothing else in the system will ask for it. Raise
$it — check \`.claude/.ingest-drain.log\` for the reason, read the file, and ask
what to do. Once resolved, remove the name from \`.claude/.ingest-deferred\` so
the drain will pick it up again."
  if [ -n "$summary" ]; then
    summary+=", $nb deferred"
  else
    summary="_raw: $nb $noun deferred, needs a decision"
  fi
fi

[ -n "$context" ] || exit 0

context+="

If the user's prompt asks for something unrelated, answer that first and mention
this rather than displacing what they asked for."

if command -v jq >/dev/null 2>&1; then
  jq -n --arg ctx "$context" --arg ev "$EVENT" --arg msg "$summary" \
    '{systemMessage: $msg, hookSpecificOutput: {hookEventName: $ev, additionalContext: $ctx}}'
else
  # No jq: escape by hand so a quote or backslash in a filename cannot break the JSON.
  esc="$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g' | sed ':a;N;$!ba;s/\n/\\n/g')"
  msg="$(printf '%s' "$summary" | sed 's/\\/\\\\/g; s/"/\\"/g')"
  printf '{"systemMessage":"%s","hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' \
    "$msg" "$EVENT" "$esc"
fi
