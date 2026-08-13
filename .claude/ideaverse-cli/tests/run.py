#!/usr/bin/env python3
"""Test runner for ideaverse-cli. Stdlib only, no pytest.

    python .claude/ideaverse-cli/tests/run.py             # offline + live
    python .claude/ideaverse-cli/tests/run.py --offline   # no Obsidian needed

Exit codes: 0 all STRICT checks pass, 1 any STRICT failure,
7 live suites requested but the REST server is unreachable.

Modules run in an EXPLICIT list (same enumerate-don't-scan principle as the
command registry). All checks are read-only against the live vault.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
PACKAGE = TESTS.parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(PACKAGE))

import lib  # noqa: E402

OFFLINE_MODULES = ("test_contract", "test_errors")
LIVE_MODULES = ("test_rest", "test_cli_backend", "test_commands")


def server_reachable() -> bool:
    from tooling.config import Config, Context
    return Context(Config()).probe_rest()


def main() -> int:
    parser = argparse.ArgumentParser(prog="ideaverse-tests")
    parser.add_argument("--offline", action="store_true",
                        help="run only the checks that need no Obsidian")
    args = parser.parse_args()

    modules = list(OFFLINE_MODULES)
    if not args.offline:
        if server_reachable():
            modules += list(LIVE_MODULES)
        else:
            print("error: REST server unreachable — start Obsidian or pass --offline",
                  file=sys.stderr)
            return 7

    for name in modules:
        print(f"\n== {name} " + "=" * (60 - len(name)))
        __import__(name).main()

    print("\n" + "=" * 62)
    print(f"STRICT: {lib.COUNTS['strict'] - len(lib.STRICT_FAILURES)}"
          f"/{lib.COUNTS['strict']} passed"
          f"   INFO notes: {len(lib.INFO_NOTES)}/{lib.COUNTS['info']}")
    for failure in lib.STRICT_FAILURES:
        print(f"  FAIL  {failure}")
    for note in lib.INFO_NOTES:
        print(f"  note  {note}")
    return 1 if lib.STRICT_FAILURES else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
