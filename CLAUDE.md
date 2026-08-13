# <Your Organization> Ideaverse

<!--
  Replace this header block with your own context. Everything below the "Vault
  Layout" heading is the system and works unchanged; this top section is the
  part the skills read to know whose vault this is and what it is for.
-->

<Describe your organization: what it does, who it serves, what problems it
solves.> The Ideaverse, built with Obsidian, serves as a central vault for
connecting ideas, learning concepts, identifying workflows, brainstorming
solutions, and exploring new opportunities.

## Who am I
<Your name, your role, and anything the skills should assume about your
perspective. Open Questions generated during ingestion are written to be
decision-oriented for *you* — the more specific this is, the better they land.>

## Vault Layout
- `./.claude` -- Skills, agents, scripts, references, etc for claude
- `./_archived` -- Archived documents / notes
- `./_raw` -- Unprocessed documents ready for capture
- `./resources` -- Reference material, web clips
- `./templates` -- Templates for different note types
- `./wiki` -- Main directory that contains topics and notes (AI, Business Planning, Design Principles, etc)

## Tagging conventions
Tag notes by infering the type of note and selecting the right tags to associate with it. Tags are lower case, hyphen serpated for multi-word tags. The controlled vocabulary lives in [tags.md](wiki/tags.md) — use an existing tag over a more precise new one, and only register a new tag when it will apply to three or more notes.

| **Tag Type** | **Example**             | **Use Case**              |
| ------------ | ----------------------- | ------------------------- |
| Topic        | `#productivity`         | Finding related themes    |
| Status       | `#todo`, `#draft`       | Workflow tracking         |
| Project      | `#project-website`      | Group project notes       |
| Person       | `#alice`, `#client-bob` | People-related notes      |
| Time/Context | `#year/2026`, `#workshop` | Temporal/context grouping |

A tag must contain at least one non-digit character — Obsidian rejects `#2026`, and a single invalid tag breaks the rendering of the whole `tags` property on that note. Year tags are therefore nested: `year/2026`, not `2026`.

## Frontmatter
All notes must contain yaml frontmatter. Frontmatter can have more or less properties. Infer them from the type of note you create and the content within them.
### ** Example **
```
---
title: "Redesign the onboarding flow"
status: active
priority: high
date-created: 2026-07-01
tags: [productivity]
---
```

## Note templates
When creating notes, use a pre-existing template. Review the [templates.md](templates/templates.md) file to pick the right template to use for the type of note you are creating.

## Linking Conventions
- Use [[wikilinks]] for internal connections
- Tag topics following conventions listed above
- Mark open tasks with `- [ ]`, completed with `- [x]`

## Your responsibilites
- Create and edit notes following the format above
- Search vault using `grep -r "query" ./wiki/` from the vault root
- Link related notes together
- Research topics and save findings to resources/

## Vault invariants
- Adding, moving, or archiving a note requires updating its domain MOC in the same change. **Before editing a MOC or recording a cross-domain link, read `.claude/references/moc-structure.md`** — the five-section shape, the line budgets, and the bridge-ledger format are enforced by `vault-check.sh`
- Never read a MOC whole: `cli.py mocs "<Domain>"`, then `read --heading "<D> MOC" "Notes" "<Cluster>"` for the one cluster you need
- Check `wiki/tags.md` before using a tag; a note's domain tag matches its top-level folder
- Create a note only if it will accumulate from future sources AND be linked from an unrelated note — otherwise it's a section in an existing note
- Run `bash .claude/scripts/vault-check.sh` after any structural change
- Note filenames contain spaces: always quote paths and use `find -print0`. Unquoted `$(find ...)` word-splits and fails *silently* with confident wrong answers

## Important Considerations
- Never delete notes, move them to `./_archived` instead.
- Never change a note's filename without asking first.
- Never modify `./templates/` files.
