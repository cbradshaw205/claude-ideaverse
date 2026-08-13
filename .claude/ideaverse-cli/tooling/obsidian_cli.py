"""Subprocess wrapper for the Obsidian CLI binary (Obsidian.com launcher).

The binary is fast and its search ranking beats the REST engine, but it is
hazardous plumbing:

- It ALWAYS exits 0. Errors are `Error: ...` strings on stdout.
- Its command surface includes mutating and code-executing commands
  (`delete`, `append`, `move`, `plugin:install`, `eval`, `dev:cdp`). This is
  a read-only tool, so run_obsidian() enforces a hardcoded allowlist — no
  code path may reach the dangerous commands, even via a bug.
- It routes by vault NAME (the active vault by default, which may not be this
  one) — every call pins vault="<name>" explicitly.
- Its behavior when the Obsidian app is closed is undefined (may error, hang,
  or launch the GUI); the timeout plus the error-mapping state machine below
  bound the damage without needing to know the failure text.

Error mapping (the state machine, see also README):
    binary missing        -> CliUnavailable (callers fall back to REST or exit 1;
                             NEVER exit 7 — REST may still be answering)
    Error:/timeout/garbage-> known-real pattern ("not found"...) -> ToolError (1)
                             else probe REST GET /:
                                 unreachable -> ServerUnreachable (7)
                                 reachable   -> ToolError (1)
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from typing import Any, Mapping, Sequence

from tooling.errors import CliUnavailable, ServerUnreachable, ToolError

# Read-only surface only. Never extend this with mutating or code-executing
# commands (append/create/delete/move/rename/eval/dev:*/plugin:install/...).
ALLOWED = {
    "search", "search:context", "backlinks", "links", "tags", "tag",
    "files", "folders", "properties", "property:read", "outline", "aliases",
    "read", "file", "vault", "vaults", "version", "orphans", "deadends",
    "unresolved", "wordcount",
}

# Error texts that are definitely a real answer from a running app — cheap
# gate that skips the REST probe for the common case.
KNOWN_REAL_PATTERNS = ("not found", "no such", "does not exist", "not a folder",
                       "invalid", "requires")


def _resolve_binary(config) -> str:
    resolved = shutil.which(config.obsidian_bin)
    if not resolved:
        raise CliUnavailable(
            f"obsidian CLI binary {config.obsidian_bin!r} not on PATH "
            "(set $OBSIDIAN_CLI_BIN to override)")
    return resolved


def _build_invocation(binary: str, command: str, params: Mapping[str, str],
                      flags: Sequence[str]) -> str | list[str]:
    """Build the subprocess invocation.

    Obsidian's parser wants key="multi word" — but subprocess's list2cmdline
    would quote the WHOLE token ("key=multi word"), which the parser may not
    accept. On Windows a plain string passes to CreateProcess verbatim, so we
    build it by hand; on posix a token list is correct.
    """
    for value in params.values():
        if '"' in value:
            raise ToolError(f'obsidian CLI values cannot contain double quotes: {value!r}')
    if sys.platform == "win32":
        parts = [f'"{binary}"', command]
        parts += [f'{key}="{value}"' for key, value in params.items()]
        parts += list(flags)
        return " ".join(parts)
    return [binary, command] + [f"{key}={value}" for key, value in params.items()] + list(flags)


def run_obsidian(ctx, command: str, params: Mapping[str, str] | None = None,
                 flags: Sequence[str] = ()) -> str:
    """Run an allowlisted obsidian command pinned to this vault; return stdout.

    Raises CliUnavailable (binary missing), ToolError (real error), or
    ServerUnreachable (Obsidian appears closed) per the state machine.
    """
    if command not in ALLOWED:
        raise ToolError(f"obsidian command {command!r} is not on the read-only allowlist")
    binary = _resolve_binary(ctx.config)
    params = dict(params or {})
    params["vault"] = ctx.config.vault_name

    try:
        proc = subprocess.run(
            _build_invocation(binary, command, params, flags),
            capture_output=True, encoding="utf-8", errors="replace",
            timeout=ctx.config.cli_timeout,
        )
    except FileNotFoundError as error:
        raise CliUnavailable(f"cannot run {binary!r}: {error}") from error
    except subprocess.TimeoutExpired as error:
        raise map_failure(ctx, f"timed out after {ctx.config.cli_timeout}s "
                               "(is the Obsidian app running?)") from error

    stdout = proc.stdout or ""
    first_line = next((line for line in stdout.splitlines() if line.strip()), "")
    if proc.returncode != 0 or first_line.startswith("Error:"):
        raise map_failure(ctx, first_line or (proc.stderr or "").strip()
                          or f"exit code {proc.returncode} with no output")
    return stdout


def run_obsidian_json(ctx, command: str, params: Mapping[str, str] | None = None,
                      flags: Sequence[str] = ()) -> Any:
    """run_obsidian + format=json + parse; unparseable output enters the
    failure path (the binary reports errors as plain text even under
    format=json, so garbage here means something went wrong)."""
    params = dict(params or {})
    params["format"] = "json"
    stdout = run_obsidian(ctx, command, params, flags)
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        raise map_failure(ctx, f"expected JSON from `obsidian {command}`, got: "
                               f"{stdout.strip()[:200]}")


def map_failure(ctx, error_text: str) -> Exception:
    """Decide what a CLI-binary failure means (returns the exception to raise).

    The binary can't distinguish "that path doesn't exist" from "the app is
    closed" for us — both are text on stdout with exit 0. Known-real patterns
    short-circuit; anything else is disambiguated by probing the REST server:
    if it answers, Obsidian is running and the error is real (exit 1); if not,
    Obsidian is closed (exit 7, the skills' grep-fallback signal).
    """
    lowered = error_text.lower()
    if any(pattern in lowered for pattern in KNOWN_REAL_PATTERNS):
        return ToolError(error_text)
    if ctx.probe_rest():
        return ToolError(error_text)
    return ServerUnreachable(
        f"Obsidian appears closed — CLI backend said {error_text!r} "
        "and the REST server is down")
