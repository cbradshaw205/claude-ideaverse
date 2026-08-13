#!/usr/bin/env python3
"""Verification suite for the Obsidian MCP server, via the obsidian_mcp client.

Cross-checks MCP answers against filesystem ground truth so a plugin update or
Obsidian upgrade can be re-verified before skills rely on it. STRICT checks
fail the run; INFO checks report behaviour worth knowing but don't fail.

Run from the vault root:  python .claude/scripts/obsidian_mcp_test.py
Exit codes: 0 all strict checks pass, 1 otherwise, 7 server unreachable.
"""

from __future__ import annotations

import concurrent.futures
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import obsidian_mcp as om  # noqa: E402

VAULT = Path(__file__).resolve().parents[2]
FRESH_FILE = VAULT / "_raw" / "zz-mcp-freshness-test.md"
FRESH_TOKEN = "zzmcpfreshtoken442"

RESULTS: list[tuple[str, str, bool, str]] = []  # (kind, name, ok, detail)


def check(kind: str, name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((kind, name, ok, detail))
    mark = "PASS" if ok else ("FAIL" if kind == "STRICT" else "NOTE")
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))


# ---------------------------------------------------------- filesystem helpers


def fs_listing(rel: str = "") -> set[str]:
    """Directory entries the way the vault sees them: no dot entries,
    directories suffixed with '/'. A directory whose only contents are
    dotfiles (e.g. .gitkeep) is empty to Obsidian and is omitted from
    vault_list — mirror that."""
    base = VAULT / rel if rel else VAULT
    out = set()
    for entry in os.listdir(base):
        if entry.startswith("."):
            continue
        path = base / entry
        if path.is_dir():
            visible = any(not part.name.startswith(".") for part in path.rglob("*")
                          if not any(seg.startswith(".") for seg in part.relative_to(path).parts[:-1]))
            if visible:
                out.add(entry + "/")
        else:
            out.add(entry)
    return out


def vault_md_files() -> list[Path]:
    files = []
    for path in VAULT.rglob("*.md"):
        if any(part.startswith(".") for part in path.relative_to(VAULT).parts):
            continue
        files.append(path)
    return files


def parse_headings(text: str) -> list[tuple[int, str]]:
    """(level, text) per heading, skipping fenced code blocks."""
    headings, in_fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            headings.append((len(match.group(1)), match.group(2)))
    return headings


def extract_section(text: str, heading: str) -> str:
    """Body of the first heading with this text, up to the next heading of the
    same or higher level, fence-aware."""
    lines, in_fence, capture, level, body = text.splitlines(), False, False, 0, []
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            if capture and len(match.group(1)) <= level:
                break
            if not capture and match.group(2) == heading:
                capture, level = True, len(match.group(1))
                continue
        elif capture:
            body.append(line)
    return "\n".join(body).strip()


# ------------------------------------------------------------------ the checks


def t_listings(client: om.ObsidianMcp) -> None:
    for rel in ("", "wiki", "wiki/Legal"):
        mcp = set(client.vault_list(rel))
        fs = fs_listing(rel)
        label = f"vault_list('{rel or '/'}') matches filesystem"
        if mcp == fs:
            check("STRICT", label, True, f"{len(mcp)} entries")
        else:
            check("STRICT", label, False,
                  f"only-mcp={sorted(mcp - fs)} only-fs={sorted(fs - mcp)}")


def t_search_parity(client: om.ObsidianMcp) -> None:
    # Single token => search_simple behaves as case-insensitive substring match,
    # which is grep parity. Multi-word queries are term-AND, not phrase — INFO'd.
    token = "liability"
    mcp = {hit["filename"] for hit in client.search_simple(token)}
    fs = set()
    for path in vault_md_files():
        if token in path.read_text(encoding="utf-8", errors="replace").lower():
            fs.add(path.relative_to(VAULT).as_posix())
    if mcp == fs:
        check("STRICT", f"search_simple('{token}') == grep", True, f"{len(mcp)} files")
    else:
        check("STRICT", f"search_simple('{token}') == grep", False,
              f"only-mcp={sorted(mcp - fs)} only-grep={sorted(fs - mcp)}")


