#!/usr/bin/env python3
"""Obsidian Local REST API — production MCP client and CLI for the CAG vault.

Read-only integration surface for vault skills: full-text and JsonLogic search,
targeted section reads, document maps, listings, and tags — all over the
plugin's MCP server (Streamable HTTP), stdlib only.

Designed to be shelled out to by skills. Output is compact and line-oriented
by default; pass --json for full-fidelity JSON. Writes are deliberately not
exposed: vault mutations go through direct file edits so vault invariants and
hooks stay in force. The one exception is `open`, which drives the Obsidian UI
rather than the vault's contents -- and it refuses to run unless the file
already exists, so it cannot create a note behind the invariants' back.

Usage:
    python .claude/scripts/obsidian_mcp.py status
    python .claude/scripts/obsidian_mcp.py search "context engineering" --limit 5
    python .claude/scripts/obsidian_mcp.py search "eval harness" --files-only
    python .claude/scripts/obsidian_mcp.py query --tag ai-engineering
    python .claude/scripts/obsidian_mcp.py query --folder "wiki/Legal" --frontmatter status=active
    python .claude/scripts/obsidian_mcp.py query --links-to "wiki/AI Engineering/Context Engineering.md"
    python .claude/scripts/obsidian_mcp.py query '{"in": ["myTag", {"var": "tags"}]}'
    python .claude/scripts/obsidian_mcp.py map "wiki/AI Engineering/Context Engineering.md"
    python .claude/scripts/obsidian_mcp.py graph --prefix wiki/ > link-graph.json
    python .claude/scripts/obsidian_mcp.py read "wiki/Legal/Personal Liability Protection.md" --heading "Relevance to CAG"
    python .claude/scripts/obsidian_mcp.py read "CLAUDE.md" --key tags
    python .claude/scripts/obsidian_mcp.py ls "wiki/Finance"
    python .claude/scripts/obsidian_mcp.py tags
    python .claude/scripts/obsidian_mcp.py active
    python .claude/scripts/obsidian_mcp.py open "wiki/Legal/Legal MOC.md" --new-leaf
    python .claude/scripts/obsidian_mcp.py tools

Configuration (environment overrides the plugin's own data.json):
    OBSIDIAN_API_KEY    bearer token (default: read from the plugin's data.json)
    OBSIDIAN_HOST       default 127.0.0.1
    OBSIDIAN_PORT       default 27124

Exit codes (stable contract for skills):
    0  success
    1  tool or protocol error (file not found, invalid query, ...)
    2  usage error (argparse)
    3  authentication failed
    7  server unreachable — Obsidian not running; fall back to grep/Read
"""

from __future__ import annotations

import argparse
import json
import os
import ssl
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

VAULT_ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DATA = VAULT_ROOT / ".obsidian" / "plugins" / "obsidian-local-rest-api" / "data.json"
PROTOCOL_VERSION = "2025-06-18"

EXIT_TOOL_ERROR = 1
EXIT_AUTH = 3
EXIT_UNREACHABLE = 7


# ------------------------------------------------------------------ exceptions


class ServerUnreachable(RuntimeError):
    """Obsidian isn't running or the plugin's server isn't listening."""


class AuthError(RuntimeError):
    """The API key was rejected."""


class McpError(RuntimeError):
    """A JSON-RPC error frame or MCP tool error came back instead of a result."""


# ----------------------------------------------------------------------- config


def load_plugin_config() -> dict[str, Any]:
    if not PLUGIN_DATA.exists():
        return {}
    with PLUGIN_DATA.open(encoding="utf-8") as handle:
        return json.load(handle)


def resolve_api_key(config: dict[str, Any]) -> str:
    key = os.environ.get("OBSIDIAN_API_KEY") or config.get("apiKey")
    if not key:
        raise AuthError(
            "No API key: set $OBSIDIAN_API_KEY, or enable the plugin in Obsidian "
            "(Settings -> Local REST API with MCP) so it writes its data.json."
        )
    return key


