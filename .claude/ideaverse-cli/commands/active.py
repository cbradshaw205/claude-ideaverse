"""active — path of the file currently open in Obsidian.

    cli.py active
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json

NAME = "active"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="path of the file currently open in Obsidian")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    path = ctx.rest.active_file_path()
    if ctx.as_json:
        emit_json({"path": path})
    else:
        print(path)
    return EXIT_OK
