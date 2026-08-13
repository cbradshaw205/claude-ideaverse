#!/usr/bin/env bash
# Advisory vault lint. REPORT-ONLY: always exits 0, never blocks ingest.
#   bash .claude/scripts/vault-lint.sh
#   AGE_DAYS=90 bash .claude/scripts/vault-lint.sh   (fast-aging threshold)
#
# Blocking invariants (dead links, MOC coverage, tag registry, provenance
# presence) live in vault-check.sh, embedded in ingest. This script reports the
# judgment-shaped rest — findings a human should see, not gates:
#
#   1. Graph             — content notes with no inbound links from other
#                          content notes (reachable only via a MOC), and notes
#                          with no outbound wikilinks at all
#   2. Frontmatter       — missing block, or missing title / tags / date-created
#   3. Empty sections    — headings with no content beneath them
#   4. Stale index       — [[links]] that resolve only into _archived: the note
#                          was archived and the reference never updated
#   5. Provenance ledger — a note cites an _archived source that does not link
#                          back (two-way provenance broken)
#   6. Staleness sweep   — explicit STALE / superseded markers (with age), and
#                          fast-aging content (model ids, prices, beta labels)
#                          in notes older than AGE_DAYS
#   7. Component registry— skills, scripts, and agents on disk that either
#                          registry does not name, and names they carry for
#                          components that no longer exist. The registries are
#                          the Ideaverse Skills Reference note and
#                          .claude/references/vault-skills-reference.md
#
# NOTE: all path iteration is null-delimited. Vault filenames contain spaces;
# unquoted $(find ...) word-splits on them and silently produces false results.

set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

AGE_DAYS="${AGE_DAYS:-90}"

VAULT_NOTES=()
while IFS= read -r -d '' f; do VAULT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' -print0)

CONTENT_NOTES=()
while IFS= read -r -d '' f; do CONTENT_NOTES+=("$f"); done \
  < <(find wiki -name '*.md' ! -name '*MOC.md' ! -name 'tags.md' -print0)

total=0
sec_count=0
section() { printf '\n=== %s ===\n' "$1"; sec_count=0; }
adv()     { printf '  ADVISORY — %s\n' "$1"; sec_count=$((sec_count+1)); total=$((total+1)); }
ok()      { [ "$sec_count" -eq 0 ] && printf '  OK — %s\n' "$1"; }

note_age_days() {  # $1 = file; prints age in days, or nothing if unparseable
  local d then_s
  d=$(grep -m1 '^date-created:' "$1" | sed 's/^date-created:[[:space:]]*//' | tr -d '"')
  [ -n "$d" ] || return 0
  then_s=$(date -d "$d" +%s 2>/dev/null) || return 0
  printf '%d' $(( ( $(date +%s) - then_s ) / 86400 ))
}

# ---------- 1. graph ----------
section "Graph — inbound and outbound degree"
for f in "${CONTENT_NOTES[@]}"; do
  b=$(basename "$f" .md)
  linked=0
  for g in "${CONTENT_NOTES[@]}"; do
    [ "$f" = "$g" ] && continue
    if grep -qF "[[${b}]]" "$g" || grep -qF "[[${b}|" "$g"; then linked=1; break; fi
  done
  [ "$linked" -eq 0 ] && adv "no inbound links from content notes (MOC-only) -> $b"
done
for f in "${CONTENT_NOTES[@]}"; do
  n=$(grep -o '\[\[[^]]*\]\]' "$f" | wc -l)
  [ "$n" -eq 0 ] && adv "no outbound wikilinks -> $(basename "$f" .md)"
done
ok "every content note linked in both directions"

# ---------- 2. frontmatter ----------
section "Frontmatter"
for f in "${VAULT_NOTES[@]}"; do
  if [ "$(head -n 1 "$f")" != "---" ]; then
    adv "no frontmatter block -> $f"
    continue
  fi
  fm=$(awk 'NR==1{next} /^---[[:space:]]*$/{exit} {print}' "$f")
  for key in title tags date-created; do
    printf '%s\n' "$fm" | grep -q "^${key}:" || adv "missing ${key} -> $f"
  done
done
ok "every note carries title, tags, date-created"

