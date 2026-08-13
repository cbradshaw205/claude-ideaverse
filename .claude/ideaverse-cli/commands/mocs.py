"""mocs — the bounded MOC read: routing, positions, and filtered bridges.

    cli.py mocs "AI Engineering"   # focus domain's routing/positions/questions
                                   #   + every bridge touching it
                                   #   + one routing line per other domain
    cli.py mocs --all              # every domain's routing (the vault's map)
    flags: --clusters --bridges-only --no-questions [--json]

**This returns navigation, not content.** The intended sequence is:

    mocs "AI Engineering"                             # pick a cluster
    read "<that MOC>" --heading "<MOC title>" "Notes" "Context"   # read it

Rewritten 2026-08-13 for the agent-optimized MOC contract. The previous version
returned the focus MOC *whole* and extracted every other MOC's prose bridge
section — which was precisely the section measured to grow at 23.5*n^2 bytes,
so its 35% saving was a one-time constant against a superlinear curve. Bridges
now live in `wiki/Bridges.md` and are retrieved filtered, and a MOC's own
sections are bounded by budget, so this command's output no longer tracks vault
size at all.

MOCs are discovered by frontmatter `type: moc` (rename-proof), one server call;
each MOC is one read. Bridges come from the local ledger and need no server, so
the bridge half of the output survives Obsidian being closed.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from commands.bridges import matches as bridge_matches
from commands.bridges import parse_ledger
from tooling.config import VAULT_ROOT
from tooling.errors import EXIT_OK
from tooling.render import emit_json
from tooling.sections import extract_section

NAME = "mocs"

LEDGER_REL = "wiki/Bridges.md"


def register(subparsers) -> None:
    p = subparsers.add_parser(NAME, help="bounded MOC read: routing, positions, filtered bridges")
    p.add_argument("focus", nargs="?",
                   help="domain to focus: exact path, or case-insensitive substring "
                        "of the MOC filename (e.g. \"ai engineering\")")
    p.add_argument("--all", action="store_true", dest="all_mocs",
                   help="no focus: every domain's routing block")
    p.add_argument("--clusters", action="store_true",
                   help="also include the focus MOC's full Notes inventory")
    p.add_argument("--bridges-only", action="store_true",
                   help="only the ledger lines touching the focus domain")
    p.add_argument("--no-questions", action="store_true", help="omit Open Questions")
    p.add_argument("--limit", type=int, default=25,
                   help="max bridge lines to print (default 25); the rest are counted, not hidden")
    p.set_defaults(run=run)


def discover_mocs(rest) -> list[str]:
    hits = rest.search_query({"==": [{"var": "frontmatter.type"}, "moc"]})
    return sorted(hit["filename"] for hit in hits)


def resolve_focus(paths: list[str], focus: str) -> str:
    if focus in paths:
        return focus
    needle = focus.casefold()
    candidates = [p for p in paths if needle in PurePosixPath(p).stem.casefold()]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError(f"No MOC matches {focus!r}. Known MOCs:\n  " + "\n  ".join(paths))
    raise ValueError(f"{focus!r} is ambiguous. Candidates:\n  " + "\n  ".join(candidates))


def domain_of(path: str) -> str:
    """wiki/AI Engineering/AI Engineering MOC.md -> 'AI Engineering'."""
    parts = PurePosixPath(path).parts
    return parts[1] if len(parts) > 2 else PurePosixPath(path).stem


def read_markdown(rest, path: str) -> str:
    content = rest.read(path)
    if isinstance(content, dict):
        # A whole-file read returns a NoteJson envelope; the markdown is
        # its "content" field.
        return content.get("content", "")
    return content if isinstance(content, str) else str(content)


def ledger_lines(domain: str) -> list[str]:
    ledger = VAULT_ROOT / LEDGER_REL
    if not ledger.exists():
        return []
    rows = parse_ledger(ledger.read_text(encoding="utf-8", errors="replace"))
    return [r["line"] for r in rows if bridge_matches(r, domain, None, None)]


def run(ctx, args) -> int:
    if bool(args.focus) == bool(args.all_mocs):
        raise ValueError("Pass a focus domain or --all (exactly one of the two).")
    want_questions = not args.no_questions

    paths = discover_mocs(ctx.rest)
    if not paths:
        raise ValueError('No notes with frontmatter type "moc" found.')

    # --all: the vault's map, one routing block per domain.
    if args.all_mocs:
        blocks = []
        for path in paths:
            text = read_markdown(ctx.rest, path)
            blocks.append({
                "path": path,
                "domain": domain_of(path),
                "routing": extract_section(text, "Routing"),
                "openQuestions": extract_section(text, "Open Questions") if want_questions else None,
            })
        if ctx.as_json:
            emit_json({"mocs": blocks})
            return EXIT_OK
        for b in blocks:
            print(f"=== {b['path']} ===")
            print((b["routing"] or "(no Routing section)").strip())
            if want_questions and b["openQuestions"]:
                print("-- Open Questions --")
                print(b["openQuestions"].strip())
            print()
        return EXIT_OK

    focus_path = resolve_focus(paths, args.focus)
    focus_domain = domain_of(focus_path)
    bridges = ledger_lines(focus_domain)

    if args.bridges_only:
        if ctx.as_json:
            emit_json({"domain": focus_domain, "bridges": bridges})
        else:
            print("\n".join(bridges) if bridges
                  else f"# no bridges recorded for {focus_domain}")
        return EXIT_OK

    focus_text = read_markdown(ctx.rest, focus_path)
    focus = {
        "path": focus_path,
        "domain": focus_domain,
        "routing": extract_section(focus_text, "Routing"),
        "positions": extract_section(focus_text, "Positions"),
        "openQuestions": extract_section(focus_text, "Open Questions") if want_questions else None,
        "notes": extract_section(focus_text, "Notes") if args.clusters else None,
    }
    others = []
    for path in paths:
        if path == focus_path:
            continue
        others.append({
            "path": path,
            "domain": domain_of(path),
            "routing": extract_section(read_markdown(ctx.rest, path), "Routing"),
        })

    if ctx.as_json:
        emit_json({"focus": focus, "bridges": bridges, "others": others})
        return EXIT_OK

    print(f"=== {focus['path']} (focus) ===")
    for label, key in (("Routing", "routing"), ("Notes", "notes"),
                       ("Positions", "positions"), ("Open Questions", "openQuestions")):
        if focus.get(key):
            print(f"-- {label} --")
            print(focus[key].strip())
    print()
    print(f"=== bridges touching {focus_domain} ({len(bridges)}) ===")
    if not bridges:
        print("(none recorded)")
    else:
        print("\n".join(bridges[:args.limit]))
        if len(bridges) > args.limit:
            # Never truncate silently: a capped list that looks complete is the
            # failure this vault ranks by detectability.
            print(f"# ... and {len(bridges) - args.limit} more — raise --limit, "
                  f"or narrow with: bridges --domain \"{focus_domain}\" --topic <term>")
    print()
    print("=== other domains (routing only) ===")
    for o in others:
        print(f"-- {o['domain']} --")
        print((o["routing"] or "(no Routing section)").strip())
    return EXIT_OK