def t_tag_semantics(client: om.ObsidianMcp) -> None:
    nested = {h["filename"] for h in client.search_query({"in": ["year/2026", {"var": "tags"}]})}
    parent = {h["filename"] for h in client.search_query({"in": ["year", {"var": "tags"}]})}
    check("INFO", "nested-tag semantics", True,
          f"tag 'year/2026' matches {len(nested)} notes; parent 'year' matches "
          f"{len(parent)} — parent {'IS' if nested <= parent and parent else 'is NOT'} implied by child")

    # Frontmatter ground truth: every note whose frontmatter tags include 'legal'
    # must be matched by the tag query (inline #legal may add extras — allowed).
    fm_tagged = set()
    for path in vault_md_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        fm = re.match(r"\A---\n(.*?)\n---", text, re.S)
        if fm and re.search(r"^tags:.*\blegal\b|^\s*-\s+legal\s*$", fm.group(1), re.M):
            fm_tagged.add(path.relative_to(VAULT).as_posix())
    mcp = {h["filename"] for h in client.search_query({"in": ["legal", {"var": "tags"}]})}
    missing = fm_tagged - mcp
    check("STRICT", "tag query covers all frontmatter-tagged notes", not missing,
          f"{len(fm_tagged)} frontmatter-tagged, {len(mcp)} matched"
          + (f", MISSING: {sorted(missing)}" if missing else ""))


def t_document_map(client: om.ObsidianMcp) -> None:
    rel = "wiki/Legal/Personal Liability Protection.md"
    text = (VAULT / rel).read_text(encoding="utf-8")
    expected = parse_headings(text)

    doc_map = client.document_map(rel)

    flat: list[tuple[int, str]] = []

    def walk(tree: dict, depth: int) -> None:
        for key, children in tree.items():
            flat.append((depth, key))
            walk(children, depth + 1)

    walk(doc_map.get("headings", {}), 0)
    # The map nests by containment, not raw level; compare the ordered heading
    # texts, which must match exactly.
    ok = [h for _, h in flat] == [h for _, h in expected]
    check("STRICT", "document map headings match file", ok,
          f"{len(flat)} headings" if ok else f"map={[h for _, h in flat]} file={[h for _, h in expected]}")

    fm_keys = re.findall(r"^([\w][\w-]*):", re.match(r"\A---\n(.*?)\n---", text, re.S).group(1), re.M)
    ok = set(doc_map.get("frontmatterFields", [])) == set(fm_keys)
    check("STRICT", "document map frontmatter fields match file", ok,
          f"map={sorted(doc_map.get('frontmatterFields', []))} file={sorted(set(fm_keys))}" if not ok else "")


def t_targeted_read(client: om.ObsidianMcp) -> None:
    rel = "wiki/Legal/Personal Liability Protection.md"
    text = (VAULT / rel).read_text(encoding="utf-8")
    section_fs = extract_section(text, "Relevance to CAG")
    section_mcp = client.read(
        rel, "heading",
        ["Personal Liability Protection", "Details", "Relevance to CAG"])
    ok = isinstance(section_mcp, str) and section_mcp.strip() == section_fs
    check("STRICT", "targeted heading read matches extracted section", ok,
          "" if ok else f"mcp={section_mcp!r:.120} fs={section_fs!r:.120}")

    fm_value = client.read(rel, "frontmatter", "jurisdiction")
    in_file = re.search(r"^jurisdiction:\s*\"?(.+?)\"?\s*$", text, re.M)
    ok = in_file is not None and str(fm_value) == in_file.group(1)
    check("STRICT", "frontmatter key read matches file", ok,
          f"mcp={fm_value!r} file={in_file.group(1) if in_file else None!r}" if not ok else "")


def t_links(client: om.ObsidianMcp) -> None:
    rel = "wiki/Legal/Personal Liability Protection.md"
    note = client.read(rel)
    text = (VAULT / rel).read_text(encoding="utf-8")
    wikilinks = {w.split("|")[0].split("#")[0].strip()
                 for w in re.findall(r"\[\[([^\]]+)\]\]", text)}
    resolved_names = {Path(p).stem for p in note.get("links", [])}
    unresolved = set(note.get("unresolvedLinks", []))
    # Every wikilink in the file must appear as either a resolved link or an
    # unresolved one; nothing may be silently dropped.
    # A wikilink may be a bare name ("Business Entity Structures") or a full
    # vault path ("_archived/Business Types"); the server resolves both to
    # path-with-extension links.
    resolved_pathnames = {re.sub(r"\.md$", "", p) for p in note.get("links", [])}
    covered = {w for w in wikilinks
               if w in resolved_names or w in unresolved or w in resolved_pathnames}
    missing = wikilinks - covered
    check("STRICT", "links+unresolvedLinks cover the file's wikilinks", not missing,
          f"{len(wikilinks)} wikilinks, {len(resolved_names)} resolved, "
          f"{len(unresolved)} unresolved" + (f", MISSING: {sorted(missing)}" if missing else ""))

    backlinks = set(note.get("backlinks", []))
    grep_back = set()
    stem = Path(rel).stem
    for path in vault_md_files():
        if path.relative_to(VAULT).as_posix() == rel:
            continue
        if f"[[{stem}" in path.read_text(encoding="utf-8", errors="replace"):
            grep_back.add(path.relative_to(VAULT).as_posix())
    ok = backlinks == grep_back
    check("STRICT", "backlinks match grep for [[wikilinks]]", ok,
          f"{len(backlinks)} backlinks" if ok else
          f"only-mcp={sorted(backlinks - grep_back)} only-grep={sorted(grep_back - backlinks)}")


