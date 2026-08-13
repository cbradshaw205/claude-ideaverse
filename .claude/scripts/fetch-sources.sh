#!/usr/bin/env bash
# Batch source fetcher for wiki-research searchers.
#   bash .claude/scripts/fetch-sources.sh URL [URL ...]
#
# Fetches every URL through defuddle.md IN PARALLEL and prints each as clean
# markdown with a YAML frontmatter block (title/author/published/source).
# One invocation = one agent turn, however many URLs. That is the whole point:
# a searcher's token cost scales with turns, not bytes, so fetching four
# sources in four turns costs far more than fetching them in one.
#
# Env:
#   CAP_BYTES   per-source body cap (default 8000)
#
# Exit status is always 0 — a dead URL is data for the searcher, not a run
# failure. Failed sources are marked FETCH-FAILED for WebFetch fallback.
#
# NOTE: the browser User-Agent is REQUIRED. defuddle.md sits behind Cloudflare
# and answers curl's default UA with a 403 challenge page on every request.

set -uo pipefail

CAP_BYTES="${CAP_BYTES:-8000}"
UA="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"

if [ "$#" -eq 0 ]; then
  echo "usage: bash .claude/scripts/fetch-sources.sh URL [URL ...]" >&2
  exit 2
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ---------- fetch all URLs concurrently ----------
i=0
for url in "$@"; do
  curl -sS -A "$UA" --max-time 30 "https://defuddle.md/$url" \
    -o "$TMP/$i.md" -w '%{http_code}' > "$TMP/$i.code" 2>/dev/null &
  i=$((i + 1))
done
wait

# ---------- emit ----------
ok_count=0
fail_count=0
i=0
for url in "$@"; do
  body="$TMP/$i.md"
  code="$(cat "$TMP/$i.code" 2>/dev/null || echo 000)"
  size=$(wc -c < "$body" 2>/dev/null || echo 0)

  printf '\n===== SOURCE %d: %s =====\n' "$((i + 1))" "$url"

  # A defuddle miss returns either a non-200 or a tiny {"error":...} body.
  if [ "$code" != "200" ] || [ "$size" -lt 500 ]; then
    reason="http $code"
    [ "$code" = "200" ] && reason="empty extraction (${size}B)"
    printf 'FETCH-FAILED — %s\n' "$reason"
    printf 'ACTION: retry this URL with WebFetch before dropping it.\n'
    fail_count=$((fail_count + 1))
  else
    head -c "$CAP_BYTES" "$body"
    if [ "$size" -gt "$CAP_BYTES" ]; then
      printf '\n[...truncated at %s of %s bytes — request more only if this source is load-bearing]\n' \
        "$CAP_BYTES" "$size"
    fi
    ok_count=$((ok_count + 1))
  fi
  i=$((i + 1))
done

printf '\n===== FETCH SUMMARY: %d ok, %d failed, %d total =====\n' \
  "$ok_count" "$fail_count" "$#"
