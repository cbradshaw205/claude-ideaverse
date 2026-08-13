#!/usr/bin/env bash
# Vault integrity check. Run after every ingestion.
#   bash .claude/scripts/vault-check.sh
#
# Checks:
#   1. Wikilink integrity  — every [[link]] resolves to a real note
#   2. MOC coverage        — every note is indexed in a Map of Content
#   3. Tag registry        — every tag is registered; no retired tags in use
#   4. Provenance          — every derived note records derived-from
#   5. MOC contract        — the agent-retrieval shape: required headings and
#                            the line budgets that keep MOC growth linear
#
# All five block (exit 1) — this is wiki-ingest's gate. Check 5 shipped advisory
# on 2026-08-13 while the seven MOCs were migrated one at a time, because failing
# an unrelated ingest over a not-yet-migrated MOC is the false failure that
# teaches people to ignore the checks that matter. It became blocking the same
# day, once every MOC passed it.
#
# NOTE: all path iteration is null-delimited. Vault filenames contain spaces;
# unquoted $(find ...) word-splits on them and silently produces false results.

set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

VAULT_NOTES=()
while IFS= read -r -d '' f; do VAULT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' -print0)

# Bridges.md is the cross-domain bridge ledger, not a note: no frontmatter, no
# provenance, not indexed by a MOC. Same standing as tags.md.
CONTENT_NOTES=()
while IFS= read -r -d '' f; do CONTENT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' ! -name '*MOC.md' ! -name 'tags.md' ! -name 'Bridges.md' -print0)

fail=0
section()  { printf '\n=== %s ===\n' "$1"; }
ok()       { printf '  OK — %s\n' "$1"; }
bad()      { printf '  FAIL — %s\n' "$1"; fail=1; }

# ---------- 1. wikilink integrity ----------
section "Wikilink integrity"
found=0
while IFS= read -r target; do
  [ -z "$target" ] && continue
  probe="${target#_archived/}"
  if [ -z "$(find wiki _archived -name "$probe.md" 2>/dev/null)" ]; then
    bad "dead link -> [[$target]]"; found=1
  fi
done < <(grep -roh '\[\[[^]]*\]\]' wiki/ | sed 's/\[\[//;s/\]\]//' | cut -d'|' -f1 | sort -u)
[ "$found" -eq 0 ] && ok "all wikilinks resolve"

# ---------- 2. MOC coverage ----------
section "MOC coverage"
moc_links=$(find wiki -name '*MOC.md' -exec grep -oh '\[\[[^]]*\]\]' {} + \
  | sed 's/\[\[//;s/\]\]//' | cut -d'|' -f1 | sort -u)
found=0
for f in "${CONTENT_NOTES[@]}"; do
  b=$(basename "$f" .md)
  if ! printf '%s\n' "$moc_links" | grep -qxF "$b"; then
    bad "not indexed in any MOC -> $b"; found=1
  fi
done
[ "$found" -eq 0 ] && ok "every note reachable from a MOC"

# Per-domain coverage. The check above pools every MOC's links, so a note is
# "covered" even when the only mention is a bridge paragraph in a neighbouring
# domain's MOC. The redesign makes each domain's MOC answerable for its own
# notes; until the migration lands this reports rather than fails.
found=0
while IFS= read -r -d '' dir; do
  domain=$(basename "$dir")
  moc="$dir/$domain MOC.md"
  if [ ! -f "$moc" ]; then
    bad "domain has no MOC -> wiki/$domain"; found=1; continue
  fi
  links=$(grep -o '\[\[[^]]*\]\]' "$moc" | sed 's/\[\[//;s/\]\]//' | cut -d'|' -f1 | sort -u)
  while IFS= read -r -d '' f; do
    b=$(basename "$f" .md)
    printf '%s\n' "$links" | grep -qxF "$b" \
      || { bad "not indexed in its own domain MOC -> $b (wiki/$domain)"; found=1; }
  done < <(find "$dir" -name '*.md' ! -name '*MOC.md' -print0)
done < <(find wiki -mindepth 1 -maxdepth 1 -type d -print0)
[ "$found" -eq 0 ] && ok "every note indexed in its own domain's MOC"