# ---------- 3. empty sections ----------
section "Empty sections"
for f in "${VAULT_NOTES[@]}"; do
  # A heading is empty only when nothing sits under it — neither body text nor a
  # deeper subsection. "# Title" followed by "## Summary" is structure, not rot.
  while IFS= read -r line; do
    [ -n "$line" ] && adv "$line"
  done < <(awk '
    function lvl(s,  n) { n = 0; while (substr(s, n + 1, 1) == "#") n++; return n }
    /^```/            { fence = !fence; if (prev != "") content = 1; next }
    fence             { if (prev != "") content = 1; next }
    /^#{1,6} /        { l = lvl($0)
                        if (prev != "" && !content && l <= plvl)
                          printf "%s:%d: empty section -> %s\n", FILENAME, pl, prev
                        prev = $0; plvl = l; pl = NR; content = 0; next }
    /^[[:space:]]*$/  { next }
                      { if (prev != "") content = 1 }
    END               { if (prev != "" && !content)
                          printf "%s:%d: empty section -> %s\n", FILENAME, pl, prev }
  ' "$f")
done
ok "no heading sits over an empty body"

# ---------- 4. stale index ----------
section "Stale index — links into _archived"
while IFS= read -r target; do
  [ -z "$target" ] && continue
  case "$target" in _archived/*) continue ;; esac   # explicit provenance links are intentional
  if [ -z "$(find wiki -name "$target.md" 2>/dev/null)" ] \
     && [ -n "$(find _archived -name "$target.md" 2>/dev/null)" ]; then
    refs=$(grep -rlF "[[${target}" wiki/ | sed 's/^wiki\///' | tr '\n' ',' | sed 's/,$//;s/,/, /g')
    adv "link resolves only into _archived -> [[$target]] (referenced from: $refs)"
  fi
done < <(grep -roh '\[\[[^]]*\]\]' wiki/ | sed 's/\[\[//;s/\]\]//' | cut -d'|' -f1 | sort -u)
ok "no live link points at an archived note"

# ---------- 5. provenance ledger ----------
section "Provenance ledger — two-way links with _archived"
for f in "${CONTENT_NOTES[@]}"; do
  b=$(basename "$f" .md)
  while IFS= read -r src; do
    [ -z "$src" ] && continue
    sf="_archived/${src}.md"
    [ -f "$sf" ] || continue   # missing file is vault-check's dead-link finding
    if ! grep -qF "[[${b}]]" "$sf" && ! grep -qF "[[${b}|" "$sf"; then
      adv "archived source does not link back -> $sf -x-> $b"
    fi
  done < <(grep -oh '\[\[_archived/[^]]*\]\]' "$f" \
             | sed 's/\[\[_archived\///;s/\]\]//' | cut -d'|' -f1 | sort -u)
done
ok "every cited archived source links back to its derived notes"

# ---------- 6. staleness sweep ----------
section "Staleness sweep"
# Content notes only: MOCs *describe* other notes' staleness warnings, which is
# not the same as carrying one — scanning them reports every mention as a match.
for f in "${CONTENT_NOTES[@]}"; do
  b=$(basename "$f" .md)
  age=$(note_age_days "$f")
  if grep -q 'STALE\|[Ss]taleness warning\|[Ss]uperseded' "$f"; then
    adv "carries an explicit staleness/superseded marker -> $b${age:+ (${age} days old)} — re-verify its parameters before citing"
  elif [ -n "$age" ] && [ "$age" -gt "$AGE_DAYS" ] \
       && grep -qE 'claude-[a-z0-9.-]+|\$[0-9]+(\.[0-9]+)? per|per million tokens|research preview|\(beta\)' "$f"; then
    adv "fast-aging content older than ${AGE_DAYS} days -> $b (${age} days old) — model ids, prices, or maturity labels may have drifted"
  fi
done
ok "no staleness markers, no fast-aging content past threshold"

# ---------- 7. component registry ----------
section "Component registry — .claude/ vs the two registries"
# Shells out rather than reimplementing: the SessionStart hook runs the same
# detector, and two copies of this logic would eventually disagree about what
# counts as drift — which is the exact failure this check exists to catch.
while IFS= read -r finding; do
  [ -n "$finding" ] || continue
  adv "$finding — a registry is the operating surface; an unnamed component is undiscoverable"
done < <(bash "$(dirname "$0")/component-drift.sh")
ok "every skill, script, and agent is named in both registries"

# ---------- summary ----------
section "Totals"
printf '  notes: %s (content: %s)   advisories: %s   fast-aging threshold: %s days\n' \
  "${#VAULT_NOTES[@]}" "${#CONTENT_NOTES[@]}" "$total" "$AGE_DAYS"
if [ "$total" -eq 0 ]; then
  printf '\nVault healthy — no advisories.\n'
else
  printf '\n%s advisories above. Report-only: nothing is blocked, nothing was changed.\n' "$total"
fi
exit 0
