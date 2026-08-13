---
name: wiki-query
description: >-
  Answer a question from the CAG vault's `wiki/` notes, returning a grounded answer plus
  the evidence it stands on. Use whenever the user asks what the vault, wiki, notes, or
  "we" know, say, or decided about a topic, or what the vault is missing on it — and
  equally when they ask a substantive question in a domain the vault covers (AI
  engineering, agentic systems, context engineering, business planning, startups, legal
  entity form, liability, finance, tax). Prefer it to general knowledge there: the vault
  holds positions, recorded disagreements, and credibility warnings a from-memory answer
  will silently contradict.
  Do NOT use to process `_raw` or create notes (`wiki-ingest`), or to hunt for new links
  between notes (`wiki-connect`). Do NOT use when the user wants to *reach* a note
  rather than learn what it says — that is `wiki-find`. The verb decides:
  what/how/does/remind me are questions and belong here; find/open/where/show me/take me
  to are navigation and belong to `wiki-find`.
---

# Wiki Query

Answer a question **from the vault**, and show what the answer stands on.

The retrieval counterpart to `wiki-ingest`: ingest resolves incoming material against
what exists; query resolves a *question* against what exists.

Rationale, the rehearsal and eval evidence behind these rules, and known gaps live in
`.claude/references/retrieval-workflow.md`. Read it when a decision here is ambiguous
or the user asks *why* the workflow is shaped this way.

## What this skill is actually for

Measured against an unaided baseline, finding the right notes was **not** the problem —
the vault's MOCs, bridges, and Open Questions already do that work, which is what
just-in-time retrieval means by "organisation is context."

What does not happen reliably without deliberate effort is **honest reporting of what
the answer rests on**. So the discipline below matters more than the search procedure,
and the failure it prevents is specific: an answer that reads authoritative because
every sentence in it is true, resting on one weak source, or on fragments that were
never a position, or on your own priors wearing the vault's voice.

**Traverse before you answer, and never let the answer outrun the retrieval.**

## Invariants

1. **Never write to `wiki/`, `_raw`, or `_archived`.** Findings that imply a write are
   reported, not applied. This keeps the skill safe to run unattended. Writing to
   `.claude/reports/` is permitted and specified below.
2. **Never flatten a live disagreement.** Where the vault records a conflict, return the
   conflict. The vault preserves contradictions deliberately, and collapsing one to a
   single side destroys the most valuable thing it holds.
3. **Carry staleness and credibility forward.** Several notes carry explicit staleness
   warnings on model ids, token ceilings, and price thresholds. Serving those as current
   is how stale parameters reach a client deliverable.
4. **Never present assembled fragments as a vault position.** If several notes mention a
   topic and none develops it, that is a gap. Mentions are not coverage.
5. **Label the vault/priors boundary.** Model knowledge may bridge vocabulary and may
   supplement an answer — but it is marked, and it never sits unlabelled in a list
   otherwise sourced from notes. The user asked what *the vault* says.
6. **Negative results are valid output**, often more useful than a thin synthesis.
7. **Quote and attribute.** Prefer the vault's own words for load-bearing claims; your
   paraphrase carries your confidence, not the source's.
8. **Report raw hits and relevant hits as different numbers.** If a grep returns six
   matches and two survive your judgment, say so. Collapsing them into "zero matches"
   or "six hits" puts a claim you did not verify into the one block meant to be
   verifiable.

---

## Searching

Read the map, read the notes, follow the links, then verify. In practice:

**Search surface.** Prefer the vault CLI (`python .claude/ideaverse-cli/cli.py`,
contract in `.claude/references/ideaverse-cli.md`) over raw grep where the two
overlap: `search` returns ranked hits, `query --tag/--links-to` reads the graph's
own metadata, and `tags` lists the vault's controlled vocabulary with counts. On
**exit code 7** (Obsidian not running) every use below falls back to the grep
form as written — and the report's Flags line says `mcp-offline`. Either way,
nothing below about *discipline* changes: candidates still get read in full, the
ceiling still holds, and ranked results are still your judgment's input, not its
replacement.

