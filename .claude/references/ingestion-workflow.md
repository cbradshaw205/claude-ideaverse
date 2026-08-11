# Raw Ingestion Workflow

Reference specification for ingesting files from `_raw` into `wiki`. Derived from the session of 2026-08-10. Source material for a future skill — this document describes the procedure, not the vault invariants (those live in `CLAUDE.md`).

**Core principle: resolve before you write.** Every expensive mistake in ingestion comes from creating a note before knowing what already exists.

---

## Phase 0 — Preconditions

Verify once per session, not per file.

| Requirement | Why |
| --- | --- |
| Domain MOCs exist for every `wiki/` folder | The resolve step depends on them; without one, resolution silently degrades to guessing |
| `wiki/tags.md` exists | Tag choices are otherwise invented per-note and drift |
| `.claude/scripts/vault-check.sh` exists | Verification must be executable, not remembered |
| `templates/templates.md` read | Template choice is a real decision, not a default |

---

## Phase 1 — Select and triage

**1. List `_raw`, select exactly one file.**

**2. Triage before reading in full.** Classify and route:

| Signal | Route |
| --- | --- |
| Markdown/text, moderate size | Normal path |
| PDF, image | Normal path (Read handles both; PDFs >10 pages need `pages`) |
| `.docx`, `.xlsx`, other binary | Convert first — do not guess at content |
| Very large (beyond one Read) | Chunk, and extract topics across chunks *before* writing any note |
| Structured data (CSV of records) | Not note material — ask |
| Contains client names, contract terms, credentials | **Stop and ask** before fanning into the wiki |
| Source URL already present in existing frontmatter | Possible re-ingest — check before extracting |
| No extractable topics (receipt, logistics, bare URL) | Archive without notes — **say so explicitly**, do not silently drop |

*Consideration:* triage is cheap and prevents the two worst outcomes — publishing sensitive material into a shared knowledge base, and producing confident notes from a file that was never fully read.

---

## Phase 2 — Read and extract

**3. Read the file completely.** Never extract from a partial read.

**4. Extract candidate topics.** A candidate is a concept the file actually teaches, not a section heading. Look specifically for cross-cutting axes the source implies but does not name — these are usually the highest-value notes and are invisible to a heading-by-heading pass.

*Worked example:* a six-row legal entity comparison table yielded four notes — the table itself plus liability, tax treatment, and fundraising capacity. Those three axes appear in every row but are named nowhere in the source.

---

## Phase 3 — Resolve

**Do not write anything during this phase.**

**5. Read the domain MOCs.** O(1) per domain. This is the primary lookup and the reason MOCs exist. Full-vault frontmatter inventory is O(vault) and does not scale past a few hundred notes.

Read the *topically relevant* MOCs in full. Then read the **`## Domain notes` section of every other MOC** — cheap, and it is the only defense against the blind spot below.

> **Measured failure (2026-08-10):** reading only topically-relevant MOCs produced two disconnected islands. Business Planning, Legal, and Finance accumulated 20 cross-domain links; AI Engineering had **zero** in either direction, despite the vault belonging to a company whose business *is* AI engineering. The efficiency optimization that made resolve scale is precisely what removed cross-domain discovery. The replaced full-inventory approach at least surfaced every title on every pass.

**5b. Ask explicitly: does this topic bear on any other domain?** Topical similarity is the wrong test — the valuable links are the non-obvious ones. Record a link when a note in another domain would change how a reader acts on this one.

**6. Targeted search per candidate.** Grep the candidate term *and plausible synonyms* across `wiki/`. Catches concepts mentioned inside notes that have no file yet — a term appearing in three notes with no home is a signal to create it, not evidence of a duplicate.

**7. Classify each candidate:**

| Situation | Action |
| --- | --- |
| Same concept, same scope | Enrich the existing note. Do not create. Report it as an edit |
| Same concept, narrower slice | New child note, linked both directions |
| Different concept, adjacent | New note, link only, no content merge |
| New source contradicts an existing note | Keep both claims with attribution. Raise in Open Questions. **Never silently overwrite** |

*Consideration on the last row:* an existing note is evidence of what a prior source claimed. Overwriting destroys the disagreement, which is usually the most valuable thing in the vault.

