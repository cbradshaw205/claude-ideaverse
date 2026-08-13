"""Live REST parity checks: the server's answers vs filesystem ground truth.

Port of the predecessor suite's core: if these pass, the REST backend's
listings, search, maps, and targeted reads faithfully reflect the files on
disk.
"""

from __future__ import annotations

from lib import PACKAGE, VAULT, check, fs_listing

from pathlib import Path

PROBE_NOTE = "wiki/AI Engineering/Prompt Caching.md"


def main() -> None:
    import sys
    sys.path.insert(0, str(PACKAGE))
    from tooling.config import Config, Context
    from tooling.sections import extract_section, parse_headings

    ctx = Context(Config())
    rest = ctx.rest

    # -- listings parity ------------------------------------------------------
    for rel in ("wiki", "wiki/Legal"):
        server = set(rest.vault_list(rel))
        disk = fs_listing(rel)
        check("strict", f"ls parity: {rel}", server == disk,
              f"server-only={sorted(server - disk)[:3]}, disk-only={sorted(disk - server)[:3]}")

    # -- single-token search parity vs grep -----------------------------------
    token = "cache_control"
    server_files = {h["filename"] for h in rest.search_simple(token)}
    disk_files = {p.relative_to(VAULT).as_posix()
                  for p in (VAULT / "wiki").rglob("*.md")
                  if token.lower() in p.read_text(encoding="utf-8", errors="replace").lower()}
    wiki_server = {f for f in server_files if f.startswith("wiki/")}
    check("strict", f"search parity for {token!r} (wiki scope)",
          disk_files <= wiki_server,
          f"disk-only={sorted(disk_files - wiki_server)}")

    # -- document map vs file -------------------------------------------------
    note_path = VAULT / PROBE_NOTE
    text = note_path.read_text(encoding="utf-8")
    doc_map = rest.document_map(PROBE_NOTE)

    def flatten(tree: dict, out: list[str]) -> list[str]:
        for key, kids in tree.items():
            out.append(key)
            if isinstance(kids, dict):
                flatten(kids, out)
        return out

    map_headings = set(flatten(doc_map.get("headings") or {}, []))
    disk_headings = {h for _, h in parse_headings(text)}
    check("strict", "document map headings == disk headings",
          map_headings == disk_headings,
          f"map-only={map_headings - disk_headings}, disk-only={disk_headings - map_headings}")

    # -- targeted heading read vs local extraction ----------------------------
    server_section = rest.read(PROBE_NOTE, "heading", ["Prompt Caching", "Summary"])
    local_section = extract_section(text, "Summary")
    check("strict", "targeted heading read == fence-aware local extraction",
          isinstance(server_section, str) and server_section.strip() == local_section,
          f"server={str(server_section)[:80]!r}...")

    # -- exists() guard semantics ---------------------------------------------
    check("strict", "exists: real note", rest.exists(PROBE_NOTE))
    check("strict", "exists: missing note is False (not an error)",
          rest.exists("wiki/zz-definitely-not-here.md") is False)

    # -- frontmatter key read -------------------------------------------------
    title = rest.read(PROBE_NOTE, "frontmatter", "title")
    check("strict", "frontmatter key read returns the title",
          "Prompt Caching" in str(title), str(title))
