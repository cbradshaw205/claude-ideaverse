#!/usr/bin/env bash
# Web clipper for the CAG vault.
#   bash .claude/scripts/wiki-clip.sh [--force] URL [URL ...]
#
# Reads each page through defuddle.md and saves it into _raw/ as one titled
# markdown file per URL, stamped with capture provenance. Nothing else is
# touched — wiki/ and _archived stay untouched, because a clip is unprocessed
# material and wiki-ingest is the gate that decides what becomes a note.
#
# Doing this in a script rather than in the model's head is deliberate: the
# curl flags, the Cloudflare workaround, the JSON-error detection, the Windows
# filename rules and the collision suffix are all fiddly and all deterministic.
# Re-deriving them per invocation wastes turns and invites silent mistakes —
# a truncated clip looks exactly like a short article.
#
# Env:
#   TIMEOUT   per-URL fetch timeout in seconds (default 60)
#
# Exit: 0 if every URL was clipped, 1 if any failed or was skipped as a dupe.
#
# NOTE: the browser User-Agent is REQUIRED. defuddle.md sits behind Cloudflare
# and answers curl's default UA with a 403 challenge page on every request.
# Same reason it appears in fetch-sources.sh — do not "simplify" it away.

set -uo pipefail

TIMEOUT="${TIMEOUT:-60}"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
RAW_DIR="$VAULT_ROOT/_raw"
TODAY="$(date +%F)"

FORCE=0
if [ "${1:-}" = "--force" ]; then
  FORCE=1
  shift
fi

if [ "$#" -eq 0 ]; then
  echo "usage: bash .claude/scripts/wiki-clip.sh [--force] URL [URL ...]" >&2
  exit 2
fi

mkdir -p "$RAW_DIR"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Windows forbids < > : " / \ | ? * in filenames, and Obsidian chokes on a few
# more. Colons become semicolons to match the vault's existing archived titles
# ("Claude models explained; choosing the best model for your use case").
sanitize() {
  printf '%s' "$1" \
    | tr -d '\r\n' \
    | sed -e 's/[:]/;/g' \
          -e 's#[/\\]# - #g' \
          -e 's/[<>"|?*]//g' \
          -e 's/[[:space:]]\{1,\}/ /g' \
          -e 's/^[[:space:]]*//' \
          -e 's/[[:space:].]*$//' \
    | cut -c1-120 \
    | sed -e 's/[[:space:].]*$//'
}

# Fall back to the URL's last meaningful path segment when a page ships no title.
slug_from_url() {
  printf '%s' "$1" \
    | sed -e 's#[?#].*$##' -e 's#/*$##' \
    | awk -F/ '{ print $NF }' \
    | sed -e 's/[-_]\{1,\}/ /g' -e 's/\.[a-zA-Z0-9]\{1,5\}$//'
}

exit_code=0

for url in "$@"; do
  body="$TMP/body.md"
  code="$(curl -sSL -A "$UA" --max-time "$TIMEOUT" "https://defuddle.md/$url" \
            -o "$body" -w '%{http_code}' 2>/dev/null || echo 000)"
  size=$(wc -c < "$body" 2>/dev/null || echo 0)

  # A defuddle miss is a non-200 carrying a small JSON error body, e.g.
  # {"error":"Failed to fetch: 404 Not Found"}. A 200 that is nearly empty
  # means extraction found no article — also a failure, just a quieter one.
  if [ "$code" != "200" ] || [ "$size" -lt 400 ]; then
    detail="$(sed -n 's/.*"error":"\([^"]*\)".*/\1/p' "$body" 2>/dev/null | head -1)"
    [ -z "$detail" ] && detail="empty extraction (${size}B)"
    printf 'FAILED   %s\n         http %s — %s\n' "$url" "$code" "$detail" >&2
    exit_code=1
    continue
  fi

  # --- provenance dedupe -------------------------------------------------
  # Re-clipping a URL already waiting in _raw (or already ingested and filed
  # in _archived) manufactures duplicate notes downstream, which the ingest
  # dedup pass then has to untangle by hand. Cheaper to catch it here.
  if [ "$FORCE" -eq 0 ]; then
    dupe="$(grep -rl --include='*.md' -F "source: \"$url\"" \
              "$RAW_DIR" "$VAULT_ROOT/_archived" 2>/dev/null | head -1)"
    if [ -n "$dupe" ]; then
      printf 'SKIPPED  %s\n         already clipped: %s\n         re-clip with --force\n' \
        "$url" "${dupe#$VAULT_ROOT/}" >&2
      exit_code=1
      continue
    fi
  fi

  # --- title ---------------------------------------------------------------
  title=""
  if [ "$(head -1 "$body")" = "---" ]; then
    title="$(awk 'NR==1 && $0=="---" { fm=1; next }
                  fm && $0=="---" { exit }
                  fm && /^title:[[:space:]]*/ {
                    sub(/^title:[[:space:]]*/, "")
                    gsub(/^"|"$/, "")
                    print; exit
                  }' "$body")"
  fi
  [ -z "$title" ] && title="$(slug_from_url "$url")"
  stem="$(sanitize "$title")"
  [ -z "$stem" ] && stem="clipped-$TODAY"

  target="$RAW_DIR/$stem.md"
  n=2
  while [ -e "$target" ]; do
    target="$RAW_DIR/$stem ($n).md"
    n=$((n + 1))
  done

  # --- stamp capture provenance -------------------------------------------
  # defuddle's own fields vary by site (docs pages often carry no author or
  # published date), so append rather than assume. The clipper field mirrors
  # wiki-research's researcher field: machine-fetched material stays
  # distinguishable from human-captured material for as long as it lives here.
  if [ "$(head -1 "$body")" = "---" ]; then
    awk -v d="$TODAY" '
      NR==1 && $0=="---" { print; fm=1; next }
      fm && $0=="---" {
        printf "date-captured: %s\nclipper: \"Claude (wiki-clip)\"\n", d
        print; fm=0; next
      }
      { print }
    ' "$body" > "$target"
  else
    {
      printf -- '---\ntitle: "%s"\nsource: "%s"\ndate-captured: %s\nclipper: "Claude (wiki-clip)"\n---\n\n' \
        "$title" "$url" "$TODAY"
      cat "$body"
    } > "$target"
  fi

  words="$(sed -n 's/^word_count:[[:space:]]*\([0-9]\{1,\}\).*/\1/p' "$target" | head -1)"
  [ -z "$words" ] && words="$(awk 'f{n+=NF} /^---$/{c++; if(c==2) f=1} END{print n+0}' "$target")"
  domain="$(sed -n 's/^domain:[[:space:]]*"\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$target" | head -1)"
  [ -z "$domain" ] && domain="$(printf '%s' "$url" | sed -e 's#^[a-zA-Z]*://##' -e 's#/.*##')"

  printf 'CLIPPED  %s\n         %s words · %s\n' "${target#$VAULT_ROOT/}" "$words" "$domain"
done

exit "$exit_code"
