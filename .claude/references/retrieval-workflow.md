# Retrieval Workflow — Reasoning and Evidence

Reference document for the `wiki-query` skill. Records *why* the workflow is shaped the
way it is, the rehearsal evidence behind each rule, and what remains untested.

Companion documents: [ingestion-workflow.md](./ingestion-workflow.md),
[connection-pass.md](./connection-pass.md).

---

## Why this is a separate skill

Three workflows now consume the same vault, and they are genuinely different operations:

| | Trigger | Input | Fails by |
| --- | --- | --- | --- |
| **wiki-ingest** | A new file in `_raw` | One document | Duplicating an existing note |
| **connection pass** | Time or note-count delta | The whole vault | Manufacturing plausible links |
| **wiki-query** | A question | A question | **Answering beyond what was retrieved** |

Ingest's Phase 3 (*Resolve*) is already a retrieval operation, implemented inline and not
reusable. Connection pass Phases 2–4 are a third. Query is the first one where retrieval
is the *product* rather than a step, which is why it is worth specifying separately —
and eventually why the primitive may be worth factoring out so all three call it.

---

## The governing constraint

> **Traverse before you answer.**

Three rehearsal queries were run against the vault on 2026-08-11, each chosen to stress a
different failure. All three failed — or nearly failed — in the same direction: **a
fluent answer outrunning the actual retrieval.**

That is a different failure from ingestion's. Ingest fails by creating a duplicate, which
is discoverable later. Query fails by producing an answer that is *individually accurate
in every sentence* and wrong as a whole, which is discoverable by nobody.

Structural verification cannot catch it. `vault-check.sh` proves links resolve; it says
nothing about whether an answer was grounded.

---

## Rehearsal evidence

### Contamination caveat

Six relevant notes were already in context when the rehearsal began. **Grep results and
file counts are hard evidence; tier-ordering conclusions are partly reconstruction.** The
finding that reordered the ladder (F3) is the one most affected. A cold re-run is listed
in Known Gaps and has not been done.

### Query 1 — "How do I stop an agent from losing track of things over a long session?"

Chosen to attack the gap `ingestion-workflow.md` already records as measured: *"resolve
is lexical — grep and MOC hooks cannot match a concept phrased differently from any
recorded alias."* Zero of the question's vocabulary matches the vault's vocabulary for
the answer.

| Probe | Result |
| --- | --- |
| `los(e\|ing) track\|forget\|forgetting` | **1 hit** — `Agent Graph Components`, state drift |
| `long session\|long-running\|across sessions` | 5 hits, mostly noise; correct note hit via a table cell |
| `memory\|remember` | 8 files — 22% of the vault, unrankable |

**F1 — Grep did not fail, it produced a confident decoy.** The single hit for the
question's own words was a verbatim phrase match on a plausible, wrong note. A grep-first
agent stops there. The lexical failure mode is not "no results," it is "one good-looking
wrong result."

**F2 — The load-bearing step was a vocabulary translation no tier provides.** "Losing
track over a long session" → "context / memory" is what unlocks the vault, and it came
from model priors, not from vault structure. The third probe only worked because the
translation had already happened silently. **The gap is the bridge, it lives outside the
vault, and it is invisible because the model supplies it without reporting it.**

**F3 — Tier 0 beat grep outright; the ladder order was wrong.** The AI Engineering MOC's
`## Context` cluster heading plus the hook *"Compaction, structured note-taking,
sub-agent architectures, and which to use when"* is a direct hit on "long session." MOC
**cluster headings** did retrieval work no note's frontmatter does. Grep was demoted from
discovery to audit.

**F4 — Aliases are optimised for the wrong direction.** `Long-Horizon Context
Techniques` carries: Compaction, Structured Note-Taking, Agentic Memory, Sub-Agent
Architectures, Sliding Window, Hierarchical Memory, Context Management Strategies. Every
one is an **expert term** — a synonym for the *answer*, not the *question*. Correct for
ingest-resolve, which matches incoming source vocabulary (also expert). Useless for a
user's naive question. One field, two incompatible jobs.

**F5 — Link traversal found what search could not.** Two of the four notes in the answer
were unreachable by search; they arrived through `## Related`.

**F6 — No stopping signal.** Stopped at four notes because it felt sufficient. Nothing
indicated whether a fifth would have changed the answer.

