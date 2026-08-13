---
name: wiki-ingest
description: >-
  Ingest one unprocessed file from the CAG vault's `_raw` into `wiki/` as templated,
  tagged, bidirectionally-linked notes, then archive the source with two-way provenance.
  Use whenever the user mentions `_raw`, ingesting or processing or capturing raw files,
  turning a document, article, or clipping into notes, adding material to the wiki or
  vault, working through the inbox, or asks "what's in _raw" — even when they name
  neither the folder nor the skill. Also use when they hand over an article, PDF, or web
  clipping to capture as notes rather than summarize in chat.
---

# Raw Ingestion

Turn one file in `_raw` into a set of notes that are correctly placed, correctly
tagged, linked in both directions, indexed, and traceable back to their source —
then archive the source.

Full rationale, worked examples, and known gaps live in
`.claude/references/ingestion-workflow.md`. Read it when a decision below is
ambiguous, when you hit a branch this file only names (chunking, format
conversion, contradictions), or when the user asks *why* the workflow is shaped
this way. This file is the operational version; that one is the reasoning.

## Core principle

**Resolve before you write.** Every expensive mistake in ingestion comes from
creating a note before knowing what already exists. The resolve phase produces no
files — resist the pull to start writing during it.

## Cadence

Process **exactly one file**, report, and stop for confirmation before touching the
next one. Do not batch, even when `_raw` holds many files and the user seems to
want speed.

The stop is the only point where extraction quality gets corrected. Extraction is
judgment — which topics matter, how finely to split them, what to call them — and
judgment errors compound silently across files. One correction after file one is
worth more than a large cleanup after file ten. If the user wants everything
processed, do file one, report, and ask; they can approve repeatedly.

---

## Phase 0 — Claim the ingest lock

**Before listing `_raw`, before reading anything.** An unattended drain
(`ingest-drain.sh`) processes this same queue on a timer, so an ingest you start
by hand can collide with one already running. Claim the mutex first:

```bash
bash .claude/scripts/ingest-lock.sh acquire --holder session
```

| Exit | Meaning | Do |
| --- | --- | --- |
| `0`, `token=<id>` | Yours. Keep the token — release needs it | Continue to Phase 0.5 |
| `0`, `token=inherited` | You *are* a drain run; the parent holds it | Continue. Release is a no-op |
| `3` | Another ingest is mid-flight | **Stop.** Report the holder and its file verbatim, do not ingest, and offer to retry once it finishes |

Then, once you have picked a file in Phase 1, name it on the lock so anyone
looking at `--status` sees what is in progress:
`bash .claude/scripts/ingest-lock.sh retarget <token> "<filename>"`.

Selecting before locking is the bug this prevents: two runs read the same queue,
both take the top file, and the second one writes notes from a source the first
already archived. Locking first also protects what a per-file lock would miss —
both runs edit the same MOCs and `wiki/tags.md`, and both stage and commit.

**Keep it fresh if the ingest runs long.** The lock self-reclaims after 30 idle
minutes, on the assumption that a session silent that long has died. A genuinely
slow ingest — a chunked source, a dozen notes — can cross that line and get its
lock taken mid-write. Run `bash .claude/scripts/ingest-lock.sh refresh <token>`
at the Phase 4 and Phase 8 boundaries when the file is large.

**Release on every exit path**, not just the happy one:

```bash
bash .claude/scripts/ingest-lock.sh release <token>
```

- After Phase 9's report — the ingest is done, and the Cadence stop is a wait for
  a human, which is exactly when the drain should be free to take the next file.
- Before **any** pause to ask the user something (triage hits client names,
  a format you cannot read, an ambiguous split). Re-acquire when they answer —
  and re-check that your file is still in `_raw` before resuming, since a drain
  tick may have taken it while you waited.
- If you abandon the ingest for any reason. A lock held by a dead session blocks
  the drain for 30 minutes before it self-reclaims.

Never `--force` a release to get past a held lock — that flag is for a human who
has confirmed the holding run is dead. If you lose your own token, say so and
leave it: `ingest-lock.sh status` shows the holder, and the lock frees itself.
`bash .claude/scripts/ingest-drain.sh --status` shows the queue, the lock, and
recent unattended runs together, which is the fastest way to see what happened.

## Phase 0.5 — Preconditions

Check at the start of an ingest run. Skip if already confirmed earlier in this
session — but a fresh session cannot know that, so a new session always checks.

