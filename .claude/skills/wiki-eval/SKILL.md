---
name: wiki-eval
description: Run the vault's eval harness — a versioned golden set of query and ingest-resolve cases graded deterministically — to measure whether wiki-query and wiki-ingest still perform as the vault grows. Use when the user asks to run the evals, eval the vault, regression-test the skills, check retrieval quality, or after any structural change (MOC split, folder reorganization, skill rewrite, model change). Do NOT use for testing a single new skill during development (that is skill-creator's loop), for grading research files (ingestion is that gate), or for vault health checks (that is wiki-lint — lint checks the graph's structure, this checks the skills' behavior).
allowed-tools: [Bash, Read, Grep, Glob, Write, Agent]
---

# Wiki Eval

Measure the retrieval and ingestion skills against a fixed golden set, so "the
vault got too big for this design" arrives as a number instead of a feeling. This
harness is the design's **redesign trigger**: no ingest/query re-architecture
happens on intuition — it happens when these results say so.

The golden set lives at `.claude/evals/golden-set.json` (fixtures under
`.claude/evals/fixtures/`); the grader is `.claude/scripts/eval-grade.py`.
Expectations are judgment, frozen into the set; grading is deterministic, in the
script. Do not re-judge a script verdict — if an expectation is wrong, the fix is
a golden-set edit and a **version bump**, never a hand-waved pass.

## Invariants

1. **Never write to `wiki/` or `_archived`.** Case agents read the vault; nothing
   mutates it. Verify after every run (step 7).
2. **Snapshot and restore `.claude/reports/query-gaps.md`.** Gap-type cases
   legitimately write to the register — that write is *graded from the diff*, then
   reverted, so eval runs never pollute real demand data.
3. **Pin everything** (per the vault's own eval research): results record the
   golden version, tier, date, session model, and vault note count. Results are
   only comparable within a golden version.
4. **A golden-set change is a version bump.** Edit a case, bump `version`, and note
   that cross-version comparisons are void.
5. **`manual_review` cases get regex checks plus a human.** Their script verdict is
   partial by design — surface them for the user, never count them silently.

## Tiers

| Tier | Cases | When |
| --- | --- | --- |
| **smoke** (default) | the 4 marked `smoke: true` | routine checks, after skill edits |
| **full** | all 16 | after structural changes; the redesign-trigger measurement |

A full run spawns one agent per case, each doing a complete traversal — real cost.
Default to smoke unless the user asks for full or the run follows a structural
change.

## Procedure

1. **Setup.** Read `golden-set.json`; pick the tier. Create a run directory
   `.claude/reports/eval-results/<date>-<tier>/`. Snapshot the gap register into
   it and `touch` a `run-start.marker`.
2. **Spawn case agents** — all non-register-writing cases in one parallel batch;
   cases with `expects_register_write: true` **sequentially after them** (parallel
   writers corrupt the shared register file).
   - **query** cases: a `general-purpose` agent instructed to read
     `.claude/skills/wiki-query/SKILL.md` and execute it for the case prompt
     exactly as written, honoring every invariant including register writes; its
     final message is the complete report.
   - **ingest-resolve** cases: a `general-purpose` agent instructed to read
     `.claude/skills/wiki-ingest/SKILL.md`, run **Phases 1–3 only** on the fixture
     file, and return one line per candidate —
     `DECISION: <candidate> -> <new note | enrich existing | child note | link only | section in existing | archive without notes | stop-and-ask> [target]`
     — followed by a RATIONALE section. Writing anything is forbidden: no notes, no
     MOC edits, no register entries.
   - Do not spawn the model that grades as the model that answers where avoidable;
     at minimum, never let a case agent see the golden expectations.
3. **Save** each agent's final message verbatim to `<run-dir>/<case-id>.md`.
4. **Diff the register** against the snapshot into `<run-dir>/register.diff`, then
   **restore the snapshot**.
5. **Grade**: `python .claude/scripts/eval-grade.py case <golden> <id> <run-dir>/<id>.md [register.diff]`
   per case, then `aggregate` into `<run-dir>/results.json`.
6. **Compare** to the most recent previous run of the same tier and golden version
   (`compare` subcommand). First run of a version has no comparison — say so.
7. **Verify no vault writes**: any file under `wiki/` or `_archived/` newer than
   `run-start.marker` fails the run itself, whatever the cases scored.
8. **Report** (format below), and append pins + summary line to
   `.claude/reports/eval-results/history.md`.

## The redesign trigger

A **regression** is a case that passed in the previous same-tier run and fails
now. The trigger fires when **two consecutive full runs each carry regressions**
that golden-set errors don't explain. When it fires, say so explicitly — that is
the signal the design doc reserves for considering MOC splits or retrieval
infrastructure, and it outranks any single run's score.

## Report format

```
**Eval run:** <tier> · golden v<version> · <date> · model <model> · <N> vault notes

**Cases:** <ok>/<run> clean · assertions <passed>/<total>
<per-case line: id, name, score, one-line failure summary if any>

**Manual review needed:** <manual_review cases with their outputs' locations — or none>
**vs previous run:** <regressions/recoveries — or "first run at this version">
**Vault writes:** none (verified) | VIOLATION: <files>
**Redesign trigger:** <not armed | armed (1 of 2) | FIRED — two consecutive full runs with regressions>
```

Failures are findings, not embarrassments — a failing case either caught a real
skill regression (the harness working) or exposed a wrong expectation (fix the
golden set, bump the version, rerun). Say which you believe it is, and why.
