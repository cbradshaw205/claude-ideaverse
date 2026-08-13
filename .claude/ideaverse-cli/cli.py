#!/usr/bin/env python3
"""ideaverse-cli — the CAG vault's read layer over two backends.

Read-only integration surface for vault skills: ranked full-text search,
JsonLogic metadata queries, targeted section reads, document maps, listings,
tags, link graph, backlinks, MOC section extraction, and the name/alias index
— routed per command over the Obsidian CLI binary or the Local REST API
plugin's MCP server, whichever is better at the job. Stdlib only, no install.

Writes are deliberately not exposed: vault mutations go through direct file
edits so vault invariants and hooks stay in force. The one exception is
`open`, which drives the Obsidian UI rather than the vault's contents — and
it refuses paths that don't already exist.

Usage:
    python .claude/ideaverse-cli/cli.py <command> [options]
    python .claude/ideaverse-cli/cli.py <command> --help

See README.md next to this file for the full command/backend table, and
tooling/errors.py for the exit-code contract:
    0 ok, 1 tool error, 2 usage, 3 auth, 7 server unreachable (fall back to grep).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

# Run as a script from anywhere: make commands/ and tooling/ importable.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tooling import errors  # noqa: E402
from tooling.config import Config, Context  # noqa: E402
from tooling.render import configure_stdio  # noqa: E402


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ideaverse",
        description="Read-only CLI for the CAG vault (Obsidian CLI + Local REST API backends).",
        epilog="Exit codes: 0 ok, 1 tool error, 2 usage, 3 auth, 7 server unreachable.",
    )
    parser.add_argument("--host", default=None, help="REST host (default $OBSIDIAN_HOST or 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="REST port (default $OBSIDIAN_PORT or 27124)")
    parser.add_argument("--timeout", type=float, default=60.0, help="REST request timeout, seconds")
    parser.add_argument("--insecure", action="store_true", help="skip TLS verification")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="emit full-fidelity JSON instead of compact text")
    sub = parser.add_subparsers(dest="command", required=True)

    from commands import COMMAND_MODULES
    for module in COMMAND_MODULES:
        module.register(sub)
    return parser


def build_context(args: argparse.Namespace) -> Context:
    config = Config(timeout=args.timeout, insecure=args.insecure)
    if args.host:
        config.host = args.host
    if args.port:
        config.port = args.port
    return Context(config, as_json=args.as_json)


def main() -> int:
    configure_stdio()
    args = make_parser().parse_args()
    try:
        return args.run(build_context(args), args)
    except (errors.ServerUnreachable, errors.AuthError, errors.ToolError,
            errors.CliUnavailable, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return errors.resolve_exit(error)
    except OSError as error:
        # Downstream closed the pipe (e.g. `graph | head`). Windows raises
        # EINVAL where posix raises BrokenPipeError. Detach stdout so the
        # interpreter's shutdown flush doesn't print "Exception ignored".
        import errno
        if isinstance(error, BrokenPipeError) or error.errno in (errno.EPIPE, errno.EINVAL):
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            return errors.EXIT_OK
        raise


if __name__ == "__main__":
    sys.exit(main())
