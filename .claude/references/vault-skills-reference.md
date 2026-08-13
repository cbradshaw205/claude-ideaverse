---
title: "Vault Skills Reference"
status: active
date-created: 2026-08-11
date-updated: 2026-08-13
author: Christian Bradshaw, with Claude
tags: [cag, agentic-systems, reference, year/2026]
---

# Vault Skills Reference

Usage and inputs for the nine skills that operate the CAG Ideaverse. Companion to
[[Vault System Expansion Design]], which holds the architecture and the rationale;
this file holds how to drive it. Each skill is invocable as `/<name>` or by natural
language matching its triggers.

This file is one of the two component registries `component-drift.sh` checks at
session start — every skill, script, and agent under `.claude/` must be named here
(and in the vault's own `Ideaverse Skills Reference` note), and every component
named here must exist. Derive names and counts from disk when editing it.

## Quick reference

| Skill | One line | Inputs | Writes | Cost |
| --- | --- | --- | --- | --- |
| `wiki-clip` | Clip a URL into `_raw` as clean markdown | one or more URLs | one `_raw` file per URL | trivial |
| `wiki-research` | Fill a knowledge gap from the web into `_raw` | gap entry, Open Question, or free topic | one `_raw` file; register closure | **highest** |
| `wiki-ingest` | Turn one `_raw` file into placed, linked, indexed notes | one file from `_raw` (auto-announced) | `wiki/`, MOCs, `tags.md`, `_archived` | moderate |
| `wiki-query` | Answer a question from the vault, with evidence | a question | gap register (type-3 results only) | moderate |
| `wiki-find` | Open the one note the user is looking for | a fuzzy description of a note | nothing | trivial |
| `wiki-connect` | Propose new links between existing notes | focus set (auto: notes since last pass) | proposals report + state file | low–moderate |
| `wiki-lint` | Deterministic read-only vault health check | none (optional `AGE_DAYS`) | nothing | trivial |
| `wiki-eval` | Regression-test query + ingest against the golden set | tier: `smoke` (default) or `full` | `eval-results/` only | smoke moderate; full high |
| `wiki-retract` | Trace and remove everything resting on a bad source | target + reason | `wiki/`/`_archived` **only after approval** | high (tracer is Opus) |

Two human gates hold everywhere: ingest confirms each file before it enters
`wiki/`, and retraction applies nothing without an approved proposal. Everything
else reports or proposes.

The pipeline runs left to right: material is **acquired** (`wiki-clip`,
`wiki-research`) into `_raw`, **admitted** (`wiki-ingest`) into `wiki/`, then
**retrieved** (`wiki-query`, `wiki-find`) and **maintained** (`wiki-connect`,
`wiki-lint`, `wiki-eval`, `wiki-retract`). Nothing skips the middle step: every
skill that fetches from outside the vault stops at `_raw`.

---

## wiki-clip

**What it does:** fetches a web page through the defuddle.md reader and lands it in
`_raw` as one markdown file per URL, carrying the page's own metadata plus a
capture stamp. It is the cheapest path into the vault — one script call, no
reading, no summarizing.

**Inputs**
- One or more URLs. Pass them all in a single invocation: the script reports per
  URL, so one call costs one turn regardless of count.
- Nothing else. A bare link pasted in a vault context is valid input.

**Outputs:** `_raw/<Page Title>.md` with the source's frontmatter plus
`date-captured` and `clipper: "Claude (wiki-clip)"`. The body is the source's,
verbatim — a clip that mixes source text with model text is unfalsifiable
downstream.

**The three outcomes** (`wiki-clip.sh` exit `0` = all landed, `1` = any failed):
`CLIPPED` is done; `SKIPPED` means the URL's `source:` already appears in `_raw`
or `_archived`, which is usually the right answer rather than an obstacle; `FAILED`
carries defuddle's real reason and offers a WebFetch fallback stamped with a
distinct `clipper` value so ingestion can weigh the lower fidelity.

**It never chains into ingestion.** Whether a clip becomes notes is your call or
the drain's.

---

## wiki-research

**What it does:** fans out parallel Sonnet searcher agents (3 angles default, 5
max) to fill one identified gap, delivering a single attributed,
credibility-assessed file to `_raw` for normal ingestion. It queries the vault
before searching, so the orchestrator holds context no subagent has and does the
filtering itself. v1 is **human-triggered only** — it never fires on its own
initiative.

**Inputs** (one of three target shapes)
- A gap register entry: "research the eval-set gap" — the entry's fields are the
  research brief.
- An Open Question from any MOC: "chase down the E&O insurance question in Legal".
- A free topic: "get us material on pricing AI engagements".
- Optional emphasis: flagging the topic as important raises the angle count
  toward 5; otherwise 3.

**Cost controls you can rely on:** each searcher is hard-capped at 4 web fetches
and batches them through `fetch-sources.sh` (one turn, however many URLs);
cited-but-unread sources are fetched before open web search. It states the angles
before launching — that's your moment to redirect a misaimed fan-out cheaply.

**Outputs:** `_raw/Research - <topic> (<date>).md` with per-source URLs, capture
dates, credibility blocks, disagreements preserved, a corroboration map, `## Not
found` and `## Filtered out` sections, and the Claude-as-researcher attribution.
If the research sufficiently answers a registered gap, the entry moves to the
register's `## Closed` section; a thin result leaves it open with a `partial:`
annotation. It never invokes ingestion — the raw-watch hook queues the file for
your deliberate ingest.

---

## wiki-ingest

**What it does:** processes exactly one file from `_raw` into templated, tagged,
bidirectionally-linked notes, updates the MOCs, archives the source with two-way
provenance, and runs `vault-check.sh`.

**Inputs**
- One file in `_raw/` — the raw-watch hook announces the queue at session start
  and on each prompt, so usually you just say "process the queue" or "ingest the
  next file". Naming a specific file works too.
- Your confirmation between files: the skill's cadence is *one file, report, stop*.
  It will not batch even if asked for speed — the stop is where extraction
  judgment gets corrected.

**Special inputs it reacts to**
- Client names, contract terms, credentials in a source → stops and asks before
  anything reaches `wiki/`.
- Research files from `wiki-research` (`researcher:` frontmatter) → derived notes
  credit Claude as researcher; per-source credibility in the file governs each
  claim; the `## For ingestion` block is a contract it honors.
- A source carrying a `⛔ RETRACTED` banner match → archived against the banner,
  never processed.

**Concurrency:** it claims the shared ingest mutex (`ingest-lock.sh`) before it
selects a file, so an interactive ingest and a scheduled drain tick can never land
on the same file or on each other's MOC and `tags.md` edits. Inside a drain run the
lock is inherited and the sequence is identical.

**Outputs:** new/enriched notes, MOC rows and bridges, tag registry updates,
ingestion manifest on the archived source, and a report listing creations *and*
edits (the edits are what you're most likely to veto).

---

## wiki-query

**What it does:** answers a question **from the vault** — MOC traversal first,
grep last for verification — and shows what the answer stands on. Returns one of
four result types: synthesis, preserved conflict, gap-absent, or
gap-scattered-no-hub.

**Inputs**
- The question, as you'd naturally ask it. It translates your vocabulary to the
  vault's out loud (e.g. "losing track of things" → context rot / compaction).
- No flags. Asking "what are we missing on X" is also valid input — negative
  results are deliverables.

**Outputs:** the answer plus the evidence block (**Read / Confidence / Flags /
Gaps / Priors**). On a gap result it appends to
`.claude/reports/query-gaps.md` — the demand-side feed that `wiki-research`
consumes. It never writes to `wiki/`.

**Reading the output:** `Flags` is the point — staleness warnings, live
disagreements, and weak sources carried forward change how you act on everything
above them. `Priors` marks anything that came from the model rather than the
vault.

---

## wiki-find

**What it does:** turns a fuzzy description into **one open note** in Obsidian.
The navigational counterpart to `wiki-query`: query resolves a *question* and
returns evidence; find resolves a *description* and returns a file on screen.
Budget: ~3 tool calls, zero notes read in full.

**Inputs**
- A description of the note — its title, its subject, or what you remember it
  saying. A domain hint ("in ai engineering") narrows candidates nearly free.
- Nothing else. Needing a note's full text to identify it means the request was a
  query in disguise.

**Why it looks up names rather than searching:** ranked search scores term density
in body text, while ingest writes dated bridge paragraphs into *related* notes — so
rank reliably surfaces referrers instead of subjects, and gets worse as the vault
connects. The name index (`.claude/ideaverse-cli/cli.py index names`) matches
filenames and aliases instead, and prints
the full index when no term matches (the rescue path, not a failure: a note is
often recognised in a list when its title shares no words with the request).
Ranked `search` remains the step-3 fallback for requests with no lexical handle.

**Outputs:** one note open in a new pane, and a two-line report naming the note
opened and the runners-up. The runners-up line is the safety net — choosing one
note from several defensible ones is a decision you cannot see from Obsidian.

**When it doesn't resolve:** Obsidian closed (exit `7`) is reported plainly and the
skill stops rather than describing the note from memory; nothing plausible matching
opens nothing. It never writes, and never passes `--create` — a wrong guess must
fail loudly instead of quietly creating an orphan.

---

## wiki-connect

**What it does:** the connection pass — hunts for links and cross-domain bridges
that *should* exist between notes already in `wiki/`, and proposes them to
`.claude/reports/connection-proposals.md`. **Never applies a link.** The bar:
propose only where a note elsewhere would change how someone acts on this one —
topical similarity is ingestion's job, not this pass's.

**Inputs**
- Usually none: the `connection-due.sh` hook announces when a pass is due (10
  ingests since the last pass, or daily with at least 1 ingest — whichever first),
  and "run the connection pass" does the rest. The focus set defaults to notes
  ingested since the last pass.
- Optional scoping: name specific notes or a domain to focus on.
- **Your verdicts on past proposals**: edit each entry's `status:` to `accepted`
  or `rejected` in the report — a one-line rejection reason teaches future passes
  where the bar sits. Applying an accepted link is a manual edit (with
  `vault-check.sh` after), outside the skill.

**Outputs:** dated proposal entries with rationale and confidence, the dropped
candidates (documenting where the bar sat), and an updated cadence state file.
Zero proposals is a valid pass and is recorded as one.

---

## wiki-lint

**What it does:** runs the deterministic check scripts and relays their findings
verbatim — `vault-check.sh` (blocking invariants: dead links, MOC coverage, tag
registry, provenance), then `vault-lint.sh` (advisories: graph degree,
frontmatter, empty sections, stale index, provenance ledger, staleness sweep,
component registry), then `.claude/ideaverse-cli/cli.py index check --advisory`
(Obsidian's live resolver vs the
filesystem). Read-only; repairs are never applied.

**Inputs**
- None required — "lint the vault", "health check", "find orphans".
- Optional: a fast-aging threshold override, e.g. "lint with a 30-day staleness
  window" (`AGE_DAYS=30`).

**Outputs:** a report separating invariant failures (blocking — fix before the
next ingest) from advisories (report-only), with recommended actions listed but
never taken. Bad-source findings are flagged as retraction candidates rather than
edit suggestions. The index cross-check prints `SKIPPED` when Obsidian is closed,
and that line is reported as its own category rather than as a pass.

---

## wiki-eval

**What it does:** runs the versioned golden set (`.claude/evals/golden-set.json`)
against the live skills — query cases end-to-end, ingest cases resolve-phase-only
against fixtures — grades deterministically via `eval-grade.py`, and compares to
the previous run. This is the design's **redesign trigger**: ingest/query
re-architecture happens when two consecutive full runs carry unexplained
regressions, not on intuition.

**Inputs**
- Tier: **smoke** (4 cases, default — after skill edits, routine checks) or
  **full** (all 16 — after structural changes: MOC splits, folder moves, model
  changes). Say "run the full evals" to get full.
- Nothing else. Editing expectations happens in the golden set file itself, with
  a version bump.

**Outputs:** per-case grades and a run summary in
`.claude/reports/eval-results/<date>-<tier>/`, a history line in `history.md`,
and regression/recovery comparison. Gap-case register writes are graded from a
diff and then reverted — eval runs never pollute real demand data. `wiki/` is
verified untouched after every run.

---

## wiki-retract

**What it does:** propose → approve → apply removal of everything resting on a
discredited source. The Opus tracer agent (read-only) maps the full contamination
surface — derived notes, inbound links, MOC rows, bridges, claims that traveled
without links — and distinguishes claims that die with the source from claims
that survive via genuinely independent corroboration.

**Inputs**
- The target: a source (URL or archived original), a note, or specific claims.
  Scope matters by an order of magnitude — it will ask if "this source is bad"
  vs "this one claim is bad" is ambiguous.
- The reason, stated plainly (it goes in banners and the log).
- **Your approval decisions**: the proposal arrives with an "uncertain — needs a
  human call" section; every uncertain item must be resolved before anything
  depending on it is applied. Partial approval is normal — approve a subset,
  decline the rest.

**Outputs:** the saved proposal in `.claude/reports/retraction-proposals/`;
after approval, the ordered apply (annotate survivors → excise → MOC changes →
archive moves with RETRACTED banners), a ledger entry in
`.claude/reports/retractions.md`, and a vault-check + lint verification. Nothing
is ever deleted — archive only. Compiled research files retract at claim level;
their other sources stand.

---

## Supporting infrastructure (not skills, but where things live)

### Agents (`.claude/agents/`)

Spawned by their skills, not invoked directly. Newly created agent definitions
register at session start; the skills carry a general-purpose fallback for
same-session use.

| Agent | Spawned by | Role |
| --- | --- | --- |
| `research-searcher` | `wiki-research` | One angle of the search fan-out; hard-capped at 4 fetches |
| `connection-scout` | `wiki-connect` | Read-only link scout over a focus set |
| `retraction-tracer` | `wiki-retract` | Read-only contamination tracer (Opus) |

**`research-reviewer` was removed 2026-08-13** — `wiki-research` now queries the
vault before searching, which leaves the orchestrator holding context no subagent
had, so filtering the searchers' findings moved to where that context already is.

### Scripts (`.claude/scripts/`)

| Script | Role |
| --- | --- |
| `vault-check.sh` | Blocking invariants — the gate `wiki-ingest` must pass |
| `vault-lint.sh` | Advisories, always exit 0 |
| `component-drift.sh` | This file and the reference note vs what exists under `.claude/` |
| `eval-grade.py` | Deterministic grader for the golden set |
| `wiki-clip.sh` | Web clipper → `_raw`, one file per URL, with provenance dedupe |
| `pdf-extract.sh` | PDF → markdown for the `_raw` queue; files the binary in `_archived`. Exit 7 = no converter installed |
| `fetch-sources.sh` | Parallel batch fetcher for research searchers |
| `raw-watch.sh` | Hook: announces the `_raw` queue and escalates deferrals |
| `connection-due.sh` | Hook: announces when the connection pass is owed |
| `ingest-drain.sh` | Unattended one-file-per-run drain of `_raw` |
| `ingest-lock.sh` | The shared ingest mutex, drain and session alike |
| `run-drain.ps1` | Scheduled task's entry point; locates Git Bash, refuses WSL's |
| `register-drain-task.ps1` | Registers/removes the Windows task; owns the interval |
| `sync-public.sh` | Exports the vault *system* to the public distribution repo |

### The read layer (`.claude/ideaverse-cli/`)

One CLI (`python .claude/ideaverse-cli/cli.py`), two backends — the Local REST API
plugin's MCP server and the `obsidian` CLI binary — routed per command to whichever
is better at the job. This is the skills' read surface: ranked hybrid `search`,
JsonLogic `query`, targeted section `read`/`map`, `graph` (JSONL link graph),
`backlinks`, `mocs` (the token-efficient MOC read), and `index` (the name/alias
lookup and the resolver-vs-filesystem audit, absorbing the two retired index
scripts). Read-only plus the guarded `open`. It is one component here on purpose:
its internals police themselves (`.claude/ideaverse-cli/tests/run.py`
registry-vs-disk parity, README command table), and its operating contract for
skills is `ideaverse-cli.md` in references. Replaced the four 2026-08-12
scripts — obsidian_mcp.py, its test suite, and the two index scripts —
retired 2026-08-13.

### References (`.claude/references/`)

`ingestion-workflow.md` and `retrieval-workflow.md` (the two pipelines in detail),
`connection-pass.md` (the bar for a proposed link), `ideaverse-cli.md` (the vault
read layer's operating contract and exit-code table), `moc-structure.md` (the MOC
five-section shape, its enforced line budgets, and the bridge ledger — read before
editing any MOC), `publishing.md` (what leaves the private vault), and this file.

### Reports (`.claude/reports/`)

`query-gaps.md` (demand-side gap register with its `## Closed` section),
`connection-proposals.md`, `retractions.md`, `retraction-proposals/`,
`eval-results/`. All gitignored — they are working state, not vault content.

### Hooks (`.claude/settings.json`)

`raw-watch.sh` announces the `_raw` queue at session start and on each prompt;
`connection-due.sh` announces when the pass is owed; `component-drift.sh --hook`
announces when a component exists that neither registry names. All three are
announcements — every action still goes through you or a skill's own gate.

### Unattended drain (`.claude/ingest-drain-settings.json`)

A Windows scheduled task fires `run-drain.ps1` → `ingest-drain.sh` on an interval
(default 10 minutes), processing one file per tick through a headless session.
Unattended runs use their own restricted permission envelope: no network, no
subagents, no edits to `.claude/` or `templates/`. Files a headless run refuses —
sensitive content, unreadable formats, judgment calls — are deferred and escalated
to your next interactive session by `raw-watch.sh` rather than forced through.