**8. Apply the fragmentation test.** A candidate becomes a note only if **both** hold:
- It will accumulate material from future sources, **and**
- It would plausibly be linked from an unrelated note

Otherwise it is a section inside an existing or new note.

*Consideration:* this test exists to counteract a measured bias toward fan-out. Without it the graph fills with notes too thin to be worth traversing.

---

## Phase 4 — Write

**9. Choose the template.**
- The note that owns the source (URL, credibility assessment) → **research template**
- Concepts derived from it → **general template** with a `source:` pointer back

*Consideration:* concentrating source metadata in one hub means a later credibility revision touches one file, not seven.

**10. Choose the domain folder.** Must match the note's domain tag. Folder and domain tag are the same decision.

**11. Write frontmatter.**

| Field | Consideration |
| --- | --- |
| `aliases` | **Dedupe infrastructure, not decoration.** Every alias is a future resolve hit. Include abbreviations, the original raw filename, and alternate phrasings |
| `tags` | From `wiki/tags.md` only. Exactly one domain tag |
| `derived-from` | Wikilink to the archived raw file |
| `credibility` | On source-owning notes. Record undated, unattributed, or general-audience sources as such |
| `jurisdiction` | Where legal/tax/regulatory scope applies |

**12. Write the body** using the template's sections. Open Questions should be CAG-specific and decision-oriented, not generic prompts.

**13. Add outbound links.**

---

## Phase 5 — Integrate

The most-skipped phase. Skipping it produces orphans that pass every automated check.

**14. Edit existing notes' `## Related` sections.** Obsidian generates backlinks automatically, but `## Related` is hand-maintained. Editing already-committed notes is normal ingestion work, not an exception.

**15. Update the domain MOC(s)** with the new notes and a one-line hook each.

**16. Update `wiki/tags.md`** only if a new tag was genuinely justified — applies to three or more notes and no existing tag covers it.

---

## Phase 6 — Provenance and archive

**17. Append an ingestion manifest** to the raw file listing every note derived from it.

**18. Move the raw file to `_archived`.**

*Consideration:* provenance must resolve in both directions. `derived-from` answers "where did this note come from"; the manifest answers "what did this file become". Neither alone survives a question asked from the other end.

---

## Phase 7 — Verify and report

**19. Run `bash .claude/scripts/vault-check.sh`.** Checks wikilink integrity, MOC coverage, tag registry compliance, and provenance completeness.

*Consideration:* these checks are scripted rather than ad-hoc because ad-hoc shell checks failed **three times in one session** on the same bug — unquoted `$(find ...)` word-splitting on filenames containing spaces. It fails *silently*, producing confident wrong answers rather than errors. That is exactly the failure mode that lets a real duplicate through.

**20. Report** what was created, what existing notes were **edited**, judgment calls made, and anything flagged for the user.

**21. Stop for confirmation** before the next file.

*Consideration:* the stop exists so extraction quality can be corrected early. It is the only calibration point in the workflow, and it does not scale — see Known Gaps.

---

## Known gaps

Documented deliberately. Defined-but-untested is close to undefined.

| Gap | Impact |
| --- | --- |
| Verification is structural, not semantic | All checks green proves links resolve. It proves nothing about whether a summary is accurate or a topic split was sound |
| Resolve is lexical | Grep and MOC hooks cannot match a concept phrased differently from any recorded alias |
| Relevance-gated MOC reads cause domain islands | **Measured, not theoretical.** See Phase 3 step 5. Mitigated by 5/5b, not solved — the judgment of "relevant" is still the model's |
| Fragmentation test has no external check | "Will it accumulate?" is a prediction that can always be answered yes |
| No batch mode | One-file-then-confirm is unworkable at 200 files |
| Not idempotent | The archive move is the only completion marker. A crash mid-run leaves partial notes and re-running duplicates them |
| `derived-from` is single-valued | Cannot express a note later enriched from a second source. Should become a list |
| Untested branches | Contradiction handling, archive-without-notes, sensitive content, chunking, format conversion — all specified, none exercised |
| Append-only | Nothing revisits an existing note when better information arrives |
