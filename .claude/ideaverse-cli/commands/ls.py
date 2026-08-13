"""ls — list a vault directory (REST vault_list).

    cli.py ls [DIR]

Directories end with '/'. Gotcha (contract): a directory whose only contents
are dotfiles (e.g. .gitkeep) does not appear at all — empty folders are
invisible to the index.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json

NAME = "ls"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="list a vault directory (default: root)")
    p.add_argument("path", nargs="?", default="")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    entries = ctx.rest.vault_list(args.path)
    if ctx.as_json:
        emit_json(entries)
    else:
        print("\n".join(entries))
    return EXIT_OK
