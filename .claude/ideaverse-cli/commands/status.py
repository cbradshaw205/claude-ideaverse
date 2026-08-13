"""status — reachability and auth check for both backends.

    cli.py status [--json]

REST (GET /) is authoritative for the exit code: 0 reachable+authenticated,
3 reachable but key rejected/missing, 7 unreachable. The Obsidian CLI binary's
availability is reported as extra lines but never changes the exit code — the
skills' "exit 7 -> grep fallback" contract is defined against REST only.

Also verifies vault identity when the binary answers: `obsidian vault` must
report this vault's path, guarding against the binary silently targeting a
different vault (it routes by NAME, not path).
"""

from __future__ import annotations

import os
import sys

from tooling.config import VAULT_ROOT
from tooling.errors import EXIT_AUTH, EXIT_OK
from tooling.render import emit_json
from tooling.rest import server_status

NAME = "status"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="server reachability + auth check (both backends)")
    p.set_defaults(run=run)


def _cli_status(ctx) -> dict:
    """Best-effort probe of the obsidian binary; never raises."""
    from tooling.obsidian_cli import run_obsidian
    from tooling.errors import CliUnavailable, ToolError
    try:
        version = run_obsidian(ctx, "version").strip()
        vault_info = run_obsidian(ctx, "vault", {"info": "path"}).strip()
        return {
            "available": True,
            "version": version,
            "vaultPath": vault_info,
            "vaultMatches": os.path.normcase(vault_info) == os.path.normcase(str(VAULT_ROOT)),
        }
    except (CliUnavailable, ToolError, Exception) as error:  # noqa: BLE001 — status must not die on the optional backend
        return {"available": False, "error": str(error)}


def run(ctx, args) -> int:
    api_key = os.environ.get("OBSIDIAN_API_KEY") or ctx.plugin_config.get("apiKey")
    info = server_status(ctx.ssl_context(), api_key, ctx.config.host, ctx.config.port)
    cli = _cli_status(ctx)

    if ctx.as_json:
        emit_json({"rest": info, "obsidianCli": cli})
    else:
        versions = info.get("versions", {})
        print(f"service: {info.get('service')}")
        print(f"plugin: {versions.get('self')}  obsidian-api: {versions.get('obsidian')}")
        print(f"authenticated: {info.get('authenticated')}")
        if cli.get("available"):
            match = "ok" if cli.get("vaultMatches") else f"MISMATCH ({cli.get('vaultPath')})"
            print(f"obsidian-cli: {cli.get('version')}  vault: {match}")
        else:
            print(f"obsidian-cli: unavailable ({cli.get('error')})")

    if not info.get("authenticated"):
        print("error: API key missing or rejected", file=sys.stderr)
        return EXIT_AUTH
    return EXIT_OK