### Query 2 — "Should I build a curated context layer for a client, or let the agent search?"

The **disagreement probe**. The vault deliberately holds an unresolved conflict here
(`Governance as AI Context Supply` vs `Just-in-Time Context Retrieval`), so a retrieval
that flattens it fails invisibly.

**F7 — The anti-flattening mechanism lives in MOC `## Positions`.** The AI Engineering
MOC carries an explicit line naming the disagreement, the reconciliation, and the
deciding question. (It sat in `## Domain notes` until the 2026-08-13 MOC redesign
moved domain judgment into `## Positions`; the mechanism is unchanged.) **Tier 0
delivered the warning label before a single note was read.** Both underlying notes
cross-reference each other, but only the MOC frames the conflict as unsettled up front.

**F8 — Reading non-topical MOCs paid, and gating would have suppressed it.** The Legal
MOC's open question (*"liability surface — client data access"*) and the Finance MOC's
bridge (*"who bears run cost?"*) both materially changed the answer to a question that
looked purely technical. This is `ingestion-workflow.md`'s measured domain-islands gap,
confirmed on the retrieval side.

Checked rather than asserted: everything Legal and Finance contributed came from
**bridges and open questions**, not index tables. `Personal Liability Protection` was
reachable via the AI Engineering MOC's own bridge. This is what justifies the two-tier
read — Tier B keeps the payload and drops the inventory.

**F9 — The lexical gap is query-dependent, not vault-dependent.** Q1's naive phrasing
produced a decoy; Q2's near-verbatim vault vocabulary made grep land perfectly. The gap
is a function of **how expert the asker's phrasing is**, which is why the vocabulary
bridge is folded into the map read rather than run as an unconditional step.

**F10 — Grep-as-audit earned its place immediately.** The verification pass surfaced
`Agentic Complexity Ladder` — *"simple lookup or retrieval → a direct API call or RAG"* —
a **third option the question's framing excluded** and that no earlier phase produced.

**F11 — "Preserved conflict" is a distinct result type.** Q1 wanted a synthesis; Q2's
correct answer is "the vault deliberately does not answer this — here are both positions,
both sources' commercial bias, and the question that decides it." The skill must be able
to return an unresolved disagreement without forcing it into the shape of an answer, and
must carry `credibility` forward: that both sources sell what they recommend *is* the
finding.

### Query 3 — "What does the vault say about evaluating agent output quality?"

The **negative-result probe**.

**F12 — Negative results have a shape, and it is not "nothing."** Five notes touch
evaluation — principle 7 in `Context Engineering`, TDD and metrics in `Agent Failure
Recovery`, the VERIFY step in `Loop Engineering`, the reviewer-node row in `Graph vs
Loop`, supervisor-executor and confidence-routing in `Multi-Agent Orchestration` — and
none owns it. Scattered concept, no hub. This is connection-pass's *"connection implied
but no note exists"* category, reached independently from the retrieval side; the two
workflows share an output type.

**F13 — The paired grep is what proved the gap.**

| Grep | Result |
| --- | --- |
| Concept: `verifier\|evaluat\|assert\|benchmark\|judge\|scor(e\|ing)\|accuracy` | **36 hits / 14 files** — looks well covered |
| Practice: `output quality\|quality control\|golden\|regression\|ground truth\|hallucinat` | **1 hit**, an incidental table cell |

**Neither grep alone shows the gap.** The broad one suggests rich coverage; the narrow one
alone suggests nothing exists. The contrast is the finding. The vault can say *that* you
should verify and *where* verification sits architecturally; it cannot say how to write a
verifier.

**F14 — Open Questions are a machine-readable gap registry.** ~95 across 33 files, and
two named this exact gap: `Loop Engineering`'s *"the verifier-writing mechanics are still
missing"* — citing an unread source titled *"Stop Writing Prompts, Start Writing
Verifiers"* — and the AI Engineering MOC's *"the production cluster is built almost
entirely on one secondary source whose production patterns are pseudocode, not field
reports."* On gap-shaped queries these are the primary answer source.

