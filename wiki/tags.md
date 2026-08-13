---
title: "Tag Registry"
aliases: ["tags", "Tag Vocabulary", "Controlled Vocabulary"]
date-created: 2026-08-11
tags: [meta, reference, year/2026]
type: registry
---

# Tag Registry

Controlled vocabulary for the vault. **Check this list before inventing a new tag.** Tags are lowercase and hyphen-separated per the vault conventions.

The purpose is navigational: a tag used on exactly one note sorts nothing and finds nothing. Prefer an existing tag over a more precise new one unless the new tag will plausibly apply to three or more notes.

> **Starter registry.** This ships with the system so `vault-check.sh` has a
> registry to validate against on a fresh clone — section 3 of that script reads
> this file directly. Replace the Domain and Topic tables with your own subject
> areas as you build out `wiki/`. Keep the `meta`, `reference` and year tags:
> this note itself carries them, and the check validates its own frontmatter.

## Domain
The primary subject area. Every note carries exactly one. Domain tags mirror the
top-level folders under `wiki/` — a note's domain tag should match the folder it
lives in. Replace these with your own.

| Tag | Use for |
| --- | --- |
| `ai-engineering` | Agentic systems, LLM application design, prompting and orchestration |
| `business-planning` | Business models, strategy, team, founder practice |

## Topic
Zero or more per note. Grow this table as real notes need it — not in advance.

| Tag | Use for |
| --- | --- |
| `agentic-systems` | Autonomous/multi-step AI systems |
| `context-engineering` | What information reaches the model — retrieval, grounding, context governance |
| `verification` | Checking agent output — verifiers, evaluation, testing, observability |

## Type
What kind of note it is. Zero or one per note.

| Tag | Use for |
| --- | --- |
| `definitions` | The note's primary job is defining a term |
| `frameworks` | A named, reusable framework or model |
| `reference` | Lookup material — tables, comparisons |
| `moc` | Map of Content / index note |
| `meta` | Notes about the vault itself |

## Time and context
| Tag | Use for |
| --- | --- |
| `year/2026` | Year captured. Applied to every note |

Year tags are nested under `year/` because **Obsidian rejects any tag made only of digits** — `#2026` is not a valid tag, and one invalid entry breaks the rendering of the entire `tags` property on that note, not just its own. Any future purely-numeric tag needs the same treatment.

## Retired tags
Tags consolidated away. Do not reintroduce; use the replacement. This table is
load-bearing — `vault-check.sh` fails the vault if a retired tag is still in use,
so retiring a tag and leaving it on a note is caught rather than forgotten.

| Retired | Use instead |
| --- | --- |
| — | — |

## Adding a tag
A new tag is justified when it will apply to three or more notes and no existing tag covers it. Add it to the correct table above in the same commit as the note that introduces it.
