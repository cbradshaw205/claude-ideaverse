#!/usr/bin/env bash
# Announce unprocessed files in _raw so the session picks them up on its own.
# Invoked by the SessionStart and UserPromptSubmit hooks in .claude/settings.json.
#
#   raw-watch.sh session-start   re-announce everything (a new session has no memory)
#   raw-watch.sh user-prompt     announce only files not announced yet this session
#
# Seen filenames live in .claude/.raw-seen, so a file dropped mid-session is
# announced once rather than on every prompt.

set -uo pipefail

MODE="${1:-user-prompt}"
VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RAW="$VAULT/_raw"
SEEN="$VAULT/.claude/.raw-seen"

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

count="$(printf '%s\n' "$new" | wc -l | tr -d ' ')"
list="$(printf '%s\n' "$new" | sed 's/^/  - /')"
noun="file"
[ "$count" -eq 1 ] || noun="files"

context="$count unprocessed $noun awaiting ingestion in \`_raw\`:
$list

Invoke the \`wiki-ingest\` skill to process this now. Honour that skill's cadence:
one file, then report and stop for confirmation before the next.

If the user's prompt asks for something unrelated, answer that first and mention
the queue rather than displacing what they asked for."

if command -v jq >/dev/null 2>&1; then
  jq -n --arg ctx "$context" --arg ev "$EVENT" --arg msg "_raw: $count $noun queued for ingest" \
    '{systemMessage: $msg, hookSpecificOutput: {hookEventName: $ev, additionalContext: $ctx}}'
else
  # No jq: escape by hand so a quote or backslash in a filename cannot break the JSON.
  esc="$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g' | sed ':a;N;$!ba;s/\n/\\n/g')"
  printf '{"systemMessage":"_raw: %s %s queued for ingest","hookSpecificOutput":{"hookEventName":"%s","additionalContext":"%s"}}\n' \
    "$count" "$noun" "$EVENT" "$esc"
fi