| Check | If missing |
| --- | --- |
| A MOC exists for every folder under `wiki/` | **Build it before ingesting**, then say so in the report. Read that folder's notes and write the index with a one-line hook each. Resolve depends on MOCs; without one it silently degrades to guessing, which produces duplicates rather than errors |
| A folder exists but contains **no notes** | A declared-but-unfilled domain — someone created a placeholder. Do not fabricate an index of nothing, and do not treat the folder as an error. Ask what the domain is for if it is not obvious, then write a **stub MOC stating its scope and what belongs there**. That stub is what stops later material defaulting into a neighbouring domain because the empty folder looked unused. Register the matching domain tag in `wiki/tags.md` at the same time — domain tags mirror folders, so the tag is implied by the folder's existence even before a note uses it |
| `wiki/tags.md` exists | **Build it** from the tags currently in use, grouping into domain / topic / type / time. Ask before retiring anything — consolidating existing tags rewrites notes and is the user's call |
| `.claude/scripts/vault-check.sh` exists | Do **not** silently skip verification. Do the Phase 7 checks by hand, say in the report that the script was missing, and offer to restore it |
| `templates/templates.md` read | Read it. Template choice is a real decision, not a default |

Building a missing MOC or tag registry is in scope — they are infrastructure this
workflow depends on, and ingesting without them degrades quality invisibly. Anything
that rewrites *existing* notes (retiring tags, moving files between domains) is not:
ask first.

## Phase 1 — Select and triage

List `_raw` and pick one file. Before reading it in full, classify it:

| Signal | Route |
| --- | --- |
| Markdown, text, image | Normal path |
| `.pdf` | **Convert first:** `bash .claude/scripts/pdf-extract.sh "<path to pdf>"` writes a markdown sibling into `_raw` and files the binary original in `_archived`; ingest the markdown. **Exit 7 means no converter is installed** — report that and stop, rather than guessing at contents you cannot read. Extraction keeps prose and loses figures, screenshots and table alignment, so if an extracted table or a figure is load-bearing for a note, say in the report that it was not visually verified. Default reading-order mode gets prose right and flattens code blocks and YAML onto one line; `--layout` preserves those line breaks but interleaves multi-column pages. **Re-run with `--layout` when the examples are the payload**, and compare rather than trusting either alone |
| `.docx`, `.xlsx`, other binary | Convert first. Never guess at content you cannot read |
| Too large for one Read | Chunk, and extract topics across **all** chunks before writing anything |
| Structured records (a CSV of leads) | Not note material — ask |
| Client names, contract terms, credentials | **Stop and ask** before fanning any of it into the wiki |
| Source URL already in existing frontmatter | Possible re-ingest — check before extracting: `python .claude/ideaverse-cli/cli.py query '{"in": ["<url>", {"var": "content"}]}'` sweeps frontmatter and body in one call (exit 7 → grep the URL across `wiki/` and `_archived/`) |
| Nothing worth extracting (receipt, logistics, bare URL) | Archive without notes, and **say so explicitly** |
| Vendor blog, marketing content, analyst piece with a sponsor | Normal path, but separate the **transferable claim** from the **sales conclusion** — see below |

Promotional content deserves its own attention because most web clippings are some
form of it, and it distorts notes in a specific, hard-to-spot way: the observations
are usually sound while the *conclusion* quietly points at whatever the author sells.
A note that absorbs both reads as neutral knowledge and is not.

Tells: a demo or contact CTA, a "where <product> fits" section, a closing line
framing the topic as the next evolution of the author's product category, or
statistics cited to reach a conclusion the source is commercially invested in.

Keep the mechanism, drop the pitch, and record the commercial framing in
`credibility` so the note carries its own reliability. Check the third-party
citations too — a legitimate study cited beside a weakly-sourced factoid is common,
and the note should distinguish them rather than inherit the source's confidence.

Triage is cheap and prevents the two worst outcomes: publishing sensitive material
into a shared knowledge base, and writing confident notes from a file that was
never fully read.

## Phase 2 — Read and extract

Read the file completely. Never extract from a partial read.

Then extract candidate topics. A candidate is a concept the file *teaches*, not a
heading it contains. The highest-value candidates are usually **cross-cutting axes
the source implies but never names** — these are invisible to a heading-by-heading
pass.

> A six-row legal entity comparison table yielded four notes: the table itself,
> plus liability, tax treatment, and fundraising capacity. Those three axes appear
> in every row and are named nowhere in the source.

## Phase 3 — Resolve

**Write nothing during this phase.**

**Read the MOCs** with `python .claude/ideaverse-cli/cli.py mocs "<domain>"`, then
`read --heading "<D> MOC" "Notes" "<Cluster>"` for the clusters the topic touches.
That one call also returns **every bridge touching the domain and one routing line
per other domain** — do not skip the other domains. Relevance-gating MOC reads is
exactly what once left this vault with two disconnected islands (20 cross-domain
links among the business domains, zero involving AI Engineering). Topical
similarity is the wrong test for relevance.

