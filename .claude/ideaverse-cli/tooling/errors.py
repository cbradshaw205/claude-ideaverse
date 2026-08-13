"""Exit-code contract and exception hierarchy for ideaverse-cli.

The exit codes are a stable contract that vault skills branch on — several
SKILL.md files document "on exit 7, fall back to grep". Do not renumber.

    0  success
    1  tool or protocol error (file not found, invalid query, CLI-binary error)
    2  usage error (argparse)
    3  authentication failed
    7  server unreachable — Obsidian not running; skills fall back to grep/Read

Known collision (documented, deliberate): `.claude/scripts/ingest-lock.sh` uses
exit 3 to mean "lock held by someone else". Same number, unrelated meaning.
Never branch on a bare exit code across tools.
"""

from __future__ import annotations

EXIT_OK = 0
EXIT_TOOL_ERROR = 1
EXIT_USAGE = 2
EXIT_AUTH = 3
EXIT_UNREACHABLE = 7


class ServerUnreachable(RuntimeError):
    """Obsidian isn't running or the plugin's server isn't listening."""


class AuthError(RuntimeError):
    """The API key was rejected or is missing."""


class ToolError(RuntimeError):
    """A JSON-RPC error frame, MCP tool error, or a real CLI-binary error."""


class CliUnavailable(RuntimeError):
    """The `obsidian` binary is not on PATH / not runnable.

    Internal signal: commands with a REST fallback catch it and degrade;
    commands without one convert it to ToolError before main() sees it.
    Never maps to exit 7 — 7 means "Obsidian not running, grep instead",
    and the REST server may still be answering.
    """


def resolve_exit(error: BaseException) -> int:
    """Map an exception to the contract exit code (used by cli.py's guard)."""
    if isinstance(error, ServerUnreachable):
        return EXIT_UNREACHABLE
    if isinstance(error, AuthError):
        return EXIT_AUTH
    return EXIT_TOOL_ERROR
