# ideaverse-cli — vault read layer for skills

`python .claude/ideaverse-cli/cli.py <command>` (run from the vault root) reads the
vault through two backends — the Local REST API plugin's MCP server and the `obsidian`
CLI binary — routed per command to whichever is better at the job. Skills never pick a
backend; the routing and its failure handling live inside the tool. Successor to
`.claude/scripts/obsidian_mcp.py` (retired 2026-08-13).

Read-only by design: writes stay on the direct file-edit path so vault invariants and
hooks remain in force. `open` is the sole exception — it drives the Obsidian *UI*, not
the vault's contents, and refuses paths that don't already exist.

Architecture, backend hazards, env vars, and tests: `.claude/ideaverse-cli/README.md`.
This document is the operating contract skills rely on.

## Why skills should prefer it

- **Ranked full-text search** instead of unranked grep hits — hybrid: the Obsidian
  CLI's ranking (measurably better) with the REST engine's snippets, two calls total.
- **Metadata queries** (tags, frontmatter, folder, links) without parsing YAML by hand.
- **Targeted section reads**: `map` a note, then `read --heading ...` just the section
  you need — the context saver that matters once the vault is large.
- **Backlink/link traversal** (`backlinks`, `query --links-to`) without scanning every file.
- **`mocs`**: one MOC in full plus the cross-domain bridges and Open Questions of the
  rest — the token-efficient replacement for reading every MOC whole.

## Availability check and fallback

The read layer only exists while Obsidian is running. The exit codes are a stable
contract (unchanged from the predecessor):

| exit | meaning | skill response |
|---|---|---|
| 0 | success | use the output |
| 1 | tool error (missing file, bad query) | fix the call, don't fall back |
| 2 | usage error | fix the call |
| 3 | auth failure | report; check plugin settings / `$OBSIDIAN_API_KEY` |
| 7 | server unreachable | **fall back to `grep -r` + Read** |

Pattern: try the call; on exit 7 use the grep-based approach the skill already
documents. Never treat exit 7 as "no results". Backend degradations short of exit 7
(binary missing, plugin off while the app is up) announce themselves on stderr and
still exit 0 — trust the exit code, read stderr for why output is thinner than usual.

**Exit-3 collision:** `ingest-lock.sh` also exits 3, meaning "lock held". Same number,
unrelated meaning — branch on which tool you just ran, never on a bare code.

## Commands

```
status                                    # reachability + auth; reports CLI-binary availability
search "QUERY" [--limit N] [--files-only] [--context N]
query  ['JSONLOGIC'] [--tag T] [--folder F] [--frontmatter K[=V]] [--links-to PATH]
                                          # flags AND together; repeatable
map    "PATH"                             # heading tree, blocks, frontmatter keys, version
read   "PATH" [--heading LEVEL1 LEVEL2 .. | --block ID | --key FRONTMATTER_KEY]
ls     [DIR]                              # directory listing; dirs end with /
graph  [--prefix PATH]                    # whole-vault link graph, JSONL one note/line:
                                          #   path, links, backlinks, aliases, derivedFrom, tags
                                          #   (resolver-accurate: includes alias-mediated links;
                                          #    Grep-sliceable — used by wiki-retract's tracer)
backlinks "PATH" [--counts]               # notes linking to a note, resolver-accurate
tags   [--limit N]                        # all tags with usage counts
active                                    # file currently open in Obsidian
open   "PATH" [--new-leaf] [--create]     # open an existing note in the Obsidian UI
mocs   [FOCUS | --all] [--bridges-only] [--no-questions]
                                          # focus MOC whole + bridges/Open Questions of the rest
index  names [TERM ...] [--prefix DIR]    # path :: alias | alias lookup (wiki-find)
index  check [--advisory]                 # resolver-vs-filesystem audit (wiki-lint)
```

Global flags: `--json` (full-fidelity output), `--host`, `--port`, `--timeout`,
`--insecure`. Config: `$OBSIDIAN_API_KEY` / `$OBSIDIAN_HOST` / `$OBSIDIAN_PORT`
override the plugin's `data.json`; `$OBSIDIAN_VAULT` re-pins the CLI binary after a
vault rename.

## The scalable-read pattern

```bash
# 1. Find candidate notes (ranked, cheap)
python .claude/ideaverse-cli/cli.py search "liability exposure" --files-only --limit 5

# 2. Map a candidate instead of reading it whole
python .claude/ideaverse-cli/cli.py map "wiki/Legal/Personal Liability Protection.md"

# 3. Read only the section that matters (heading path = one arg per level)
python .claude/ideaverse-cli/cli.py read "wiki/Legal/Personal Liability Protection.md" \
    --heading "Personal Liability Protection" "Details" "Relevance to CAG"
```

Metadata examples:

```bash
# Notes tagged X under a folder (AND)
python .claude/ideaverse-cli/cli.py query --tag verification --folder "wiki/AI Engineering"

# Notes whose frontmatter has a source property
python .claude/ideaverse-cli/cli.py query --frontmatter source

# Backlinks: every note linking to a given note
python .claude/ideaverse-cli/cli.py backlinks "wiki/AI Engineering/Context Engineering.md"

# Raw JsonLogic when the shorthands aren't enough (regexp/glob operators supported)
python .claude/ideaverse-cli/cli.py query '{"regexp": [".*MOC.*", {"var": "path"}]}'
```

## Gotchas

- **Tag matching is exact, not hierarchical**: `query --tag year` does NOT match notes
  tagged `year/2026` (0 hits vs 65). Query the full nested tag. (`tags` output counts
  parents separately — don't let that mislead you.)
- **JsonLogic `glob` `*` crosses `/`**: `wiki/*` matches the whole subtree, not one
  level. The `--folder` shorthand uses an anchored prefix and is unaffected.
- **Freshness is immediate**: externally created/edited/deleted files are visible to
  read, search, and the map version token in under a second — write-then-query is safe.
- **Empty folders are invisible**: a directory whose only contents are dotfiles
  (e.g. `.gitkeep`) does not appear in `ls`.
- **`open` creates on miss — underneath**: the raw `open_file` tool (and `POST
  /open/{filename}`) answers 200 whether the note existed or not, silently spawning an
  empty file for a typo'd path. The CLI checks existence first and exits 1 instead;
  `--create` opts back into the raw behaviour. Never bypass the CLI for this call —
  a stray note is unlinked from any MOC and only surfaces later as a `vault-check.sh`
  failure. `--new-leaf` opens a new pane instead of replacing the user's current one.
- **A search hit with no snippets is honest output, not an error**: the CLI binary's
  ranking sometimes surfaces a note the REST term-AND search didn't match; it renders
  as a bare path line.
- **`index names` prints the FULL index on no match — deliberately**: a note is often
  recognised in a list when its title shares no words with the request. stderr says
  which mode ran.
- **A MOC reporting `(no cross-domain bridges section)` is data, not an error** — some
  MOCs predate the bridges convention.

- Heading targets are a **path**, one argument per level, from the top-level heading
  down. A single top-level heading is still a one-element path.
- Duplicate sibling headings/block ids carry invisible marker suffixes. The compact
  `map` output annotates them; copy the exact key from `map --json` — never retype it.
- `query` returns paths whose expression is truthy; `search` returns ranked matches
  with context (scores are the REST engine's and negative; closer to 0 is better —
  ordering is the CLI binary's).
- Full source doc for the underlying plugin API: see the ingested Local REST API
  documentation note in the vault (originally captured to `_raw` on 2026-08-12).
