"""read — read a file, or one targeted section of it (REST vault_read).

    cli.py read "PATH" [--heading LEVEL1 LEVEL2 ... | --block ID | --key NAME]

Heading targets are a PATH, one argument per level, from the top-level heading
down — a single top-level heading is still a one-element path. Duplicate
sibling headings carry invisible marker suffixes; copy the exact key from
`map --json`, never retype it. This targeted read is the token-efficiency
primitive: map a note, then read only the section that matters.
"""

from __future__ import annotations

from tooling.errors import EXIT_OK
from tooling.render import emit_json

NAME = "read"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="read a file, or one targeted section of it")
    p.add_argument("path")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--heading", nargs="+", metavar="TEXT",
                       help="heading path, one argument per level")
    group.add_argument("--block", metavar="ID", help="block reference id, without '^'")
    group.add_argument("--key", metavar="NAME", help="frontmatter key")
    p.set_defaults(run=run)


def run(ctx, args) -> int:
    if args.heading is not None:
        result = ctx.rest.read(args.path, "heading", args.heading)
    elif args.block is not None:
        if not args.block:
            raise ValueError("--block requires a non-empty id")
        result = ctx.rest.read(args.path, "block", args.block)
    elif args.key is not None:
        if not args.key:
            raise ValueError("--key requires a non-empty frontmatter key")
        result = ctx.rest.read(args.path, "frontmatter", args.key)
    else:
        result = ctx.rest.read(args.path)

    if ctx.as_json:
        emit_json(result)
    elif isinstance(result, str):
        print(result)
    else:
        emit_json(result)
    return EXIT_OK
