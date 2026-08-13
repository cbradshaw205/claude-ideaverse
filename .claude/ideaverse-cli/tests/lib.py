"""Test harness for ideaverse-cli: check() bookkeeping + ground-truth helpers.

Two check kinds, same principle as the predecessor's suite:
    STRICT — anything a skill's documented contract or the exit-code table
             depends on; a failure fails the run.
    INFO   — cross-backend agreement and performance telemetry; reported,
             never fatal (drift is a finding, not a failure).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
VAULT = PACKAGE.parents[1]
CLI = PACKAGE / "cli.py"

STRICT_FAILURES: list[str] = []
INFO_NOTES: list[str] = []
COUNTS = {"strict": 0, "info": 0}


def check(kind: str, name: str, ok: bool, detail: str = "") -> None:
    COUNTS[kind] += 1
    marker = "PASS" if ok else ("FAIL" if kind == "strict" else "NOTE")
    line = f"[{kind.upper():6}] {marker}  {name}" + (f" — {detail}" if detail and not ok else "")
    print(line)
    if not ok:
        if kind == "strict":
            STRICT_FAILURES.append(f"{name}: {detail}")
        else:
            INFO_NOTES.append(f"{name}: {detail}")


def run_cli(*argv: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
    """Run cli.py end-to-end as skills would (fresh subprocess)."""
    return subprocess.run(
        [sys.executable, str(CLI), *argv],
        capture_output=True, encoding="utf-8", errors="replace",
        timeout=timeout, cwd=str(VAULT),
    )


def fs_listing(rel: str) -> set[str]:
    """Filesystem ground truth for `ls`: entries directly under rel, dirs
    suffixed '/', dot-entries excluded — mirroring vault_list semantics."""
    base = VAULT / rel if rel else VAULT
    out: set[str] = set()
    for child in base.iterdir():
        if child.name.startswith("."):
            continue
        out.add(child.name + "/" if child.is_dir() else child.name)
    return out


def wiki_md_files() -> set[str]:
    return {p.relative_to(VAULT).as_posix() for p in (VAULT / "wiki").rglob("*.md")
            if not any(part.startswith(".") for part in p.parts)}
