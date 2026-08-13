---
name: wiki-find
description: >-
  Find the single most relevant note in the CAG vault and open it in Obsidian. Use
  whenever the user wants to *get to* a note rather than be told what it says — "find
  the note on X", "open our note about Y", "pull up Z", "where is the note where we
  talk about...", "take me to...", "show me where the vault covers...". Reach for it on
  any request whose verb is find / open / where / show me / pull up / take me to, even
  when the user never says "note" or "Obsidian", and even when they describe the note's
  contents instead of naming it. The deliverable is a file open on their screen, not prose.
  Do NOT use it when the user wants an answer assembled from the notes — "what do we know
  about X", "what did we decide", "how does Y work" — that is `wiki-query`. Not for
  creating notes (`wiki-ingest`), link-hunting (the connection pass), or health checks
  (`wiki-lint`).
---

# Wiki Find

Turn a fuzzy description into **one open note**. Fast, single-target, read-only.

The navigational counterpart to `wiki-query`: query resolves a *question* and returns
evidence; find resolves a *description* and returns a file on screen. When both fit, the
verb decides — "what does the vault say about Fargate cost" is a query, "open our Fargate
cost note" is a find.

Speed and cost are the feature. A find that takes as long as a query has failed even if
it lands on the right note. Budget: **~3 tool calls, zero notes read in full.** Needing a
note's full text to identify it means the request was a query in disguise — say so and
switch.

## Why names beat ranked search

The instinct is to run `search` and open the top hit. Measured on this vault, that is
close to the worst available strategy: for "graph vs loops" the right note ranked 4th,
and for "ECS Fargate" it was outside the top 5 entirely — every hit was a note that
merely *links* to the subject.

The cause is structural. Obsidian scores term density in body text, while ingest writes
dated bridge paragraphs into *related* notes. A topic's neighbours accumulate dense prose
about it; the note that owns the topic says it once, in its title. **The better connected
the vault gets, the more reliably rank surfaces referrers instead of subjects.** Names and
aliases have no such failure mode, and aliases are the vault's own record of what else a
note is called — 75 of 76 notes carry them. Match names first; treat rank as a hint you
may overrule.

## Workflow

**1. Look up the name.** Pass the request's distinctive noun phrases as terms:

```bash
python .claude/scripts/vault-name-index.py "attention budget" "context window"
```

Only matching notes print, which is what keeps this cheap as the vault grows. If nothing
matches, the full index prints instead — that is the rescue path, not a failure. Scan it
for the *subject* rather than the words the user happened to use: "how models get worse
as context fills up" shares no vocabulary with `Context Rot and the Attention Budget`,
and recognising it in the list is how that find succeeds. A domain hint in the request
("in ai engineering") narrows candidates further, nearly free, via the folder.

**2. One plausible candidate → open it and stop.** Two calls total. Don't run a search to
confirm what the name already told you.

**3. Still nothing → ranked search.**

```bash
python .claude/scripts/obsidian_mcp.py search "<core terms>" --limit 5
```

This earns its place on requests with no lexical handle at all. Read the **snippets**,
not the ranking, and discard hits whose snippet is mostly wikilinks — "*[[The Fargate-EC2
Cost Boundary]] prices the compute…*" is a signpost, not a destination.

**4. Two or three candidates → `map` them.**

```bash
python .claude/scripts/obsidian_mcp.py map "<path>"
```

Heading trees separate notes that share vocabulary without sharing subject. Frontmatter
names help too: `credibility`, `url`, and `source-type` mark an ingested source document.

**5. Open exactly one, in a new pane.**

```bash
python .claude/scripts/obsidian_mcp.py open "<path>" --new-leaf
```

`--new-leaf` protects whatever the user was mid-edit on; a stray tab is the cheaper
mistake. Never pass `--create` — this skill turns fuzzy language into a path, exactly the
input where a wrong guess must fail loudly instead of quietly creating an orphan note.

On a broad request, prefer the **most foundational** note — the one that introduces the
subject over one pricing a corner of it. Don't open a MOC as a hedge; a MOC is right only
when the user asked for an index or a whole-domain overview.

**6. Report in one or two lines.**

```
**Opened:** <path> (new pane)
**Also matched:** <runners-up, or omit if there were none>
```

The runners-up line is the safety net. Choosing one note from several defensible ones is
a decision the user cannot see — they are looking at Obsidian, not your reasoning. Naming
what you passed over turns a wrong pick into a one-word correction.

## When it doesn't resolve

- **Obsidian is closed** (any command exits **7**): report that plainly and stop. The
  skill's one job is unavailable; don't substitute a description of the note.
- **Nothing plausible matches**: say so and open nothing. A wrong note opened confidently
  is worse than an honest miss, because the miss is visible and the wrong note isn't.
- **It's really a question**: offer `wiki-query` instead.

## Invariants

1. **Never write to the vault** — no edits, no reports, no gap register. A failed find is
   a bad guess at a filename, not a knowledge gap; staying read-only is what makes this
   safe to fire on a whim.
2. **Never pass `--create`.**
3. **Open exactly one note.** Opening three is how a find stops being a decision.
