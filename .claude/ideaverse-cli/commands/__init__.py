"""Command registry for ideaverse-cli.

COMMAND_MODULES is an EXPLICIT list, not a directory scan — the same
enumerate-don't-scan rationale as the vault's plugin manifests
(.claude/references/publishing.md): a directory include is an assertion about
files that do not exist yet, and auto-discovery would let a stray .py silently
change the CLI's surface. tests/test_contract.py asserts this list matches
commands/*.py on disk, so drift is caught by a test instead.

Each module exposes:
    NAME: str
    register(subparsers) -> None    # adds its subparser and guarantees that
                                    # args.run is set after parsing — directly
                                    # via set_defaults(run=...), or per mode
                                    # subparser (as `index` does)
    run(ctx, args) -> int           # or run_<mode> functions wired by register
"""

from commands import (  # noqa: F401
    active,
    backlinks,
    bridges,
    graph,
    index_,
    ls,
    map_,
    mocs,
    open_,
    query,
    read,
    search,
    status,
    tags,
)

COMMAND_MODULES = (
    status,
    search,
    query,
    read,
    map_,
    ls,
    tags,
    graph,
    backlinks,
    bridges,
    active,
    open_,
    mocs,
    index_,
)
