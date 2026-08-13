---
name: wiki-lint
description: >-
  Run a deterministic, read-only health check on the CAG vault, reporting graph, link,
  frontmatter, provenance-ledger, empty-section, stale-index, and staleness findings.
  Use for lint, vault health check, wiki audit, audit wiki health, find orphans, find
  dead links, frontmatter audit, or provenance audit. Do NOT use to repair files or
  archive notes — repairs are manual edits or `wiki-retract` — or to hunt for new links
  between notes, which is the connection pass (`wiki-connect`).
allowed-tools: [Bash, Read, Grep, Glob]
---

# Wiki Lint

Report the vault's health. Never change it.

The checks are deterministic and live in scripts — this skill runs them and presents
the findings. Do not re-derive, filter, or second-guess a script finding: a
deterministic report re-judged by a model is no longer deterministic. Your judgment is
welcome *after* the report, clearly separated, never instead of it.

## Invariants

1. **Read-only.** Never write to `wiki/`, `_raw`, `_archived`, or the scripts. If a
   finding implies a fix, list it as a recommendation — applying it is the user's call,
   through manual edits or (for bad-source material) the retraction workflow.
2. **Relay findings verbatim**, with the `file:line` references the scripts emit.
   Counts in your summary must match the scripts' own totals.
3. **Keep the two check classes distinct.** Invariant failures block ingest; advisories
   block nothing. Never present an advisory as a failure or a failure as advice.

## Procedure

1. Run the blocking invariants: `bash .claude/scripts/vault-check.sh`
   (dead links, MOC coverage, tag registry, provenance presence — exit 1 on failure)
2. Run the advisories: `bash .claude/scripts/vault-lint.sh`
   (graph degree, frontmatter, empty sections, stale index, provenance ledger,
   staleness sweep — always exit 0)

   The fast-aging threshold defaults to 90 days; override with
   `AGE_DAYS=<n> bash .claude/scripts/vault-lint.sh` if the user asks for a stricter
   or looser sweep.
3. Run the index cross-check: `python .claude/ideaverse-cli/cli.py index check --advisory`
   (Obsidian's live resolver vs the filesystem — inventory, link, and
   unresolved-link divergence; `--advisory` always exits 0). This is the one check
   that needs Obsidian running; when it isn't, it prints `INDEX-DIVERGENCE: SKIPPED`
   — report that line verbatim as its own category, not as a pass. Divergence findings mean
   the two views of the graph disagree; which side is wrong is a judgment for
   *after* the report. The filesystem scripts in steps 1–2 remain authoritative
   for blocking decisions either way.
4. Report in the format below.

## Report format

```
**Vault health** — <clean / N invariant failures, M advisories>

**Invariants** (blocking):
<PASS, or each FAIL line verbatim>

**Advisories** (report-only), by category with counts:
<each category: count, then findings verbatim — omit clean categories>

**Recommended actions:** <one line per finding cluster, or none. Actions only —
never applied. Flag bad-source findings as retraction candidates rather than
edit suggestions.>
```

If an invariant fails, lead with it and recommend fixing before the next ingest —
that is the one finding class that will block work.

## When the scripts themselves fail

A script erroring (not reporting findings — erroring) is a finding about the harness.
Report the error verbatim and stop; do not attempt to reimplement the check inline
"just this once." An inline reimplementation silently forks the check's definition.
