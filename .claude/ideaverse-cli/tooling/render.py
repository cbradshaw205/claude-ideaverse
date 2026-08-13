"""Output rendering shared by ideaverse-cli commands.

Compact, line-oriented text by default; --json switches every command to
full-fidelity JSON via emit_json(). The shapes here are contract: skills parse
them (score-tab-path search lines, the "# ... and N more" footer, the map
tree). Change them only with the consumers in view.
"""

from __future__ import annotations

import json
import sys
import unicodedata
from typing import Any

from tooling.rest import as_list


def configure_stdio() -> None:
    """cp1252 consoles can't print vault glyphs; force utf-8 with replacement."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def emit_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def clip_snippet(text: str, width: int = 160) -> str:
    snippet = " ".join((text or "").split())
    if len(snippet) > width:
        snippet = snippet[:width - 3] + "..."
    return snippet


def render_search(results: list[dict[str, Any]], limit: int, files_only: bool) -> None:
    """REST-shape hits: [{filename, score, matches: [{context}]}]."""
    for hit in results[:limit]:
        filename = hit.get("filename", "?")
        if files_only:
            print(filename)
            continue
        score = hit.get("score")
        print(f"{score}\t{filename}" if score is not None else filename)
        for match in (hit.get("matches") or [])[:2]:
            print(f"    {clip_snippet(match.get('context') or '')}")
    if len(results) > limit:
        print(f"# ... and {len(results) - limit} more (raise --limit)")


def render_query(results: list[Any], limit: int) -> None:
    for hit in results[:limit]:
        print(hit.get("filename", hit) if isinstance(hit, dict) else hit)
    if len(results) > limit:
        print(f"# ... and {len(results) - limit} more (raise --limit)")


def annotate_invisible(key: str) -> str:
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
    print(f"blocks: {', '.join(annotate_invisible(b) for b in blocks) if blocks else '(none)'}")
    print("headings:")

    def walk(tree: dict[str, Any], depth: int) -> None:
        for key, children in tree.items():
            print("  " * depth + "  " + annotate_invisible(key))
            if isinstance(children, dict):
                walk(children, depth + 1)

    headings = doc_map.get("headings") or {}
    if headings:
        walk(headings, 0)
    else:
        print("  (none)")


def render_tags(payload: Any, limit: int) -> None:
    entries = as_list(payload)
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
