"""query — JsonLogic metadata search (REST search_query).

    cli.py query ['JSONLOGIC'] [--tag T] [--folder F] [--frontmatter K[=V]]
                 [--links-to PATH] [--limit N] [--show-logic]

Shorthand flags are repeatable and AND together (with the raw expression, if
given). Returns paths whose expression is truthy. --show-logic prints the
composed JsonLogic to stderr so it never pollutes piped stdout.

Gotchas (contract): tag matching is exact, not hierarchical — query --tag year
does NOT match year/2026. JsonLogic glob's `*` crosses `/`; the --folder
shorthand uses an anchored regexp prefix and is unaffected.
"""

from __future__ import annotations

import json
import sys

from tooling import jsonlogic
from tooling.errors import EXIT_OK
from tooling.render import emit_json, render_query

NAME = "query"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="JsonLogic metadata search (search_query)")
    p.add_argument("expr", nargs="?", help="raw JsonLogic expression as a JSON object")
    p.add_argument("--tag", action="append", help="notes carrying this tag (repeatable)")
    p.add_argument("--folder", action="append", help="notes under this folder (repeatable)")
    p.add_argument("--frontmatter", action="append", metavar="KEY[=VALUE]",
                   help="notes where the key exists / equals VALUE (repeatable)")
    p.add_argument("--links-to", action="append", metavar="PATH",
                   help="notes linking to this vault-relative path (repeatable)")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--show-logic", action="store_true",
                   help="print the composed JsonLogic to stderr")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    logic = jsonlogic.build(args.expr, args.tag, args.folder,
                            args.frontmatter, args.links_to)
    if args.show_logic:
        print(json.dumps(logic), file=sys.stderr)
    results = ctx.rest.search_query(logic)
    if ctx.as_json:
        emit_json(results[:args.limit])
    else:
        render_query(results, args.limit)
    return EXIT_OK
