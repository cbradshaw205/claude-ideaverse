# ideaverse-cli

The CAG vault's read layer. One CLI, two backends — the Obsidian CLI binary
and the Local REST API plugin's MCP server — routed per command to whichever
is better at the job. Successor to `.claude/scripts/obsidian_mcp.py`, retired
2026-08-13 (see *Migration status*). The skills' operating contract lives in
`.claude/references/ideaverse-cli.md`; this README is the package's own doc.

```
python .claude/ideaverse-cli/cli.py <command> [options]
python .claude/ideaverse-cli/cli.py <command> --help
```

Run from the vault root. **Stdlib only, no install step** — deliberately: the
unattended-drain permission envelope (`.claude/ingest-drain-settings.json`)
denies `pip`/`npm`/`node`/`python -c`, so this tool must be plain-Python
invocable by path.

Read-only by design: vault mutations go through direct file edits so vault
invariants and hooks stay in force. The one exception is `open`, which drives
the Obsidian *UI* — and refuses paths that don't already exist.

## Commands

| Command | Backend | What it does |
|---|---|---|
| `status` | REST (+CLI report) | reachability + auth; reports CLI availability and vault identity |
| `search` | **hybrid** | ranked full-text: CLI ranking + one REST call for snippets |
| `query` | REST | JsonLogic metadata search (`--tag/--folder/--frontmatter/--links-to`) |
| `read` | REST | whole file, or `--heading`/`--block`/`--key` targeted section |
| `map` | REST | heading tree, blocks, frontmatter keys, version token |
| `ls` | REST | directory listing; dirs end with `/` |
| `tags` | REST | controlled vocabulary with usage counts |
| `graph` | REST | whole-vault link graph, JSONL one note/line (Grep-sliceable) |
| `backlinks` | **CLI** (REST fallback) | notes linking to a note, resolver-accurate, `--counts` |
| `bridges` | **none** (local file) | cross-domain bridge ledger, filtered by domain/note/topic |
| `active` | REST | file currently open in Obsidian |
| `open` | REST | open an existing note in the UI (`--new-leaf`; guarded, `--create` opts out) |
| `mocs` | REST (+ local ledger) | bounded MOC read: routing, positions, filtered bridges |
| `index` | REST | `names`: path+alias lookup; `check`: resolver-vs-filesystem audit (`--advisory`) |

Global flags: `--json` (full-fidelity JSON), `--host`, `--port`, `--timeout`,
`--insecure`.

`bridges` is the one command with no backend at all: it parses `wiki/Bridges.md`
directly, so it answers with Obsidian closed and **never exits 7**. The ledger's
line format is greppable on purpose — `grep Legal wiki/Bridges.md` is its
documented fallback.

Routing principle: **REST is the contract backend** — every predecessor
behavior lives there unchanged. The CLI binary is used only where it is
strictly better (search ranking: measured better on 5-of-8 known-item
queries, ~1.8× faster) or native (`backlinks`). No command switches backends
silently; the two documented degradations announce themselves on stderr.

## Exit codes (stable contract for skills)

| exit | meaning | skill response |
|---|---|---|
| 0 | success | use the output |
| 1 | tool error (missing file, bad query, real CLI-binary error) | fix the call, don't fall back |
| 2 | usage error | fix the call |
| 3 | auth failure | check plugin settings / `$OBSIDIAN_API_KEY` |
| 7 | server unreachable — Obsidian not running | **fall back to `grep -r` + Read** |

Never treat exit 7 as "no results".

**Exit-3 collision:** `.claude/scripts/ingest-lock.sh` also exits 3, meaning
"lock held by someone else". Same number, unrelated meaning. Never branch on
a bare exit code across tools — branch on which tool you just ran.

## The obsidian CLI backend, and why it's caged

The `obsidian` binary (Obsidian.com launcher, on PATH) is fast and its search
ranking beats the REST engine — and it is hazardous plumbing:

- **It always exits 0.** Errors are `Error: ...` strings on stdout. The
  wrapper classifies output and maps failures onto the exit contract.
