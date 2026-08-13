"""Configuration for ideaverse-cli: vault root, env vars, plugin data.json.

Precedence for every setting: CLI flag > environment variable > plugin
data.json > built-in default.

Environment variables:
    OBSIDIAN_API_KEY   bearer token (default: plugin data.json apiKey)
    OBSIDIAN_HOST      REST host (default 127.0.0.1)
    OBSIDIAN_PORT      REST port (default 27124)
    OBSIDIAN_VAULT     vault name for the obsidian CLI binary (default: the
                       vault root's directory name, i.e. "CAG")
    OBSIDIAN_CLI_BIN   obsidian launcher binary (default "obsidian")

The vault root is derived from this file's location:
tooling/ -> ideaverse-cli/ -> .claude/ -> vault root.
"""

from __future__ import annotations

import json
import os
import ssl
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tooling.errors import AuthError

VAULT_ROOT = Path(__file__).resolve().parents[3]
PLUGIN_DATA = VAULT_ROOT / ".obsidian" / "plugins" / "obsidian-local-rest-api" / "data.json"
PROTOCOL_VERSION = "2025-06-18"


def load_plugin_config() -> dict[str, Any]:
    if not PLUGIN_DATA.exists():
        return {}
    with PLUGIN_DATA.open(encoding="utf-8") as handle:
        return json.load(handle)


def resolve_api_key(plugin_config: dict[str, Any]) -> str:
    key = os.environ.get("OBSIDIAN_API_KEY") or plugin_config.get("apiKey")
    if not key:
        raise AuthError(
            "No API key: set $OBSIDIAN_API_KEY, or enable the plugin in Obsidian "
            "(Settings -> Local REST API with MCP) so it writes its data.json."
        )
    return key


def build_ssl_context(plugin_config: dict[str, Any], insecure: bool = False) -> ssl.SSLContext:
    """Verify TLS against the plugin's own self-signed cert (generated CA:TRUE
    with a SAN of IP 127.0.0.1, so it validates as its own root)."""
    if insecure:
        context = ssl.create_default_context()
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context

    pem = (plugin_config.get("crypto") or {}).get("cert")
    if not pem:
        raise AuthError("No certificate in the plugin config; re-run with --insecure.")
    return ssl.create_default_context(cadata=pem)


@dataclass
class Config:
    host: str = field(default_factory=lambda: os.environ.get("OBSIDIAN_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.environ.get("OBSIDIAN_PORT", "27124")))
    timeout: float = 60.0
    insecure: bool = False
    vault_name: str = field(default_factory=lambda: os.environ.get("OBSIDIAN_VAULT", VAULT_ROOT.name))
    obsidian_bin: str = field(default_factory=lambda: os.environ.get("OBSIDIAN_CLI_BIN", "obsidian"))
    cli_timeout: float = 15.0


class Context:
    """Per-invocation context handed to every command's run().

    Backends are built lazily so CLI-binary-only paths never demand an API key
    and REST-only paths never resolve the binary. probe_rest() is cached per
    process — the error mapper may consult it more than once per invocation.
    """

    def __init__(self, config: Config, as_json: bool = False) -> None:
        self.config = config
        self.as_json = as_json
        self._plugin_config: dict[str, Any] | None = None
        self._rest = None
        self._probe: bool | None = None

    @property
    def plugin_config(self) -> dict[str, Any]:
        if self._plugin_config is None:
            self._plugin_config = load_plugin_config()
        return self._plugin_config

    def ssl_context(self) -> ssl.SSLContext:
        return build_ssl_context(self.plugin_config, self.config.insecure)

    @property
    def rest(self):
        if self._rest is None:
            from tooling.rest import RestClient
            self._rest = RestClient(
                api_key=resolve_api_key(self.plugin_config),
                ssl_context=self.ssl_context(),
                host=self.config.host,
                port=self.config.port,
                timeout=self.config.timeout,
            )
        return self._rest

    def probe_rest(self) -> bool:
        """Auth-free reachability check of the REST server, cached per process."""
        if self._probe is None:
            from tooling.rest import probe
            self._probe = probe(self.ssl_context(), self.config.host, self.config.port)
        return self._probe