**Start with the MOCs — they beat grep.** Cluster names and one-line hooks are the
vault's own vocabulary for its own contents, which is exactly what a question needs.
Read them in two steps rather than whole:

```bash
python .claude/ideaverse-cli/cli.py mocs "<domain>"     # routing, positions, bridges
python .claude/ideaverse-cli/cli.py read "wiki/<D>/<D> MOC.md" \
    --heading "<D> MOC" "Notes" "<Cluster>"             # the one cluster you picked
```

`mocs` returns **navigation, not content**: the focus domain's cluster routing,
its settled `## Positions`, its Open Questions, every bridge touching it, and one
routing line per other domain. Pick a cluster from the routing block, then read
just that cluster. Never read a MOC whole — that was the 135 KB habit this
contract replaced, and the cluster you want is about 2 KB of it.

Bridge output is capped and says how many it dropped; narrow with
`bridges --domain "<D>" --topic <term>` rather than raising the cap. On exit 7,
read the MOC files' `## Routing` and `## Positions` sections directly and
`grep <domain> wiki/Bridges.md` for the connections.

That second part is not a formality. A question that looks purely technical routinely
has its answer changed by the Legal MOC's client-data-access questions or the Finance
MOC's run-cost bridge. You rarely need another domain's inventory; you need its
connections — which is why bridges are a filtered ledger query rather than a read. (Bridges only exist where someone already found the connection — genuinely
novel cross-domain links are the connection pass's job, not this skill's.)

**State the vocabulary translation out loud.** Say how you mapped the question's words
onto the vault's. Doing it silently is how a confident wrong answer gets through: asked
how to stop an agent "losing track of things," a grep on those words returns one
plausible, wrong note, while the real answer lives under "context" and "compaction."
The `tags` command is the vault's vocabulary in one screen — consult it when the
mapping isn't obvious.

**Read candidate notes in full**, never from a hook or a grep excerpt — hooks exist to
help you decide whether to read.