- **Failure text can't distinguish "note missing" from "app closed".** The
  state machine: known-real patterns ("not found"...) → exit 1 with no
  network cost; anything else probes REST `GET /` (3s, auth-free, cached
  per process) — server answers → the error was real (exit 1); server down
  → Obsidian is closed (exit 7, the skills' grep-fallback signal).
- **A missing binary is never exit 7** — REST may still be answering.
  Commands with a REST fallback (`backlinks`, `search`) degrade with a
  stderr note; others error at exit 1.
- **It can mutate and execute** (`delete`, `append`, `move`, `eval`,
  `plugin:install`, `dev:cdp`). `tooling/obsidian_cli.py` enforces a
  hardcoded read-only allowlist; no code path may reach those commands.
- **It routes by vault NAME, not path** — every call pins
  `vault="<name>"` (default: the vault root's dir name; `$OBSIDIAN_VAULT`
  overrides after a rename). `status` and the tests verify the binary's
  vault path matches this vault root.
- App-closed behavior of the binary is undefined (may even launch the GUI);
  the 15s `cli_timeout` plus the probe bounds the damage.

### Degradation matrix

| condition | search | backlinks | REST-only commands | `bridges` |
|---|---|---|---|---|
| all healthy | hybrid | CLI | REST | local file |
| binary missing | REST ranking (stderr note) | REST fallback, no counts (stderr note) | unaffected | unaffected |
| app closed | exit 7 | exit 7 | exit 7 | **still works** |
| plugin off, app open | ranked paths, no snippets (stderr note) | CLI works | exit 7 | **still works** |

## Environment

| var | default | meaning |
|---|---|---|
| `OBSIDIAN_API_KEY` | plugin `data.json` `apiKey` | REST bearer token |
| `OBSIDIAN_HOST` | `127.0.0.1` | REST host |
| `OBSIDIAN_PORT` | `27124` | REST port |
| `OBSIDIAN_VAULT` | vault root dir name (`CAG`) | vault name pinned on CLI-binary calls |
| `OBSIDIAN_CLI_BIN` | `obsidian` | CLI binary override |

TLS is pinned to the plugin's own self-signed cert from its `data.json`
(`--insecure` to skip). The REST session re-establishes itself once,
transparently, if Obsidian restarted between calls.

## mocs and bridges — the bounded MOC read

```
cli.py mocs "AI Engineering"      # routing + positions + questions, every bridge
                                  #   touching the domain, other domains' routing
cli.py mocs --all                 # every domain's routing: the vault's map
cli.py bridges --domain Legal --topic "client data"
```

**`mocs` returns navigation, not content.** The sequence it exists for:

```
cli.py mocs "AI Engineering"                                  # pick a cluster
cli.py read "<that MOC>" --heading "AI Engineering MOC" "Notes" "Context"
```

Heading paths start at the H1 — `--heading "<MOC title>" "Notes" "<Cluster>"`,
one argument per level.

Rewritten 2026-08-13 for the agent-optimized MOC contract. The previous version
returned the focus MOC *whole* and extracted every other MOC's prose bridge
section — which was exactly the section measured to grow at 23.5·n² bytes, so
its 35% saving was a one-time constant against a superlinear curve. Bridges now
live in `wiki/Bridges.md`, retrieved filtered; MOC sections are capped by
`vault-check.sh`. Output no longer tracks vault size: 135 KB of whole-MOC
reading became ~12 KB of orientation, and a topic-scoped query is ~3 KB.

Bridge output is capped at `--limit` (default 25) and **says how many it
dropped** — a capped list that reads as complete is the failure this vault
ranks by detectability.

## index — the two vault indexes

`index names [TERM ...]` — every note's `path :: alias | alias`, filtered by
terms (case-insensitive, <3-char terms dropped). **No match prints the full
index deliberately** — a note is often recognised in a list when its title
shares no words with the request; stderr says which mode ran.

`index check` — advisory INVENTORY/LINKS/UNRESOLVED divergence between
Obsidian's live resolver and the files on disk. Findings exit 0 (advisory);
unreachable exits 7 — except `--advisory`, which always exits 0 and prints
`INDEX-DIVERGENCE: SKIPPED` when offline (the wiki-lint contract).

## Tests

```
python .claude/ideaverse-cli/tests/run.py --offline   # no Obsidian needed
python .claude/ideaverse-cli/tests/run.py             # + live parity, e2e, canaries
```

All checks are read-only. STRICT failures fail the run; INFO checks are
cross-backend drift telemetry (e.g. CLI-vs-REST tag counts) and never fatal.
The STRICT pin to know about: `obsidian <unknown-command>` must exit 0 with
an `Error:` line — if an Obsidian update changes that, the error-mapping
state machine's foundation moved, and the test run says so before skills
feel it.

## Migration status

The migration ran 2026-08-13, the same day v1 shipped. All six consuming
skills, the drain allowlist, both component registries, the vault and public
READMEs, the public export manifest, and the operating-contract reference now
point here. `obsidian_mcp.py`, `obsidian_mcp_test.py`, `vault-name-index.py`,
and `vault-lint-index.py` are retired (git history keeps them); the index
scripts live on as `index names` / `index check`. `component-drift.sh` checks
this package as one component in both registries — its *internals* are policed
by `tests/test_contract.py`'s registry-vs-disk and README-vs-registry checks.

Remaining follow-up: the MOC restructure (bridges get their own
`## Cross-domain bridges` heading) — `mocs` extraction already prefers that
shape, so it's a vault-content change with zero code change here.

Deliberate omission: the predecessor's `tools` debug command (raw MCP tool
list) was not carried over; add a command file if it earns its place.
