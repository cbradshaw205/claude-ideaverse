#!/usr/bin/env python3
"""Advisory lint check: Obsidian's live index vs the filesystem, for wiki/.

The vault's other checks parse files on disk; Obsidian's resolver is a second,
independent view of the same graph (and the one the MCP-integrated skills
read). This check reports where the two disagree — divergence is a finding,
whichever side is wrong:

  INVENTORY   a note on disk the index doesn't hold, or vice versa
              (Obsidian cache staleness, or files created while it was closed)
  LINKS       a wikilink the disk parse sees that the resolver doesn't
              (usually a dead or mis-cased link), or resolver links with no
              literal wikilink on disk (alias-mediated -- informational)
  UNRESOLVED  the resolver's dead-link list, per note

Advisory only: always exits 0, including when Obsidian is not running
(reports SKIPPED). Never writes anything.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import obsidian_mcp as om  # noqa: E402

VAULT = Path(__file__).resolve().parents[2]
WIKI = VAULT / "wiki"


def disk_notes() -> set[str]:
    return {p.relative_to(VAULT).as_posix() for p in WIKI.rglob("*.md")
            if not any(part.startswith(".") for part in p.parts)}


def disk_wikilinks(path: Path) -> set[str]:
    """Bare link targets from a note's text: [[Target#h|display]] -> Target.
    Fence-aware, since code blocks legitimately quote link syntax."""
    targets, in_fence = set(), False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for raw in re.findall(r"\[\[([^\]]+)\]\]", line):
            target = raw.split("|")[0].split("#")[0].strip()
            if target:
                targets.add(target)
    return targets


def main() -> int:
    import os
    config = om.load_plugin_config()
    try:
        client = om.ObsidianMcp(
            om.resolve_api_key(config), om.build_ssl_context(config),
            host=os.environ.get("OBSIDIAN_HOST", "127.0.0.1"),
            port=int(os.environ.get("OBSIDIAN_PORT", "27124")))
        client.connect()
        # Resolution maps must span the WHOLE vault -- wiki notes legitimately
        # link into _archived (provenance) -- even though only wiki notes are
        # checked below.
        graph: dict[str, dict] = {hit["filename"]: {}
                                  for hit in client.search_query({"var": "path"})}
        fields = {"links": {"var": "links"}, "unresolved": {"var": "unresolvedLinks"},
                  "aliases": {"var": "frontmatter.aliases"}}
        for name, expr in fields.items():
            for hit in client.search_query(expr):
                if hit["filename"] in graph:
                    graph[hit["filename"]][name] = hit["result"]
    except (om.ServerUnreachable, om.AuthError) as error:
        print("INDEX-DIVERGENCE: SKIPPED — Obsidian's Local REST API not reachable "
              f"({error}). Re-run with Obsidian open for the index cross-check.")
        return 0

    on_disk = disk_notes()
    indexed_wiki = {p for p in graph if p.startswith("wiki/")}
    findings = 0

    # -- inventory (wiki scope) ----------------------------------------------
    for path in sorted(on_disk - indexed_wiki):
        print(f"INVENTORY: on disk, not in Obsidian's index: {path}")
        findings += 1
    for path in sorted(indexed_wiki - on_disk):
        print(f"INVENTORY: in Obsidian's index, not on disk: {path}")
        findings += 1

    # -- name resolution maps (mirror Obsidian: stem, full path, alias) ------
    stem_to_path: dict[str, str] = {}
    alias_to_path: dict[str, str] = {}
    for path, record in graph.items():
        stem_to_path[Path(path).stem.lower()] = path
        for alias in (record.get("aliases") or []) if isinstance(record.get("aliases"), list) else []:
            alias_to_path[str(alias).lower()] = path

    def resolve(target: str) -> str | None:
        t = target.lower()
        if t.endswith(".md"):
            t = t[:-3]
        if t in stem_to_path:
            return stem_to_path[t]
        tail = t.rsplit("/", 1)[-1]
        if tail in stem_to_path:
            return stem_to_path[tail]
        return alias_to_path.get(t)

    # -- link divergence ------------------------------------------------------
    for path in sorted(on_disk & indexed_wiki):
        resolver_links = set(graph[path].get("links") or [])
        unresolved = set(graph[path].get("unresolved") or [])

        disk_resolved: set[str] = set()
        disk_targets = disk_wikilinks(VAULT / path)
        for target in disk_targets:
            resolved = resolve(target)
            if resolved:
                disk_resolved.add(resolved)
            elif target not in unresolved:
                # Disk sees a wikilink that neither resolves nor appears in the
                # resolver's own unresolved list -- the two views disagree.
                print(f"LINKS: {path}: [[{target}]] on disk; resolver neither "
                      "resolves nor lists it unresolved")
                findings += 1

        for extra in sorted(resolver_links - disk_resolved):
            print(f"LINKS: {path}: resolver holds link to {extra} with no "
                  "matching wikilink found on disk (alias/embed-mediated?)")
            findings += 1

    # -- resolver's dead links (context for vault-check's own dead-link view) --
    for path in sorted(on_disk & indexed_wiki):
        for target in sorted(set(graph[path].get("unresolved") or [])):
            print(f"UNRESOLVED: {path}: [[{target}]] does not resolve")
            findings += 1

    print(f"INDEX-DIVERGENCE: {findings} finding(s) across {len(on_disk)} wiki notes "
          f"({len(graph)} indexed)")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
