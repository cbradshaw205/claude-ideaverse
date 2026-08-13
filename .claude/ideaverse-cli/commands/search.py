"""search — ranked full-text search, hybrid across both backends.

    cli.py search "QUERY" [--limit N] [--files-only] [--context N]

Ranking comes from the Obsidian CLI binary (measured better than the REST
engine: 5-of-8 known-item titles ranked higher, two exact #1 hits, ~1.8x
faster). Snippets come from ONE REST search_simple call, joined to the CLI's
order — two calls total, never per-hit fetches. Scores are the REST engine's
(the CLI reports none); ordering is the CLI's.

--files-only makes the single CLI call and prints bare ranked paths — the
fastest path, and what skills use for duplicate checks.

Degradations (each announced on stderr, never silent):
    CLI backend fails, REST up  -> pure REST rendering (predecessor behavior)
    REST down, CLI answered     -> ranked paths without snippets, exit 0
    both down                   -> exit 7

A CLI hit the REST term-AND search didn't match renders as a bare path line
with no snippets — honest output, not an error.
"""

from __future__ import annotations

import sys
from typing import Any

from tooling.errors import EXIT_OK, CliUnavailable, ServerUnreachable, ToolError
from tooling.render import clip_snippet, emit_json, render_search

NAME = "search"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="ranked full-text search (hybrid CLI+REST)")
    p.add_argument("query")
    p.add_argument("--context", type=int, default=100, help="context chars per match")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--files-only", action="store_true", help="print matching paths only")
    p.set_defaults(run=run)


def _cli_ranked_paths(ctx, query: str, limit: int) -> list[str]:
    from tooling.obsidian_cli import run_obsidian_json
    paths = run_obsidian_json(ctx, "search", {"query": query, "limit": str(limit)})
    if not isinstance(paths, list):
        raise ToolError(f"unexpected obsidian search payload: {str(paths)[:200]}")
    return [str(p) for p in paths]


def run(ctx, args) -> int:
    # -- step 1: ranking from the CLI binary --------------------------------
    try:
        ranked = _cli_ranked_paths(ctx, args.query, args.limit)
    except (CliUnavailable, ToolError) as error:
        # CLI backend out; REST still carries the command (predecessor form).
        print(f"note: obsidian CLI search unavailable ({error}); using REST ranking",
              file=sys.stderr)
        results = ctx.rest.search_simple(args.query, args.context)
        if ctx.as_json:
            emit_json({"backend": "rest-only", "results": results[:args.limit]})
        else:
            render_search(results, args.limit, args.files_only)
        return EXIT_OK

    if args.files_only:
        if ctx.as_json:
            emit_json({"backend": "obsidian-cli", "paths": ranked})
        else:
            print("\n".join(ranked))
        return EXIT_OK

    # -- step 2: snippets from one REST call, joined to CLI order -----------
    try:
        rest_hits = {hit.get("filename"): hit
                     for hit in ctx.rest.search_simple(args.query, args.context)}
    except ServerUnreachable as error:
        print(f"note: REST snippets unavailable ({error}); ranked paths only",
              file=sys.stderr)
        rest_hits = {}

    joined: list[dict[str, Any]] = []
    for rank, path in enumerate(ranked, 1):
        hit = rest_hits.get(path) or {}
        joined.append({
            "rank": rank,
            "path": path,
            "score": hit.get("score"),
            "matches": (hit.get("matches") or [])[:2],
        })

    if ctx.as_json:
        emit_json({"backend": "hybrid", "results": joined})
    else:
        for row in joined:
            print(f"{row['rank']}\t{row['path']}")
            for match in row["matches"]:
                print(f"    {clip_snippet(match.get('context') or '')}")
        extra = len(rest_hits) - len(ranked)
        if extra > 0:
            print(f"# ... and {extra} more (raise --limit)")
    return EXIT_OK
