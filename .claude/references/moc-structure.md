# MOC structure and the bridge ledger

MOCs exist **for agents**. Human readability is not a goal. Optimise for bounded
retrieval: never read a MOC whole, never write an unbounded line.

`vault-check.sh` blocks on everything marked **enforced**.

## Reading a MOC — two steps, never the whole file

```bash
python .claude/ideaverse-cli/cli.py mocs "<Domain>"        # routing + positions + bridges
python .claude/ideaverse-cli/cli.py read "wiki/<D>/<D> MOC.md" \
    --heading "<D> MOC" "Notes" "<Cluster>"                # the one cluster you picked
```

Heading paths start at the H1, one argument per level. Exit 7 → read the
`## Routing` and `## Positions` sections off disk and `grep <Domain> wiki/Bridges.md`.

## The five sections — enforced, in this order

| Section | Holds | Line budget |
| --- | --- | --- |
| `## Routing` | one line per cluster: name, what belongs, vocabulary hints | 180 B |
| `## Notes` | `### <Cluster>` subheadings, one `- [[Note]] — hook` line each | hook 130 B |
| `## Positions` | domain judgment no single note owns; reading rules, settled calls | 210 B |
| `## Open Questions` | the domain's live agenda | — |
| `## Related` | sibling MOCs, the bridge ledger, the tag registry | — |

Budgets measure the **authored part** — the hook after the wikilink, not the
whole line — so a long note name never eats the claim's room.

Extra bounded sections are allowed (`## Scope` for domain boundaries). Anything
growing one entry per note is not.

## Writing rules

- **Hook says what a note is *for*, not what it argues.** The argument is in the note.
- **Cluster over ~25 notes → split the cluster**, and add the new one to `## Routing`.
  Never split the MOC into more files: 44 inbound links point at these filenames.
- **A `## Positions` line is judgment, not a summary.** If one note owns it, it
  belongs in that note.
- **Reasoning never lives in a MOC.** Indexes carry pointers.

## Bridge ledger — `wiki/Bridges.md`

Every cross-domain connection, one line, retrieved filtered and **never read whole**.

```
- YYYY-MM-DD | Domain A <-> Domain B | [[Note A]] <-> [[Note B]] | claim
```

Enforced: four ` | ` fields, leading ISO date, **exactly two wikilinks**, claim ≤140 B.

```bash
cli.py bridges --domain "Legal" --topic "client data"   # filtered retrieval
cli.py bridges --note "<Note>"                          # check before proposing
```

- **Recorded once**, from whichever side found it — check both notes before adding.
- **Three-way connection → one line per pair.**
- **The claim earns the line:** what changes because of the link. "Related to" is
  not a bridge — the bar is that a note elsewhere would change how someone acts here.
- **Intra-domain connection is not a bridge** — it is a `## Positions` line.
- Header prose in the ledger avoids `- ` bullets; parser and checker treat a
  leading `- ` outside a code fence as an entry.
- No backend: it parses locally, works with Obsidian closed, and `grep <Domain>
  wiki/Bridges.md` is the documented fallback.

## Why the budgets exist

MOC size fitted **23.5·n²** bytes across the vault's whole history. Entry *count*
grew linearly; entry *length* grew too, because each writer contextualised against
everything they knew — pooled entry length more than doubled in three days. Capping
the entry is what makes growth linear. Full derivation: the vault notes
`Index Entry Inflation` and `Agent-Optimized MOC Design`.

(Names above are deliberately unbracketed: this file ships in the public export,
where a wikilink into a private note is a dead link. `sync-public.sh` refuses on
them — it caught this file on its first write.)

An unbounded MOC section will re-create the problem within weeks. If a budget feels
tight, the content belongs in a note.
