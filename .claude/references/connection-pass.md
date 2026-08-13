# Connection Pass — Workflow and Scheduling Mechanisms

Reference specification for a periodic pass that finds links **between notes already in the vault**. Source material for a skill, separate from the ingestion skill.

Companion document: [ingestion-workflow.md](./ingestion-workflow.md).

---

## Why this is a separate skill

Ingestion resolves *incoming* material against what exists. It has no mechanism for noticing that two notes ingested weeks apart from unrelated sources belong together.

Measured on 2026-08-10: three of the four AI Engineering ↔ business bridges connected notes from different sessions and unrelated sources. No single-file resolve step could have found them. The vault had accumulated **20 cross-domain links among Business Planning / Legal / Finance and zero involving AI Engineering** — two disconnected islands that every automated check passed cleanly.

Different trigger (time or volume, not a new file), different input (the vault, not `_raw`), different failure mode (manufactured links, not duplicates).

---

## The governing constraint

> **Propose. Never apply unattended.**

On the pass that produced this document, roughly 20 cross-domain pairs were examined and **4 were genuine** — a 20% hit rate. The 16 rejected candidates were not obviously bad; they were *plausible*. `Graph vs Loop - When to Use Which` ↔ `Product-Market Fit` reads convincingly until you look for a mechanism and find only a rhyme.

A job running at that hit rate with write access degrades the graph faster than the islands did, and does so invisibly: every link it writes passes `vault-check.sh`, because the checks are structural and cannot evaluate whether a claim is true. See ingestion-workflow.md, Known Gaps.

---

## Workflow

### Phase 1 — Scope

Determine what changed since the last pass (timestamp file, or note count delta). **If nothing changed, exit without producing a report.** A pass that runs and finds nothing should be silent, not noisy.

### Phase 2 — Load the full map

Read the `## Routing` and `## Positions` of **every** MOC, plus `wiki/Bridges.md` — all domains, no relevance gating. Pull a cluster's `## Notes` only for a candidate you are actually pursuing (`.claude/references/moc-structure.md`).

This is the entire point of the pass. Ingestion reads MOCs filtered by topical relevance, and that filter is what created the islands. Here the filter is removed deliberately.

### Phase 3 — Generate candidates

Build the pair space:
- Notes in **different domains** with no existing link (highest yield)
- Notes in the **same domain** with no existing link (lower yield, still worth scanning)

### Phase 4 — Filter

The single test:

> Does a **mechanism** connect these two notes, or only a resemblance?

Operationally: **a candidate must survive being written as one sentence that names the shared mechanism.** If the sentence comes out vague, the connection is a rhyme — reject it.

Worked examples from 2026-08-10:

| Pair | Sentence | Verdict |
| --- | --- | --- |
| `Agent Graph Components` ↔ `Startup Team Composition` | "Node design and role coverage are the same problem — one unit one job, and both fail through lost state at handoffs." | **Accept** — names a shared structure |
| `Graph vs Loop` ↔ `Personal Liability Protection` | "Reviewer nodes and failure isolation are the technical controls for the exposure liability protection describes." | **Accept** — one changes how you act on the other |
| `Graph vs Loop` ↔ `Product-Market Fit` | "Over-engineering is like building something nobody needs." | **Reject** — analogy, no mechanism |

Expect a low acceptance rate. A pass returning many candidates is a signal the filter is too loose, not that the vault is rich.

### Phase 5 — Report

Write to a report file. For each candidate: the pair, the one-sentence mechanism, and which notes would be edited.

**Do not write to `_raw`** — the ingestion skill would consume the pass's own output. Suggested location: `.claude/reports/connection-candidates-YYYY-MM-DD.md`.

Report a second, distinct category: **connection implied but no note exists.** On 2026-08-10 the graph/loop decision clearly bore on engagement scoping, pricing, and maintenance commitments — and no scoping note existed to link to. That is a content gap, and it is more valuable output than a link would have been. Do not fabricate a link to close it.

### Phase 6 — Apply on approval

Only after a human accepts:
1. Edit **both** notes' `## Related` sections — Obsidian backlinks are automatic, `## Related` is not
2. Add the bridge to `wiki/Bridges.md` as one capped line — recorded once, from whichever side found it, so future *ingestion* passes inherit it
3. Run `bash .claude/scripts/vault-check.sh`

Step 2 is what makes the fix durable. Without it the connection helps only material that arrived before the pass.

---

## Scheduling mechanisms

**Claude Code hooks are event-driven, not time-driven.** Available events are `PreToolUse`, `PostToolUse`, `UserPromptSubmit`, `Notification`, `Stop`, `SubagentStop`, `PreCompact`, `SessionStart`, `SessionEnd`. None fire on a clock. "Daily" requires an external scheduler or a guarded session event.

Verify exact config schemas against current docs or the `/update-config` skill before relying on the shapes below.

### Mechanism 1 — Scheduled cloud agent (routine)

True cron scheduling via the `/schedule` skill, which manages cloud agents that run on a cron expression.

- **Blocker:** cloud agents operate against a git repository. The vault directory must be one.
- **Unblocking it:** `git init` on the vault. Worth considering independently — `CLAUDE.md` mandates never deleting notes, and version control enforces that far better than a convention does.
- **Pros:** runs whether or not the machine is on; no local scheduler to maintain.
- **Cons:** requires the repo; the report lands in the cloud environment and needs somewhere to go (commit it, or open a PR).
- Load the `/schedule` skill for its current config format rather than assuming one.

### Mechanism 2 — Windows Task Scheduler → headless `claude -p`

True daily, fully local, no repository required. Closest match to "runs daily."

```powershell
$action = New-ScheduledTaskAction `
  -Execute "claude" `
  -Argument '-p "/connection-pass"' `
  -WorkingDirectory "<path to the vault>"
$trigger = New-ScheduledTaskTrigger -Daily -At 7am
Register-ScheduledTask -TaskName "CAG Vault Connection Pass" `
  -Action $action -Trigger $trigger
```

**Critical gotcha:** an unattended run cannot answer a permission prompt — it will stall or fail. Every tool the pass needs must be pre-allowlisted in `.claude/settings.json`, or the run must specify an appropriate permission mode. Since the pass is read-and-report only, a read-only allowlist (Read, Grep, Glob) is sufficient and is the safer configuration.

Confirm `claude` resolves on PATH for the task's user context; use the full executable path if not.

### Mechanism 3 — `SessionStart` hook with a timestamp guard

Not truly daily — fires per session, guarded to act at most once per day. Runs when you are present to act on the report, which suits a propose-only workflow.

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          { "type": "command", "command": "bash .claude/scripts/connection-pass-guard.sh" }
        ]
      }
    ]
  }
}
```

The guard script compares a stored timestamp against today's date and exits immediately if the pass has already run. Keep the guard cheap — it runs on every session start.

- **Pros:** no external scheduler; no repo; the report appears when you are there to review it.
- **Cons:** skips days you do not work; adds latency to session startup.

### Choosing

| Want | Use |
| --- | --- |
| Runs regardless of whether you are working | 1 (after `git init`) or 2 |
| Simplest, no repo, true daily | **2** |
| Report surfaces exactly when you can act on it | 3 |

---

## Frequency

Daily is too frequent at current scale. At 22 notes most runs will find nothing and re-read the same MOCs.

Prefer a **change trigger over a calendar trigger**: run when N notes have been added since the last pass, or when a new domain folder appears. Connection density is a function of ingestion volume, not elapsed days. If heavy ingestion is planned, daily becomes reasonable — match the cadence to expected `_raw` throughput.
