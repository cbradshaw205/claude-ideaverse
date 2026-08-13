"""open — open an existing note in the Obsidian UI. The sole non-read command.

    cli.py open "PATH" [--new-leaf] [--create]

Drives the UI, not the vault's contents. The guard is the point: the raw
open_file tool answers 200 whether the note existed or not, silently spawning
an empty file on a typo'd path — which lands unlinked from any MOC and only
surfaces later as a vault-check.sh failure. This command checks existence
first and exits 1 instead; --create opts back into the raw behavior.
--new-leaf opens a new pane instead of replacing the user's current one.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json

NAME = "open"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="open an existing note in the Obsidian UI")
    p.add_argument("path")
    p.add_argument("--new-leaf", action="store_true",
                   help="open in a new pane instead of replacing the current one")
    p.add_argument("--create", action="store_true",
                   help="allow opening a path that doesn't exist yet, which makes "
                        "Obsidian create an empty note there")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    if not args.create and not ctx.rest.exists(args.path):
        raise ValueError(
            f"No such file: {args.path}\n"
            "  Obsidian would create an empty note at that path. Check the "
            "spelling (try: search --files-only), or pass --create if you "
            "really mean to make a new note."
        )
    ctx.rest.open_file(args.path, args.new_leaf)
    if ctx.as_json:
        emit_json({"opened": args.path, "newLeaf": args.new_leaf})
    else:
        print(f"opened: {args.path}" + ("  (new leaf)" if args.new_leaf else ""))
    return EXIT_OK
