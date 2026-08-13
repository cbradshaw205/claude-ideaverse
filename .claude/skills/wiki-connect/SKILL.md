---
name: wiki-connect
description: Run the vault's connection pass — hunt for links and cross-domain bridges that should exist between notes already in wiki/ and propose them to a report, never applying them. Use when the user asks to run the connection pass, find new links or bridges between notes, connect the vault, or when the connection-due hook announces a pass is owed (after 10 ingests or daily, whichever first). Do NOT use for linking the notes an ingest is currently creating (ingest's Phase 5 integrates its own material), for answering questions (wiki-query), for structural link checks like dead links or orphans (wiki-lint), or to apply previously proposed links — applying an accepted proposal is a manual edit with vault-check after, outside this skill.
allowed-tools: [Read, Grep, Glob, Write, Bash, Agent]
---

# Wiki Connect

Find the links the graph should have and doesn't, and **propose them — never
apply them**. A wrong wikilink degrades the graph invisibly and passes every
structural check; a wrong line in a report file costs nothing and gets fixed on
sight. That asymmetry is the whole design.

Proposals accumulate in `.claude/reports/connection-proposals.md`. The user
accepts or rejects by marking entries; applying an accepted link is a normal
manual edit (with `vault-check.sh` after), not this skill's job.

## Invariants

1. **Propose-never-apply.** No writes to `wiki/`, `_raw`, or `_archived` — the
   report file and the state file are the only writes.
2. **The bar is action, not topic:** propose only links where a note elsewhere
   would change how someone acts on this one. Ingestion already links the
   topically adjacent; this pass exists for the non-obvious, especially
   cross-domain.
3. **Never re-propose.** Check the report first: rejected proposals stay rejected
   (re-raising one needs new evidence, stated), accepted ones are done, and open
   ones don't need a duplicate.
4. **Zero proposals is a valid pass.** Record it — the pass ran, the graph was
   dense enough. Padding erodes the reviewer's trust, which is the pass's asset.
5. **Update the cadence state** (`.claude/.connection-state`: `last_pass=` today,
   `archived=` current `_archived` count) after every completed pass, including a
   zero-proposal one.

## Procedure

1. **Scope the focus set.** Read `.claude/.connection-state` and the proposals
   report. The focus set is the notes ingested since the last pass plus any notes
   those touched. Discover it with one query (contract in
   `.claude/references/obsidian-mcp-cli.md`):

   ```bash
   python .claude/scripts/obsidian_mcp.py query --folder wiki \
       '{">=": [{"var": "frontmatter.date-created"}, "<last_pass date>"]}'
   ```

   then expand with those notes' `links`/`backlinks` from the graph snapshot
   (next step). On **exit code 7** (Obsidian not running) fall back to grepping
   `date-created:` frontmatter and the ingestion manifests of newly archived
   sources. On a first/bootstrap pass, the focus set is the whole vault — say
   so, and expect it to cost accordingly.
2. **Scout.** Generate the link-graph snapshot the scout checks candidates
   against:

   ```bash
   python .claude/scripts/obsidian_mcp.py graph --prefix wiki/ > <scratchpad>/link-graph.jsonl
   ```

   (Exit 7 → no snapshot; the scout greps instead, and this pass's proposals
   should say so.) Spawn one `connection-scout` agent
   (`.claude/agents/connection-scout.md`) with the focus set, the vault root, and
   the snapshot path (or "no snapshot — grep for existing links"). It reads all
   MOCs plus the focus notes in full and returns PROPOSAL blocks plus a summary
   of candidates considered and dropped. (One agent, not a fan-out — escalate to
   parallel scouts only if vault growth makes a single pass's reading list
   unmanageable, per the complexity ladder. If the agent type isn't registered
   this session, use the general-purpose fallback: read-the-definition plus the
   model override.)
3. **Filter as the second gate.** Verify each proposal against the report history
   and against the graph: a proposed link already in the from-note's `links` in
   the snapshot is a duplicate — this catches piped and alias-mediated links a
   grep misses (without a snapshot, grep the Related sections and body). Drop
   anything failing the action bar. You are the reviewer's first line of defense,
   not a relay.
4. **Append to the report** under a dated pass heading, using the entry format
   below. Include the scout's dropped-candidates summary — it documents where the
   bar sat.
5. **Update the state file**, then report: proposals appended, candidates dropped,
   domains that yielded nothing.

## Report entry format

```markdown
## Pass <date> — <N> proposals (<focus: bootstrap | notes since last pass>)

- [ ] [[From Note]] → [[To Note]] · <related-link | cross-domain-bridge | moc-domain-note>
      <the action-bar rationale, one or two lines> · confidence: <high|medium> · status: proposed

<details: candidates considered and dropped, one line each>
```

The user edits `status:` to `accepted` or `rejected` (optionally with a reason —
rejection reasons teach future passes where the bar is). This file is the pass's
memory; keep it honest and it stays cheap.