def build_ssl_context(config: dict[str, Any], insecure: bool = False) -> ssl.SSLContext:
    """Verify TLS against the plugin's own self-signed cert (generated CA:TRUE
    with a SAN of IP 127.0.0.1, so it validates as its own root)."""
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context

    pem = (config.get("crypto") or {}).get("cert")
    if not pem:
        raise AuthError("No certificate in the plugin config; re-run with --insecure.")
    return ssl.create_default_context(cadata=pem)


# ------------------------------------------------------------------- mcp client


class ObsidianMcp:
    """MCP Streamable HTTP client for the Obsidian Local REST API plugin.

    Sessions are established lazily on the first tool call and re-established
    transparently once if the server has dropped the session (e.g. Obsidian
    restarted between calls).
    """

    def __init__(self, api_key: str, ssl_context: ssl.SSLContext,
                 host: str = "127.0.0.1", port: int = 27124, timeout: float = 60.0) -> None:
        self.base_url = f"https://{host}:{port}"
        self.api_key = api_key
        self.ssl_context = ssl_context
        self.timeout = timeout
        self.session_id: str | None = None
        self.server_info: dict[str, Any] = {}
        self._next_id = 0

    # -- transport ----------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            # Enforced by the server with a 406: both types must be acceptable.
            "Accept": "application/json, text/event-stream",
        }
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        return headers

    def _post(self, payload: dict[str, Any]) -> tuple[str, dict[str, str]]:
        request = urllib.request.Request(
            f"{self.base_url}/mcp/",
            data=json.dumps(payload).encode("utf-8"),
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, context=self.ssl_context,
                                        timeout=self.timeout) as response:
                return response.read().decode("utf-8"), {k.lower(): v for k, v in response.headers.items()}
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")
            if error.code == 401:
                raise AuthError("API key rejected (HTTP 401).") from error
            if error.code == 404:
                # Session evaporated (Obsidian restarted). Signal for one retry.
                raise _SessionLost(body) from error
            raise McpError(f"HTTP {error.code}: {body[:500]}") from error
        except urllib.error.URLError as error:
            raise ServerUnreachable(
                f"Cannot reach {self.base_url}: {error.reason}. "
                "Is Obsidian running with the Local REST API plugin enabled?"
            ) from error

    @staticmethod
    def _parse_frame(body: str) -> dict[str, Any] | None:
        """Extract the JSON-RPC frame from an SSE body, or parse bare JSON.

        The live server (v5.1.0) answers every POST as text/event-stream, but
        the spec leaves the mode open — handle both. SSE events are separated
        by blank lines; an event's payload is its data: lines joined by \\n.
        """
        body = body.strip()
        if not body:
            return None
        if not body.startswith(("event:", "data:", ":", "id:", "retry:")):
            return json.loads(body)
        for event in body.split("\n\n"):
            data_lines = [line[5:].lstrip() for line in event.splitlines()
                          if line.startswith("data:")]
            if not data_lines:
                continue
            frame = json.loads("\n".join(data_lines))
            if isinstance(frame, dict) and "jsonrpc" in frame:
                return frame
        return None

    # -- protocol -----------------------------------------------------------

    def _rpc(self, method: str, params: dict[str, Any] | None = None) -> Any:
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": self._next_id, "method": method}
        if params is not None:
            payload["params"] = params

        body, headers = self._post(payload)
        if self.session_id is None:
            self.session_id = headers.get("mcp-session-id")

        frame = self._parse_frame(body)
        if frame is None:
            raise McpError(f"Empty response to {method}")
        if "error" in frame:
            raise McpError(f"{method}: {frame['error'].get('message', json.dumps(frame['error']))}")
        return frame.get("result")

    def _notify(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method})

    def connect(self) -> dict[str, Any]:
        self.session_id = None
        result = self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "cag-obsidian-mcp", "version": "1.0"},
        })
        # Not enforced by this server, but required by the MCP protocol.
        self._notify("notifications/initialized")
        self.server_info = result or {}
        return self.server_info

    def _ensure_session(self) -> None:
        if self.session_id is None:
            self.connect()

    def list_tools(self) -> list[dict[str, Any]]:
        self._ensure_session()
        return self._rpc("tools/list").get("tools", [])

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        """Call a tool, transparently re-establishing a dropped session once."""
        self._ensure_session()
        params = {"name": name, "arguments": arguments or {}}
        try:
            result = self._rpc("tools/call", params)
        except _SessionLost:
            self.connect()
            result = self._rpc("tools/call", params)

        if result.get("isError"):
            raise McpError(_tool_error_text(result))
        if "structuredContent" in result:
            return result["structuredContent"]
        for block in result.get("content", []):
            if block.get("type") == "text":
                try:
                    return json.loads(block["text"])
                except json.JSONDecodeError:
                    return block["text"]
        return result

    # -- read-side wrappers ---------------------------------------------------

    def search_simple(self, query: str, context_length: int = 100) -> list[dict[str, Any]]:
        return _as_list(self.call_tool("search_simple",
                                       {"query": query, "contextLength": context_length}))

    def search_query(self, jsonlogic: dict[str, Any]) -> list[dict[str, Any]]:
        return _as_list(self.call_tool("search_query", {"query": jsonlogic}))

    def read(self, path: str, target_type: str | None = None,
             target: str | list[str] | None = None) -> Any:
        args: dict[str, Any] = {"path": path}
        if target_type:
            args["targetType"] = target_type
            args["target"] = target
        return self.call_tool("vault_read", args)

    def document_map(self, path: str) -> dict[str, Any]:
        return self.call_tool("vault_get_document_map", {"path": path})

    def vault_list(self, path: str = "") -> list[str]:
        return _as_list(self.call_tool("vault_list", {"path": path} if path else {}))

    def tag_list(self) -> Any:
        return self.call_tool("tag_list")

    def active_file_path(self) -> str:
        result = self.call_tool("active_file_get_path")
        if isinstance(result, dict):
            return result.get("path", str(result))
        return str(result)

    def exists(self, path: str) -> bool:
        """Server-side existence check. Uses the document map rather than a
        local stat so it stays correct when --host points elsewhere, and rather
        than vault_read so it doesn't drag the whole file back."""
        try:
            self.document_map(path)
            return True
        except McpError as error:
            if "not found" in str(error).lower():
                return False
            raise  # a real failure; don't report it as a missing file

    # -- ui side (drives Obsidian, not the vault's contents) ------------------

    def open_file(self, path: str, new_leaf: bool = False) -> Any:
        args: dict[str, Any] = {"path": path}
        if new_leaf:
            args["newLeaf"] = True
        return self.call_tool("open_file", args)


