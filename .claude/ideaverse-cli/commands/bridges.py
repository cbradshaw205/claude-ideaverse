"""bridges — the cross-domain connection ledger, filtered.

    cli.py bridges [--domain D] [--note N] [--topic T] [--limit N] [--json]

Reads `wiki/Bridges.md`, the flat ledger that replaced the MOCs' `## Domain
notes` prose. Filters AND together; each is a case-insensitive substring match.

    cli.py bridges --domain "AI Engineering"
    cli.py bridges --note "Context Engineering"
    cli.py bridges --domain Legal --topic "client data"

**Never bulk-read the ledger.** It grows with the vault's connection count;
filtered retrieval is what keeps the cost bounded, which is the whole reason
bridges left the MOCs. Reading it whole reintroduces the problem the redesign
removed.

This is the only command with no backend — it parses a local file, so it works
with Obsidian closed and never exits 7. The line format is greppable on purpose:
`grep Legal wiki/Bridges.md` is the documented fallback if this command is ever
unavailable.

Ledger line shape (four ` | ` fields, fence-aware so the file's own worked
example is not parsed as data):

    - DATE | DOMAIN A <-> DOMAIN B | [[Note A]] <-> [[Note B]] | claim
"""

from __future__ import annotations

import re
from typing import Any

from tooling.config import VAULT_ROOT
from tooling.errors import EXIT_OK, ToolError
from tooling.render import emit_json

NAME = "bridges"

LEDGER_REL = "wiki/Bridges.md"
_WIKILINK = re.compile(r"\[\[([^\]]*)\]\]")
# The ledger documents `<->`; entries authored in Obsidian may carry the glyph.
_PAIR_SPLIT = re.compile(r"\s*(?:<->|↔)\s*")


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="cross-domain bridge ledger, filtered")
    p.add_argument("--domain", help="match either side of the domain pair")
    p.add_argument("--note", help="match either linked note")
    p.add_argument("--topic", help="match the claim text")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(run=run)


def parse_ledger(text: str) -> list[dict[str, Any]]:
    """Parse ledger lines, skipping fenced blocks and malformed rows.

    Malformed rows are skipped rather than raised on: vault-check.sh is what
    reports them, and a half-migrated ledger must not break retrieval for the
    entries that are already correct.
    """
    rows: list[dict[str, Any]] = []
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced or not line.startswith("- "):
            continue
        fields = [f.strip() for f in line[2:].split(" | ")]
        if len(fields) != 4:
            continue
        date, pair, notes, claim = fields
        domains = _PAIR_SPLIT.split(pair)
        linked = _WIKILINK.findall(notes)
        rows.append({
            "date": date,
            "domains": domains,
            "notes": linked,
            "claim": claim,
            "line": line,
        })
    return rows


def matches(row: dict[str, Any], domain: str | None,
            note: str | None, topic: str | None) -> bool:
    if domain and not any(domain.casefold() in d.casefold() for d in row["domains"]):
        return False
    if note and not any(note.casefold() in n.casefold() for n in row["notes"]):
        return False
    if topic and topic.casefold() not in row["claim"].casefold():
        return False
    return True


def run(ctx, args) -> int:
    ledger = VAULT_ROOT / LEDGER_REL
    if not ledger.exists():
        raise ToolError(f"no bridge ledger at {LEDGER_REL} "
                        "(the first recorded cross-domain link creates it; "
                        "format in .claude/references/moc-structure.md)")

    rows = parse_ledger(ledger.read_text(encoding="utf-8", errors="replace"))
    hits = [r for r in rows if matches(r, args.domain, args.note, args.topic)]

    if ctx.as_json:
        emit_json({"total": len(rows), "matched": len(hits),
                   "bridges": hits[:args.limit]})
        return EXIT_OK

    if not hits:
        # Data, not an error — the same contract as a MOC with no bridges.
        print(f"# no bridges match (ledger holds {len(rows)})")
        return EXIT_OK

    for row in hits[:args.limit]:
        print(row["line"])
    if len(hits) > args.limit:
        print(f"# ... and {len(hits) - args.limit} more (raise --limit)")
    return EXIT_OK
