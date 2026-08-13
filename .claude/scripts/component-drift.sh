#!/usr/bin/env bash
# Component registry drift: what exists under .claude/ vs what the vault's two
# component registries name.
#
#   bash .claude/scripts/component-drift.sh          # plain lines, one per finding
#   bash .claude/scripts/component-drift.sh --hook   # SessionStart JSON, silent when clean
#
# Two registries, checked independently, because they document the same system to
# different readers and drift apart one at a time:
#
#   wiki/CAG/Ideaverse Skills Reference.md      the vault's own architecture record
#   .claude/references/vault-skills-reference.md  the operator's how-to-drive doc
#
# On 2026-08-13 the second one still said "seven skills" and named neither
# wiki-clip nor wiki-find, while the first was current — so checking only the note
# reported the system clean while half its documentation was two skills stale.
# Each registry is reported by name: fixing one is not fixing the other.
#
# Why this exists at all: on 2026-08-12 the note's Scripts bullet was three entries
# short (ingest-drain.sh, run-drain.ps1, register-drain-task.ps1) while the sentence
# beside it still said the count was right. Nothing detects drift between what the
# system is and what its documentation says it is — the note's own last Open
# Question. This closes the mechanical half of that.
#
# Deliberately NOT in vault-check.sh: that is wiki-ingest's blocking gate, and
# failing an ingest over an undocumented script would be a false failure on an
# unrelated operation — which teaches everyone to ignore the four checks that
# do matter. Drift is judgment-shaped, so it lints (advisory) and announces.
#
# Reports both directions. Documented-but-absent matters as much as the reverse:
# it means a registry describes a component that no longer exists.

set -uo pipefail
VAULT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

# label|path-relative-to-vault. The label is what appears in every finding, so it
# reads as a location a human can go and fix.
REGISTRIES=(
  "the reference note (wiki/CAG/Ideaverse Skills Reference.md)|wiki/CAG/Ideaverse Skills Reference.md"
  "the skills reference (.claude/references/vault-skills-reference.md)|.claude/references/vault-skills-reference.md"
)

names() {  # $1 = dir, $2 = find args...; prints basenames one per line
  local dir="$1"; shift
  [ -d "$VAULT/.claude/$dir" ] || return 0
  find "$VAULT/.claude/$dir" -maxdepth 1 -mindepth 1 "$@" -printf '%f\n' 2>/dev/null | sort -u
}

findings=()
mentioned=""
label=""

check() {  # $1 = kind, $2 = newline-separated names on disk
  local kind="$1" disk="$2" n
  [ -n "$disk" ] || return 0
  while IFS= read -r n; do
    [ -n "$n" ] || continue
    grep -qxF "$n" <<<"$mentioned" || findings+=("$kind on disk but not named in $label: $n")
  done <<<"$disk"
}

# Skills are directories; *-workspace holds eval artifacts, not components.
skills="$(names skills -type d ! -name '*-workspace')"
# __pycache__ is a build artifact; a registry should not enumerate it.
scripts="$(names scripts -type f ! -name '__pycache__')"
agents="$(names agents -type f -name '*.md' | sed 's/\.md$//')"

for entry in "${REGISTRIES[@]}"; do
  label="${entry%%|*}"
  rel="${entry#*|}"
  ref="$VAULT/$rel"

  # A registry that has gone missing is itself drift, and the loudest kind — the
  # old behaviour (print and exit 0) hid the other registry's findings behind it,
  # and emitted bare text where --hook promises JSON.
  if [ ! -f "$ref" ]; then
    findings+=("registry missing: $rel")
    continue
  fi

  # Every `backticked` token in the file. Both registries name components inline
  # in prose and tables rather than in one list, so this is the honest way to ask
  # "does this document mention X at all" without parsing its structure.
  mentioned="$(grep -o '`[^`]*`' "$ref" | tr -d '`' | sort -u)"

  check "skill"  "$skills"
  check "script" "$scripts"
  check "agent"  "$agents"

  # ideaverse-cli is checked as ONE component: its internals police themselves
  # (README command table and registry-vs-disk parity in tests/test_contract.py),
  # so a registry names the package, not its files.
  if [ -d "$VAULT/.claude/ideaverse-cli" ]; then
    grep -qF 'ideaverse-cli' <<<"$mentioned" \
      || findings+=("package on disk but not named in $label: ideaverse-cli")
  fi

  # Reverse direction: the registry names a wiki-* skill or a *.sh/*.py/*.ps1 that
  # is gone. Scoped to those shapes so ordinary backticked prose isn't mistaken for
  # a component claim.
  #
  # Extension shapes are tested FIRST and the order is load-bearing: a script named
  # after its skill (`wiki-clip.sh`) matches `wiki-*` too, and checking that branch
  # first sends it hunting for a skill directory of that name — reporting drift
  # against a registry that was correct. An extension is the more specific signal.
  while IFS= read -r m; do
    case "$m" in
      *ideaverse-cli*)
        # Tested before the extension shapes (order load-bearing again): a
        # mention like `.claude/ideaverse-cli/cli.py` ends in .py but is a claim
        # about the package, not about scripts/. Path-shaped mentions resolve
        # against the vault root; anything else just asserts the package exists.
        # Registries should path-qualify package files (`.claude/ideaverse-cli/...`)
        # so bare names like `cli.py` never reach the scripts/ branch.
        p="${m#python }"; p="${p%% *}"
        case "$p" in
          .claude/ideaverse-cli*)
            [ -e "$VAULT/$p" ] || findings+=("$label names \`$m\` but $p does not exist") ;;
          *)
            [ -d "$VAULT/.claude/ideaverse-cli" ] || findings+=("$label names \`$m\` but .claude/ideaverse-cli does not exist") ;;
        esac ;;
      *.sh|*.py|*.ps1)
        [ -f "$VAULT/.claude/scripts/$m" ] || findings+=("$label names script \`$m\` but .claude/scripts/$m does not exist") ;;
      wiki-*)
        [ -d "$VAULT/.claude/skills/$m" ] || findings+=("$label names skill \`$m\` but .claude/skills/$m does not exist") ;;
    esac
  done <<<"$mentioned"
done

if [ "${1:-}" = "--hook" ]; then
  [ "${#findings[@]}" -eq 0 ] && exit 0
  list="$(printf '  - %s\n' "${findings[@]}")"
  context="Component registry drift — the vault's component registries no longer match .claude/:

$list
Registries: your vault's own architecture record note and
.claude/references/vault-skills-reference.md (the operator's how-to-drive doc).
Each finding names the one that is stale; fixing one is not fixing the other.
Update it (and the CAG MOC row if the skill count changed) when the current task
allows. Derive every name and count from disk rather than memory: an agent writing
this note from memory on 2026-08-12 invented an alias count and omitted three
scripts. If the user's prompt asks for something else, answer that first and
mention this rather than displacing it."
  if command -v jq >/dev/null 2>&1; then
    jq -n --arg ctx "$context" --arg msg "component drift: ${#findings[@]} undocumented or stale entr(ies)" \
      '{systemMessage: $msg, hookSpecificOutput: {hookEventName: "SessionStart", additionalContext: $ctx}}'
  else
    esc="$(printf '%s' "$context" | sed 's/\\/\\\\/g; s/"/\\"/g' | sed ':a;N;$!ba;s/\n/\\n/g')"
    printf '{"systemMessage":"component drift: %s entr(ies)","hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":"%s"}}\n' \
      "${#findings[@]}" "$esc"
  fi
  exit 0
fi

printf '%s\n' "${findings[@]+"${findings[@]}"}"
exit 0
