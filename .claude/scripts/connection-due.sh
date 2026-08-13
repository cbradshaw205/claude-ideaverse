#!/usr/bin/env bash
# Announce when the connection pass is due. Invoked by the SessionStart hook.
#
# Cadence (design decision 2026-08-12): due after 10 ingests since the last pass,
# OR once per day — whichever comes first — but never with zero ingests, because
# an unchanged graph has nothing new to connect.
#
# State lives in .claude/.connection-state (last_pass=YYYY-MM-DD, archived=N).
# Ingests are counted by the _archived file count: every ingest archives exactly
# one raw file, so the delta since last pass IS the ingest count. The wiki-connect
# skill rewrites the state file when a pass completes.
#
# First run initializes the baseline silently — no announcement, no pass owed for
# material that was already integrated when the cadence began.

set -uo pipefail

# Drain runs have one job and no human to run a connection pass for. Announcing
# one there only competes with the ingest the session was started to perform.
[ -n "${CAG_DRAIN_RUN:-}" ] && exit 0

VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE="$VAULT/.claude/.connection-state"

count=$(find "$VAULT/_archived" -name '*.md' 2>/dev/null | wc -l | tr -d ' ')
today=$(date +%F)

if [ ! -f "$STATE" ]; then
  printf 'last_pass=%s\narchived=%s\n' "$today" "$count" >"$STATE"
  exit 0
fi

last_pass=$(grep '^last_pass=' "$STATE" | cut -d= -f2)
saved=$(grep '^archived=' "$STATE" | cut -d= -f2)
delta=$(( count - saved ))

due=""
if [ "$delta" -ge 10 ]; then
  due="$delta ingests since the last pass (threshold: 10)"
elif [ "$delta" -ge 1 ] && [ "$last_pass" \< "$today" ]; then
  due="$delta ingest(s) since the last pass on $last_pass (daily cadence)"
fi

[ -n "$due" ] || exit 0

context="The connection pass is due: $due.

Invoke the \`wiki-connect\` skill to propose new links between existing notes.
Proposals only — it never applies links. If the user's prompt asks for something
else, answer that first and mention this is pending rather than displacing it."

if command -v jq >/dev/null 2>&1; then
  jq -n --arg ctx "$context" --arg msg "connection pass due: $due" \
    '{systemMessage: $msg, hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $ctx}}'
else
  esc="$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g' | sed ':a;N;$!ba;s/\n/\\n/g')"
  printf '{"systemMessage":"connection pass due: %s","hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' \
    "$due" "$esc"
fi
