"""MCP Streamable-HTTP client for the Obsidian Local REST API plugin.

Fresh implementation for ideaverse-cli (ported from the proven transport in
the predecessor script, not imported from it). Protocol facts this encodes:

- POST https://host:port/mcp/ with JSON-RPC 2.0 frames.
- Accept must offer BOTH "application/json" and "text/event-stream" — the
  server enforces this with a 406.
- The live plugin (v5.1.0) answers every POST as an SSE body; the spec leaves
  the mode open, so bare JSON is parsed too.
- The session id arrives in the `mcp-session-id` response header on the first
  call and is echoed back as `Mcp-Session-Id` (+ MCP-Protocol-Version).
- HTTP 401 -> AuthError; HTTP 404 -> session lost (Obsidian restarted), which
  call_tool() retries exactly once after reconnecting; URLError -> unreachable.
- `status` is NOT MCP: plain GET / returns service/versions/authenticated.
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from typing import Any

from tooling.config import PROTOCOL_VERSION
from tooling.errors import AuthError, ServerUnreachable, ToolError


class _SessionLost(Exception):
    """HTTP 404 from /mcp/: the server no longer knows our session."""


class RestClient:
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
                return (response.read().decode("utf-8"),
                        {k.lower(): v for k, v in response.headers.items()})
        except urllib.error.HTTPError as error:
            body = error.read().decode("utf-8", "replace")
            if error.code == 401:
                raise AuthError("API key rejected (HTTP 401).") from error
            if error.code == 404:
                raise _SessionLost(body) from error
            raise ToolError(f"HTTP {error.code}: {body[:500]}") from error
        except urllib.error.URLError as error:
            raise ServerUnreachable(
                f"Cannot reach {self.base_url}: {error.reason}. "
                "Is Obsidian running with the Local REST API plugin enabled?"
            ) from error

    @staticmethod
    def _parse_frame(body: str) -> dict[str, Any] | None:
        """Extract the JSON-RPC frame from an SSE body, or parse bare JSON.

        SSE events are separated by blank lines; an event's payload is its
        data: lines joined by \\n.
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
            raise ToolError(f"Empty response to {method}")
        if "error" in frame:
            raise ToolError(f"{method}: {frame['error'].get('message', json.dumps(frame['error']))}")
        return frame.get("result")

    def _notify(self, method: str) -> None:
        self._post({"jsonrpc": "2.0", "method": method})

    def connect(self) -> dict[str, Any]:
        self.session_id = None
        result = self._rpc("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "ideaverse-cli", "version": "1.0"},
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
            raise ToolError(_tool_error_text(result))
        if "structuredContent" in result:
            return result["structuredContent"]
        for block in result.get("content", []):
            if block.get("type") == "text":
                try:
                    return json.loads(block["text"])
                except json.JSONDecodeError:
                    return block["text"]
        return result

    # -- read-side wrappers --------------------------------------------------

    def search_simple(self, query: str, context_length: int = 100) -> list[dict[str, Any]]:
        return as_list(self.call_tool("search_simple",
                                      {"query": query, "contextLength": context_length}))

    def search_query(self, jsonlogic: dict[str, Any]) -> list[dict[str, Any]]:
        return as_list(self.call_tool("search_query", {"query": jsonlogic}))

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
        return as_list(self.call_tool("vault_list", {"path": path} if path else {}))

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
        except ToolError as error:
            if "not found" in str(error).lower():
                return False
            raise  # a real failure; don't report it as a missing file

    # -- ui side (drives Obsidian, not the vault's contents) -----------------

    def open_file(self, path: str, new_leaf: bool = False) -> Any:
        args: dict[str, Any] = {"path": path}
        if new_leaf:
            args["newLeaf"] = True
        return self.call_tool("open_file", args)


def _tool_error_text(result: dict[str, Any]) -> str:
    for block in result.get("content", []):
        if block.get("type") == "text":
            return block["text"]
    return json.dumps(result)


def as_list(payload: Any) -> list[Any]:
    """Tools may return a bare list or wrap it under a results-style key."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("results", "matches", "files", "items", "tags", "entries"):
            if isinstance(payload.get(key), list):
                return payload[key]
    return []


# -- non-MCP endpoints -------------------------------------------------------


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


def probe(ssl_context: ssl.SSLContext, host: str, port: int, timeout: float = 3.0) -> bool:
    """Auth-free reachability check: True iff the REST server answers GET /.

    Used by the CLI-backend error mapper to distinguish "Obsidian is closed"
    (exit 7) from "the obsidian binary reported a real error" (exit 1). GET /
    answers even without a valid key, so only a URLError means unreachable.
    """
    request = urllib.request.Request(f"https://{host}:{port}/")
    try:
        with urllib.request.urlopen(request, context=ssl_context, timeout=timeout):
            return True
    except urllib.error.HTTPError:
        return True  # it answered — reachable, whatever the status
    except urllib.error.URLError:
        return False
