"""graph — whole-vault link graph, JSONL one note per line.

    cli.py graph [--prefix PATH] > link-graph.jsonl

Each line: {"path", "links", "backlinks", "aliases", "derivedFrom", "tags"}
(fields absent where falsy — the server filters empty values out).

CONTRACT — do not change the output shape: wiki-retract's tracer and
wiki-connect's scout Grep single notes out of the snapshot by path instead of
reading the whole file. Resolver-accurate: includes alias-mediated links a
literal text grep cannot see.

Cost model: six search_query calls regardless of vault size, because
search_query returns each note's evaluated expression value.
"""

from __future__ import annotations

import json
from typing import Any

from tooling.errors import EXIT_OK
from tooling.render import emit_json

NAME = "graph"

FIELDS = {
    "links": {"var": "links"},
    "backlinks": {"var": "backlinks"},
    "aliases": {"var": "frontmatter.aliases"},
    "derivedFrom": {"var": "frontmatter.derived-from"},
    "tags": {"var": "tags"},
}


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="vault-wide link graph as JSONL: links, backlinks, "
                                         "aliases, derived-from, tags per note")
    p.add_argument("--prefix", default="", metavar="PATH",
                   help="only include notes whose path starts with this prefix")
    p.set_defaults(run=run)


def build_graph(rest, prefix: str = "") -> dict[str, dict[str, Any]]:
    graph: dict[str, dict[str, Any]] = {
        hit["filename"]: {} for hit in rest.search_query({"var": "path"})
        if hit["filename"].startswith(prefix)
    }
    for name, expr in FIELDS.items():
        for hit in rest.search_query(expr):
            if hit["filename"] in graph:
                graph[hit["filename"]][name] = hit["result"]
    return graph


def run(ctx, args) -> int:
    graph = build_graph(ctx.rest, args.prefix)
    if ctx.as_json:
        emit_json(graph)
    else:
        for path, record in sorted(graph.items()):
            print(json.dumps({"path": path, **record}, ensure_ascii=False))
    return EXIT_OK
