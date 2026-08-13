---
name: wiki-retract
description: Retract bad-sourced information from the CAG vault — trace every note, claim, MOC row, and bridge resting on a discredited source, propose the full cleanup, and apply it only after explicit human approval. Use when the user says a source was wrong, fabricated, or discredited, asks to retract or pull a source or note, distrusts material that made it into the wiki, or wants claims derived from a specific source removed. Do NOT use for archiving obsolete-but-still-valid notes (that is a manual move), deleting anything (this skill never deletes — vault invariant: archive, never delete), routine graph cleanup (wiki-lint), or filtering sources during research (the research reviewer does that before ingestion).
allowed-tools: [Read, Grep, Glob, Edit, Write, Bash, Agent, AskUserQuestion]
---

# Wiki Retract

Remove what a bad source put into the vault — **all** of it, not just the obvious
note — without ever deleting anything and without changing a single file before
the user has approved exactly what will change.

This is the system's most destructive capability, which is why it is shaped as
propose → approve → apply. The phases sort by reversibility ([[Agent Safety and
Permission Design]]'s criterion): an archive move can be undone by moving the file
back; excising claims from a dozen notes cannot be reliably undone, so the
irreversible half sits strictly behind the approval.

## Invariants

1. **Never delete.** Notes move to `_archived` with a RETRACTED banner; lines are
   excised only inside notes that remain, per the approved proposal.
2. **Propose is read-only.** The tracer agent holds `Read, Grep, Glob` and nothing
   else. No file changes of any kind before approval — including "harmless" ones.
3. **Apply exactly the approved proposal.** No drive-by fixes, no improvements
   noticed along the way. Anything extra you spot goes in the report as a
   follow-up, not in the apply.
4. **Corroborated claims survive.** A claim independently supported by another
   source is annotated (one source withdrawn), not excised. Two notes deriving
   from the same retracted source are one source, not corroboration.
5. **Compiled research files retract at claim level.** Trace via the file's
   per-source attribution; the other sources' claims stand. (Design decision,
   2026-08-12.)
6. **Every retraction is logged** in `.claude/reports/retractions.md` — target,
   reason, date, blast radius, and what survived. The retraction record is itself
   evidence; a vault that silently unknows things is worse than one that was
   briefly wrong.

## Procedure

### 1. Scope the target
Establish precisely what is being retracted: a whole source (archived original,
URL), a note, or specific claims. If the user's ask is ambiguous between "this
source is bad" and "this one claim is bad," ask — the blast radius differs by an
order of magnitude, and tracing the wrong scope wastes the expensive phase.

### 2. Propose (read-only)
First, generate the link-graph snapshot the tracer traces from (requires Obsidian
running; contract in `.claude/references/obsidian-mcp-cli.md`):

```bash
python .claude/scripts/obsidian_mcp.py graph > <scratchpad>/link-graph.jsonl
```

One line per note: `links`, `backlinks`, `aliases`, `derivedFrom`, `tags` — from
Obsidian's own resolver, so it includes **alias-mediated links that grep cannot
see** (this vault defines 274 aliases). On **exit code 7** (Obsidian not running)
skip the snapshot and tell the tracer to use its grep fallback; the proposal must
then carry a caveat that alias-mediated links were traced by pattern, not by
resolver.

Spawn the `retraction-tracer` agent (`.claude/agents/retraction-tracer.md`) with:
the target, the user's stated reason, any scope limits from step 1, and the
snapshot path (or "no snapshot — grep fallback"). (Agent
types register at session start. If `retraction-tracer` is not yet available, a
`general-purpose` agent instructed to read and follow the definition works — but
note that fallback enforces read-only by instruction rather than tool scoping,
which is weaker; for a real retraction, prefer a fresh session where the scoped
agent type exists.) It returns
a structured proposal: archive moves, exact edits with verbatim current text,
surviving corroborated claims, MOC/index changes, re-ingestion protection, and an
"uncertain — needs a human call" section.

Save the proposal verbatim to `.claude/reports/retraction-proposals/<date>-<target-slug>.md`.

**Then run the residual sweep before presenting.** Tracer claim-propagation has
single-run variance (verified 2026-08-12: two independent tracers on the same
target each missed residual-vocabulary edits the other caught). Grep the source's
distinctive vocabulary — the proposal's section 5 lists it — across `wiki/`, and
check every hit against the proposal's edit list. Unaddressed hits go back to the
tracer for classification (edit vs legitimately-surviving), or into the proposal
as explicitly flagged additions — never silently into the apply.

### 3. Approval gate
Present the proposal — the summary and blast radius up front, the uncertain items
explicitly, and where the full text is saved. The user may approve all of it, a
subset, or none. **Silence is not approval; enthusiasm about the tracing is not
approval.** Partial approval means applying only the approved items and recording
the rest as declined in the log.

Resolve every "uncertain" item to a decision before applying anything that
depends on it.

### 4. Apply (only what was approved)
In this order, so the graph never passes through a state worse than necessary:
1. **Annotate surviving claims** (their support is about to thin).
2. **Excise/edit** per the proposal's exact texts.
3. **MOC and index changes** — rows, hooks, bridges, reopened Open Questions.
4. **Archive moves last**, prepending the RETRACTED banner (date, reason, URL,
   "do not re-ingest") to each moved file and updating the `_archived` manifest.
5. **Log** the retraction in `.claude/reports/retractions.md`.

### 5. Verify
- `bash .claude/scripts/vault-check.sh` — must pass; archive moves are the classic
  source of dead links, and a failing invariant here means the apply is incomplete,
  not that the check is wrong.
- `bash .claude/scripts/vault-lint.sh` — advisory; expect the retraction to change
  graph-degree findings and read them before dismissing them.

## Report format

```
**Retracted:** <target> — <reason, one line>

**Applied:** <N> archive moves · <M> edits across <files> · <K> claims annotated as thinner-but-corroborated
**Declined by user:** <items, or none>
**Reopened:** <Open Questions whose answers rested on the source, or none>
**Verification:** vault-check <clean/FAIL> · lint <advisories relevant to the retraction>
**Trace path:** <mcp graph snapshot | grep fallback — Obsidian was not running>
**Log:** .claude/reports/retractions.md · proposal archived at <path>

<Anything noticed during apply that was out of scope — as follow-ups, not actions taken.>
```

## When the tracer's proposal looks wrong

Do not quietly fix it during apply — that converts an approved proposal into an
unapproved one. Either re-run the tracer with sharper scoping, or surface the
specific disagreement to the user at the approval gate. The gate exists exactly so
that judgment errors get caught while everything is still reversible.