Ask explicitly: **does this topic bear on another domain?** Record a link when a
note elsewhere would change how someone acts on this one. The valuable links are
the non-obvious ones.

**Search per candidate.** Search the term *and plausible synonyms* across `wiki/` —
prefer the ranked form (`python .claude/ideaverse-cli/cli.py search "<term>"
--files-only`; contract in `.claude/references/ideaverse-cli.md`), which orders
candidates by relevance and sees through filename/alias mismatches; on exit 7 grep
as before. Either way read what you find before classifying — ranked hits are
discovery, not evidence. A term appearing in three notes with no file of its own is
a signal to create it, not evidence of a duplicate.

**Classify each candidate:**

| Situation | Action |
| --- | --- |
| Same concept, same scope | Enrich the existing note. Do not create. Report it as an edit |
| Same concept, narrower slice | New child note, linked both directions |
| **Same concept, broader or better-sourced** | **Enrich the hub *and* split out children.** Add the new framing, mechanism, and attribution to the existing note; give genuinely new substance its own child notes. Do not create a second note on the same concept — a stronger source replacing a weaker one is still the same topic, and two competing hubs is the worst outcome |
| Different concept, adjacent | New note, link only, no content merge |
| Contradicts an existing note | Keep both claims with attribution, raise in Open Questions. **Never silently overwrite** |

The broader/better-sourced row is the one most likely to be misread as "create a new
note" — a much stronger source feels like new material. Signs you are in it rather
than in "narrower slice": the new source defines the *same* term, supplies the
mechanism behind claims the existing note asserts, or answers a question the existing
note left open.

When a better source lands, also **revisit what the old one left unresolved**. An
Open Question or a flagged tension in the existing note may now be answered — update
it rather than leaving a stale question standing beside its own answer. Upgrade the
`credibility` field to describe both sources rather than replacing one assessment
with the other, and make `derived-from` a list.

That last row matters most. An existing note is evidence of what a prior source
claimed; overwriting it destroys the disagreement, which is usually the most
valuable thing in the vault.

**Apply the fragmentation test.** A candidate earns its own note only if **both**
hold:

1. It will accumulate material from future sources, **and**
2. It would plausibly be linked from an unrelated note

Otherwise it is a section inside another note. This test exists to counteract a
real bias toward fan-out — a graph full of notes too thin to traverse is worse than
a few dense ones. Be honest applying it; "will this accumulate?" is a prediction
that can always be answered yes if you want it to.

## Phase 4 — Write

**Template:** the note that owns the source (URL, credibility assessment) uses the
**research** template; concepts derived from it use the **general** template with a
`source:` pointer back. Concentrating source metadata in one hub means a later
credibility revision touches one file instead of seven.

**Folder:** must match the note's domain tag. Folder and domain tag are one decision.

**Frontmatter:**

| Field | Consideration |
| --- | --- |
| `aliases` | Dedupe infrastructure, not decoration. Every alias is a future resolve hit — include abbreviations, the original raw filename, alternate phrasings |
| `tags` | From `wiki/tags.md` only. Exactly one domain tag. Register a new tag only if it will apply to 3+ notes |
| `derived-from` | Wikilink to the archived raw file |
| `credibility` | On source-owning notes. Record undated, unattributed, or general-audience sources honestly |
| `jurisdiction` | Where legal/tax/regulatory scope applies |

**Body:** follow the template's sections. Open Questions should be CAG-specific and
decision-oriented — "which of these roles is currently uncovered at CAG" beats
"what are the key takeaways".

## Phase 5 — Integrate

The most-skipped phase. Skipping it produces orphans that pass every automated check.

- **Edit existing notes' `## Related` sections.** Obsidian generates backlinks automatically; `## Related` is hand-maintained. Editing already-committed notes is normal ingestion work, not an exception.
- **Update the domain MOC(s)**: add the note under the right `### <Cluster>` in
  `## Notes` with a one-line hook. **The hook is capped at 130 bytes** and
  `vault-check.sh` blocks on it — say what the note is *for*, not what it argues.
  If no cluster fits, add one to `## Routing` too; if a cluster passes ~25 notes,
  split it rather than letting it grow.
- **Add any cross-domain bridge as one line in `wiki/Bridges.md`**, not to a MOC:
  `- DATE | Domain A <-> Domain B | [[Note A]] <-> [[Note B]] | claim` — exactly
  two wikilinks, claim capped at 140 bytes, also blocking. Check it is not already
  recorded from the other side first: `cli.py bridges --note "<Note>"`. Reasoning
  belongs in the notes, not the ledger.