class _SessionLost(Exception):
    """HTTP 404 from /mcp/: the server no longer knows our session."""


def _tool_error_text(result: dict[str, Any]) -> str:
    for block in result.get("content", []):
        if block.get("type") == "text":
            return block["text"]
    return json.dumps(result)


def _as_list(payload: Any) -> list[Any]:
    """Tools may return a bare list or wrap it under a results-style key."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("results", "matches", "files", "items", "tags", "entries"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


# ------------------------------------------------------------------- rest status


def server_status(ssl_context: ssl.SSLContext, api_key: str | None,
                  host: str, port: int) -> dict[str, Any]:
    """GET / — health check plus API-key validation via the `authenticated` flag."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    request = urllib.request.Request(f"https://{host}:{port}/", headers=headers)
    try:
        with urllib.request.urlopen(request, context=ssl_context, timeout=10) as response:
            return json.load(response)
    except urllib.error.URLError as error:
        raise ServerUnreachable(f"Cannot reach https://{host}:{port}/: "
                                f"{getattr(error, 'reason', error)}") from error


# --------------------------------------------------------------- query building


def build_jsonlogic(args: argparse.Namespace) -> dict[str, Any]:
    """Compose a JsonLogic expression from shorthand flags and/or a raw JSON arg.

    Multiple conditions AND together. Values in KEY=VALUE are parsed as JSON
    when possible so `--frontmatter priority=1` compares numerically.
    """
    import re as _re

    conditions: list[dict[str, Any]] = []
    if args.expr:
        raw = json.loads(args.expr)
        if not isinstance(raw, dict):
            raise ValueError("JsonLogic expression must be a JSON object")
        conditions.append(raw)
    for tag in args.tag or []:
        conditions.append({"in": [tag, {"var": "tags"}]})
    for folder in args.folder or []:
        prefix = folder.rstrip("/") + "/"
        conditions.append({"regexp": ["^" + _re.escape(prefix), {"var": "path"}]})
    for spec in args.frontmatter or []:
        key, sep, value = spec.partition("=")
        var = {"var": f"frontmatter.{key}"}
        if not sep:
            conditions.append({"!!": var})
        else:
            try:
                parsed = json.loads(value)
            except json.JSONDecodeError:
                parsed = value
            conditions.append({"==": [var, parsed]})
    for path in args.links_to or []:
        conditions.append({"in": [path, {"var": "links"}]})

    if not conditions:
        raise ValueError("No query given: pass a JsonLogic object and/or shorthand flags "
                         "(--tag, --folder, --frontmatter, --links-to).")
    return conditions[0] if len(conditions) == 1 else {"and": conditions}


