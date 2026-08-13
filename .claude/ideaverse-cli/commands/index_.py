"""index — vault indexes: the name/alias lookup and the resolver cross-check.

    cli.py index names [TERM ...] [--prefix wiki/]
    cli.py index check [--advisory]

`index names` — every note's path plus its aliases, one line each:

    wiki/CAG/Vault API Access Layer.md :: Local REST API | MCP CLI
    wiki/Legal/Legal MOC.md

Built for name-first lookup (wiki-find): ranked search scores term density in
body text, so a note that LINKS to a topic outranks the note that IS the
topic. Names and aliases don't have that failure mode. Two server calls
regardless of vault size. Terms filter case-insensitively against path and
aliases; terms under three characters are dropped. **When nothing matches,
the full index prints anyway** — that is the rescue path, not a failure: a
request like "how models get worse as context fills" shares no words with
`Context Rot and the Attention Budget`, and the note gets found by a reader
recognising it in the list. stderr always says which mode you got.

`index check` — advisory divergence report between Obsidian's live resolver
and the filesystem for wiki/: INVENTORY (a note one side doesn't hold),
LINKS (a wikilink the two views disagree on), UNRESOLVED (the resolver's
dead-link list). Findings are advisory: they print, and the exit code stays
0. Server unreachable exits 7 per contract — EXCEPT with --advisory, which
always exits 0 and prints `INDEX-DIVERGENCE: SKIPPED` when offline (the
behavior wiki-lint documents and reports verbatim as its own category).
"""

from __future__ import annotations

import sys
from pathlib import Path

from tooling.config import VAULT_ROOT
from tooling.errors import EXIT_OK, AuthError, ServerUnreachable
from tooling.render import emit_json
from tooling.sections import disk_wikilinks

NAME = "index"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="vault indexes: name/alias lookup, resolver cross-check")
    mode = p.add_subparsers(dest="mode", required=True)

    names = mode.add_parser("names", help="path :: alias | alias, one line per note")
    names.add_argument("terms", nargs="*", metavar="TERM",
                       help="distinctive noun phrases; only matching notes print "
                            "(no match -> full index prints). Omit to list everything.")
    names.add_argument("--prefix", default="wiki/",
                       help="only notes whose path starts with this (default: wiki/)")
    names.set_defaults(run=run_names)

    check = mode.add_parser("check", help="resolver vs filesystem divergence (advisory)")
    check.add_argument("--advisory", action="store_true",
                       help="always exit 0; print INDEX-DIVERGENCE: SKIPPED when "
                            "Obsidian is closed (wiki-lint compatibility)")
    check.set_defaults(run=run_check)


# ---------------------------------------------------------------- index names


def build_name_index(rest, prefix: str) -> list[tuple[str, list[str]]]:
    """Two server calls regardless of vault size: every path, then aliases.
    Notes with no aliases are falsy server-side and don't come back in the
    second call; the paths call guarantees full coverage."""
    paths = sorted(
        hit["filename"] for hit in rest.search_query({"var": "path"})
        if hit["filename"].startswith(prefix)
    )
    aliases: dict[str, list[str]] = {}
    for hit in rest.search_query({"var": "frontmatter.aliases"}):
        value = hit.get("result")
        if isinstance(value, str):  # a lone alias may be a bare string
            value = [value]
        if isinstance(value, list) and value:
            aliases[hit["filename"]] = [str(v) for v in value]
    return [(path, aliases.get(path, [])) for path in paths]


def filter_name_index(index: list[tuple[str, list[str]]],
                      terms: list[str]) -> tuple[list[tuple[str, list[str]]], bool]:
    """(entries, filtered). filtered=False means the terms matched nothing and
    the full index is being shown instead — the documented rescue path.
    Terms under three characters are dropped: they match half the vault."""
    useful = [t.casefold() for t in terms if len(t.strip()) >= 3]
    if not useful:
        return index, False
    hits = [(path, aliases) for path, aliases in index
            if any(term in " ".join([path] + aliases).casefold() for term in useful)]
    return (hits, True) if hits else (index, False)