# ---------- 3. tag registry ----------
section "Tag registry"
# Valid tags: backticked cells above the "## Retired tags" heading.
valid=$(sed '/^## Retired tags/,$d' wiki/tags.md \
  | grep -oh '^| `[a-z0-9/-]*`' | tr -d '|` ' | sort -u)
# Retired tags: first column below that heading.
retired=$(sed -n '/^## Retired tags/,$p' wiki/tags.md \
  | grep -oh '^| `[a-z0-9/-]*`' | tr -d '|` ' | sort -u)
# Tags in use. Both YAML forms count: the inline `tags: [a, b]` the skills write,
# and the block list Obsidian rewrites frontmatter into when properties are edited
# in the UI. Only the first frontmatter block of each file is read.
in_use=$(awk '
  FNR==1 { fm=0; intags=0 }
  /^---[[:space:]]*$/ { fm++; intags=0; next }
  fm!=1 { next }
  /^tags:[[:space:]]*\[/ {
    line=$0; sub(/^tags:[[:space:]]*\[/,"",line); sub(/\][[:space:]]*$/,"",line)
    n=split(line,a,",")
    for (i=1;i<=n;i++) { gsub(/^[[:space:]]+|[[:space:]]+$/,"",a[i]); if (a[i]!="") print a[i] }
    intags=0; next
  }
  /^tags:[[:space:]]*$/ { intags=1; next }
  intags {
    if ($0 ~ /^[[:space:]]*-[[:space:]]*/) {
      t=$0; sub(/^[[:space:]]*-[[:space:]]*/,"",t)
      gsub(/^[[:space:]]+|[[:space:]]+$/,"",t); gsub(/^"|"$/,"",t)
      if (t!="") print t
      next
    }
    intags=0
  }
' "${VAULT_NOTES[@]}" | sort -u)
found=0
while IFS= read -r t; do
  [ -z "$t" ] && continue
  if printf '%s\n' "$t" | grep -qx '[0-9]*'; then
    # Obsidian rejects all-digit tags outright, and one invalid entry breaks the
    # whole tags property on the note. Nest them instead: year/2026, not 2026.
    bad "all-digit tag -> $t (Obsidian rejects it; nest it, e.g. year/$t)"; found=1
  elif printf '%s\n' "$retired" | grep -qxF "$t"; then
    bad "retired tag still in use -> $t"; found=1
  elif ! printf '%s\n' "$valid" | grep -qxF "$t"; then
    bad "unregistered tag -> $t (add to wiki/tags.md or use an existing tag)"; found=1
  fi
done < <(printf '%s\n' "$in_use")
[ "$found" -eq 0 ] && ok "all tags registered, no retired tags in use"

# ---------- 4. provenance ----------
section "Provenance"
found=0
for f in "${CONTENT_NOTES[@]}"; do
  n=$(grep -c '^derived-from:' "$f")
  if [ "$n" -eq 0 ]; then bad "missing derived-from -> $f"; found=1
  elif [ "$n" -gt 1 ]; then bad "duplicate derived-from ($n) -> $f"; found=1; fi
done
[ "$found" -eq 0 ] && ok "every derived note records its source"

# ---------- 5. MOC contract ----------
# The agent-retrieval shape from the 2026-08-13 MOC redesign. Limits are BYTE
# budgets: bytes are what cost tokens.
#
# The budget applies to the AUTHORED part of a line — the hook after the
# wikilink, the claim after the ledger's link pair — never to the whole line.
# Measuring the whole line was the first implementation and it was quietly
# unfair: "White-Label and Subcontracting Channels" spends 42 bytes before its
# author writes anything, so a bridge between two verbosely-named notes got less
# room to say something than one between short-named notes. Nobody chose that,
# and it was about to become a blocking rule.
#
# `## Positions` was added to the contract on 2026-08-13, during the first
# domain migration. The approved plan treated `## Domain notes` as bridges; the
# AI Engineering MOC showed it was two things — 40 lines of intra-domain
# synthesis (settled positions, reading rules) ahead of the cross-domain
# bridges. The synthesis is judgment that no note owns and the ledger cannot
# hold, so it gets a bounded section of its own. It is bounded because positions
# consolidate as they accumulate; they do not grow one per note.
section "MOC contract"
MOC_HEADINGS=("## Routing" "## Notes" "## Positions" "## Open Questions" "## Related")
HOOK_MAX=130       # a note's hook, after its wikilink
ROUTING_MAX=180    # a cluster's one-line description
POSITION_MAX=210   # a position's claim
CLAIM_MAX=140      # a bridge's claim, after the ledger's link pair
before=$fail

# Strip list marker, any leading wikilink, and the separator after it, leaving
# what the author actually wrote.
authored() {
  printf '%s' "$1" | sed 's/^- *//; s/^\[\[[^]]*\]\]//; s/^[^A-Za-z0-9(*"]*//'
}

# $1 section heading, $2 budget, $3 label, $4 file
budget_section() {
  local moc="$4" line body
  while IFS= read -r line; do
    body=$(authored "$line")
    [ "${#body}" -gt "$2" ] \
      && bad "$3 ${#body} B > $2 -> $moc :: $(printf '%.50s' "$body")..."
    # Exact heading match, not a prefix: `$0 ~ "^## Notes"` also matches
    # `## Notes-On-Things`, which a probe caught linting the wrong section's
    # lines against the wrong budget.
  done < <(awk -v h="$1" '$0 == h {s=1;next} /^## /{s=0} s && /^- /' "$moc")
}

while IFS= read -r -d '' moc; do
  for h in "${MOC_HEADINGS[@]}"; do
    grep -qxF "$h" "$moc" || bad "missing heading '$h' -> $moc"
  done
  budget_section "## Notes"     "$HOOK_MAX"     "hook"     "$moc"
  budget_section "## Routing"   "$ROUTING_MAX"  "routing"  "$moc"
  budget_section "## Positions" "$POSITION_MAX" "position" "$moc"
done < <(find wiki -name '*MOC.md' -print0)

# Bridge ledger: one line per bridge, four ` | ` fields —
#   - DATE | Domain A <-> Domain B | [[Note A]] <-> [[Note B]] | claim
# Flat and greppable on purpose: it must stay usable when the CLI is not.
LEDGER="wiki/Bridges.md"
if [ -f "$LEDGER" ]; then
  n=0
  while IFS= read -r line; do
    n=$((n + 1))
    fields=$(printf '%s' "$line" | awk -F' \\| ' '{print NF}')
    [ "$fields" -eq 4 ] || { bad "ledger line $fields fields, want 4 -> $(printf '%.54s' "$line")..."; continue; }
    printf '%s' "$line" | grep -qE '^- 20[0-9]{2}-[0-9]{2}-[0-9]{2} \| ' \
      || bad "ledger line missing leading ISO date -> $(printf '%.54s' "$line")..."
    [ "$(printf '%s' "$line" | grep -o '\[\[[^]]*\]\]' | wc -l)" -eq 2 ] \
      || bad "ledger line needs exactly 2 wikilinks -> $(printf '%.54s' "$line")..."
    claim=$(printf '%s' "$line" | awk -F' \\| ' '{print $4}')
    [ "${#claim}" -le "$CLAIM_MAX" ] \
      || bad "ledger claim ${#claim} B > $CLAIM_MAX -> $(printf '%.50s' "$claim")..."
    # Fence-aware: the file documents its own format with a worked example, and a
    # naive `grep '^- '` would lint that example as a real entry. This vault has
    # already paid for three parsers that disagreed about code fences.
  done < <(awk '/^```/{f=!f; next} !f && /^- /' "$LEDGER")
  printf '  note — bridge ledger present, %d entries checked\n' "$n"
else
  printf '  note — no bridge ledger yet (wiki/Bridges.md); the first cross-domain link creates it\n'
fi

[ "$fail" -eq "$before" ] && ok "all MOCs match the retrieval contract"

# ---------- summary ----------
section "Totals"
printf '  notes: %s   raw: %s   archived: %s\n' \
  "${#VAULT_NOTES[@]}" "$(find _raw -name '*.md' | wc -l)" "$(find _archived -name '*.md' | wc -l)"
if [ "$fail" -eq 0 ]; then printf '\nVault clean.\n'; else printf '\nIssues found above.\n'; fi
exit "$fail"
