"""Offline goldens: the CLI-backend error mapper, jsonlogic, sections.

The map_failure table is the state machine's specification in executable
form; the probe is passed in as a lambda so these run with Obsidian closed
(and so the known-pattern gate can assert the probe was NOT consulted).
"""

from __future__ import annotations

import textwrap

from lib import PACKAGE, check


class _FakeCtx:
    """Minimal Context stand-in: a config plus a counting probe."""

    def __init__(self, probe_answer: bool):
        self.probe_answer = probe_answer
        self.probe_calls = 0

    def probe_rest(self) -> bool:
        self.probe_calls += 1
        return self.probe_answer


def main() -> None:
    import sys
    sys.path.insert(0, str(PACKAGE))
    from tooling.errors import ServerUnreachable, ToolError
    from tooling.jsonlogic import build
    from tooling.obsidian_cli import map_failure
    from tooling.sections import (disk_wikilinks, extract_bridges,
                                  extract_open_questions, extract_section)

    # -- map_failure table ----------------------------------------------------
    ctx = _FakeCtx(probe_answer=True)
    err = map_failure(ctx, 'Error: File "x.md" not found.')
    check("strict", "known-real pattern -> ToolError", isinstance(err, ToolError))
    check("strict", "known-real pattern skips the probe", ctx.probe_calls == 0,
          f"probe called {ctx.probe_calls}x")

    ctx = _FakeCtx(probe_answer=True)
    err = map_failure(ctx, "Error: something unrecognizable")
    check("strict", "unknown error + REST reachable -> ToolError",
          isinstance(err, ToolError) and ctx.probe_calls == 1)

    ctx = _FakeCtx(probe_answer=False)
    err = map_failure(ctx, "Error: something unrecognizable")
    check("strict", "unknown error + REST down -> ServerUnreachable (7)",
          isinstance(err, ServerUnreachable))

    ctx = _FakeCtx(probe_answer=False)
    err = map_failure(ctx, "timed out after 15s (is the Obsidian app running?)")
    check("strict", "timeout + REST down -> ServerUnreachable (7)",
          isinstance(err, ServerUnreachable))

    # -- jsonlogic goldens ----------------------------------------------------
    check("strict", "jsonlogic: single tag passes through bare",
          build(tags=["x"]) == {"in": ["x", {"var": "tags"}]})
    check("strict", "jsonlogic: conditions AND together",
          build(tags=["x"], folders=["wiki"]) ==
          {"and": [{"in": ["x", {"var": "tags"}]},
                   {"regexp": ["^wiki/", {"var": "path"}]}]})
    check("strict", "jsonlogic: K=V parses JSON values numerically",
          build(frontmatter=["priority=1"]) ==
          {"==": [{"var": "frontmatter.priority"}, 1]})
    check("strict", "jsonlogic: bare K is an existence test",
          build(frontmatter=["source"]) == {"!!": {"var": "frontmatter.source"}})
    try:
        build()
        check("strict", "jsonlogic: empty input raises", False)
    except ValueError:
        check("strict", "jsonlogic: empty input raises", True)

    # -- bridge ledger goldens ------------------------------------------------
    # The fence case is the load-bearing one: wiki/Bridges.md documents its own
    # format with a worked example, and a parser that ignores fences lints (and
    # returns) that example as real data.
    from commands.bridges import matches, parse_ledger
    ledger = textwrap.dedent("""\
        # Bridges
        Format:
        ```
        - DATE | DOMAIN A <-> DOMAIN B | [[Note A]] <-> [[Note B]] | claim
        ```
        ## Ledger
        - 2026-08-13 | AI Engineering <-> Legal | [[Keeping Data Out]] <-> [[Liability]] | data access constrains design
        - 2026-08-13 | Finance <-> CAG | [[Alpha Note]] ↔ [[Beta Note]] | glyph form parses too
        - 2026-08-13 | broken line with too few fields
        """)
    rows = parse_ledger(ledger)
    check("strict", "ledger: fenced example is not parsed as an entry",
          len(rows) == 2, f"parsed {len(rows)} rows")
    check("strict", "ledger: malformed row skipped, not raised",
          all(len(r["notes"]) == 2 for r in rows))
    check("strict", "ledger: both <-> and the glyph split the domain pair",
          rows[0]["domains"] == ["AI Engineering", "Legal"]
          and rows[1]["notes"] == ["Alpha Note", "Beta Note"],
          f"{rows[0]['domains']} / {rows[1]['notes']}")
    check("strict", "ledger: --domain matches either side, case-insensitively",
          matches(rows[0], "legal", None, None)
          and matches(rows[0], "ai engineering", None, None)
          and not matches(rows[0], "Finance", None, None))
    check("strict", "ledger: filters AND together",
          matches(rows[0], "Legal", None, "constrains")
          and not matches(rows[0], "Legal", None, "no such topic"))

    # -- sections goldens -----------------------------------------------------
    today_shape = textwrap.dedent("""\
        # Legal MOC
        ## Domain notes
        | Note | Hook |
        **Cross-domain bridges** — read these before ingesting AI material:
        - **Bridge one.** [[A]] <-> [[B]] because reasons.
        ## Open Questions
        - Is this open?
        ## Related
        - [[Other MOC]]
        """)
    bridges = extract_bridges(today_shape)
    check("strict", "bridges: bold-marker shape extracts marker->end of section",
          bridges is not None and bridges.startswith("**Cross-domain bridges**")
          and "[[A]]" in bridges and "Open Questions" not in bridges, repr(bridges))
    check("strict", "open questions extract",
          extract_open_questions(today_shape) == "- Is this open?")

    future_shape = today_shape.replace(
        "**Cross-domain bridges** — read these before ingesting AI material:",
        "## Cross-domain bridges")
    bridges = extract_bridges(future_shape)
    check("strict", "bridges: future heading shape wins",
          bridges is not None and "[[A]]" in bridges and "| Note |" not in bridges,
          repr(bridges))

    no_bridges = "# X MOC\n## Domain notes\n| Note |\n## Open Questions\n- q\n"
    check("strict", "bridges: missing marker -> None (never an error)",
          extract_bridges(no_bridges) is None)

    fenced = "# N\n## S\nbody\n```\n## Not A Heading\n[[Not A Link]]\n```\ntail\n"
    check("strict", "sections: fenced ## is not a heading boundary",
          extract_section(fenced, "S") == "body\n```\n## Not A Heading\n[[Not A Link]]\n```\ntail")

    subheads = "# N\n## S\nbody\n### Sub\nsub-body\n## Next\nx\n"
    check("strict", "sections: sub-headings are KEPT in the body",
          extract_section(subheads, "S") == "body\n### Sub\nsub-body")

    # disk_wikilinks: fence-aware, strips #heading and |display
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as tmp:
        note = Path(tmp) / "n.md"
        note.write_text("[[A|shown]] [[B#h]]\n```\n[[fenced]]\n```\n[[C]]\n",
                        encoding="utf-8")
        links = disk_wikilinks(note)
    check("strict", "disk_wikilinks: fence-aware, strips # and |",
          links == {"A", "B", "C"}, str(links))
