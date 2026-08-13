#!/usr/bin/env bash
# PDF → markdown converter for the CAG vault's _raw queue.
#   bash .claude/scripts/pdf-extract.sh [--keep] FILE.pdf [FILE.pdf ...]
#
# Turns a PDF waiting in _raw into a markdown file wiki-ingest can actually
# read, and files the binary original in _archived. Nothing reaches wiki/ —
# a converted PDF is still unprocessed material and ingest remains the gate.
#
# WHY THIS EXISTS AT ALL
# The ingest skill used to route PDFs down the "normal path", on the assumption
# that the Read tool handles them natively. It does — by rendering pages to
# images with pdftoppm, which is part of poppler and is NOT installed here.
# Every PDF therefore failed at the point of reading, silently as far as the
# queue was concerned. Git for Windows ships Xpdf's pdftotext but not pdftoppm,
# so text extraction is available with no install and page rendering is not.
#
# WHY TEXT AND NOT PAGE IMAGES
# Even with poppler installed, the Read tool caps at 20 pages per request, so a
# 200-page guide is a dozen requests of images before a single note is written.
# Extraction is one call and a fraction of the tokens. What it loses is real and
# worth stating in the ingest report: diagrams, screenshots, and anything whose
# meaning is carried by layout rather than words. For those, render the specific
# pages instead — this script's job is the 95% case, not every case.
#
# WHY READING ORDER RATHER THAN -layout
# -layout preserves visual column positions, which on a two-column spread
# interleaves the columns into single lines and produces sentences that read as
# though two documents were shuffled together. Reading order gets the prose
# right, which is what ingestion extracts from. Tables lose their alignment
# either way; -layout is the better choice for a PDF that is mostly tables, and
# is one flag away if you need it.
#
# Exit: 0 if every PDF converted, 1 if any failed, 7 if pdftotext is missing.
# 7 is the vault's established shape for "the thing this depends on is absent" —
# a distinguishable absence signal rather than an empty result, per the
# Accelerator-Never-a-Dependency rule.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VAULT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
RAW_DIR="$VAULT_ROOT/_raw"
ARCHIVE_DIR="$VAULT_ROOT/_archived"
TODAY="$(date +%F)"

# Below this many non-whitespace characters the PDF is almost certainly scanned
# pages or pure imagery, and the "extraction" is a handful of stray glyphs. That
# failure must be loud: an empty markdown file looks exactly like a short
# document to everything downstream, which is the same trap wiki-clip guards.
MIN_CHARS=200

KEEP=0
LAYOUT=0
while [ "$#" -gt 0 ]; do
  case "${1:-}" in
    --keep)   KEEP=1;   shift ;;
    --layout) LAYOUT=1; shift ;;
    --)       shift; break ;;
    -*)       printf 'unknown option: %s\n' "$1" >&2; exit 2 ;;
    *)        break ;;
  esac
done

if [ "$#" -eq 0 ]; then
  echo "usage: bash .claude/scripts/pdf-extract.sh [--keep] [--layout] FILE.pdf [FILE.pdf ...]" >&2
  exit 2
fi

if ! command -v pdftotext >/dev/null 2>&1; then
  cat >&2 <<'EOF'
pdf-extract: pdftotext not found — cannot convert.

  Git for Windows normally supplies it at /mingw64/bin/pdftotext.
  Install poppler (choco install poppler) or xpdf-tools and retry.

No file was read, written, or moved.
EOF
  exit 7
fi

# Xpdf and poppler both ship a `pdftotext` and both answer -v with a version on
# line 1 and their copyright on line 2, so the number alone does not say which
# implementation produced the text. Record the flavour too: the two differ in
# how they order columns, which is exactly the property this script depends on.
vinfo="$(pdftotext -v 2>&1)"
vnum="$(printf '%s' "$vinfo" | head -1 | grep -o '[0-9][0-9.]*' | head -1)"
case "$vinfo" in
  *[Pp]oppler*)              flavour="poppler" ;;
  *Glyph*|*xpdf*|*Xpdf*)     flavour="Xpdf" ;;
  *)                         flavour="pdftotext" ;;
esac
VERSION="$flavour ${vnum:-unknown}"

mkdir -p "$RAW_DIR" "$ARCHIVE_DIR"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

