# Obsidian MCP CLI — vault read layer for skills

`python .claude/scripts/obsidian_mcp.py <command>` (run from the vault root) reads the
vault through the Local REST API plugin's MCP server instead of grep + full-file Reads.
Read-only by design: writes stay on the direct file-edit path so vault invariants and
hooks remain in force. `open` is the sole exception — it drives the Obsidian *UI*, not
the vault's contents, and refuses paths that don't already exist.

## Why skills should prefer it

- **Ranked full-text search** instead of unranked grep hits.
- **Metadata queries** (tags, frontmatter, folder, links) without parsing YAML by hand.
- **Targeted section reads**: `map` a note, then `read --heading ...` just the section
  you need — the context saver that matters once the vault is large.
- **Backlink/link traversal** (`query --links-to`) without scanning every file.

## Availability check and fallback

The server only exists while Obsidian is running. The exit codes are a stable contract:

| exit | meaning | skill response |
|---|---|---|
| 0 | success | use the output |
| 1 | tool/protocol error (missing file, bad query) | fix the call, don't fall back |
| 2 | usage error | fix the call |
| 3 | auth failure | report; check plugin settings / `$OBSIDIAN_API_KEY` |
| 7 | server unreachable | **fall back to `grep -r` + Read** |

Pattern: try the MCP call; on exit 7 use the grep-based approach the skill already
documents. Never treat exit 7 as "no results".

## Commands

```
status                                    # reachability + auth check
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
tags   [--limit N]                        # all tags with usage counts
active                                    # file currently open in Obsidian
open   "PATH" [--new-leaf] [--create]     # open an existing note in the Obsidian UI
tools                                     # list raw MCP tools
```

Global flags: `--json` (full-fidelity output), `--host`, `--port`, `--timeout`,
`--insecure`. Config: `$OBSIDIAN_API_KEY` / `$OBSIDIAN_HOST` / `$OBSIDIAN_PORT`
override the plugin's `data.json`.

## The scalable-read pattern

```bash
# 1. Find candidate notes (ranked, cheap)
python .claude/scripts/obsidian_mcp.py search "liability exposure" --files-only --limit 5

# 2. Map a candidate instead of reading it whole
python .claude/scripts/obsidian_mcp.py map "wiki/Legal/Personal Liability Protection.md"

# 3. Read only the section that matters (heading path = one arg per level)
python .claude/scripts/obsidian_mcp.py read "wiki/Legal/Personal Liability Protection.md" \
    --heading "Personal Liability Protection" "Details" "Relevance to CAG"
```

Metadata examples:

```bash
# Notes tagged X under a folder (AND)
python .claude/scripts/obsidian_mcp.py query --tag verification --folder "wiki/AI Engineering"

# Notes whose frontmatter has a source property
python .claude/scripts/obsidian_mcp.py query --frontmatter source

# Backlinks: every note linking to a given note
python .claude/scripts/obsidian_mcp.py query --links-to "wiki/AI Engineering/Context Engineering.md"

# Raw JsonLogic when the shorthands aren't enough (regexp/glob operators supported)
python .claude/scripts/obsidian_mcp.py query '{"regexp": [".*MOC.*", {"var": "path"}]}'
```

## Related scripts

- `vault-lint-index.py` — wiki-lint's advisory cross-check of Obsidian's resolver
  vs the filesystem (inventory/link/unresolved divergence). Skips cleanly offline.
- `vault-name-index.py` — wiki-find's name/alias lookup: `path :: alias | alias`, two
  server calls, filtered by the request's terms so cost stays flat as the vault grows.
  Prints the full index when no term matches, which is the point — a note is often
  recognised in a list when its title shares no words with the request.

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

- Heading targets are a **path**, one argument per level, from the top-level heading
  down. A single top-level heading is still a one-element path.
- Duplicate sibling headings/block ids carry invisible marker suffixes. The compact
  `map` output annotates them; copy the exact key from `map --json` — never retype it.
- `query` returns paths whose expression is truthy; `search` returns ranked matches
  with context (scores are negative; closer to 0 is better).
- Full source doc for the underlying plugin API: see the ingested Local REST API
  documentation note in the vault (originally captured to `_raw` on 2026-08-12).
