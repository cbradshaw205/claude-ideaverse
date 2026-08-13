"""tags — all vault tags with usage counts (REST tag_list).

    cli.py tags [--limit N]

The vault's controlled vocabulary in one screen — wiki-query consults it when
mapping a question's words onto the vault's. Gotcha (contract): parent tags
are counted separately from nested ones (`year` vs `year/2026`), and query
--tag matching is exact, so query the full nested tag.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json, render_tags

NAME = "tags"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="all vault tags with usage counts")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    payload = ctx.rest.tag_list()
    if ctx.as_json:
        emit_json(payload)
    else:
        render_tags(payload, args.limit)
    return EXIT_OK
