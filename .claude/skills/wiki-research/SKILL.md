---
name: wiki-research
description: Research a knowledge gap for the CAG vault using parallel web-searching agents, delivering one attributed, credibility-assessed research file to _raw for later ingestion. Use whenever the user asks to research a topic for the vault, fill or work a gap from the query-gap register, chase down an Open Question, ingest a cited-but-unread source, find sources on a subject the vault lacks, or types /wiki-research — even when they phrase it as "look into X for the wiki" or "we should get material on Y". Do NOT use to answer questions from existing notes (wiki-query), to process files already in _raw (wiki-ingest), or to fire automatically on gap discovery — this skill is v1: human-triggered only, never invoked on your own initiative.
allowed-tools: [Read, Grep, Glob, Write, Agent]
---

# Wiki Research

Fill one identified knowledge gap with well-sourced material. The deliverable is a
single research file in `_raw` — attributed, credibility-assessed, disagreements
preserved — which the normal ingestion workflow later turns into notes. This skill
**never writes to `wiki/`**: research that bypassed ingestion would bypass dedup,
resolution against existing notes, and the human gate.

This is the vault's most expensive path — a fan-out of web-searching agents plus a
reviewer. The procedure controls that cost deliberately; do not widen it casually.

## Invariants

1. **Human-triggered only (v1).** Never launch research because you noticed a gap.
   Register the gap and tell the user; they decide whether to spend the fan-out.
2. **Writes:** exactly one research file into `_raw`, plus an annotation on the gap
   register entry if the trigger was a registered gap. Nothing else — never `wiki/`,
   never `_archived`, never the scripts.
3. **Every claim carries its source.** No URL, no claim. Disagreements between
   sources are preserved with attribution, never resolved into one voice.
4. **Claude is cited as the researcher.** The output frontmatter carries
   `researcher: "Claude (wiki-research)"` and the `## For ingestion` block instructs
   that derived notes credit Claude as researcher in their credibility assessment.
   Machine-researched material must be distinguishable from human-captured material
   for as long as it lives in the vault.
5. **Negative results are deliverables.** "The web holds little on this" saved to
   the register is worth more than a padded file that fakes coverage.

## Procedure

### 1. Resolve the target
The target arrives as one of three shapes — read the relevant material for each:

| Trigger | Read first |
| --- | --- |
| Query-gap register entry | `.claude/reports/query-gaps.md` — the entry's "Scattered across", "Already named in", and "Named source, unread" fields are the research brief |
| An Open Question from a MOC | The MOC section it sits in, and the notes it names |
| A free topic from the user | The topically nearest MOC, to learn what exists and what vocabulary the vault uses |

From this, write down: the research question, what the vault already holds (so
searchers don't re-fetch it), and any **cited-but-unread sources** — check the
relevant notes' `## Sources` blocks for "cited but not read" entries.

### 2. Scope the fan-out — and say so
Decompose the question into **3 search angles by default** (5 maximum, for questions
the user has flagged as important). Good angles differ in *kind*, not phrasing:
primary/vendor documentation, practitioner first-hand accounts, and independent or
cross-vendor corroboration is a solid default trio — the vault's evidence bar is
claims corroborated by unrelated parties, so at least one angle should hunt
corroboration explicitly.

Cited-but-unread sources are assigned to an angle as **named fetch-first targets**.

Tell the user the angles before launching. If the target is ambiguous enough that
the angles could be wrong, ask — a misdirected fan-out is the expensive version of a
one-line question.

### 3. Launch searchers in parallel
Spawn one `research-searcher` agent per angle, **all in one message**. (Agent types
register at session start — if `research-searcher`/`research-reviewer` are not yet
available, spawn `general-purpose` agents instructed to first Read the definition in
`.claude/agents/` and follow it, passing the definition's model as the override.) Each prompt
carries: the research question, the searcher's specific angle, named fetch-first
sources if any, a compressed summary of what the vault already holds, today's
date for capture-dating, and **the fetch cap: 4 fetches maximum for the whole
angle**. Restate the cap in every prompt even though the agent definition carries
it — the first live run had one searcher fetch 7 pages and cost 2.6× its siblings,
and the cap is the control on exactly that.

### 4. Review
Spawn one `research-reviewer` agent with: the research question, the vault-context
summary, the trigger (quoted verbatim), today's date, and every searcher's findings
in full. The reviewer filters, attributes, preserves disagreements, and returns the
complete file content in the output template — including the `researcher`
frontmatter and `## For ingestion` block. Do not edit its judgments afterward; if
the result is unusable, re-run the reviewer with sharper instructions rather than
quietly rewriting — a hand-patched review is no longer the reviewer's.

Verify before writing: frontmatter complete, every claim sourced, `## Filtered out`
and `## Not found` present, both `## For ingestion` lines intact.

### 5. Deliver, and judge closure
- Write the file to `_raw/Research - <topic> (<date>).md`.
- If the trigger was a registered gap, judge whether the research **sufficiently
  fills it**. The test: does the file answer the entry's "Asked as" question with
  attributed, corroborated substance — not fragments, and not a thin angle padded
  into shape? A file whose `## Not found` section contains the gap's core question
  is not sufficient, however long it is.
  - **Sufficient** → remove the entry from the active register and record it as one
    line under a `## Closed` section at the bottom (create if absent): the gap
    title, its hit count and dates, the closure date, and the `_raw/` file. The
    frequency history is the register's value — closure compresses it, never
    erases it. A closed gap that gets asked again re-registers as a fresh entry,
    which is itself signal that the research (or its ingestion) didn't hold.
  - **Insufficient** → leave the entry in place and annotate it:
    `- **Researched:** <date> → _raw/<filename> — partial: <what remains open>`.
- Do not invoke ingestion. The raw-watch hook announces the file; ingesting it is a
  separate, deliberate step with its own gate.

## Report format

```
**Researched:** <topic> → `_raw/<filename>`

**Angles:** <N> — <one line each>
**Sources:** <fetched> fetched, <included> survived review
**Gap status:** <closed and removed from register | left open — partial: why | not a registered gap>
**Strongest finding:** <one line, with its corroboration status>
**Disagreements preserved:** <N, one line each — or none>
**Not found:** <what the web did not yield>
**Filtered:** <N dropped — the reviewer's reasons, compressed>

Awaiting ingestion via wiki-ingest when you're ready.
```

Report the fan-out's cost honestly: if an angle came back thin, say so rather than
letting the file's size imply coverage it doesn't have.
