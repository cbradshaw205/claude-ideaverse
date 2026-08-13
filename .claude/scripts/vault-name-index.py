#!/usr/bin/env python3
"""Vault name index — every note's path plus its aliases, one line each.

Built for wiki-find, whose job is request-words -> one file. Ranked search is a
poor fit for that: it scores term density in body text, so a note that *links*
to a topic in a dense bridge paragraph outranks the note that *is* the topic and
states it once, in its title. The better-connected the vault gets, the worse
that inversion becomes. Names and aliases don't have that failure mode.

Aliases matter as much as filenames: they are the vault's own hand-written
record of what else a note is called, which is exactly the bridge between the
words someone asks with and the words the file is named with. `Vault API Access
Layer` is unfindable by name from "the Obsidian REST API plugin" -- and trivial
to find from its aliases.

Output (one line per note, aliases only where present):

    wiki/CAG/Vault API Access Layer.md :: Local REST API | Obsidian Local REST API | MCP CLI
    wiki/Legal/Legal MOC.md

Usage:
    python .claude/scripts/vault-name-index.py ["term" "term" ...] [--prefix wiki/]

Pass the request's distinctive noun phrases as terms and only matching lines
print, which is what keeps a find cheap: the full index grows with the vault,
a filtered one doesn't. Terms match case-insensitively against the path and
every alias, and any single term hitting is enough.

**When nothing matches, the full index prints anyway.** That is deliberate, not
a fallback of last resort: a request like "how models get worse as the context
window fills up" shares no words with `Context Rot and the Attention Budget`,
and the way that note gets found is a reader recognising it in a list of 76.
Filtering that away to save tokens would trade the skill's whole rescue path
for a rounding error. stderr always says which mode you got.

Exit codes match obsidian_mcp.py: 0 ok, 1 tool error, 3 auth, 7 unreachable.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from obsidian_mcp import (  # noqa: E402
    EXIT_AUTH,
    EXIT_TOOL_ERROR,
    EXIT_UNREACHABLE,
    AuthError,
    McpError,
    ObsidianMcp,
    ServerUnreachable,
    build_ssl_context,
    load_plugin_config,
    resolve_api_key,
)


def build_index(client: ObsidianMcp, prefix: str) -> list[tuple[str, list[str]]]:
    """Two server calls regardless of vault size: every path, then the aliases.

    Notes with no aliases are falsy server-side and simply don't come back in
    the second call, so the paths call is what guarantees full coverage.
    """
    paths = sorted(
        hit["filename"] for hit in client.search_query({"var": "path"})
        if hit["filename"].startswith(prefix)
    )
    aliases: dict[str, list[str]] = {}
    for hit in client.search_query({"var": "frontmatter.aliases"}):
        value = hit.get("result")
        if isinstance(value, str):  # a lone alias may be a bare string
            value = [value]
        if isinstance(value, list) and value:
            aliases[hit["filename"]] = [str(v) for v in value]
    return [(path, aliases.get(path, [])) for path in paths]


def filter_index(index: list[tuple[str, list[str]]],
                 terms: list[str]) -> tuple[list[tuple[str, list[str]]], bool]:
    """Keep entries where any term appears in the path or an alias.

    Returns (entries, filtered). `filtered` is False when the terms matched
    nothing and the caller should show everything instead -- see the module
    docstring for why that case prints the full index rather than an empty list.
    Terms under three characters are dropped: they match half the vault and
    turn the filter into a no-op that still costs the tokens.
    """
    useful = [t.casefold() for t in terms if len(t.strip()) >= 3]
    if not useful:
        return index, False
    hits = [(path, aliases) for path, aliases in index
            if any(term in " ".join([path] + aliases).casefold() for term in useful)]
    return (hits, True) if hits else (index, False)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        prog="vault-name-index",
        description="Every note's path and aliases, one line each.",
        epilog="Exit codes: 0 ok, 1 tool error, 3 auth, 7 server unreachable.",
    )
    parser.add_argument("terms", nargs="*", metavar="TERM",
                        help="distinctive noun phrases from the request; only matching "
                             "notes print. Omit to list everything.")
    parser.add_argument("--prefix", default="wiki/",
                        help="only notes whose path starts with this (default: wiki/)")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    try:
        config = load_plugin_config()
        client = ObsidianMcp(
            resolve_api_key(config),
            build_ssl_context(config),
            **{k: v for k, v in (("host", args.host), ("port", args.port)) if v},
        )
        index = build_index(client, args.prefix)
    except ServerUnreachable as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_UNREACHABLE
    except AuthError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_AUTH
    except McpError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_TOOL_ERROR

    shown, filtered = filter_index(index, args.terms)
    for path, aliases in shown:
        print(f"{path} :: {' | '.join(aliases)}" if aliases else path)

    if filtered:
        note = f"# {len(shown)} of {len(index)} notes match {args.terms}"
    elif args.terms:
        note = (f"# no name or alias matched {args.terms} — showing all {len(index)} "
                f"notes; scan for the subject rather than the words used")
    else:
        note = f"# {len(index)} notes"
    print(note, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
