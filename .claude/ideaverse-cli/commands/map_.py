"""map — document map: heading tree, blocks, frontmatter keys, version.

    cli.py map "PATH" [--json]

The read-planning companion to `read --heading`: map a note first, then read
only the section you need. Compact output annotates heading/block keys that
carry invisible duplicate-markers (Unicode Cf/Cc) so you know to copy the
exact key from --json rather than retyping what the terminal shows.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json, render_map

NAME = "map"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="document map: headings, blocks, frontmatter, version")
    p.add_argument("path")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    doc_map = ctx.rest.document_map(args.path)
    if ctx.as_json:
        emit_json(doc_map)
    else:
        render_map(doc_map)
    return EXIT_OK