**F15 — The dangerous failure, which no tier fixes.** The five fragments could be
assembled into a fluent answer that reads like a vault position. Unlike Q1's decoy there
is no wrong fact to catch it on. **Nothing in a search ladder distinguishes "the vault
covers this" from "I assembled something plausible from fragments."** The remedy is not
another phase but a **report-level requirement**: source count and strongest-source
quality on every answer. F6's stopping problem resurfaces here as a confidence problem,
and this is where it is actually solved.

---

## Design decisions

### Read-only, precisely scoped

`wiki-query` never writes to `wiki/`, `_raw`, or `_archived`. It may write to
`.claude/reports/`.

`_raw` is excluded specifically because the ingestion skill would consume the query's own
output — the same trap connection-pass avoids. `wiki/` is excluded because a read
operation that edits the graph cannot be run unattended safely, and because the 20%
candidate hit rate measured during the connection pass is a standing warning about
plausible-but-wrong writes.

### The gap register is a demand signal

`.claude/reports/query-gaps.md`. Type 3 results append; types 1 and 2 write nothing,
because a query that finds its answer should be silent.

Open Questions are **supply-side** — authored during ingest from the source's
perspective, "what CAG should decide." A query gap is **demand-side** — someone asked
and the vault could not answer. The vault has ~95 of the first and none of the second.

The register deduplicates and counts because **frequency is the new information**: a gap
asked three times is a different priority from one asked once, and an append-only log
throws that away. The `Already named in` field matters most — a gap the vault *predicted*
and a user *hit* is the highest-value ingest target available, and neither signal
produces that alone.

Auto-append is acceptable here, unlike connection-pass's propose-never-apply, because
that pass edits notes where a wrong link degrades the graph invisibly and passes every
structural check. A wrong line in a report file costs nothing.

This makes `wiki-query` a feeder for `wiki-ingest`. The system previously had no
mechanism by which what you *ask* influenced what you *capture*.

### Why not a generated index

Pre-computing a concept-to-note index was considered and rejected. MOCs are
hand-maintained by ingest as a side effect of every write, so they cannot drift; a
generated index would. `Just-in-Time Context Retrieval` is explicit that agentic search
"sidesteps stale indexing," and the two-tier map read captures the cost saving without
buying the staleness problem.

### How the three skills divide the MOCs

Each reads the same files differently, and each division is justified by its job:

| Skill | Reads | Because |
| --- | --- | --- |
| **wiki-ingest** | Focus routing + topical clusters + every domain's routing | Placement needs to know what exists everywhere |
| **wiki-query** | Focus routing + one cluster + **filtered bridges** + Open Questions | A question needs connections, not inventories |
| **connection pass** | `## Routing` + `## Positions` of all + the whole ledger, **no gating** | Its whole job is finding what the other filters missed |

The residual risk of query's Tier B: **bridges only exist where someone already found the
connection.** A genuinely novel cross-domain relevance that no bridge records will be
missed. That is precisely the connection pass's job, so the system covers it — just not
in this skill.

---

## Known gaps

Documented deliberately. Defined-but-untested is close to undefined.

| Gap | Impact |
| --- | --- |
| **Ladder validated on 3 queries, one contaminated** | F3 reordered the ladder and is the finding most affected by prior context. A cold re-run has not been done |
| **The vocabulary bridge relies on model priors** | No vault structure supplies it (F2). It will fail silently in domains the model knows less well than AI engineering — likely Legal and Finance before AI Engineering |
| **Aliases serve ingest, not query** | F4. Whether a question-side alias layer earns its maintenance cost is undecided |
| **Stopping rule is untested** | Proposed from F6, never exercised. The 8-note ceiling is a guess |
| **Two-tier map read will eventually not scale** | Cheap at 5 MOCs. Bridges grow with cross-domain density rather than note count, which is the better curve, but no threshold is defined for when Tier B itself becomes expensive |
| **No cross-domain query tested** | The probe that would stress whether MOC bridges fire under load rather than by luck was designed and not run |
| **Confidence reporting is unvalidated** | F15's remedy is a reporting requirement with no check that it is honest. A model can write "5 notes, strong sources" as easily as the truth |
| **Gap register dedupe is manual judgment** | "Is this the same gap?" is the same prediction problem as ingest's fragmentation test, with the same bias toward answering yes |
| **Result-type misclassification is unmeasured** | Type 3b reported as type 1 is the expected error (F15) and nothing detects it |