**Follow `## Related` one hop.** It is hand-maintained and carries the vault's own
judgment about what bears on what. A large share of any good answer arrives here rather
than through search. Related is outbound-only, so also check the **inbound** hop —
`query --links-to "<note path>"` — for each note the answer leans on: a note whose
Related points *at* your evidence bears on it just as much, and reciprocity gaps are
real in this graph. (Fallback: grep the note's name and aliases across `wiki/`.)

**Verify last, rather than discover** — the question is "what did I miss?" Run both
the grep on the query's core terms and a ranked `search`; the ranked form catches
multi-word co-occurrence a single grep misses. Any file that comes back unread is
read now or consciously excluded.

**When testing whether the vault covers something, run a paired grep:** broad concept
terms (*does it discuss this?*) against narrow practice terms — method and procedure
names (*does it tell you how to do it?*). **The contrast between the two is the
finding.** A vault that discusses a topic across fourteen files but holds no method for
it looks identical to one that covers it properly under any single search.

**Write shell carefully.** Vault filenames contain spaces; unquoted `$(find ...)`
word-splits and fails *silently*, producing confident wrong answers rather than errors.
Quote every path, use `find -print0` with `while IFS= read -r -d ''`, and watch for
substring false positives — `LoRA` matches inside "exp**lora**tion." (The MCP CLI
sidesteps the quoting hazards entirely — one more reason it is the preferred surface.)

### When to stop

Stop when a verification grep on the query's core terms returns no file you have not
either read or consciously excluded.

**Ceiling: 8 notes.** This is a stop, not a disclosure — on reaching it, answer with what
you have and name what you left unread. Reading past it and then mentioning that you did
is not compliance; it defeats the point, which is that an answer assembled from
everything is no longer traceable to anything. If eight notes genuinely cannot carry the
question, that is itself worth reporting.

---

## Result types

Match the shape of the answer to what the vault actually holds. Queries often produce
more than one type at once — a synthesis on the technical half and a gap on the
commercial half is a normal, useful result. Report each part as what it is.

| Type | When | Shape |
| --- | --- | --- |
| **1. Synthesis** | The vault holds a position | State it, cite the notes, quote the load-bearing lines |
| **2. Preserved conflict** | The vault records a disagreement | **Both** sides, each source's commercial bias, and the question that decides between them. Never collapse to one side, even when one is better sourced |
| **3a. Gap — absent** | Nothing in the vault | Say so plainly; suggest what would fill it |
| **3b. Gap — scattered, no hub** | Several notes touch it, none owns it | Name the fragments, name the missing centre |

Type 2 exists because the vault deliberately keeps contradictions with attribution, and
several MOCs carry explicit "do not treat as settled" warnings. Where you find one, it
governs — return the conflict even if one side looks obviously stronger. The strongest
move available is finding where the two sides *agree despite themselves*; that is worth
more than either headline.

Type 3b is the one most likely to be misreported as type 1. The test: **does any note
develop this, or do several merely mention it?**

---

## Report format

```
**Answer** — shaped by result type.

**Read:** <notes, in traversal order>
**Confidence:** <N notes> · strongest source: <name> (<credibility in a few words>)
**Flags:** <staleness · live disagreement · weak source · partial retrieval · mcp-offline · none>
**Gaps:** <implied but missing — or none>
**Priors:** <anything not from the vault, marked — or none>
```

`Confidence` and `Flags` are the point of the exercise, not decoration. "Five notes,
strongest source is a self-flagged secondary with stale parameters" costs one line and
changes how the user acts on everything above it. Be specific about *which* source is
weak and *what* about it — a credibility rating with no consequence attached is noise.

---

## Gap register

On a **type 3** result, append to `.claude/reports/query-gaps.md` (create if absent).
Types 1 and 2 write nothing — a query that finds its answer should be silent.

**Exception — queries invoked by another skill write nothing at all.** `wiki-research`
runs this skill as its first step to learn what the vault already holds. That is not
a user asking a question, and recording it would have research manufacturing the
demand signal it then closes. The register counts *demand*, and it has already been
reset once because non-demand entries polluted it. When you are invoked by another
skill rather than by a user, use the report and skip this section entirely.

A query gap differs from an Open Question in a way that makes it worth storing. Open
Questions are **supply-side**: authored during ingest, from the source's perspective. A
query gap is **demand-side**: someone asked, and the vault could not answer. The vault
holds ~95 of the first and none of the second, and this register is what lets what you
*ask* shape what gets *captured* next.

**Deduplicate and count** — if the gap is already registered, add the date and increment
hits rather than appending a second entry. Frequency is the whole point.

Entries under `## Closed` do **not** count as registered: a closed gap that gets asked
again re-registers as a fresh entry (note the prior closure and its `_raw` file in the
new entry). Recurrence after closure is the signal that the research or its ingestion
didn't hold — do not silently increment the closed line.

```markdown
### <Gap, as a topic>
- **Hits:** <N> — <dates>
- **Asked as:** "<most recent query, verbatim>"
- **Scattered across:** <notes that touch it, and what each contributes>
- **Already named in:** <existing Open Question that anticipates it, or "not named">
- **Named source, unread:** <source the vault cites but never ingested, if any>
```

`Already named in` does real work: a gap the vault *predicted* and a user *hit* is the
highest-value ingest target available, and neither signal produces that alone.

Auto-append is fine here, unlike the connection pass's propose-never-apply rule. That
pass edits *notes*, where a wrong link degrades the graph invisibly and passes every
structural check. A wrong line in a report file costs nothing and gets fixed on sight.

---

## When the vault is not the answer

If the vault holds little or nothing and you can answer from general knowledge, do — but
report the gap first, then answer separately under **Priors**. The user asked what the
vault says. Blending the two is how a from-memory answer gets cited back later as
something the vault holds.
