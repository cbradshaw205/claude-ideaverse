---
name: wiki-clip
description: Clip a web page into the CAG vault's `_raw` as clean markdown, via the defuddle.md reader. Use whenever the user hands over a URL and wants it kept, captured, clipped, saved, read into the vault, or "grabbed for later" — and equally when they paste a bare link with no instructions in a vault context, or say things like "save this article", "clip this", "add this page to _raw", "get this into the wiki". Reach for it on any request whose object is a URL and whose verb is save / clip / capture / grab / keep / read into the vault, even when they never name `_raw` or the skill. Do NOT use it to research a topic that has no URL yet — that is `wiki-research`, which searches the web and writes an attributed research file. Do NOT use it to turn a `_raw` file into notes — that is `wiki-ingest`, the gate that decides what enters `wiki/`. Do NOT use it to answer a question about a page's contents (`wiki-query`) or to open an existing note (`wiki-find`). The deliverable here is one file sitting in `_raw`, not notes and not prose.
allowed-tools: [Bash, Read, WebFetch]
---

# Wiki Clip

Capture a web page as unprocessed material. The deliverable is one markdown file
per URL in `_raw`, carrying the page's own metadata plus a capture stamp — nothing
more. Ingestion is a separate, deliberate step: a clip is raw input, and letting a
clipper write into `wiki/` would bypass dedup, resolution against existing notes,
and the human gate that decides what the vault actually believes.

This is the cheapest path into the vault. It is one script call. Resist the urge to
read, summarize, or "improve" the page on the way through — the point is that the
material reaches ingestion unmediated, so that later judgments rest on what the
source said rather than on what a clipper thought it meant.

## Invariants

1. **Writes only to `_raw`.** Never `wiki/`, never `_archived`, never a MOC. A clip
   creates no notes, so it triggers none of the structural obligations that adding a
   note does — no MOC update, no `vault-check.sh` run.
2. **The body is the source's, verbatim.** Defuddle's extraction lands as-is. Do not
   trim, reword, or reorder it, and never fill a gap from your own knowledge of the
   topic: a clip that mixes source text with model text is unfalsifiable downstream.
3. **Machine-fetched material stays labelled.** Every clip carries
   `clipper: "Claude (wiki-clip)"`, mirroring wiki-research's `researcher` field.
4. **Stop at `_raw`.** Report the file and stop. Ingestion is the user's call, or
   the drain's — do not chain into `wiki-ingest` unprompted.

## Procedure

Run the script. It handles the whole deterministic path — fetch, failure detection,
provenance dedupe, filename sanitization, collision suffix, capture stamp:

```bash
bash .claude/scripts/wiki-clip.sh URL [URL ...]
```

Pass every URL in one invocation when the user gives several — the script fetches
each in turn and reports per URL, so one call costs one turn regardless of count.

Then report what it printed: the path, the word count, the domain. Nothing else is
needed. The script's own output is already the summary; re-reading the clipped file
to describe it to the user spends context on material the user has not asked you to
process yet.

**Exit status is meaningful.** `0` means every URL landed. `1` means at least one
failed or was skipped — the per-URL lines say which, and they go to stderr so they
stand out. Never report a clean clip on a non-zero exit.

## Handling the three outcomes

**`CLIPPED`** — done. Tell the user the path and word count, and mention that
`/wiki-ingest` turns it into notes. Do not run ingest yourself.

**`SKIPPED — already clipped`** — the URL's `source:` already appears in `_raw` or
`_archived`. This is usually the right answer, not an obstacle: the page is either
waiting to be ingested or has already become notes. Say which file matched and let
the user decide. Re-clip with `--force` only when they want a fresh copy of a page
that has genuinely changed since capture.

**`FAILED`** — defuddle could not extract the page. The message carries the real
reason, and the reasons want different responses:

| Message | What it means | What to do |
| --- | --- | --- |
| `Failed to fetch: 404 Not Found` | The page is gone or the URL is wrong | Check the URL with the user before retrying |
| `Failed to fetch: 403` / `530` | The site blocks readers, or the domain is dead | Offer the WebFetch fallback below |
| `empty extraction (NNNB)` | Page loaded but held no article — a login wall, a JS-only app, a link index | Offer the fallback, but say the page may hold nothing worth clipping |

A failure is information, not something to route around silently. Do not quietly
substitute your own summary of the page for the clip that failed — the user asked
for the source, and a model's recollection of a page is exactly the kind of material
`_raw` exists to keep out.

### WebFetch fallback

When defuddle fails on a page the user still wants, WebFetch can usually reach it.
Offer this rather than doing it automatically — the output is meaningfully lower
fidelity, and the user should know the clip is second-best before it enters the
pipeline.

If they accept: fetch the page, write it to `_raw/<Title>.md` yourself following the
same shape the script produces, and stamp it honestly so ingestion can weigh it:

```yaml
---
title: "<page title>"
source: "<url>"
date-captured: <YYYY-MM-DD>
clipper: "Claude (wiki-clip, WebFetch fallback)"
---
```

The distinct clipper value matters. Defuddle returns article text; WebFetch returns
what the model saw and re-rendered, which can drop tables, reorder sections, or
compress detail. Ingestion should be able to tell those apart without asking.

## Filenames

The script derives the filename from the page's own title, matching the vault's
existing convention — colons become semicolons (`Claude models explained; choosing
the best model...`), slashes become dashes, and Windows-illegal characters are
dropped. A page with no title falls back to its URL slug. Collisions get ` (2)`.

Do not rename a clip to something you find tidier. The title is the source's, and
keeping it makes the file recognizable against the page it came from — which is what
someone reconciling a note against its origin six months from now actually needs.
