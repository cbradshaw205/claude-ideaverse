"""Offline contract checks: registry drift, usage errors, help text, README.

These need no Obsidian — they gate the package's own structure. The registry
check is the deliberate replacement for auto-discovery: commands/*.py on disk
and COMMAND_MODULES must name the same set, so a stray or forgotten module is
a test failure instead of a silent surface change.
"""

from __future__ import annotations

from pathlib import Path

from lib import PACKAGE, check, run_cli


def main() -> None:
    import sys
    sys.path.insert(0, str(PACKAGE))
    from commands import COMMAND_MODULES

    # -- registry matches disk ------------------------------------------------
    on_disk = {p.stem for p in (PACKAGE / "commands").glob("*.py")} - {"__init__"}
    registered = {m.__name__.rsplit(".", 1)[-1] for m in COMMAND_MODULES}
    check("strict", "registry matches commands/*.py on disk", on_disk == registered,
          f"disk-only: {on_disk - registered}, registry-only: {registered - on_disk}")

    # -- every module honors the contract ------------------------------------
    # NAME + register are required; register must leave args.run set after
    # parsing (directly, or via mode subparsers as `index` does) — the e2e
    # suite proves the latter by running every command.
    bad = [m.__name__ for m in COMMAND_MODULES
           if not (hasattr(m, "NAME") and callable(getattr(m, "register", None)))]
    check("strict", "every command module exposes NAME/register", not bad, str(bad))

    # -- usage errors exit 2 ---------------------------------------------------
    proc = run_cli("definitely-not-a-command")
    check("strict", "unknown command exits 2", proc.returncode == 2,
          f"exit={proc.returncode}")
    proc = run_cli("read")  # missing required path arg
    check("strict", "missing required arg exits 2", proc.returncode == 2,
          f"exit={proc.returncode}")

    # -- --help works everywhere ----------------------------------------------
    proc = run_cli("--help")
    check("strict", "top-level --help exits 0", proc.returncode == 0)
    for module in COMMAND_MODULES:
        proc = run_cli(module.NAME, "--help")
        check("strict", f"`{module.NAME} --help` exits 0", proc.returncode == 0,
              f"exit={proc.returncode}: {proc.stderr[:120]}")

    # -- README names every command -------------------------------------------
    readme = PACKAGE / "README.md"
    if readme.exists():
        text = readme.read_text(encoding="utf-8")
        missing = [m.NAME for m in COMMAND_MODULES if f"`{m.NAME}`" not in text]
        check("strict", "README command table names every command", not missing,
              f"missing: {missing}")
    else:
        check("strict", "README.md exists", False, "not written yet")