# --------------------------------------------------------------------- rendering


def _emit_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def render_search(results: list[dict[str, Any]], limit: int, files_only: bool) -> None:
    for hit in results[:limit]:
        filename = hit.get("filename", "?")
        if files_only:
            print(filename)
            continue
        score = hit.get("score")
        print(f"{score}\t{filename}" if score is not None else filename)
        for match in (hit.get("matches") or [])[:2]:
            snippet = " ".join((match.get("context") or "").split())
            if len(snippet) > 160:
                snippet = snippet[:157] + "..."
            print(f"    {snippet}")
    if len(results) > limit:
        print(f"# ... and {len(results) - limit} more (raise --limit)")


def render_query(results: list[Any], limit: int) -> None:
    for hit in results[:limit]:
        print(hit.get("filename", hit) if isinstance(hit, dict) else hit)
    if len(results) > limit:
        print(f"# ... and {len(results) - limit} more (raise --limit)")


def _annotate_invisible(key: str) -> str:
    """Duplicate headings/blocks carry non-printable marker suffixes that a
    terminal renders invisibly; flag them so the reader knows to use --json."""
    if any(unicodedata.category(ch) in ("Cf", "Cc") for ch in key):
        return key + "  [has invisible dup-marker: copy exact key from --json]"
    return key


def render_map(doc_map: dict[str, Any]) -> None:
    print(f"version: {doc_map.get('version')}")
    fields = doc_map.get("frontmatterFields") or []
    print(f"frontmatter: {', '.join(fields) if fields else '(none)'}")
    blocks = doc_map.get("blocks") or []
    print(f"blocks: {', '.join(_annotate_invisible(b) for b in blocks) if blocks else '(none)'}")
    print("headings:")

    def walk(tree: dict[str, Any], depth: int) -> None:
        for key, children in tree.items():
            print("  " * depth + "  " + _annotate_invisible(key))
            if isinstance(children, dict):
                walk(children, depth + 1)

    headings = doc_map.get("headings") or {}
    if headings:
        walk(headings, 0)
    else:
        print("  (none)")


def render_tags(payload: Any, limit: int) -> None:
    entries = _as_list(payload)
    rows: list[tuple[str, Any]] = []
    for entry in entries:
        if isinstance(entry, dict):
            name = entry.get("tag") or entry.get("name") or "?"
            rows.append((name, entry.get("count", entry.get("usages", ""))))
        else:
            rows.append((str(entry), ""))
    rows.sort(key=lambda r: (-(r[1] if isinstance(r[1], (int, float)) else 0), r[0]))
    for name, count in rows[:limit]:
        print(f"{count}\t{name}" if count != "" else name)
    if len(rows) > limit:
        print(f"# ... and {len(rows) - limit} more (raise --limit)")


