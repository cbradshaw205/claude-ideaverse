"""backlinks — every note linking to a given note (Obsidian CLI native).

    cli.py backlinks "PATH" [--counts]

Resolver-accurate (includes alias-mediated links a text grep cannot see).
Default output is bare paths, one per line, composable with the other
commands; --counts prepends the per-source link count.

Backend: `obsidian backlinks path=... counts format=json` — one native call.
When the binary is missing, degrades transparently to the REST equivalent
(query links-to), which returns the same paths without counts; a stderr note
says so.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK, CliUnavailable
from tooling.render import emit_json

NAME = "backlinks"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="notes linking to a given note (resolver-accurate)")
    p.add_argument("path")
    p.add_argument("--counts", action="store_true", help="include per-source link counts")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    import sys
    from tooling.obsidian_cli import run_obsidian_json

    try:
        rows = run_obsidian_json(ctx, "backlinks", {"path": args.path}, flags=("counts",))
        results = [{"path": row.get("file"), "count": int(row.get("count", 0))}
                   for row in rows]
        backend = "obsidian-cli"
    except CliUnavailable as error:
        print(f"note: {error}; falling back to REST (no counts)", file=sys.stderr)
        hits = ctx.rest.search_query({"in": [args.path, {"var": "links"}]})
        results = [{"path": hit["filename"], "count": None} for hit in hits]
        backend = "rest-fallback"

    if ctx.as_json:
        emit_json({"backend": backend, "backlinks": results})
    else:
        for row in results:
            if args.counts and row["count"] is not None:
                print(f"{row['count']}\t{row['path']}")
            else:
                print(row["path"])
    return EXIT_OK