def run_names(ctx, args) -> int:
    index = build_name_index(ctx.rest, args.prefix)
    shown, filtered = filter_name_index(index, args.terms)

    if ctx.as_json:
        emit_json({"filtered": filtered, "total": len(index),
                   "entries": [{"path": p, "aliases": a} for p, a in shown]})
    else:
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
    return EXIT_OK


# ---------------------------------------------------------------- index check


def _disk_notes() -> set[str]:
    wiki = VAULT_ROOT / "wiki"
    return {p.relative_to(VAULT_ROOT).as_posix() for p in wiki.rglob("*.md")
            if not any(part.startswith(".") for part in p.parts)}


def run_check(ctx, args) -> int:
    try:
        # Resolution maps must span the WHOLE vault — wiki notes legitimately
        # link into _archived (provenance) — even though only wiki notes are
        # checked below.
        graph: dict[str, dict] = {hit["filename"]: {}
                                  for hit in ctx.rest.search_query({"var": "path"})}
        fields = {"links": {"var": "links"},
                  "unresolved": {"var": "unresolvedLinks"},
                  "aliases": {"var": "frontmatter.aliases"}}
        for name, expr in fields.items():
            for hit in ctx.rest.search_query(expr):
                if hit["filename"] in graph:
                    graph[hit["filename"]][name] = hit["result"]
    except (ServerUnreachable, AuthError) as error:
        if args.advisory:
            print("INDEX-DIVERGENCE: SKIPPED — Obsidian's Local REST API not reachable "
                  f"({error}). Re-run with Obsidian open for the index cross-check.")
            return EXIT_OK
        raise

    on_disk = _disk_notes()
    indexed_wiki = {p for p in graph if p.startswith("wiki/")}
    findings = 0

    # -- inventory (wiki scope) ----------------------------------------------
    for path in sorted(on_disk - indexed_wiki):
        print(f"INVENTORY: on disk, not in Obsidian's index: {path}")
        findings += 1
    for path in sorted(indexed_wiki - on_disk):
        print(f"INVENTORY: in Obsidian's index, not on disk: {path}")
        findings += 1

    # -- name resolution maps (mirror Obsidian: stem, full path, alias) ------
    stem_to_path: dict[str, str] = {}
    alias_to_path: dict[str, str] = {}
    for path, record in graph.items():
        stem_to_path[Path(path).stem.lower()] = path
        aliases = record.get("aliases")
        for alias in (aliases if isinstance(aliases, list) else []):
            alias_to_path[str(alias).lower()] = path

    def resolve(target: str) -> str | None:
        t = target.lower()
        if t.endswith(".md"):
            t = t[:-3]
        if t in stem_to_path:
            return stem_to_path[t]
        tail = t.rsplit("/", 1)[-1]
        if tail in stem_to_path:
            return stem_to_path[tail]
        return alias_to_path.get(t)

    # -- link divergence ------------------------------------------------------
    for path in sorted(on_disk & indexed_wiki):
        resolver_links = set(graph[path].get("links") or [])
        unresolved = set(graph[path].get("unresolved") or [])

        disk_resolved: set[str] = set()
        for target in disk_wikilinks(VAULT_ROOT / path):
            resolved = resolve(target)
            if resolved:
                disk_resolved.add(resolved)
            elif target not in unresolved:
                print(f"LINKS: {path}: [[{target}]] on disk; resolver neither "
                      "resolves nor lists it unresolved")
                findings += 1

        for extra in sorted(resolver_links - disk_resolved):
            print(f"LINKS: {path}: resolver holds link to {extra} with no "
                  "matching wikilink found on disk (alias/embed-mediated?)")
            findings += 1

    # -- resolver's dead links ------------------------------------------------
    for path in sorted(on_disk & indexed_wiki):
        for target in sorted(set(graph[path].get("unresolved") or [])):
            print(f"UNRESOLVED: {path}: [[{target}]] does not resolve")
            findings += 1

    print(f"INDEX-DIVERGENCE: {findings} finding(s) across {len(on_disk)} wiki notes "
          f"({len(graph)} indexed)")
    return EXIT_OK