# ------------------------------------------------------------------------- main


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="obsidian_mcp",
        description="Read-only MCP client for the Obsidian Local REST API plugin.",
        epilog="Exit codes: 0 ok, 1 tool error, 2 usage, 3 auth, 7 server unreachable.",
    )
    parser.add_argument("--host", default=os.environ.get("OBSIDIAN_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("OBSIDIAN_PORT", "27124")))
    parser.add_argument("--timeout", type=float, default=60.0, help="request timeout, seconds")
    parser.add_argument("--insecure", action="store_true", help="skip TLS verification")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="emit full-fidelity JSON instead of compact text")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="server reachability + auth check (GET /)")
    sub.add_parser("tools", help="list the MCP tools the server exposes")
    sub.add_parser("active", help="path of the file currently open in Obsidian")

    p = sub.add_parser("open", help="open an existing note in the Obsidian UI")
    p.add_argument("path")
    p.add_argument("--new-leaf", action="store_true",
                   help="open in a new pane instead of replacing the current one")
    p.add_argument("--create", action="store_true",
                   help="allow opening a path that doesn't exist yet, which makes "
                        "Obsidian create an empty note there")
    sub.add_parser("tags", help="all vault tags with usage counts").add_argument(
        "--limit", type=int, default=50)

    p = sub.add_parser("search", help="full-text search (search_simple)")
    p.add_argument("query")
    p.add_argument("--context", type=int, default=100, help="context chars per match")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--files-only", action="store_true", help="print matching paths only")

    p = sub.add_parser("query", help="JsonLogic metadata search (search_query)")
    p.add_argument("expr", nargs="?", help="raw JsonLogic expression as a JSON object")
    p.add_argument("--tag", action="append", help="notes carrying this tag (repeatable)")
    p.add_argument("--folder", action="append", help="notes under this folder (repeatable)")
    p.add_argument("--frontmatter", action="append", metavar="KEY[=VALUE]",
                   help="notes where the key exists / equals VALUE (repeatable)")
    p.add_argument("--links-to", action="append", metavar="PATH",
                   help="notes linking to this vault-relative path (repeatable)")
    p.add_argument("--limit", type=int, default=50)
    p.add_argument("--show-logic", action="store_true",
                   help="print the composed JsonLogic to stderr")

    p = sub.add_parser("read", help="read a file, or one targeted section of it")
    p.add_argument("path")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--heading", nargs="+", metavar="TEXT",
                       help="heading path, one argument per level")
    group.add_argument("--block", metavar="ID", help="block reference id, without '^'")
    group.add_argument("--key", metavar="NAME", help="frontmatter key")

    sub.add_parser("map", help="document map: headings, blocks, frontmatter, version") \
        .add_argument("path")

    p = sub.add_parser("ls", help="list a vault directory (default: root)")
    p.add_argument("path", nargs="?", default="")

    p = sub.add_parser("graph", help="vault-wide link graph as JSON: links, backlinks, "
                                     "aliases, derived-from, tags per note")
    p.add_argument("--prefix", default="", metavar="PATH",
                   help="only include notes whose path starts with this prefix")

    return parser


