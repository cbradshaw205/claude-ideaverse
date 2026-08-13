#!/usr/bin/env bash
# Vault integrity check. Run after every ingestion.
#   bash .claude/scripts/vault-check.sh
#
# Checks:
#   1. Wikilink integrity  — every [[link]] resolves to a real note
#   2. MOC coverage        — every note is indexed in a Map of Content
#   3. Tag registry        — every tag is registered; no retired tags in use
#   4. Provenance          — every derived note records derived-from
#
# NOTE: all path iteration is null-delimited. Vault filenames contain spaces;
# unquoted $(find ...) word-splits on them and silently produces false results.

set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

VAULT_NOTES=()
while IFS= read -r -d '' f; do VAULT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' -print0)

CONTENT_NOTES=()
while IFS= read -r -d '' f; do CONTENT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' ! -name '*MOC.md' ! -name 'tags.md' -print0)

fail=0
section() { printf '\n=== %s ===\n' "$1"; }
ok()      { printf '  OK — %s\n' "$1"; }
bad()     { printf '  FAIL — %s\n' "$1"; fail=1; }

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

# ---------- summary ----------
section "Totals"
printf '  notes: %s   raw: %s   archived: %s\n' \
  "${#VAULT_NOTES[@]}" "$(find _raw -name '*.md' | wc -l)" "$(find _archived -name '*.md' | wc -l)"
if [ "$fail" -eq 0 ]; then printf '\nVault clean.\n'; else printf '\nIssues found above.\n'; fi
exit "$fail"