def _poll(fn, timeout: float = 20.0, interval: float = 0.5):
    """Poll until fn() returns a truthy value; (elapsed, value) or (None, None)."""
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        try:
            value = fn()
            if value:
                return time.monotonic() - start, value
        except om.McpError:
            pass
        time.sleep(interval)
    return None, None


def t_freshness(client: om.ObsidianMcp) -> None:
    """The write-then-query pattern: does the server see external file changes?"""
    rel = FRESH_FILE.relative_to(VAULT).as_posix()
    try:
        FRESH_FILE.write_text(f"# Freshness\n\n{FRESH_TOKEN} first pass\n", encoding="utf-8")

        elapsed, _ = _poll(lambda: isinstance(client.read(rel), dict))
        check("STRICT", "externally created file becomes readable", elapsed is not None,
              f"visible after {elapsed:.1f}s" if elapsed is not None else "not visible within 20s")
        if elapsed is None:
            return

        elapsed, _ = _poll(lambda: [h for h in client.search_simple(FRESH_TOKEN)
                                    if h["filename"] == rel])
        check("INFO", "search index picks up the new file",
              True, f"after {elapsed:.1f}s" if elapsed is not None else "NOT within 20s")

        version_before = client.document_map(rel).get("version")
        with FRESH_FILE.open("a", encoding="utf-8") as handle:
            handle.write("\nsecond pass line\n")
        elapsed, _ = _poll(lambda: client.document_map(rel).get("version") != version_before)
        check("STRICT", "external edit changes the version token", elapsed is not None,
              f"after {elapsed:.1f}s" if elapsed is not None else "version stale after 20s")

        FRESH_FILE.unlink()

        def gone() -> bool:
            try:
                client.read(rel)
                return False
            except om.McpError:
                return True

        elapsed, _ = _poll(gone)
        check("STRICT", "external delete becomes a read error", elapsed is not None,
              f"after {elapsed:.1f}s" if elapsed is not None else "still readable after 20s")
    finally:
        if FRESH_FILE.exists():
            FRESH_FILE.unlink()


def t_concurrency() -> None:
    config = om.load_plugin_config()

    def worker(i: int) -> bool:
        client = om.ObsidianMcp(om.resolve_api_key(config), om.build_ssl_context(config))
        client.connect()
        hits = client.search_simple("MOC")
        note = client.read("CLAUDE.md")
        return bool(hits) and isinstance(note, dict)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(worker, range(4)))
    check("STRICT", "4 concurrent sessions search+read", all(outcomes),
          f"{sum(outcomes)}/4 succeeded")


def t_behaviour_notes(client: om.ObsidianMcp) -> None:
    short = client.search_simple("liability", context_length=30)
    long_ = client.search_simple("liability", context_length=200)

    def avg(hits):
        lengths = [len(m["context"]) for h in hits for m in h.get("matches", [])]
        return sum(lengths) / len(lengths) if lengths else 0

    check("INFO", "contextLength is honoured", True,
          f"avg context 30->{avg(short):.0f} chars, 200->{avg(long_):.0f} chars")

    glob_flat = client.search_query({"glob": ["wiki/*", {"var": "path"}]})
    nested = [h for h in glob_flat if h["filename"].count("/") > 1]
    check("INFO", "JsonLogic glob '*' crosses '/'", True,
          f"'wiki/*' matched {len(glob_flat)} paths, {len(nested)} nested -> "
          + ("* crosses slashes" if nested else "* does NOT cross slashes"))


def main() -> int:
    config = om.load_plugin_config()
    try:
        client = om.ObsidianMcp(om.resolve_api_key(config), om.build_ssl_context(config))
        info = client.connect()
    except om.ServerUnreachable as error:
        print(f"error: {error}", file=sys.stderr)
        return 7
    server = info.get("serverInfo", {})
    print(f"# server {server.get('name')} — protocol {info.get('protocolVersion')}\n")

    t_listings(client)
    t_search_parity(client)
    t_tag_semantics(client)
    t_document_map(client)
    t_targeted_read(client)
    t_links(client)
    t_behaviour_notes(client)
    t_freshness(client)
    t_concurrency()

    strict = [r for r in RESULTS if r[0] == "STRICT"]
    failed = [r for r in strict if not r[2]]
    print(f"\n# {len(strict) - len(failed)}/{len(strict)} strict checks passed, "
          f"{len([r for r in RESULTS if r[0] == 'INFO'])} informational notes")
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
