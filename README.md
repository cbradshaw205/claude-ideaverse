# Claude Ideaverse

An agentic knowledge vault for Claude Code — a working system for turning raw
material into a linked, tagged, provenance-tracked [Obsidian](https://obsidian.md)
vault, and for querying it honestly afterwards.

It is not a prompt pack. The skills enforce invariants, the shell scripts verify
them deterministically, and an eval harness measures whether the skills still
behave as the vault grows. The design bet is that a knowledge base is only worth
querying if something mechanical keeps it honest.

## What it does

| Skill | Job |
| --- | --- |
| `/wiki-ingest` | Take one file from `_raw/`, resolve it against what the vault already knows, write templated and linked notes, archive the source with two-way provenance |
| `/wiki-query` | Answer from the notes and show the evidence — including recorded disagreements and credibility warnings a from-memory answer would flatten |
| `/wiki-research` | Fan out parallel web searchers on a knowledge gap; one reviewer filters and attributes the findings into a single research file for `_raw/` |
| `/wiki-connect` | Hunt for links and cross-domain bridges that *should* exist between notes, and propose them without applying them |
| `/wiki-lint` | Read-only health check: orphans, dead links, frontmatter, provenance ledger, stale indexes |
| `/wiki-retract` | Trace every note, claim, MOC row and bridge resting on a discredited source, and clean up only after explicit approval |
| `/wiki-eval` | Run a versioned golden set against `wiki-query` and `wiki-ingest` to catch regressions |

Two invariants do most of the work. **Nothing is ever deleted** — notes move to
`_archived/` with provenance intact, which is what makes retraction tractable.
And **every derived note records where it came from**, which is what makes
retraction *possible* at all.

## Install

```bash
git clone <this-repo> my-vault
cd my-vault
```

1. In Obsidian, choose **Open folder as vault** and select the clone. Obsidian
   will offer to enable the community plugins in `.obsidian/community-plugins.json`
   (Dataview, Templater). Plugin code is not committed — Obsidian reinstalls it;
   the committed `manifest.json` / `data.json` preserve each plugin's settings.
2. Open `CLAUDE.md` and replace the header block with your own organization,
   role, and subject areas. The skills read this to know whose vault it is.
3. Edit `wiki/tags.md` — swap the starter Domain and Topic tables for your own.
   Create one folder under `wiki/` per domain tag; the two must match.
4. Run `bash .claude/scripts/vault-check.sh`. A fresh clone should report clean.

Then drop a document in `_raw/` and run `/wiki-ingest`. A `SessionStart` hook
notices unprocessed files and reminds you.

Requires Claude Code and `bash` (Git Bash or WSL on Windows). `eval-grade.py`
needs Python 3.

## Repository layout

| Path | Contents |
| --- | --- |
| `.claude/skills/` | The seven skills above, one `SKILL.md` each |
| `.claude/agents/` | Subagents the skills fan out to — searchers, reviewer, link scout, retraction tracer |
| `.claude/references/` | The long-form workflows skills load on demand, kept out of the skill bodies |
| `.claude/scripts/` | Deterministic checks: `vault-check.sh`, `vault-lint.sh`, the `_raw` and connection-cadence hooks |
| `.claude/evals/` | Versioned golden set plus synthetic fixtures |
| `templates/` | One template per note type — see `templates/templates.md` |
| `wiki/` | Your notes, one folder per domain. Ships with only the tag registry |
| `_raw/` `_archived/` `resources/` `_attachments/` | Inbox, archive, reference clips, binaries |

## Conventions

Full conventions live in [CLAUDE.md](CLAUDE.md). In brief:

- Every note carries YAML frontmatter; tags are lower-case and hyphen-separated.
- The controlled tag vocabulary is `wiki/tags.md` — reuse a tag before minting one.
- Internal connections use `[[wikilinks]]`; tasks use `- [ ]` / `- [x]`.
- Adding, moving or archiving a note updates its domain MOC in the same change.
- Run `bash .claude/scripts/vault-check.sh` after any structural change.
- Note filenames contain spaces. Always quote paths and use `find -print0` —
  unquoted `$(find ...)` word-splits and fails *silently* with confident wrong answers.

## A note on the eval harness

`.claude/evals/golden-set.json` mixes two kinds of case. The **ingest-resolve**
cases run against the synthetic fixtures in `evals/fixtures/` and are portable —
they should pass anywhere. The **query** cases assert against specific note
titles from the vault this system was built in, so they will fail against an
empty `wiki/`. That is expected. Re-author them against your own notes once you
have material; the case *shapes* — cross-domain traversal, preserved
disagreement, true-absence gap reporting — are the reusable part.

Bump `version` in the golden set on any case change. Results are only comparable
within a version.

## Status

Built and used in a real vault, published as a system. Expect the skill prose to
carry some of its origin vault's vocabulary.

## License

MIT — see [LICENSE](LICENSE).