exit_code=0

for pdf in "$@"; do
  if [ ! -f "$pdf" ]; then
    printf 'FAILED   %s\n         no such file\n' "$pdf" >&2
    exit_code=1
    continue
  fi

  base="$(basename "$pdf")"
  stem="${base%.[Pp][Dd][Ff]}"
  txt="$TMP/out.txt"

  mode_args="-enc UTF-8"
  mode_note="reading order"
  if [ "$LAYOUT" -eq 1 ]; then
    mode_args="-enc UTF-8 -layout"
    mode_note="physical layout"
  fi

  # shellcheck disable=SC2086 -- mode_args is two or three fixed literals
  if ! pdftotext $mode_args "$pdf" "$txt" 2>"$TMP/err"; then
    detail="$(head -1 "$TMP/err" 2>/dev/null)"
    [ -z "$detail" ] && detail="pdftotext returned non-zero"
    printf 'FAILED   %s\n         %s\n' "$base" "$detail" >&2
    exit_code=1
    continue
  fi

  # Form feeds are the only page count available without pdfinfo, which is not
  # installed here. pdftotext terminates *every* page with one, including the
  # last, so the count is already the page total — adding one for the final page
  # overcounts by exactly one on every document. The guard covers the case where
  # output ends mid-page without its terminator.
  pages="$(tr -cd '\f' < "$txt" | wc -c | tr -d ' ')"
  [ "$(tail -c 1 "$txt")" = "$(printf '\f')" ] || pages=$((pages + 1))
  chars="$(tr -d '[:space:]' < "$txt" | wc -c | tr -d ' ')"

  if [ "$chars" -lt "$MIN_CHARS" ]; then
    printf 'FAILED   %s\n         %s pages yielded %s characters — scanned or image-only.\n         The PDF was left in place; it needs OCR or page rendering, not this.\n' \
      "$base" "$pages" "$chars" >&2
    exit_code=1
    continue
  fi

  target="$RAW_DIR/$stem.md"
  n=2
  while [ -e "$target" ]; do
    target="$RAW_DIR/$stem ($n).md"
    n=$((n + 1))
  done

  # The extractor field mirrors wiki-clip's clipper and wiki-research's
  # researcher: machine-derived material stays distinguishable from
  # human-captured material for as long as it lives in the vault. Ingestion
  # should be able to weigh "this prose came out of a PDF converter" without
  # having to ask, because extraction drops figures and mangles tables and the
  # reader deserves to know that before trusting a table in the body.
  {
    printf -- '---\n'
    printf -- 'title: "%s"\n' "$stem"
    printf -- 'source-pdf: "%s"\n' "$base"
    printf -- 'pdf-pages: %s\n' "$pages"
    printf -- 'date-captured: %s\n' "$TODAY"
    printf -- 'extractor: "Claude (pdf-extract, pdftotext %s, %s)"\n' "$VERSION" "$mode_note"
    printf -- '---\n\n'
    printf -- '> Converted from `%s` on %s by `pdf-extract.sh`.\n' "$base" "$TODAY"
    printf -- '> Text only — figures, screenshots and table alignment are lost in extraction.\n'
    printf -- '> The binary original is in `_archived/` if a figure needs checking.\n\n'
    # Form feeds are invisible in a markdown reader and would silently glue the
    # last line of one page to the first of the next. An explicit marker keeps
    # page boundaries legible without pretending they are semantic breaks.
    sed -e 's/\f/\n\n---\n\n/' "$txt"
  } > "$target"

  moved="(kept in place)"
  if [ "$KEEP" -eq 0 ]; then
    dest="$ARCHIVE_DIR/$base"
    m=2
    while [ -e "$dest" ]; do
      dest="$ARCHIVE_DIR/$stem ($m).pdf"
      m=$((m + 1))
    done
    if mv "$pdf" "$dest" 2>/dev/null; then
      moved="original → ${dest#$VAULT_ROOT/}"
    else
      moved="WARNING: could not move original out of the queue"
      exit_code=1
    fi
  fi

  printf 'EXTRACTED %s\n          %s pages · %s chars · %s\n' \
    "${target#$VAULT_ROOT/}" "$pages" "$chars" "$moved"
done

exit "$exit_code"