def run(args: argparse.Namespace) -> int:
    config = load_plugin_config()
    ssl_context = build_ssl_context(config, args.insecure)

    if args.command == "status":
        api_key = os.environ.get("OBSIDIAN_API_KEY") or config.get("apiKey")
        info = server_status(ssl_context, api_key, args.host, args.port)
        if args.as_json:
            _emit_json(info)
        else:
            versions = info.get("versions", {})
            print(f"service: {info.get('service')}")
            print(f"plugin: {versions.get('self')}  obsidian-api: {versions.get('obsidian')}")
            print(f"authenticated: {info.get('authenticated')}")
        if not info.get("authenticated"):
            print("error: API key missing or rejected", file=sys.stderr)
            return EXIT_AUTH
        return 0

    client = ObsidianMcp(resolve_api_key(config), ssl_context,
                         host=args.host, port=args.port, timeout=args.timeout)

    if args.command == "tools":
        tools = client.list_tools()
        if args.as_json:
            _emit_json(tools)
        else:
            for tool in tools:
                first_line = (tool.get("description") or "").split("\n")[0]
                print(f"{tool['name']:<24} {first_line}")

    elif args.command == "search":
        results = client.search_simple(args.query, args.context)
        _emit_json(results[:args.limit]) if args.as_json else render_search(
            results, args.limit, args.files_only)

    elif args.command == "query":
        logic = build_jsonlogic(args)
        if args.show_logic:
            print(json.dumps(logic), file=sys.stderr)
        results = client.search_query(logic)
        _emit_json(results[:args.limit]) if args.as_json else render_query(results, args.limit)

    elif args.command == "read":
        if args.heading is not None:
            result = client.read(args.path, "heading", args.heading)
        elif args.block is not None:
            if not args.block:
                raise ValueError("--block requires a non-empty id")
            result = client.read(args.path, "block", args.block)
        elif args.key is not None:
            if not args.key:
                raise ValueError("--key requires a non-empty frontmatter key")
            result = client.read(args.path, "frontmatter", args.key)
        else:
            result = client.read(args.path)
        if args.as_json:
            _emit_json(result)
        elif isinstance(result, str):
            print(result)
        else:
            _emit_json(result)

    elif args.command == "map":
        doc_map = client.document_map(args.path)
        _emit_json(doc_map) if args.as_json else render_map(doc_map)

    elif args.command == "ls":
        entries = client.vault_list(args.path)
        _emit_json(entries) if args.as_json else print("\n".join(entries))

    elif args.command == "graph":
        # search_query returns each note's evaluated expression value, so the
        # whole graph costs six server calls regardless of vault size. Notes
        # where a field is empty/absent are filtered server-side (falsy) and
        # simply lack that key here.
        fields = {
            "links": {"var": "links"},
            "backlinks": {"var": "backlinks"},
            "aliases": {"var": "frontmatter.aliases"},
            "derivedFrom": {"var": "frontmatter.derived-from"},
            "tags": {"var": "tags"},
        }
        graph: dict[str, dict[str, Any]] = {
            hit["filename"]: {} for hit in client.search_query({"var": "path"})
            if hit["filename"].startswith(args.prefix)
        }
        for name, expr in fields.items():
            for hit in client.search_query(expr):
                if hit["filename"] in graph:
                    graph[hit["filename"]][name] = hit["result"]
        if args.as_json:
            _emit_json(graph)
        else:
            # JSONL, one note per line: a Grep-only consumer (e.g. the
            # retraction tracer) can slice out single notes by path instead of
            # reading the whole snapshot.
            for path, record in sorted(graph.items()):
                print(json.dumps({"path": path, **record}, ensure_ascii=False))

    elif args.command == "tags":
        payload = client.tag_list()
        _emit_json(payload) if args.as_json else render_tags(payload, args.limit)

    elif args.command == "active":
        path = client.active_file_path()
        _emit_json({"path": path}) if args.as_json else print(path)

    elif args.command == "open":
        # open_file creates the note when the path misses, and answers 200
        # either way -- so a typo silently spawns an empty file that no MOC
        # references and vault-check.sh then flags. Guard by default.
        if not args.create and not client.exists(args.path):
            raise ValueError(
                f"No such file: {args.path}\n"
                "  Obsidian would create an empty note at that path. Check the "
                "spelling (try: search --files-only), or pass --create if you "
                "really mean to make a new note."
            )
        client.open_file(args.path, args.new_leaf)
        if args.as_json:
            _emit_json({"opened": args.path, "newLeaf": args.new_leaf})
        else:
            print(f"opened: {args.path}" + ("  (new leaf)" if args.new_leaf else ""))

    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):  # cp1252 consoles can't print vault glyphs
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    args = make_parser().parse_args()
    try:
        return run(args)
    except ServerUnreachable as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_UNREACHABLE
    except AuthError as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_AUTH
    except (McpError, ValueError, json.JSONDecodeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return EXIT_TOOL_ERROR


if __name__ == "__main__":
    sys.exit(main())
