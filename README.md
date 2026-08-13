# Claude Ideaverse

An agentic knowledge vault for Claude Code — a working system for turning raw
material into a linked, tagged, provenance-tracked [Obsidian](https://obsidian.md)
vault, and for querying it honestly afterwards.

It is not a prompt pack. The skills enforce invariants, the shell scripts verify
them deterministically, and an eval harness measures whether the skills still
behave as the vault grows. The design bet is that a knowledge base is only worth
querying if something mechanical keeps it honest.

## What it does

Material enters through `_raw/`, passes a human-gated ingest into `wiki/`, and
every structural claim about the graph is checked by a script rather than
asserted by a model.

| Skill | Job | Writes |
| --- | --- | --- |
| `/wiki-clip` | Clip a URL into `_raw/` as clean markdown, deduped against earlier clips | one `_raw` file |
| `/wiki-research` | Fan out parallel web searchers on a knowledge gap — vault queried first, so the search targets what is actually missing — into one attributed, credibility-assessed research file | one `_raw` file |
| `/wiki-ingest` | Take one file from `_raw/`, resolve it against what the vault already knows, write templated and linked notes, archive the source with two-way provenance | `wiki/`, MOCs, `tags.md`, `_archived/` |
| `/wiki-query` | Answer from the notes and show the evidence — including recorded disagreements and credibility warnings a from-memory answer would flatten | gap register only |
| `/wiki-find` | Open the single most relevant note in Obsidian, without reading it to you | nothing |
| `/wiki-connect` | Hunt for links and cross-domain bridges that *should* exist between notes, and propose them without applying them | proposals report |
| `/wiki-lint` | Read-only health check: orphans, dead links, frontmatter, provenance ledger, stale indexes | nothing |
| `/wiki-eval` | Run a versioned golden set against `wiki-query` and `wiki-ingest` to catch regressions | `eval-results/` only |
| `/wiki-retract` | Trace every note, claim, MOC row and bridge resting on a discredited source, and clean up only after explicit approval | only after approval |

Each is invocable as `/<name>` or by natural language matching its triggers.

Two human gates hold everywhere: **ingest confirms each file before it enters
`wiki/`**, and **retraction applies nothing without an approved proposal**.
Everything else reports or proposes — `wiki-connect` never applies a link,
`wiki-lint` never repairs, `wiki-research` never writes to `wiki/`.

Two invariants do most of the work. **Nothing is ever deleted** — notes move to
`_archived/` with provenance intact, which is what makes retraction tractable.
And **every derived note records where it came from**, which is what makes
retraction *possible* at all.

The verb decides between the two retrieval skills: *what / how / does / remind
me* is a question (`wiki-query`); *find / open / where / show me* is navigation
(`wiki-find`).

## Install

```bash
git clone <this-repo> my-vault
cd my-vault
```

1. In Obsidian, choose **Open folder as vault** and select the clone. Obsidian
   will offer to enable the community plugins in `.obsidian/community-plugins.json`
   (Dataview, Templater, and optionally Local REST API). Plugin code is not
   committed — Obsidian reinstalls it from the committed `manifest.json`.
   **Per-plugin `data.json` is not committed either**, so configure each plugin
   once per machine; see the read layer below for why that one is deliberate.
2. Open `CLAUDE.md` and replace the header block with your own organization,
   role, and subject areas. The skills read this to know whose vault it is.
3. Edit `wiki/tags.md` — swap the starter Domain and Topic tables for your own.
   Create one folder under `wiki/` per domain tag; the two must match.
4. Run `bash .claude/scripts/vault-check.sh`. A fresh clone should report clean.

Then drop a document in `_raw/` and run `/wiki-ingest`. A `SessionStart` hook
notices unprocessed files and reminds you.

| Requirement | Why |
| --- | --- |
| Obsidian 1.13+ | Editing, and the live index the read layer queries |
| Claude Code | Runs the skills |
| `bash` | Every check script is bash — Git Bash on Windows |
| Python 3.11+ | The read layer and the graders — standard library only, no installs |

## The read layer (optional)

With the **Local REST API (with MCP)** plugin installed, Obsidian exposes its own
live index over the Model Context Protocol while it is running, and
`.claude/ideaverse-cli/cli.py` puts that behind a CLI: ranked full-text search,
JsonLogic metadata queries, targeted section reads, document maps, backlinks, a
token-efficient MOC read, the vault's name/alias index, and the whole-vault link
graph, without grepping and re-parsing YAML. Where the `obsidian` CLI binary is
installed too, `search` and `backlinks` use it (better ranking, native backlinks)
and degrade cleanly to the REST server without it.

```bash
python .claude/ideaverse-cli/cli.py status
python .claude/ideaverse-cli/cli.py search "context engineering" --limit 5
python .claude/ideaverse-cli/cli.py query --tag ai-engineering --folder "wiki/AI Engineering"
python .claude/ideaverse-cli/cli.py graph --prefix wiki/
```

Two properties are load-bearing:

- **Read-only.** Writes stay on the direct file-edit path, so vault invariants
  and hooks keep governing every mutation. `open` is the sole exception — it
  drives the Obsidian UI, not the vault's contents, and refuses paths that do not
  already exist.
- **Accelerator, never a dependency.** The server exists only while Obsidian is
  running. Exit codes are a stable contract: `0` success, `1` tool error, `2`
  usage, `3` auth, **`7` unreachable → fall back to `grep -r` + Read**. Every
  skill documents its own fallback, so the vault stays fully operable with
  Obsidian closed, and with this plugin never installed at all.

Leave the HTTPS server on `127.0.0.1:27124` and the insecure HTTP port disabled.
The plugin generates a self-signed certificate as its own CA; the client pins to
that certificate rather than skipping verification, reading both it and the
bearer token from the plugin's `data.json`. That file holds a **TLS private key**
alongside the token, which is why it is gitignored and why every machine
configures its own. Override with `OBSIDIAN_API_KEY`, `OBSIDIAN_HOST`, and
`OBSIDIAN_PORT` when calling from elsewhere.

Operating contract: `.claude/references/ideaverse-cli.md`. Architecture and the
`obsidian` binary's hazards: `.claude/ideaverse-cli/README.md`. After any
Obsidian or plugin update, re-verify with
`python .claude/ideaverse-cli/tests/run.py`, which checks the layer against
filesystem ground truth (`--offline` runs the contract checks with Obsidian
closed).

**The live suites carry vault-specific probes that need repointing before they
run on your vault.** `test_rest.py`, `test_cli_backend.py`, and
`test_commands.py` each pin concrete content from the vault this system was
built in — a `PROBE_NOTE` path with its heading path and frontmatter title, a
`wiki/Finance` listing, a `databases` tag, a "prompt caching" search, and an
"ai engineering" MOC — so they fail rather than skipping on your clone. Point
those constants at a note of your own with nested headings and frontmatter, and
a tag, folder, and MOC you actually have. The offline suites
(`test_contract.py`, `test_errors.py`) and the structural live checks compare
the tool against its own registry and your own filesystem and are portable as
they stand.

This is the same tradeoff as the eval harness below: the checks that assert
against real vault content are worth more than generic ones, and the cost is
that they are yours to re-author.

## Unattended ingest drain (optional, Windows)

A scheduled task can drain `_raw/` on a timer, one file per tick, through a
headless Claude session.

```powershell
powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1
powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1 -Status
powershell -ExecutionPolicy Bypass -File .claude\scripts\register-drain-task.ps1 -Unregister
```

- Default cadence is **10 minutes**. One file per run is `wiki-ingest`'s own
  cadence, so throughput comes from the interval, not from batching.
- Per-user task, no elevation. It runs only while you are logged on, and
  `StartWhenAvailable` catches up after a logon.
- Unattended runs use a restricted permission envelope
  (`.claude/ingest-drain-settings.json`): no network, no subagents, no `.claude/`
  or `templates/` edits. `_raw/` holds text written by strangers and these runs
  read it with no human watching, so the envelope treats the input as hostile.
- Runs a human cannot be asked to confirm are **deferred**, not forced —
  sensitive content, unreadable formats, judgment calls. Deferred files are
  escalated to your next interactive session.
- Interactive and scheduled ingests share one mutex, so a session and a tick
  cannot land on the same file or on each other's MOC and `tags.md` edits.

Check state without touching the queue: `bash .claude/scripts/ingest-drain.sh --status`.

## Repository layout

| Path | Contents |
| --- | --- |
| `.claude/skills/` | The nine skills above, one `SKILL.md` each |
| `.claude/agents/` | Subagents the skills fan out to — searchers, link scout, retraction tracer |
| `.claude/references/` | The long-form workflows skills load on demand, kept out of the skill bodies |
| `.claude/scripts/` | Deterministic checks, the clipper, the PDF extractor, the drain, the hooks |
| `.claude/ideaverse-cli/` | The read layer — commands, backends, and its own test suite |
| `.claude/evals/` | Versioned golden set plus synthetic fixtures |
| `templates/` | One template per note type — see `templates/templates.md` |
| `wiki/` | Your notes, one folder per domain. Ships with only the tag registry |
| `_raw/` `_archived/` `resources/` `_attachments/` | Inbox, archive, reference clips, binaries |

### Session hooks

Registered in `.claude/settings.json`. All three are announcements — every action
still goes through you or a skill's own gate.

| Hook | When | Announces |
| --- | --- | --- |
| `raw-watch.sh` | SessionStart + on each prompt | The `_raw` queue, escalating files the drain deferred |
| `connection-due.sh` | SessionStart | A connection pass is owed (10 ingests, or daily) |
| `component-drift.sh` | SessionStart | A skill/script/agent exists that the reference omits |

### Scripts

| Script | Purpose |
| --- | --- |
| `vault-check.sh` | **Blocking** invariants: dead links, MOC coverage and contract, tag registry, provenance |
| `vault-lint.sh` | Advisories: graph degree, frontmatter, empty sections, stale index, staleness |
| `wiki-clip.sh` | Web clipper → `_raw/`, one file per URL, deduped against prior clips |
| `pdf-extract.sh` | PDF → markdown in `_raw/`, binary original filed to `_archived/` |
| `fetch-sources.sh` | Parallel batch fetcher for research searchers |
| `eval-grade.py` | Deterministic grader for the golden set |
| `ingest-drain.sh` | Unattended one-file-per-run drain of `_raw/` |
| `ingest-lock.sh` | The shared ingest mutex |

The read layer lives in its own package, `.claude/ideaverse-cli/` (commands,
backend tooling, and its test suite) — see *The read layer* above.

## Conventions

Full conventions live in [CLAUDE.md](CLAUDE.md). In brief:

- Every note carries YAML frontmatter; tags are lower-case and hyphen-separated.
- The controlled tag vocabulary is `wiki/tags.md` — reuse a tag before minting one.
  A tag must contain a non-digit character, so year tags nest: `year/2026`, never `2026`.
- Internal connections use `[[wikilinks]]`; tasks use `- [ ]` / `- [x]`.
- Adding, moving or archiving a note updates its domain MOC in the same change.
  MOCs are written for agents, not readers — five fixed sections, budgeted lines,
  never read whole. The contract is `.claude/references/moc-structure.md` and
  `vault-check.sh` blocks on it.
- Cross-domain connections are one line each in the `wiki/Bridges.md` ledger,
  retrieved filtered, never written as prose inside a MOC.
- Nothing is deleted — notes move to `_archived/`.
- Run `bash .claude/scripts/vault-check.sh` after any structural change.
- Note filenames contain spaces. Always quote paths and use `find -print0` —
  unquoted `$(find ...)` word-splits and fails *silently* with confident wrong answers.

## A note on the eval harness

`.claude/evals/golden-set.json` mixes two kinds of case. The **ingest-resolve**
cases run against the synthetic fixtures in `evals/fixtures/` and are portable —
they should pass anywhere. The **query** cases assert against specific note
titles from the vault this system was built in, so they will fail against an
empty `wiki/`. That is expected. Re-author them against your own notes once you
have material; the case *shapes* — cross-domain traversal, preserved
disagreement, true-absence gap reporting — are the reusable part.

Bump `version` in the golden set on any case change. Results are only comparable
within a version.

## Status

Built and used in a real vault, published as a system. This repo is a generated
export of that vault's `.claude/` tree, so expect the skill prose to carry some
of its origin vault's vocabulary.

## License

MIT — see [LICENSE](LICENSE).
