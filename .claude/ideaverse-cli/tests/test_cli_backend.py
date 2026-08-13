"""Live checks of the obsidian binary's assumed behavior (the foundation the
error-mapping state machine stands on) plus cross-backend drift canaries.

STRICT here means: if a future Obsidian update changes this, the wrapper's
assumptions are broken and skills would feel it — fail loudly in a test run
instead.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

from lib import PACKAGE, VAULT, check


def main() -> None:
    import sys
    sys.path.insert(0, str(PACKAGE))
    from tooling.config import Config, Context
    from tooling.obsidian_cli import run_obsidian, run_obsidian_json

    ctx = Context(Config())
    binary = shutil.which(ctx.config.obsidian_bin)
    if not binary:
        check("info", "obsidian binary on PATH", False,
              "not found — CLI-backend checks skipped (REST fallbacks cover skills)")
        return

    # -- foundational pin: errors are exit-0 + `Error:` on stdout -------------
    proc = subprocess.run(
        f'"{binary}" definitely-not-a-command vault="{ctx.config.vault_name}"',
        capture_output=True, encoding="utf-8", errors="replace", timeout=15)
    first = next((l for l in (proc.stdout or "").splitlines() if l.strip()), "")
    check("strict", "unknown command exits 0 with Error: line (state-machine pin)",
          proc.returncode == 0 and first.startswith("Error:"),
          f"exit={proc.returncode}, first line={first!r}")

    # -- vault identity: the binary routes by NAME, we pin it -----------------
    info = run_obsidian(ctx, "vault", {"info": "path"}).strip()
    check("strict", "obsidian vault path == this vault root",
          os.path.normcase(info) == os.path.normcase(str(VAULT)), info)

    # -- format=json parses; multi-word quoting survives the win32 arg string --
    paths = run_obsidian_json(ctx, "search", {"query": "prompt caching", "limit": "5"})
    check("strict", "search format=json parses to a list of paths",
          isinstance(paths, list) and all(isinstance(p, str) for p in paths),
          str(paths)[:120])
    check("strict", "multi-word query returns multi-word matches (quoting pin)",
          any("Caching" in p for p in paths), str(paths)[:200])

    # -- non-ASCII round-trip -------------------------------------------------
    arrows = run_obsidian_json(ctx, "search", {"query": "↔", "limit": "3"})
    check("strict", "non-ASCII query round-trips (utf-8 pin)",
          isinstance(arrows, list), str(arrows)[:120])

    # -- cross-backend canaries (INFO: drift telemetry, not promises) ---------
    from tooling.rest import as_list
    rest_tags = {e.get("tag") or e.get("name"): e.get("count", e.get("usages"))
                 for e in as_list(ctx.rest.tag_list()) if isinstance(e, dict)}
    cli_tags_raw = run_obsidian(ctx, "tags", flags=("counts",))
    cli_tags = {}
    for line in cli_tags_raw.splitlines():
        parts = line.split("\t")
        if len(parts) == 2 and parts[0].startswith("#"):
            cli_tags[parts[0].lstrip("#")] = int(parts[1])
    overlap = set(rest_tags) & set(cli_tags)
    disagreements = [t for t in overlap if rest_tags[t] != cli_tags[t]]
    check("info", f"tags agree across backends ({len(overlap)} shared)",
          not disagreements, f"count mismatches: {disagreements[:5]}")

    target = "wiki/AI Engineering/Prompt Caching.md"
    cli_back = {r["file"] for r in run_obsidian_json(ctx, "backlinks",
                                                     {"path": target}, flags=("counts",))}
    rest_back = {h["filename"] for h in
                 ctx.rest.search_query({"in": [target, {"var": "links"}]})}
    check("info", "backlinks agree across backends",
          cli_back == rest_back,
          f"cli-only={sorted(cli_back - rest_back)}, rest-only={sorted(rest_back - cli_back)}")


def _dump(x) -> str:
    return json.dumps(x)[:100]