- **A domain-level judgment that no single note owns** goes in that MOC's
  `## Positions`, one capped line. This is where the vault's settled reading rules
  live, and it is the section that keeps MOC growth linear.
- **Update `wiki/tags.md`** only if a new tag was genuinely justified.
- **Verify integration landed** — Obsidian indexes external writes in under a
  second, so each new note's inbound links are immediately queryable:
  `python .claude/ideaverse-cli/cli.py query --links-to "wiki/<path>"` must
  return the MOC and every note whose Related you edited. Empty output means the
  integration step above was skipped or a link is malformed — fix it now, not at
  lint time. (Exit 7 → skip; vault-check's dead-link pass still gates.)

## Phase 6 — Provenance and archive

- Append an **ingestion manifest** to the raw file listing every note derived from it.
- Move the raw file to `_archived`.

Provenance must resolve both ways: `derived-from` answers "where did this note come
from", the manifest answers "what did this file become". Neither alone survives a
question asked from the other end.

## Phase 7 — Verify

Run `bash .claude/scripts/vault-check.sh` — wikilink integrity, MOC coverage, tag
registry compliance, provenance completeness.

**Write shell carefully.** Vault filenames contain spaces. Unquoted `$(find ...)`
word-splits on them and fails *silently*, producing confident wrong answers rather
than errors. Use `find -print0` with `while IFS= read -r -d ''`, and quote every
path. This bug produced three false results in one session — it is the exact
failure mode that lets a real duplicate through.

Remember what the check does and does not prove: it is **structural, not semantic**.
Green means links resolve and tags are registered. It says nothing about whether a
summary is accurate or a topic split was sound. Report it accordingly rather than
letting "vault clean" imply the notes are good.

## Phase 8 — Commit

One ingest is one commit. Committing here — not at the end of a batch — means each
file's extraction is an isolated, revertable unit, which is what makes the Cadence
stop useful: the user can reject file one's judgment without unpicking file four's.

**Gate on the check.** Commit only if `vault-check.sh` exited 0. A failing check
means links are dangling or provenance is incomplete; fix it and re-run, or report
the failure and stop. Never commit a red vault.

**Stage the paths this ingest touched, explicitly** — every new note, every existing
note whose `## Related` you edited, the MOC(s), and `wiki/tags.md` if a tag was
registered. Do not use `git add -A` or `git add .`: the working tree routinely holds
unrelated edits, and sweeping them into an ingest commit misattributes work the user
never asked to be committed. If `git status` shows modified files you did not touch,
leave them alone and say so in the report.

**Commit with the same pathspec, not a bare `git commit`.** The index is shared
state, and the ingest lock does not cover it — the user, or a session running in
another window, can have things staged before you start. A bare `git commit` takes
everything in the index, so an ingest commit quietly carries someone else's staged
deletion. Name the paths on the commit itself:

```bash
git commit -m "$MSG" -- "wiki/<Domain>/<Note>.md" "wiki/<Domain>/<Domain> MOC.md"
```

`_raw/` and `_archived/` are gitignored, so neither the source move nor the manifest
appears in the commit. That is intended — `derived-from` points at a local working-tree
file. It also means an **archive-without-notes** triage outcome leaves nothing to
stage: skip the commit entirely rather than forcing an empty one, and say so.

Message format — subject names the source and the yield, body carries the judgment
calls worth reading in a `git log`:

```
Ingest: <raw filename> → <N> notes

<One or two lines: what was extracted, what was enriched instead of created,
any credibility caveat that would matter to someone reading these notes later.>

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
```

Do not push. Publishing to the public repo is `sync-public.sh`'s job and a separate
decision.

## Phase 9 — Report and release

Release the lock (`ingest-lock.sh release <token>`) **before** the report, not
after. The report ends in a question, and the Cadence stop that follows it is an
open-ended wait for a human — holding the mutex through it would keep the drain
standing off the rest of the queue for as long as the user takes to answer. If
they say "yes, next one", re-acquire and start again at Phase 0.

### Report format

```
**Ingested:** <filename> → archived.

| Note | Template | Why |
|---|---|---|
| <note> | <research/general> | <one line> |

**N existing notes edited:** <list>

**Committed:** <short sha> <subject>  — or: not committed, <why>.

<Judgment calls worth surfacing — topic splits, rejected candidates,
credibility caveats, anything the user should be able to veto.>

**Remaining in _raw:** <files>. Proceed to <next file>?
```

Report **edits alongside creations**. A note quietly enriched instead of created is
the single most useful thing for the user to know, because it is the decision they
are most likely to disagree with.

Surface the decisions you made, not just the artifacts. If a candidate was rejected
by the fragmentation test, say which and why. If a source is weak, say so — the
vault recording its own reliability is worth more than a confident-sounding note.
