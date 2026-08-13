"""Fence-aware markdown structure utilities.

The vault previously had three wikilink-extraction dialects that disagreed on
code fences (two shell regexes count links inside ``` blocks; one Python
parser doesn't). This module is the single Python implementation; fenced code
is always skipped, since code blocks legitimately quote link and heading
syntax.

extract_bridges() knows both shapes of a MOC's cross-domain bridges:
1. A real "Cross-domain bridges" heading (any level, case-insensitive) — the
   planned vault restructure; tried FIRST so the command silently improves
   the day that lands.
2. Today's shape: a bold `**Cross-domain bridges**` marker paragraph inside
   the `## Domain notes` section, running to the end of that section.
"""

from __future__ import annotations

import re
from pathlib import Path

_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_WIKILINK = re.compile(r"\[\[([^\]]+)\]\]")
_BRIDGE_MARKER = re.compile(r"^\*\*Cross-domain bridges?\*\*", re.IGNORECASE)


def parse_headings(text: str) -> list[tuple[int, str]]:
    """(level, text) per heading, skipping fenced code blocks."""
    headings, in_fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = _HEADING.match(line)
        if match:
            headings.append((len(match.group(1)), match.group(2)))
    return headings


def extract_section(text: str, heading: str, *, casefold: bool = False) -> str | None:
    """Body of the first heading with this text, up to the next heading of the
    same or higher level. Sub-headings inside the section are kept. Returns
    None when the heading doesn't exist (as opposed to existing empty)."""
    wanted = heading.casefold() if casefold else heading
    in_fence, capture, level, body = False, False, 0, []
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        match = None if in_fence else _HEADING.match(line)
        if match:
            found = match.group(2).casefold() if casefold else match.group(2)
            if capture and len(match.group(1)) <= level:
                break
            if not capture and found == wanted:
                capture, level = True, len(match.group(1))
                continue
        if capture:
            body.append(line)
    if not capture:
        return None
    return "\n".join(body).strip()


def extract_bridges(text: str) -> str | None:
    """A MOC's cross-domain bridges, whichever shape they're in (see module
    docstring). None when the MOC has no bridges at all."""
    # Shape 2 (future restructure): a dedicated heading.
    section = extract_section(text, "Cross-domain bridges", casefold=True)
    if section is not None:
        return section

    # Shape 1 (today): bold marker inside ## Domain notes, to end of section.
    domain = extract_section(text, "Domain notes")
    if domain is None:
        return None
    lines = domain.splitlines()
    for i, line in enumerate(lines):
        if _BRIDGE_MARKER.match(line.strip()):
            return "\n".join(lines[i:]).strip()
    return None


def extract_open_questions(text: str) -> str | None:
    return extract_section(text, "Open Questions")


def disk_wikilinks(path: Path) -> set[str]:
    """Bare link targets from a note's text: [[Target#h|display]] -> Target."""
    targets, in_fence = set(), False
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for raw in _WIKILINK.findall(line):
            target = raw.split("|")[0].split("#")[0].strip()
            if target:
                targets.add(target)
    return targets
